"""Shipment registry API (Phase 2a, spec FR-01)."""

import hashlib
import json
import re
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import Session

from app.auth import CurrentUser, Principal, Writer
from app.db.reference_models import AuditEvent, CommandReceipt, Location, Party
from app.db.session import Database
from app.db.shipment_models import (
    SHIPMENT_NUMBERS,
    Appointment,
    CargoLine,
    Shipment,
    ShipmentReference,
    ShipmentStop,
)
from app.errors import ApiError
from app.permissions import can_write

router = APIRouter(prefix="/api/v1/shipments", tags=["Shipments"])
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]
Status = Literal["DRAFT", "BOOKED", "ACTIVE", "DELIVERED", "CLOSED", "CANCELLED"]
EDITABLE = {"DRAFT", "BOOKED", "ACTIVE"}
TRANSITIONS: dict[str, set[str]] = {
    "DRAFT": {"BOOKED", "CANCELLED"},
    "BOOKED": {"ACTIVE", "CANCELLED"},
    "ACTIVE": {"DELIVERED"},
    "DELIVERED": {"CLOSED"},
}
NOT_NORMALIZED = re.compile(r"[\s\-#./_]")


def normalize_reference(raw: str) -> str:
    return NOT_NORMALIZED.sub("", raw.upper())


class Strict(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class ReferenceInput(Strict):
    ref_type: Literal["BROKER_LOAD", "CUSTOMER", "PO", "BOL", "PICKUP", "DELIVERY", "OTHER"]
    raw_value: str = Field(min_length=1, max_length=100)
    issuer_party_id: UUID | None = None

    @field_validator("raw_value")
    @classmethod
    def has_characters(cls, value: str) -> str:
        if not normalize_reference(value):
            raise ValueError("Reference needs letters or digits")
        return value


class AppointmentInput(Strict):
    kind: Literal["UNKNOWN", "EXACT", "WINDOW", "BY", "FCFS"] = "UNKNOWN"
    local_start: datetime | None = None
    local_end: datetime | None = None
    timezone: str | None = Field(default=None, max_length=64)
    raw: str | None = Field(default=None, max_length=200)
    reason: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def shape(self) -> "AppointmentInput":
        for value in (self.local_start, self.local_end):
            if value is not None and value.tzinfo is not None:
                raise ValueError("Give local facility time without an offset; set timezone")
        start, end = self.local_start, self.local_end
        required = {
            "UNKNOWN": (False, False),
            "EXACT": (True, False),
            "WINDOW": (True, True),
            "BY": (False, True),
            "FCFS": (True, True),
        }[self.kind]
        if (start is not None, end is not None) != required:
            names = {
                "UNKNOWN": "no times",
                "EXACT": "a start time only",
                "WINDOW": "a start and an end",
                "BY": "an end time only",
                "FCFS": "a start and an end",
            }
            raise ValueError(f"{self.kind} appointment needs {names[self.kind]}")
        if start and end and end < start:
            raise ValueError("Appointment end is before start")
        if (start or end) and not self.timezone:
            raise ValueError("Timezone is required when the appointment has times")
        return self


class StopInput(Strict):
    id: UUID | None = None
    stop_type: Literal["PICKUP", "DELIVERY"]
    location_id: UUID | None = None
    unresolved_location: str | None = Field(default=None, max_length=300)
    instructions: str | None = Field(default=None, max_length=2000)
    service_duration_min: int | None = Field(default=None, ge=0, le=24 * 60)
    appointment: AppointmentInput = Field(default_factory=AppointmentInput)

    @model_validator(mode="after")
    def located(self) -> "StopInput":
        if self.unresolved_location == "":
            self.unresolved_location = None
        if self.location_id is None and not self.unresolved_location:
            raise ValueError("Choose a location or describe the unresolved place")
        return self


class CargoInput(Strict):
    pickup_stop: int = Field(ge=0, description="Index into stops")
    delivery_stop: int = Field(ge=0, description="Index into stops")
    commodity: str | None = Field(default=None, max_length=200)
    quantity: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    quantity_unit: Literal["PALLET", "PIECE", "CARTON", "CRATE", "OTHER"] = "PALLET"
    pallets: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    floor_spots: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    linear_in: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    weight_lb: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    stackable: bool | None = None
    raw_quantity: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)


