"""Warehouse receiving, handling units, inventory ledger and reservations (plan R6 step 3).

Rules (master spec FR-03, ADR 0019):
- Only a warehouse or cross-dock site within the user's facility scope receives freight.
- A receipt against a local leg cannot exceed what was actually picked up on that leg.
- Damaged quantity goes on hold at once; held stock is never available for planning.
- Balances are projections of the append-only ledger; there is no negative stock.
- Reservations claim part of a unit; concurrent requests are serialised on the unit row.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import Field, model_validator
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app import commands
from app.auth import CurrentUser, Principal, Writer
from app.crews import IdempotencyKey, Strict, audit, aware
from app.db.directory_models import SiteProfile
from app.db.inventory_models import (
    HU_NUMBERS,
    HandlingUnit,
    InventoryMovement,
    InventoryReservation,
    WarehouseReceipt,
)
from app.db.operation_models import LocalTask, TaskEvent, TransportLeg
from app.db.reference_models import Location
from app.db.session import Database
from app.db.shipment_models import CargoLine, Shipment
from app.errors import ApiError
from app.permissions import can_write, facility_allowed
from app.timezones import site_zone

router = APIRouter(prefix="/api/v1/warehouse", tags=["Warehouse"])
STORAGE = ("WAREHOUSE", "CROSS_DOCK")
ZERO = Decimal("0")
CENT = Decimal("0.01")


def qty(value: Decimal) -> str:
    return str(Decimal(value).quantize(CENT))


# ------------------------------------------------------------------ inputs


class ReceiptInput(Strict):
    facility_id: UUID
    cargo_line_id: UUID
    shipment_id: UUID
    leg_id: UUID | None = None
    quantity: Decimal = Field(gt=0, le=1000000, decimal_places=2)
    damaged_quantity: Decimal = Field(default=ZERO, ge=0, le=1000000, decimal_places=2)
    bin: str | None = Field(default=None, max_length=40)
    received_at: datetime
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def damaged_within(self) -> "ReceiptInput":
        if self.damaged_quantity > self.quantity:
            raise ValueError("Damaged quantity cannot exceed the received quantity.")
        return self


class MovementInput(Strict):
    version: int = Field(ge=1)
    kind: Literal["MOVE", "HOLD", "RELEASE_HOLD", "ADJUST_IN", "ADJUST_OUT"]
    quantity: Decimal | None = Field(default=None, gt=0, le=1000000, decimal_places=2)
    bin: str | None = Field(default=None, min_length=1, max_length=40)
    reason: str | None = Field(default=None, max_length=2000)
    occurred_at: datetime | None = None


class ReservationInput(Strict):
    quantity: Decimal = Field(gt=0, le=1000000, decimal_places=2)
    purpose: str = Field(min_length=1, max_length=200)


class ReleaseInput(Strict):
    reason: str = Field(min_length=1, max_length=2000)


# ------------------------------------------------------------------ helpers


def need_writer(principal: Principal) -> None:
    if not can_write(principal.roles, "warehouse"):
        raise ApiError(403, "ROLE_FORBIDDEN", "Your role cannot change warehouse records.")


def facility_for(session: Session, principal: Principal, facility_id: UUID) -> Location:
    """A storage site of this organization that the user is allowed to work with."""
    location = session.scalar(
        select(Location).where(
            Location.id == facility_id, Location.organization_id == principal.organization_id
        )
    )
    if location is None or not facility_allowed(
        principal.all_facilities, principal.facility_ids, facility_id
    ):
        raise ApiError(404, "NOT_FOUND", "This warehouse is not available.")
    profile = session.scalar(select(SiteProfile).where(SiteProfile.location_id == facility_id))
    if not location.active or profile is None or not set(STORAGE) & set(profile.capabilities):
        raise ApiError(
            422, "NOT_A_WAREHOUSE", "Choose an active warehouse or cross-dock to receive freight."
        )
    return location


def iso(value: datetime | None) -> str | None:
    return value.astimezone(UTC).isoformat() if value else None


def actual_time(value: datetime | None) -> datetime:
    occurred = aware(value) if value else datetime.now(UTC)
    if occurred > datetime.now(UTC) + timedelta(minutes=15):
        raise ApiError(422, "FUTURE_TIME", "An actual warehouse event cannot be in the future.")
    return occurred


def balances(session: Session, unit_ids: list[UUID]) -> dict[UUID, dict[str, Decimal]]:
    """On hand, hold and reserved per unit, projected from the ledger."""
    result = {unit: {"on_hand": ZERO, "hold": ZERO, "reserved": ZERO} for unit in unit_ids}
    if not unit_ids:
        return result
    signed = case(
        (InventoryMovement.kind.in_(("RECEIVE", "ADJUST_IN")), InventoryMovement.quantity),
        (InventoryMovement.kind.in_(("ADJUST_OUT", "LOAD")), -InventoryMovement.quantity),
        else_=0,
    )
    held = case(
        (InventoryMovement.kind == "HOLD", InventoryMovement.quantity),
        (InventoryMovement.kind == "RELEASE_HOLD", -InventoryMovement.quantity),
        else_=0,
    )
    for unit, on_hand, hold in session.execute(
        select(InventoryMovement.unit_id, func.sum(signed), func.sum(held))
        .where(InventoryMovement.unit_id.in_(unit_ids))
        .group_by(InventoryMovement.unit_id)
    ):
        result[unit]["on_hand"] = Decimal(on_hand or 0)
        result[unit]["hold"] = Decimal(hold or 0)
    for unit, reserved in session.execute(
        select(InventoryReservation.unit_id, func.sum(InventoryReservation.quantity))
        .where(InventoryReservation.unit_id.in_(unit_ids), InventoryReservation.state == "ACTIVE")
        .group_by(InventoryReservation.unit_id)
    ):
        result[unit]["reserved"] = Decimal(reserved or 0)
    # Loaded freight has left: it no longer counts against its reservation.
    for unit, loaded in session.execute(
        select(InventoryMovement.unit_id, func.sum(InventoryMovement.quantity))
        .join(InventoryReservation, InventoryReservation.id == InventoryMovement.reservation_id)
        .where(
            InventoryMovement.unit_id.in_(unit_ids),
            InventoryMovement.kind == "LOAD",
            InventoryReservation.state == "ACTIVE",
        )
        .group_by(InventoryMovement.unit_id)
    ):
        result[unit]["reserved"] -= Decimal(loaded or 0)
    for values in result.values():
        values["available"] = values["on_hand"] - values["hold"] - values["reserved"]
    return result


def unit_out(
    unit: HandlingUnit, balance: dict[str, Decimal], names: dict[UUID, str]
) -> dict[str, Any]:
    return {
        "id": str(unit.id),
        "label": unit.label,
        "facility_id": str(unit.facility_id),
        "facility_name": names.get(unit.facility_id),
        "shipment_id": str(unit.shipment_id),
        "shipment_ref": names.get(unit.shipment_id),
        "cargo_line_id": str(unit.cargo_line_id),
        "receipt_id": str(unit.receipt_id),
        "quantity_unit": unit.quantity_unit,
        "bin": unit.bin,
        "version": unit.version,
        "created_at": iso(unit.created_at),
        **{key: qty(value) for key, value in balance.items()},
    }


def labels_for(session: Session, units: list[HandlingUnit]) -> dict[UUID, str]:
    facilities = {unit.facility_id for unit in units}
    shipments = {unit.shipment_id for unit in units}
    names: dict[UUID, str] = {}
    if facilities:
        names.update(
            session.execute(select(Location.id, Location.name).where(Location.id.in_(facilities)))
            .tuples()
            .all()
        )
    if shipments:
        names.update(
            session.execute(
                select(Shipment.id, Shipment.internal_ref).where(Shipment.id.in_(shipments))
            )
            .tuples()
            .all()
        )
    return names


def unit_detail(session: Session, unit: HandlingUnit) -> dict[str, Any]:
    result = unit_out(unit, balances(session, [unit.id])[unit.id], labels_for(session, [unit]))
    receipt = session.get(WarehouseReceipt, unit.receipt_id)
    assert receipt is not None
    result["receipt"] = {
        "id": str(receipt.id),
        "leg_id": str(receipt.leg_id) if receipt.leg_id else None,
        "quantity": str(receipt.quantity),
        "damaged_quantity": str(receipt.damaged_quantity),
        "received_at": iso(receipt.received_at),
        "notes": receipt.notes,
    }
    result["movements"] = [
        {
            "id": str(m.id),
            "kind": m.kind,
            "quantity": str(m.quantity) if m.quantity is not None else None,
            "bin": m.bin,
            "reason": m.reason,
            "occurred_at": iso(m.occurred_at),
            "recorded_at": iso(m.recorded_at),
        }
        for m in session.scalars(
            select(InventoryMovement)
            .where(InventoryMovement.unit_id == unit.id)
            .order_by(InventoryMovement.occurred_at, InventoryMovement.recorded_at)
        )
    ]
    result["reservations"] = [
        {
            "id": str(r.id),
            "quantity": str(r.quantity),
            "purpose": r.purpose,
            "state": r.state,
            "created_at": iso(r.created_at),
            "released_at": iso(r.released_at),
            "release_reason": r.release_reason,
        }
        for r in session.scalars(
            select(InventoryReservation)
            .where(InventoryReservation.unit_id == unit.id)
            .order_by(InventoryReservation.created_at)
        )
    ]
    return result


def unit_for(
    session: Session, principal: Principal, unit_id: UUID, lock: bool = False
) -> HandlingUnit:
    query = select(HandlingUnit).where(
        HandlingUnit.id == unit_id, HandlingUnit.organization_id == principal.organization_id
    )
    unit = session.scalar(query.with_for_update() if lock else query)
    if unit is None or not facility_allowed(
        principal.all_facilities, principal.facility_ids, unit.facility_id
    ):
        raise ApiError(404, "NOT_FOUND", "This handling unit is not available.")
    return unit


def start_command(
    session: Session, principal: Principal, request: Request, key: str, payload: Any
) -> tuple[str, Any]:
    need_writer(principal)
    fingerprint = commands.fingerprint(request.method, request.url.path, payload)
    return fingerprint, commands.begin(session, principal, key, fingerprint)


def done(
    session: Session,
    principal: Principal,
    unit: HandlingUnit,
    action: str,
    key: str,
    fingerprint: str,
) -> dict[str, Any]:
    session.flush()
    audit(session, principal, "handling_unit", unit.id, action, unit.version)
    result = unit_detail(session, unit)
    commands.remember(session, principal, key, fingerprint, result)
    session.commit()
    return result


def leg_progress(session: Session, legs: list[TransportLeg]) -> dict[UUID, dict[str, Decimal]]:
    ids = [leg.id for leg in legs]
    picked: dict[UUID | None, Decimal | None] = {}
    received: dict[UUID | None, Decimal | None] = {}
    if ids:
        picked = dict(
            session.execute(
                select(TaskEvent.leg_id, func.sum(TaskEvent.quantity))
                .where(TaskEvent.leg_id.in_(ids), TaskEvent.kind == "PICKUP")
                .group_by(TaskEvent.leg_id)
            )
            .tuples()
            .all()
        )
        received = dict(
            session.execute(
                select(WarehouseReceipt.leg_id, func.sum(WarehouseReceipt.quantity))
                .where(WarehouseReceipt.leg_id.in_(ids))
                .group_by(WarehouseReceipt.leg_id)
            )
            .tuples()
            .all()
        )
    return {
        leg.id: {
            "expected": leg.expected_quantity,
            "picked": Decimal(picked.get(leg.id) or 0),
            "received": Decimal(received.get(leg.id) or 0),
        }
        for leg in legs
    }


# ------------------------------------------------------------------ reads


@router.get("/facilities")
def list_facilities(principal: CurrentUser, session: Database) -> dict[str, Any]:
    rows = session.execute(
        select(Location, SiteProfile.capabilities)
        .join(SiteProfile, SiteProfile.location_id == Location.id)
        .where(Location.organization_id == principal.organization_id, Location.active)
        .order_by(Location.name)
    ).all()
    items = [
        {
            "id": str(location.id),
            "name": location.name,
            "city": location.city,
            "state": location.state,
            "timezone": site_zone(location),
            "capabilities": [c for c in capabilities if c in STORAGE],
        }
        for location, capabilities in rows
        if set(STORAGE) & set(capabilities)
        and facility_allowed(principal.all_facilities, principal.facility_ids, location.id)
    ]
    return {"items": items, "total": len(items)}


@router.get("/expected")
def expected_inbound(
    facility_id: UUID, principal: CurrentUser, session: Database
) -> dict[str, Any]:
    """Freight on local legs bound for this site that has not been received yet."""
    facility_for(session, principal, facility_id)
    rows = session.execute(
        select(TransportLeg, LocalTask, Shipment.internal_ref, CargoLine)
        .join(LocalTask, LocalTask.id == TransportLeg.task_id)
        .join(Shipment, Shipment.id == TransportLeg.shipment_id)
        .join(CargoLine, CargoLine.id == TransportLeg.cargo_line_id)
        .where(
            TransportLeg.organization_id == principal.organization_id,
            TransportLeg.destination_id == facility_id,
            LocalTask.state.notin_(("DRAFT", "CANCELLED")),
        )
        .order_by(LocalTask.planned_start, TransportLeg.id)
    ).all()
    progress = leg_progress(session, [row[0] for row in rows])
    items = []
    for leg, task, reference, cargo in rows:
        p = progress[leg.id]
        to_receive = p["picked"] - p["received"]
        not_picked = p["expected"] - p["picked"]
        if to_receive <= 0 and (not_picked <= 0 or task.state in ("COMPLETED", "FAILED")):
            continue
        items.append(
            {
                "leg_id": str(leg.id),
                "task_id": str(task.id),
                "task_title": task.title,
                "task_state": task.state,
                "planned_end": iso(task.planned_end),
                "shipment_id": str(leg.shipment_id),
                "shipment_ref": reference,
                "cargo_line_id": str(cargo.id),
                "commodity": cargo.commodity,
                "quantity_unit": cargo.quantity_unit,
                "expected": qty(p["expected"]),
                "picked": qty(p["picked"]),
                "received": qty(p["received"]),
                "ready_to_receive": qty(to_receive),
                "not_picked_up": qty(not_picked),
            }
        )
    return {"items": items, "total": len(items)}


@router.get("/inventory")
def inventory(
    principal: CurrentUser,
    session: Database,
    facility_id: UUID | None = None,
    shipment_id: UUID | None = None,
    include_empty: bool = False,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
) -> dict[str, Any]:
    conditions = [HandlingUnit.organization_id == principal.organization_id]
    if facility_id:
        facility_for(session, principal, facility_id)
        conditions.append(HandlingUnit.facility_id == facility_id)
    elif not principal.all_facilities:
        conditions.append(HandlingUnit.facility_id.in_(principal.facility_ids or (None,)))
    if shipment_id:
        conditions.append(HandlingUnit.shipment_id == shipment_id)
    units = list(
        session.scalars(
            select(HandlingUnit).where(*conditions).order_by(HandlingUnit.created_at.desc())
        )
    )
    values = balances(session, [unit.id for unit in units])
    if not include_empty:
        units = [unit for unit in units if values[unit.id]["on_hand"] > 0]
    page = units[offset : offset + limit]
    names = labels_for(session, page)
    totals = {"on_hand": ZERO, "hold": ZERO, "reserved": ZERO, "available": ZERO}
    for unit in units:
        for name in totals:
            totals[name] += values[unit.id][name]
    return {
        "items": [unit_out(unit, values[unit.id], names) for unit in page],
        "total": len(units),
        "offset": offset,
        "limit": limit,
        "totals": {name: qty(value) for name, value in totals.items()},
    }


@router.get("/units/{unit_id}")
def get_unit(unit_id: UUID, principal: CurrentUser, session: Database) -> dict[str, Any]:
    return unit_detail(session, unit_for(session, principal, unit_id))


# ------------------------------------------------------------------ commands


@router.post("/receipts", status_code=201)
def receive(
    payload: ReceiptInput,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, Any]:
    fingerprint, stored = start_command(
        session, principal, request, key, payload.model_dump(mode="json")
    )
    if stored is not None:
        return dict(stored)
    facility_for(session, principal, payload.facility_id)
    received_at = actual_time(payload.received_at)
    cargo = session.scalar(
        select(CargoLine)
        .where(
            CargoLine.id == payload.cargo_line_id,
            CargoLine.shipment_id == payload.shipment_id,
            CargoLine.organization_id == principal.organization_id,
        )
        .with_for_update()
    )
    if cargo is None:
        raise ApiError(422, "CARGO_INVALID", "Choose a cargo line of this shipment.")
    if payload.leg_id:
        leg = session.scalar(
            select(TransportLeg)
            .where(
                TransportLeg.id == payload.leg_id,
                TransportLeg.organization_id == principal.organization_id,
            )
            .with_for_update()
        )
        if leg is None or leg.cargo_line_id != cargo.id:
            raise ApiError(422, "LEG_INVALID", "This leg does not carry the chosen cargo.")
        if leg.destination_id != payload.facility_id:
            raise ApiError(422, "LEG_INVALID", "This leg is bound for a different site.")
        p = leg_progress(session, [leg])[leg.id]
        if p["received"] + payload.quantity > p["picked"]:
            raise ApiError(
                409,
                "NOT_PICKED_UP",
                f"Only {qty(p['picked'] - p['received'])} picked-up {cargo.quantity_unit} on this "
                "leg wait for receiving. Record the actual pickup first.",
            )
    else:
        if cargo.quantity is None:
            raise ApiError(
                422, "QUANTITY_UNKNOWN", "Confirm the cargo quantity on the shipment first."
            )
        already = session.scalar(
            select(func.coalesce(func.sum(WarehouseReceipt.quantity), 0)).where(
                WarehouseReceipt.cargo_line_id == cargo.id
            )
        )
        if Decimal(already or 0) + payload.quantity > cargo.quantity:
            raise ApiError(
                409,
                "QUANTITY_EXCEEDED",
                "More would be received than the shipment carries. Record a discrepancy.",
            )
    receipt = WarehouseReceipt(
        organization_id=principal.organization_id,
        facility_id=payload.facility_id,
        shipment_id=payload.shipment_id,
        cargo_line_id=cargo.id,
        leg_id=payload.leg_id,
        quantity=payload.quantity,
        damaged_quantity=payload.damaged_quantity,
        quantity_unit=cargo.quantity_unit,
        received_at=received_at,
        notes=payload.notes,
        actor_id=principal.user_id,
    )
    session.add(receipt)
    session.flush()
    number = session.scalar(select(HU_NUMBERS.next_value()))
    unit = HandlingUnit(
        organization_id=principal.organization_id,
        receipt_id=receipt.id,
        facility_id=payload.facility_id,
        shipment_id=payload.shipment_id,
        cargo_line_id=cargo.id,
        label=f"HU-{number:06d}",
        quantity_unit=cargo.quantity_unit,
        bin=payload.bin,
    )
    session.add(unit)
    session.flush()
    ledger = [InventoryMovement(kind="RECEIVE", quantity=payload.quantity, bin=payload.bin)]
    if payload.damaged_quantity > 0:
        ledger.append(
            InventoryMovement(
                kind="HOLD", quantity=payload.damaged_quantity, reason="Damaged on receipt"
            )
        )
    for movement in ledger:
        movement.organization_id = principal.organization_id
        movement.unit_id = unit.id
        movement.occurred_at = received_at
        movement.actor_id = principal.user_id
        session.add(movement)
    return done(session, principal, unit, "RECEIVE", key, fingerprint)


@router.post("/units/{unit_id}/movements", status_code=201)
def move(
    unit_id: UUID,
    payload: MovementInput,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, Any]:
    fingerprint, stored = start_command(
        session, principal, request, key, payload.model_dump(mode="json")
    )
    if stored is not None:
        return dict(stored)
    unit = unit_for(session, principal, unit_id, lock=True)
    if unit.version != payload.version:
        raise ApiError(409, "STALE_VERSION", "This unit changed. Reload it before saving.")
    occurred = actual_time(payload.occurred_at)
    balance = balances(session, [unit.id])[unit.id]
    if payload.kind == "MOVE":
        if not payload.bin or payload.quantity is not None:
            raise ApiError(422, "BIN_REQUIRED", "A move names the new bin and no quantity.")
        if payload.bin == unit.bin:
            raise ApiError(422, "NOTHING_CHANGES", "The unit is already in that bin.")
        unit.bin = payload.bin
    else:
        if payload.quantity is None:
            raise ApiError(422, "QUANTITY_REQUIRED", "Enter the quantity.")
        if not (payload.reason or "").strip():
            raise ApiError(422, "REASON_REQUIRED", "Explain the hold, release or adjustment.")
        limit = {
            "HOLD": balance["available"],
            "RELEASE_HOLD": balance["hold"],
            "ADJUST_OUT": balance["available"],
            "ADJUST_IN": None,
        }[payload.kind]
        if limit is not None and payload.quantity > limit:
            raise ApiError(
                409,
                "QUANTITY_EXCEEDED",
                f"Only {qty(limit)} {unit.quantity_unit} can be used for this; stock never goes "
                "negative and reserved or held freight stays protected.",
            )
    session.add(
        InventoryMovement(
            organization_id=principal.organization_id,
            unit_id=unit.id,
            kind=payload.kind,
            quantity=payload.quantity,
            bin=payload.bin if payload.kind == "MOVE" else None,
            reason=payload.reason,
            occurred_at=occurred,
            actor_id=principal.user_id,
        )
    )
    unit.version += 1
    return done(session, principal, unit, payload.kind, key, fingerprint)


@router.post("/units/{unit_id}/reservations", status_code=201)
def reserve(
    unit_id: UUID,
    payload: ReservationInput,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, Any]:
    fingerprint, stored = start_command(
        session, principal, request, key, payload.model_dump(mode="json")
    )
    if stored is not None:
        return dict(stored)
    unit = unit_for(session, principal, unit_id, lock=True)
    available = balances(session, [unit.id])[unit.id]["available"]
    if payload.quantity > available:
        raise ApiError(
            409,
            "QUANTITY_EXCEEDED",
            f"Only {qty(available)} {unit.quantity_unit} are available; held and reserved freight "
            "cannot be reserved again.",
        )
    session.add(
        InventoryReservation(
            organization_id=principal.organization_id,
            unit_id=unit.id,
            quantity=payload.quantity,
            purpose=payload.purpose,
            created_by=principal.user_id,
        )
    )
    unit.version += 1
    return done(session, principal, unit, "RESERVE", key, fingerprint)


@router.post("/reservations/{reservation_id}/release")
def release(
    reservation_id: UUID,
    payload: ReleaseInput,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, Any]:
    fingerprint, stored = start_command(
        session, principal, request, key, payload.model_dump(mode="json")
    )
    if stored is not None:
        return dict(stored)
    reservation = session.scalar(
        select(InventoryReservation).where(
            InventoryReservation.id == reservation_id,
            InventoryReservation.organization_id == principal.organization_id,
        )
    )
    if reservation is None:
        raise ApiError(404, "NOT_FOUND", "This reservation is not available.")
    unit = unit_for(session, principal, reservation.unit_id, lock=True)
    session.refresh(reservation)
    if reservation.state != "ACTIVE":
        raise ApiError(409, "ALREADY_RELEASED", "This reservation was already released.")
    from app.db.plan_models import TripAllocation

    if session.scalar(
        select(TripAllocation.id).where(TripAllocation.reservation_id == reservation.id)
    ):
        raise ApiError(
            409,
            "RESERVED_FOR_TRIP",
            "This freight is allocated to a trip plan. Remove it from the trip instead.",
        )
    reservation.state = "RELEASED"
    reservation.released_at = datetime.now(UTC)
    reservation.release_reason = payload.reason
    unit.version += 1
    return done(session, principal, unit, "RELEASE", key, fingerprint)
