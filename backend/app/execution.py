"""Trip execution: loading, en-route pickup, delivery outcomes, returns and POD (R6 step 5).

Master spec FR-05 / FR-07:
- Loading a warehouse unit moves custody to the trip (an inventory LOAD against its
  reservation); an en-route pickup is confirmed per allocation.
- Dispatch needs the freight of the first stop on board and freezes a manifest snapshot.
- Each delivery records delivered / short / damaged / refused quantities. Refused freight stays
  on board until it is returned into a warehouse (on hold for review) or delivered later.
- A trip completes only when nothing is left on board. Delivery and POD are separate facts.
- Nothing is ever recorded from simulated GPS or crew status.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import commands
from app.auth import CurrentUser, Principal, Writer
from app.crews import IdempotencyKey, Strict
from app.db.document_models import ShipmentDocument
from app.db.execution_models import ShipmentPod, TripFreightEvent, TripManifest
from app.db.inventory_models import (
    HU_NUMBERS,
    HandlingUnit,
    InventoryMovement,
    InventoryReservation,
    WarehouseReceipt,
)
from app.db.plan_models import TripAllocation, TripStop
from app.db.session import Database
from app.db.shipment_models import CargoLine, Shipment, ShipmentStop
from app.db.trip_models import Trip
from app.documents import missing_for_pickup
from app.errors import ApiError
from app.shipments import writer_for_shipments
from app.trip_plans import plan_view, release_reservation, trip_for
from app.trips import audit, trip_locked
from app.warehouse import actual_time, facility_for, qty

router = APIRouter(prefix="/api/v1", tags=["Trip execution"])
ON_BOARD = ("LOAD", "PICKUP")
RESOLVED = ("DELIVER", "SHORT", "DAMAGE", "RETURN")
OUTCOMES = {
    "DELIVER": "delivered",
    "SHORT": "short",
    "DAMAGE": "damaged",
    "REFUSE": "refused",
    "RETURN": "returned",
}


class FreightEventInput(Strict):
    allocation_id: UUID
    kind: Literal["LOAD", "PICKUP", "DELIVER", "SHORT", "DAMAGE", "REFUSE", "RETURN"]
    quantity: Decimal = Field(gt=0, le=1000000, decimal_places=2)
    occurred_at: datetime
    return_to: UUID | None = None
    notes: str | None = Field(default=None, max_length=2000)


class PodInput(Strict):
    received_at: datetime
    document_reference: str = Field(min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)


def progress(session: Session, trip_id: UUID) -> dict[UUID, dict[str, Decimal]]:
    rows = session.execute(
        select(
            TripFreightEvent.allocation_id,
            TripFreightEvent.kind,
            func.sum(TripFreightEvent.quantity),
        )
        .where(TripFreightEvent.trip_id == trip_id)
        .group_by(TripFreightEvent.allocation_id, TripFreightEvent.kind)
    ).all()
    totals: dict[UUID, dict[str, Decimal]] = {}
    for allocation_id, kind, total in rows:
        totals.setdefault(allocation_id, {})[kind] = Decimal(total)
    result = {}
    for allocation in session.scalars(
        select(TripAllocation).where(TripAllocation.trip_id == trip_id)
    ):
        t = totals.get(allocation.id, {})
        loaded = sum((t.get(k, Decimal(0)) for k in ON_BOARD), Decimal(0))
        resolved = sum((t.get(k, Decimal(0)) for k in RESOLVED), Decimal(0))
        result[allocation.id] = {
            "planned": allocation.quantity,
            "loaded": loaded,
            "to_load": allocation.quantity - loaded,
            "on_board": loaded - resolved,
            **{OUTCOMES[k]: t.get(k, Decimal(0)) for k in OUTCOMES},
        }
    return result


def execution_view(session: Session, trip: Trip) -> dict[str, Any]:
    plan = plan_view(session, trip)
    done = progress(session, trip.id)
    for row in plan["allocations"]:
        row["progress"] = {key: qty(value) for key, value in done[UUID(row["id"])].items()}
    events = session.scalars(
        select(TripFreightEvent)
        .where(TripFreightEvent.trip_id == trip.id)
        .order_by(TripFreightEvent.occurred_at, TripFreightEvent.recorded_at)
    )
    manifest = session.scalar(
        select(TripManifest)
        .where(TripManifest.trip_id == trip.id)
        .order_by(TripManifest.created_at.desc())
        .limit(1)
    )
    shipments = {UUID(a["shipment_id"]) for a in plan["allocations"]}
    pods = session.scalars(
        select(ShipmentPod)
        .where(ShipmentPod.shipment_id.in_(shipments or {None}))
        .order_by(ShipmentPod.received_at)
    )
    return {
        **plan,
        "events": [
            {
                "id": str(e.id),
                "allocation_id": str(e.allocation_id),
                "kind": e.kind,
                "quantity": qty(e.quantity),
                "location_id": str(e.location_id),
                "occurred_at": e.occurred_at.astimezone(UTC).isoformat(),
                "notes": e.notes,
            }
            for e in events
        ],
        "manifest": {
            "plan_revision": manifest.plan_revision,
            "created_at": manifest.created_at.astimezone(UTC).isoformat(),
            **manifest.snapshot,
        }
        if manifest
        else None,
        "pods": [pod_out(p) for p in pods]
        + [
            {
                "id": str(d.id),
                "shipment_id": str(d.shipment_id),
                "received_at": d.uploaded_at.astimezone(UTC).isoformat(),
                "document_reference": d.filename,
                "notes": d.notes,
                "document_id": str(d.id),
            }
            for d in session.scalars(
                select(ShipmentDocument)
                .where(
                    ShipmentDocument.shipment_id.in_(shipments or {None}),
                    ShipmentDocument.kind == "POD",
                    ShipmentDocument.active,
                )
                .order_by(ShipmentDocument.uploaded_at)
            )
        ],
        "on_board": qty(sum((p["on_board"] for p in done.values()), Decimal(0))),
    }


def pod_out(pod: ShipmentPod) -> dict[str, Any]:
    return {
        "id": str(pod.id),
        "shipment_id": str(pod.shipment_id),
        "received_at": pod.received_at.astimezone(UTC).isoformat(),
        "document_reference": pod.document_reference,
        "notes": pod.notes,
    }


# ------------------------------------------------------------------ trip status hooks


def before_dispatch(session: Session, principal: Principal, trip: Trip) -> None:
    """Called by the trip status change: freight of the first stop must be on board."""
    if trip.plan_state != "PUBLISHED":
        return
    first = session.scalar(
        select(TripStop.id).where(TripStop.trip_id == trip.id, TripStop.position == 0)
    )
    done = progress(session, trip.id)
    missing = [
        a
        for a in session.scalars(
            select(TripAllocation).where(
                TripAllocation.trip_id == trip.id, TripAllocation.pickup_stop_id == first
            )
        )
        if done[a.id]["to_load"] > 0
    ]
    if missing:
        raise ApiError(
            409,
            "LOAD_NOT_CONFIRMED",
            f"Confirm loading of the first stop's freight before dispatch ({len(missing)} "
            "allocation(s) not fully on board).",
        )
    view = execution_view(session, trip)
    session.add(
        TripManifest(
            organization_id=principal.organization_id,
            trip_id=trip.id,
            plan_revision=trip.plan_revision,
            actor_id=principal.user_id,
            snapshot={
                "dispatched_at": datetime.now(UTC).isoformat(),
                "cargo_unit": view["cargo_unit"],
                "vehicle_id": str(trip.vehicle_id) if trip.vehicle_id else None,
                "driver_id": str(trip.driver_id) if trip.driver_id else None,
                "stops": view["stops"],
                "allocations": view["allocations"],
            },
        )
    )


def before_cancel(session: Session, trip: Trip) -> None:
    if any(p["on_board"] > 0 for p in progress(session, trip.id).values()):
        raise ApiError(
            409,
            "FREIGHT_ON_BOARD",
            "Freight is on board: deliver or return it before cancelling the trip.",
        )


def before_complete(session: Session, trip: Trip) -> None:
    if trip.plan_state == "NONE":
        return
    done = progress(session, trip.id)
    if any(p["on_board"] > 0 for p in done.values()):
        raise ApiError(
            409,
            "FREIGHT_ON_BOARD",
            "Freight is still on board. Record its delivery, shortage, damage or return first.",
        )
    for allocation in session.scalars(
        select(TripAllocation).where(TripAllocation.trip_id == trip.id)
    ):
        if done[allocation.id]["to_load"] > 0:
            release_reservation(
                session, allocation.reservation_id, f"Trip {trip.trip_number} completed"
            )


# ------------------------------------------------------------------ endpoints


@router.get("/trips/{trip_id}/execution")
def get_execution(trip_id: UUID, principal: CurrentUser, session: Database) -> dict[str, Any]:
    return execution_view(session, trip_for(session, principal, trip_id))


@router.post("/trips/{trip_id}/execution/events", status_code=201)
def record_freight_event(
    trip_id: UUID,
    payload: FreightEventInput,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, Any]:
    writer_for_shipments(principal)
    fingerprint = commands.fingerprint(
        request.method, request.url.path, payload.model_dump(mode="json")
    )
    stored = commands.begin(session, principal, key, fingerprint)
    if stored is not None:
        return dict(stored)
    trip = trip_locked(session, principal, trip_id)
    if trip.plan_state != "PUBLISHED" or trip.status in ("COMPLETED", "CANCELLED"):
        raise ApiError(
            409, "NOT_EXECUTABLE", "Record freight only on an open trip with a published plan."
        )
    allocation = session.scalar(
        select(TripAllocation).where(
            TripAllocation.id == payload.allocation_id, TripAllocation.trip_id == trip.id
        )
    )
    if allocation is None:
        raise ApiError(422, "ALLOCATION_INVALID", "Choose freight of this trip.")
    occurred = actual_time(payload.occurred_at)
    p = progress(session, trip.id)[allocation.id]
    stops = {s.id: s for s in session.scalars(select(TripStop).where(TripStop.trip_id == trip.id))}
    pickup, delivery = stops[allocation.pickup_stop_id], stops[allocation.delivery_stop_id]
    kind, amount = payload.kind, payload.quantity
    location = pickup.location_id if kind in ON_BOARD else delivery.location_id
    if kind in ("SHORT", "DAMAGE", "REFUSE", "RETURN") and not (payload.notes or "").strip():
        raise ApiError(422, "NOTES_REQUIRED", "Describe the shortage, damage, refusal or return.")
    if kind in ON_BOARD:
        if (kind == "LOAD") != (allocation.unit_id is not None):
            raise ApiError(
                422,
                "KIND_INVALID",
                "Load warehouse units; confirm en-route freight as a pickup.",
            )
        if amount > p["to_load"]:
            raise ApiError(
                409, "QUANTITY_EXCEEDED", f"Only {qty(p['to_load'])} remain to be put on board."
            )
        if kind == "LOAD":
            load_unit(session, principal, allocation, amount, occurred)
        else:
            # The shipper's own pickup needs its BOL and cargo photo on file first.
            for shipper_stop in session.scalars(
                select(ShipmentStop.id).where(
                    ShipmentStop.shipment_id == allocation.shipment_id,
                    ShipmentStop.stop_type == "PICKUP",
                    ShipmentStop.location_id == location,
                )
            ):
                missing = missing_for_pickup(session, shipper_stop)
                if missing:
                    raise ApiError(409, "DOCUMENTS_REQUIRED", missing)
    else:
        if trip.status == "PLANNED":
            raise ApiError(409, "NOT_DISPATCHED", "Dispatch the trip before recording delivery.")
        limit = p["on_board"] - (p["refused"] if kind == "REFUSE" else Decimal(0))
        if amount > limit:
            raise ApiError(
                409, "QUANTITY_EXCEEDED", f"Only {qty(max(limit, Decimal(0)))} are on board."
            )
        if kind == "RETURN":
            if payload.return_to is None:
                raise ApiError(422, "RETURN_SITE_REQUIRED", "Choose the warehouse receiving it.")
            location = payload.return_to
            return_to_warehouse(session, principal, trip, allocation, amount, occurred, payload)
        if trip.status == "DISPATCHED":
            trip.status = "IN_PROGRESS"
    session.add(
        TripFreightEvent(
            organization_id=principal.organization_id,
            trip_id=trip.id,
            allocation_id=allocation.id,
            kind=kind,
            quantity=amount,
            location_id=location,
            occurred_at=occurred,
            notes=payload.notes,
            actor_id=principal.user_id,
        )
    )
    trip.version += 1
    trip.updated_at = datetime.now(UTC)
    session.flush()
    audit(session, principal, "trip", trip.id, f"FREIGHT_{kind}", trip.version)
    result = execution_view(session, trip)
    commands.remember(session, principal, key, fingerprint, result)
    session.commit()
    return result


def load_unit(
    session: Session,
    principal: Principal,
    allocation: TripAllocation,
    amount: Decimal,
    occurred: datetime,
) -> None:
    unit = session.scalar(
        select(HandlingUnit).where(HandlingUnit.id == allocation.unit_id).with_for_update()
    )
    reservation = session.get(InventoryReservation, allocation.reservation_id)
    if unit is None or reservation is None or reservation.state != "ACTIVE":
        raise ApiError(409, "RESERVATION_MISSING", "This freight is no longer reserved.")
    session.add(
        InventoryMovement(
            organization_id=principal.organization_id,
            unit_id=unit.id,
            kind="LOAD",
            quantity=amount,
            reservation_id=reservation.id,
            occurred_at=occurred,
            actor_id=principal.user_id,
        )
    )
    session.flush()
    loaded = session.scalar(
        select(func.sum(InventoryMovement.quantity)).where(
            InventoryMovement.reservation_id == reservation.id
        )
    )
    if Decimal(loaded or 0) >= reservation.quantity:
        reservation.state = "CONSUMED"
    unit.version += 1


def return_to_warehouse(
    session: Session,
    principal: Principal,
    trip: Trip,
    allocation: TripAllocation,
    amount: Decimal,
    occurred: datetime,
    payload: FreightEventInput,
) -> None:
    assert payload.return_to is not None
    facility_for(session, principal, payload.return_to)
    cargo = session.get(CargoLine, allocation.cargo_line_id)
    assert cargo is not None
    receipt = WarehouseReceipt(
        organization_id=principal.organization_id,
        facility_id=payload.return_to,
        shipment_id=allocation.shipment_id,
        cargo_line_id=allocation.cargo_line_id,
        source="RETURN",
        allocation_id=allocation.id,
        quantity=amount,
        quantity_unit=cargo.quantity_unit,
        received_at=occurred,
        notes=f"Returned from trip {trip.trip_number}: {payload.notes}",
        actor_id=principal.user_id,
    )
    session.add(receipt)
    session.flush()
    number = session.scalar(select(HU_NUMBERS.next_value()))
    unit = HandlingUnit(
        organization_id=principal.organization_id,
        receipt_id=receipt.id,
        facility_id=payload.return_to,
        shipment_id=allocation.shipment_id,
        cargo_line_id=allocation.cargo_line_id,
        label=f"HU-{number:06d}",
        quantity_unit=cargo.quantity_unit,
    )
    session.add(unit)
    session.flush()
    for kind, reason in (("RECEIVE", None), ("HOLD", "Returned freight: review before use")):
        session.add(
            InventoryMovement(
                organization_id=principal.organization_id,
                unit_id=unit.id,
                kind=kind,
                quantity=amount,
                reason=reason,
                occurred_at=occurred,
                actor_id=principal.user_id,
            )
        )


@router.get("/shipments/{shipment_id}/pods")
def list_pods(shipment_id: UUID, principal: CurrentUser, session: Database) -> dict[str, Any]:
    shipment_of(session, principal, shipment_id)
    pods = session.scalars(
        select(ShipmentPod)
        .where(ShipmentPod.shipment_id == shipment_id)
        .order_by(ShipmentPod.received_at)
    )
    return {"items": [pod_out(p) for p in pods]}


@router.post("/shipments/{shipment_id}/pods", status_code=201)
def record_pod(
    shipment_id: UUID,
    payload: PodInput,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, Any]:
    writer_for_shipments(principal)
    fingerprint = commands.fingerprint(
        request.method, request.url.path, payload.model_dump(mode="json")
    )
    stored = commands.begin(session, principal, key, fingerprint)
    if stored is not None:
        return dict(stored)
    shipment_of(session, principal, shipment_id)
    pod = ShipmentPod(
        organization_id=principal.organization_id,
        shipment_id=shipment_id,
        received_at=actual_time(payload.received_at),
        document_reference=payload.document_reference.strip(),
        notes=payload.notes,
        actor_id=principal.user_id,
    )
    session.add(pod)
    session.flush()
    result = pod_out(pod)
    commands.remember(session, principal, key, fingerprint, result)
    session.commit()
    return result


def shipment_of(session: Session, principal: Principal, shipment_id: UUID) -> Shipment:
    shipment = session.scalar(
        select(Shipment).where(
            Shipment.id == shipment_id, Shipment.organization_id == principal.organization_id
        )
    )
    if shipment is None:
        raise ApiError(404, "NOT_FOUND", "This shipment is not available.")
    return shipment