class ShipmentInput(Strict):
    service_type: Literal["UNKNOWN", "STANDARD", "DIRECT_PARTIAL", "WAREHOUSE_CONSOLIDATION"] = (
        "UNKNOWN"
    )
    booking_party_id: UUID | None = None
    consolidation_permission: bool | None = None
    split_permission: bool | None = None
    notes: str | None = Field(default=None, max_length=4000)
    references: list[ReferenceInput] = Field(default_factory=list, max_length=30)
    stops: list[StopInput] = Field(default_factory=list, max_length=40)
    cargo_lines: list[CargoInput] = Field(default_factory=list, max_length=100)
    version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def consistent(self) -> "ShipmentInput":
        seen = [stop.id for stop in self.stops if stop.id is not None]
        if len(seen) != len(set(seen)):
            raise ValueError("A stop appears twice")
        keys = [
            (ref.ref_type, normalize_reference(ref.raw_value), ref.issuer_party_id)
            for ref in self.references
        ]
        if len(keys) != len(set(keys)):
            raise ValueError("A reference appears twice")
        for line in self.cargo_lines:
            if line.pickup_stop >= len(self.stops) or line.delivery_stop >= len(self.stops):
                raise ValueError("Cargo line points to a stop that does not exist")
            pickup, delivery = self.stops[line.pickup_stop], self.stops[line.delivery_stop]
            if pickup.stop_type != "PICKUP" or delivery.stop_type != "DELIVERY":
                raise ValueError("Cargo goes from a pickup stop to a delivery stop")
            if line.pickup_stop >= line.delivery_stop:
                raise ValueError("A cargo line's pickup must come before its delivery")
        return self


class StatusInput(Strict):
    status: Status
    version: int = Field(ge=1)


def to_utc(local: datetime | None, timezone: str | None) -> datetime | None:
    if local is None or timezone is None:
        return None
    try:
        zone = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise ApiError(422, "INVALID_TIMEZONE", f"Unknown time zone {timezone}.") from None
    early = local.replace(tzinfo=zone, fold=0)
    late = local.replace(tzinfo=zone, fold=1)
    if early.utcoffset() != late.utcoffset():
        raise ApiError(
            422,
            "AMBIGUOUS_LOCAL_TIME",
            f"{local:%Y-%m-%d %H:%M} happens twice in {timezone}. Pick another time.",
        )
    if early.astimezone(UTC).astimezone(zone).replace(tzinfo=None) != local:
        raise ApiError(
            422,
            "NONEXISTENT_LOCAL_TIME",
            f"{local:%Y-%m-%d %H:%M} does not exist in {timezone} (clock change).",
        )
    return early.astimezone(UTC)


def readiness(session: Session, shipment: Shipment) -> list[str]:
    issues: list[str] = []
    if shipment.booking_party_id is None:
        issues.append("Choose the booking party.")
    refs = session.scalar(
        select(func.count())
        .select_from(ShipmentReference)
        .where(ShipmentReference.shipment_id == shipment.id)
    )
    if not refs:
        issues.append("Add at least one reference.")
    stops = session.scalars(
        select(ShipmentStop)
        .where(ShipmentStop.shipment_id == shipment.id)
        .order_by(ShipmentStop.sequence)
    ).all()
    if not any(stop.stop_type == "PICKUP" for stop in stops) or not any(
        stop.stop_type == "DELIVERY" for stop in stops
    ):
        issues.append("Add at least one pickup and one delivery.")
    elif stops[0].stop_type != "PICKUP" or stops[-1].stop_type != "DELIVERY":
        issues.append("The route must start with a pickup and end with a delivery.")
    for stop in stops:
        if stop.location_id is None:
            issues.append(f"Stop {stop.sequence}: resolve the location.")
        kind = session.scalar(
            select(Appointment.kind).where(Appointment.stop_id == stop.id, Appointment.active)
        )
        if kind in (None, "UNKNOWN"):
            issues.append(f"Stop {stop.sequence}: set the appointment or window.")
    lines = session.scalar(
        select(func.count()).select_from(CargoLine).where(CargoLine.shipment_id == shipment.id)
    )
    if not lines:
        issues.append("Add at least one cargo line.")
    return issues


def duplicates(session: Session, shipment: Shipment) -> list[dict[str, object]]:
    mine = ShipmentReference
    other = select(ShipmentReference).subquery()
    rows = session.execute(
        select(Shipment.id, Shipment.internal_ref, other.c.ref_type, other.c.raw_value)
        .join(other, other.c.shipment_id == Shipment.id)
        .where(
            Shipment.organization_id == shipment.organization_id,
            Shipment.id != shipment.id,
            Shipment.status != "CANCELLED",
            exists().where(
                mine.shipment_id == shipment.id,
                mine.ref_type == other.c.ref_type,
                mine.normalized_value == other.c.normalized_value,
                or_(
                    mine.issuer_party_id == other.c.issuer_party_id,
                    and_(mine.issuer_party_id.is_(None), other.c.issuer_party_id.is_(None)),
                ),
            ),
        )
        .order_by(Shipment.internal_ref)
        .limit(20)
    ).all()
    return [
        {
            "shipment_id": str(row[0]),
            "internal_ref": row[1],
            "ref_type": row[2],
            "raw_value": row[3],
        }
        for row in rows
    ]


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def appointment_out(appointment: Appointment | None, revisions: int) -> dict[str, object] | None:
    if appointment is None:
        return None
    return {
        "revision": appointment.revision,
        "revisions": revisions,
        "kind": appointment.kind,
        "local_start": iso(appointment.local_start),
        "local_end": iso(appointment.local_end),
        "timezone": appointment.timezone,
        "utc_start": iso(appointment.utc_start),
        "utc_end": iso(appointment.utc_end),
        "raw": appointment.raw,
        "reason": appointment.reason,
    }


def num(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def detail(session: Session, shipment: Shipment) -> dict[str, Any]:
    references = session.scalars(
        select(ShipmentReference)
        .where(ShipmentReference.shipment_id == shipment.id)
        .order_by(ShipmentReference.ref_type, ShipmentReference.normalized_value)
    ).all()
    stops = session.scalars(
        select(ShipmentStop)
        .where(ShipmentStop.shipment_id == shipment.id)
        .order_by(ShipmentStop.sequence)
    ).all()
    stop_out = []
    for stop in stops:
        active = session.scalar(
            select(Appointment).where(Appointment.stop_id == stop.id, Appointment.active)
        )
        count = (
            session.scalar(
                select(func.count()).select_from(Appointment).where(Appointment.stop_id == stop.id)
            )
            or 0
        )
        stop_out.append(
            {
                "id": str(stop.id),
                "sequence": stop.sequence,
                "stop_type": stop.stop_type,
                "location_id": str(stop.location_id) if stop.location_id else None,
                "unresolved_location": stop.unresolved_location,
                "instructions": stop.instructions,
                "service_duration_min": stop.service_duration_min,
                "appointment": appointment_out(active, count),
            }
        )
    lines = session.scalars(
        select(CargoLine).where(CargoLine.shipment_id == shipment.id).order_by(CargoLine.id)
    ).all()
    return {
        "id": str(shipment.id),
        "internal_ref": shipment.internal_ref,
        "status": shipment.status,
        "service_type": shipment.service_type,
        "booking_party_id": str(shipment.booking_party_id) if shipment.booking_party_id else None,
        "consolidation_permission": shipment.consolidation_permission,
        "split_permission": shipment.split_permission,
        "notes": shipment.notes,
        "origin": shipment.origin,
        "loaded_miles": str(shipment.loaded_miles) if shipment.loaded_miles is not None else None,
        "miles_source": shipment.miles_source,
        "version": shipment.version,
        "created_at": shipment.created_at.isoformat(),
        "updated_at": shipment.updated_at.isoformat(),
        "references": [
            {
                "id": str(ref.id),
                "ref_type": ref.ref_type,
                "issuer_party_id": str(ref.issuer_party_id) if ref.issuer_party_id else None,
                "raw_value": ref.raw_value,
                "normalized_value": ref.normalized_value,
            }
            for ref in references
        ],
        "stops": stop_out,
        "cargo_lines": [
            {
                "id": str(line.id),
                "pickup_stop_id": str(line.pickup_stop_id),
                "delivery_stop_id": str(line.delivery_stop_id),
                "commodity": line.commodity,
                "quantity": num(line.quantity),
                "quantity_unit": line.quantity_unit,
                "pallets": num(line.pallets),
                "floor_spots": num(line.floor_spots),
                "linear_in": num(line.linear_in),
                "weight_lb": num(line.weight_lb),
                "stackable": line.stackable,
                "raw_quantity": line.raw_quantity,
                "notes": line.notes,
            }
            for line in lines
        ],
        "readiness": readiness(session, shipment),
        "possible_duplicates": duplicates(session, shipment),
    }


def check_links(session: Session, principal: Principal, payload: ShipmentInput) -> None:
    parties = {payload.booking_party_id} | {ref.issuer_party_id for ref in payload.references}
    parties.discard(None)
    if parties:
        found = session.scalar(
            select(func.count())
            .select_from(Party)
            .where(Party.id.in_(parties), Party.organization_id == principal.organization_id)
        )
        if found != len(parties):
            raise ApiError(422, "INVALID_PARTY", "Choose parties from your organization.")
    locations = {stop.location_id for stop in payload.stops if stop.location_id}
    if locations:
        found = session.scalar(
            select(func.count())
            .select_from(Location)
            .where(
                Location.id.in_(locations), Location.organization_id == principal.organization_id
            )
        )
        if found != len(locations):
            raise ApiError(422, "INVALID_LOCATION", "Choose locations from your organization.")


def write_children(
    session: Session, principal: Principal, shipment: Shipment, payload: ShipmentInput
) -> None:
    session.query(CargoLine).filter(CargoLine.shipment_id == shipment.id).delete()
    session.query(ShipmentReference).filter(ShipmentReference.shipment_id == shipment.id).delete()
    session.add_all(
        ShipmentReference(
            organization_id=shipment.organization_id,
            shipment_id=shipment.id,
            ref_type=ref.ref_type,
            issuer_party_id=ref.issuer_party_id,
            raw_value=ref.raw_value,
            normalized_value=normalize_reference(ref.raw_value),
        )
        for ref in payload.references
    )
    existing = {
        stop.id: stop
        for stop in session.scalars(
            select(ShipmentStop).where(ShipmentStop.shipment_id == shipment.id).with_for_update()
        )
    }
    unknown = {stop.id for stop in payload.stops if stop.id} - set(existing)
    if unknown:
        raise ApiError(422, "INVALID_STOP", "A stop does not belong to this shipment.")
    kept = {stop.id for stop in payload.stops if stop.id}
    for stop_id, removed in existing.items():
        if stop_id not in kept:
            if shipment.status != "DRAFT":
                raise ApiError(
                    409,
                    "STOP_REMOVAL_LOCKED",
                    "Stops can be removed only while the shipment is a draft.",
                )
            session.delete(removed)
    session.flush()
    stop_ids: list[UUID] = []
    for index, item in enumerate(payload.stops, start=1):
        stop: ShipmentStop | None = existing.get(item.id) if item.id else None
        if stop is None:
            stop = ShipmentStop(organization_id=shipment.organization_id, shipment_id=shipment.id)
            session.add(stop)
        stop.sequence = index
        stop.stop_type = item.stop_type
        stop.location_id = item.location_id
        stop.unresolved_location = item.unresolved_location
        stop.instructions = item.instructions
        stop.service_duration_min = item.service_duration_min
        session.flush()
        stop_ids.append(stop.id)
        revise_appointment(session, principal, stop, item.appointment)
    session.add_all(
        CargoLine(
            organization_id=shipment.organization_id,
            shipment_id=shipment.id,
            pickup_stop_id=stop_ids[line.pickup_stop],
            delivery_stop_id=stop_ids[line.delivery_stop],
            **line.model_dump(exclude={"pickup_stop", "delivery_stop"}),
        )
        for line in payload.cargo_lines
    )


def revise_appointment(
    session: Session, principal: Principal, stop: ShipmentStop, item: AppointmentInput
) -> None:
    current = session.scalar(
        select(Appointment).where(Appointment.stop_id == stop.id, Appointment.active)
    )
    fields = (item.kind, item.local_start, item.local_end, item.timezone, item.raw)
    if current is not None and fields == (
        current.kind,
        current.local_start,
        current.local_end,
        current.timezone,
        current.raw,
    ):
        return
    if current is None and item.kind == "UNKNOWN" and not item.raw:
        return
    revision = 1
    if current is not None:
        current.active = False
        revision = current.revision + 1
        session.flush()
    session.add(
        Appointment(
            stop_id=stop.id,
            revision=revision,
            kind=item.kind,
            local_start=item.local_start,
            local_end=item.local_end,
            timezone=item.timezone,
            utc_start=to_utc(item.local_start, item.timezone),
            utc_end=to_utc(item.local_end, item.timezone),
            raw=item.raw,
            reason=item.reason,
            created_by=principal.user_id,
        )
    )
    session.flush()


def writer_for_shipments(principal: Principal) -> None:
    if not can_write(principal.roles, "shipments"):
        raise ApiError(403, "ROLE_FORBIDDEN", "Your role cannot change shipments.")


def run_command(
    session: Session,
    principal: Principal,
    request: Request,
    key: str,
    payload: dict[str, object],
) -> dict[str, object] | None:
    """Idempotency: the same key + same request returns the stored response."""
    fingerprint = hashlib.sha256(
        (
            request.method + request.url.path + json.dumps(payload, sort_keys=True, default=str)
        ).encode()
    ).hexdigest()
    lock = int.from_bytes(
        hashlib.sha256(f"{principal.organization_id}:{principal.user_id}:{key}".encode()).digest()[
            :8
        ],
        signed=True,
    )
    session.execute(select(func.pg_advisory_xact_lock(lock)))
    existing = session.scalar(
        select(CommandReceipt).where(
            CommandReceipt.organization_id == principal.organization_id,
            CommandReceipt.user_id == principal.user_id,
            CommandReceipt.key == key,
        )
    )
    request.state.command_fingerprint = fingerprint
    if existing is None:
        return None
    if existing.request_hash != fingerprint:
        raise ApiError(
            409, "IDEMPOTENCY_CONFLICT", "This action key was used for a different change."
        )
    return existing.response


def finish(
    session: Session,
    principal: Principal,
    request: Request,
    key: str,
    shipment: Shipment,
    action: str,
) -> dict[str, object]:
    session.add(
        AuditEvent(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            entity_type="shipment",
            entity_id=shipment.id,
            action=action,
            entity_version=shipment.version,
        )
    )
    session.flush()
    session.refresh(shipment)
    if shipment.status in {"BOOKED", "ACTIVE"}:
        issues = readiness(session, shipment)
        if issues:
            raise ApiError(
                422, "NOT_READY", "A booked shipment must stay complete: " + " ".join(issues)
            )
    result = detail(session, shipment)
    session.add(
        CommandReceipt(
            organization_id=principal.organization_id,
            user_id=principal.user_id,
            key=key,
            request_hash=request.state.command_fingerprint,
            response=result,
        )
    )
    session.commit()
    return result


def locked(session: Session, principal: Principal, shipment_id: UUID) -> Shipment:
    shipment = session.scalar(
        select(Shipment)
        .where(Shipment.id == shipment_id, Shipment.organization_id == principal.organization_id)
        .with_for_update()
    )
    if shipment is None:
        raise ApiError(404, "NOT_FOUND", "This shipment is not available in your organization.")
    return shipment


@router.get("")
def list_shipments(
    principal: CurrentUser,
    session: Database,
    q: str = Query(default="", max_length=100),
    status: Status | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=100),
) -> dict[str, object]:
    conditions = [Shipment.organization_id == principal.organization_id]
    if status:
        conditions.append(Shipment.status == status)
    needle = normalize_reference(q)
    if needle:
        conditions.append(
            or_(
                func.replace(Shipment.internal_ref, "-", "").ilike(f"%{needle}%"),
                exists().where(
                    ShipmentReference.shipment_id == Shipment.id,
                    ShipmentReference.normalized_value.contains(needle, autoescape=True),
                ),
            )
        )
    total = session.scalar(select(func.count()).select_from(Shipment).where(*conditions)) or 0
    shipments = session.scalars(
        select(Shipment)
        .where(*conditions)
        .order_by(Shipment.created_at.desc(), Shipment.id)
        .offset(offset)
        .limit(limit)
    ).all()
    items = []
    for shipment in shipments:
        refs = session.scalars(
            select(ShipmentReference.raw_value)
            .where(ShipmentReference.shipment_id == shipment.id)
            .order_by(ShipmentReference.ref_type)
            .limit(3)
        ).all()
        stops = session.execute(
            select(
                ShipmentStop.stop_type,
                Location.name,
                ShipmentStop.unresolved_location,
                Appointment.utc_start,
                Appointment.utc_end,
            )
            .outerjoin(Location, Location.id == ShipmentStop.location_id)
            .outerjoin(
                Appointment, and_(Appointment.stop_id == ShipmentStop.id, Appointment.active)
            )
            .where(ShipmentStop.shipment_id == shipment.id)
            .order_by(ShipmentStop.sequence)
        ).all()
        party = session.get(Party, shipment.booking_party_id) if shipment.booking_party_id else None
        first_time = next((row[3] or row[4] for row in stops if row[3] or row[4]), None)
        items.append(
            {
                "id": str(shipment.id),
                "internal_ref": shipment.internal_ref,
                "status": shipment.status,
                "service_type": shipment.service_type,
                "booking_party": party.name if party else None,
                "references": list(refs),
                "pickups": sum(1 for row in stops if row[0] == "PICKUP"),
                "deliveries": sum(1 for row in stops if row[0] == "DELIVERY"),
                "origin": (stops[0][1] or stops[0][2]) if stops else None,
                "destination": (stops[-1][1] or stops[-1][2]) if stops else None,
                "first_appointment_utc": first_time.isoformat() if first_time else None,
                "updated_at": shipment.updated_at.isoformat(),
            }
        )
    return {"items": items, "total": total, "offset": offset, "limit": limit}


@router.get("/{shipment_id}")
def get_shipment(shipment_id: UUID, principal: CurrentUser, session: Database) -> dict[str, object]:
    shipment = session.scalar(
        select(Shipment).where(
            Shipment.id == shipment_id, Shipment.organization_id == principal.organization_id
        )
    )
    if shipment is None:
        raise ApiError(404, "NOT_FOUND", "This shipment is not available in your organization.")
    return detail(session, shipment)


@router.get("/{shipment_id}/stops/{stop_id}/appointments")
def appointment_history(
    shipment_id: UUID, stop_id: UUID, principal: CurrentUser, session: Database
) -> list[dict[str, object]]:
    stop = session.scalar(
        select(ShipmentStop).where(
            ShipmentStop.id == stop_id,
            ShipmentStop.shipment_id == shipment_id,
            ShipmentStop.organization_id == principal.organization_id,
        )
    )
    if stop is None:
        raise ApiError(404, "NOT_FOUND", "This stop is not available in your organization.")
    rows = session.scalars(
        select(Appointment).where(Appointment.stop_id == stop.id).order_by(Appointment.revision)
    ).all()
    return [
        {
            **(appointment_out(row, len(rows)) or {}),
            "active": row.active,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


@router.post("", status_code=201)
def create_shipment(
    payload: ShipmentInput,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    writer_for_shipments(principal)
    stored = run_command(session, principal, request, key, payload.model_dump(mode="json"))
    if stored is not None:
        return stored
    check_links(session, principal, payload)
    number = session.scalar(select(SHIPMENT_NUMBERS.next_value()))
    shipment = Shipment(
        organization_id=principal.organization_id,
        internal_ref=f"ML-{number:06d}",
        service_type=payload.service_type,
        booking_party_id=payload.booking_party_id,
        consolidation_permission=payload.consolidation_permission,
        split_permission=payload.split_permission,
        notes=payload.notes,
        created_by=principal.user_id,
    )
    session.add(shipment)
    session.flush()
    write_children(session, principal, shipment, payload)
    return finish(session, principal, request, key, shipment, "CREATE")


@router.put("/{shipment_id}")
def update_shipment(
    shipment_id: UUID,
    payload: ShipmentInput,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    writer_for_shipments(principal)
    stored = run_command(session, principal, request, key, payload.model_dump(mode="json"))
    if stored is not None:
        return stored
    shipment = locked(session, principal, shipment_id)
    if payload.version != shipment.version:
        raise ApiError(
            409, "STALE_VERSION", "This shipment changed. Reload it before saving again."
        )
    if shipment.status not in EDITABLE:
        raise ApiError(
            409, "SHIPMENT_LOCKED", f"A {shipment.status.lower()} shipment cannot be edited."
        )
    check_links(session, principal, payload)
    shipment.service_type = payload.service_type
    shipment.booking_party_id = payload.booking_party_id
    shipment.consolidation_permission = payload.consolidation_permission
    shipment.split_permission = payload.split_permission
    shipment.notes = payload.notes
    shipment.version += 1
    shipment.updated_at = datetime.now(UTC)
    write_children(session, principal, shipment, payload)
    return finish(session, principal, request, key, shipment, "UPDATE")


@router.post("/{shipment_id}/status")
def change_status(
    shipment_id: UUID,
    payload: StatusInput,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    writer_for_shipments(principal)
    stored = run_command(session, principal, request, key, payload.model_dump(mode="json"))
    if stored is not None:
        return stored
    shipment = locked(session, principal, shipment_id)
    if payload.version != shipment.version:
        raise ApiError(
            409, "STALE_VERSION", "This shipment changed. Reload it before saving again."
        )
    if payload.status not in TRANSITIONS.get(shipment.status, set()):
        raise ApiError(
            409,
            "INVALID_TRANSITION",
            f"A {shipment.status.lower()} shipment cannot become {payload.status.lower()}.",
        )
    if payload.status == "BOOKED":
        issues = readiness(session, shipment)
        if issues:
            raise ApiError(422, "NOT_READY", "Before booking: " + " ".join(issues))
    shipment.status = payload.status
    shipment.version += 1
    shipment.updated_at = datetime.now(UTC)
    return finish(session, principal, request, key, shipment, payload.status)


@router.post("/{shipment_id}/clone", status_code=201)
def clone_shipment(
    shipment_id: UUID, request: Request, principal: Writer, session: Database, key: IdempotencyKey
) -> dict[str, object]:
    """New identity: stops, appointments and cargo are copied; references are not."""
    writer_for_shipments(principal)
    stored = run_command(session, principal, request, key, {"clone": str(shipment_id)})
    if stored is not None:
        return stored
    source = detail(session, locked(session, principal, shipment_id))
    index = {stop["id"]: position for position, stop in enumerate(source["stops"])}
    payload = ShipmentInput(
        service_type=source["service_type"],
        booking_party_id=source["booking_party_id"],
        consolidation_permission=source["consolidation_permission"],
        split_permission=source["split_permission"],
        notes=source["notes"],
        stops=[
            StopInput(
                stop_type=stop["stop_type"],
                location_id=stop["location_id"],
                unresolved_location=stop["unresolved_location"],
                instructions=stop["instructions"],
                service_duration_min=stop["service_duration_min"],
                appointment=AppointmentInput(
                    **{
                        name: (stop["appointment"] or {}).get(name)
                        for name in ("kind", "local_start", "local_end", "timezone", "raw")
                        if (stop["appointment"] or {}).get(name) is not None
                    }
                ),
            )
            for stop in source["stops"]
        ],
        cargo_lines=[
            CargoInput(
                pickup_stop=index[line["pickup_stop_id"]],
                delivery_stop=index[line["delivery_stop_id"]],
                **{
                    name: line[name]
                    for name in (
                        "commodity",
                        "quantity",
                        "quantity_unit",
                        "pallets",
                        "floor_spots",
                        "linear_in",
                        "weight_lb",
                        "stackable",
                        "raw_quantity",
                        "notes",
                    )
                },
            )
            for line in source["cargo_lines"]
        ],
    )
    number = session.scalar(select(SHIPMENT_NUMBERS.next_value()))
    shipment = Shipment(
        organization_id=principal.organization_id,
        internal_ref=f"ML-{number:06d}",
        service_type=payload.service_type,
        booking_party_id=payload.booking_party_id,
        consolidation_permission=payload.consolidation_permission,
        split_permission=payload.split_permission,
        notes=payload.notes,
        created_by=principal.user_id,
    )
    session.add(shipment)
    session.flush()
    write_children(session, principal, shipment, payload)
    return finish(session, principal, request, key, shipment, "CLONE")
