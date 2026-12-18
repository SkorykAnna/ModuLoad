"""Trips (one truck run) and dispatch actions on shipments (ADR 0015).

Plans never create actual events: assigning a shipment to a trip, even CONFIRMED, does
not mark it picked up or delivered. TENTATIVE shipments reserve space and are reported
separately so the dispatcher sees "confirmed" and "with planned" fill side by side.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import CurrentUser, Principal, Writer
from app.db.reference_models import AuditEvent, Driver, Location, Vehicle
from app.db.session import Database
from app.db.shipment_models import Appointment, CargoLine, Shipment, ShipmentReference, ShipmentStop
from app.db.trip_models import (
    TRIP_NUMBERS,
    ShipmentCharge,
    Trip,
    TripDriverChange,
    TripShipment,
)
from app.errors import ApiError
from app.scheduling import check_resources, lock_schedule
from app.shipments import locked, writer_for_shipments
from app.timezones import site_zone

router = APIRouter(prefix="/api/v1", tags=["Trips"])
Commitment = Literal["CONFIRMED", "TENTATIVE"]
TripStatus = Literal["PLANNED", "DISPATCHED", "IN_PROGRESS", "COMPLETED", "CANCELLED"]
TRIP_TRANSITIONS: dict[str, set[str]] = {
    "PLANNED": {"DISPATCHED", "CANCELLED"},
    "DISPATCHED": {"IN_PROGRESS", "PLANNED", "CANCELLED"},
    "IN_PROGRESS": {"COMPLETED"},
}
OPEN_TRIP = {"PLANNED", "DISPATCHED", "IN_PROGRESS"}
ASSIGNABLE_SHIPMENT = {"DRAFT", "BOOKED", "ACTIVE"}


class Strict(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Allocation(Strict):
    shipment_id: UUID
    commitment: Commitment = "CONFIRMED"


class TripInput(Strict):
    vehicle_id: UUID | None = None
    driver_id: UUID | None = None
    notes: str | None = Field(default=None, max_length=4000)
    shipments: list[Allocation] = Field(default=[], max_length=20)


class TripUpdate(Strict):
    version: int = Field(ge=1)
    status: TripStatus | None = None
    miles: Decimal | None = Field(default=None, ge=0, le=20000, decimal_places=1)
    vehicle_id: UUID | None = None
    driver_id: UUID | None = None
    notes: str | None = Field(default=None, max_length=4000)


class CommitmentInput(Strict):
    commitment: Commitment


class DriverChangeInput(Strict):
    to_driver_id: UUID | None = None
    to_vehicle_id: UUID | None = None
    reason: Literal["BREAKDOWN", "LOAD_SOLD", "HOS", "DRIVER_UNAVAILABLE", "OTHER"]
    location_text: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=2000)
    occurred_at: datetime | None = None


class ChargeInput(Strict):
    kind: Literal["LINEHAUL", "ACCESSORIAL", "WAREHOUSE", "OTHER_COST"]
    label: str | None = Field(default=None, max_length=100)
    amount: Decimal = Field(ge=0, le=Decimal("1000000"), decimal_places=2)
    source: Literal["MANUAL", "RATECON"] = "MANUAL"
    notes: str | None = Field(default=None, max_length=500)


class MilesInput(Strict):
    miles: Decimal | None = Field(ge=0, le=20000, decimal_places=1)
    source: Literal["MANUAL", "RATECON", "ROUTE"] = "MANUAL"


PAYABLE_KINDS = {"WAREHOUSE", "OTHER_COST"}


class TonuInput(Strict):
    version: int = Field(ge=1)
    amount: Decimal = Field(ge=0, le=Decimal("100000"), decimal_places=2)
    notes: str | None = Field(default=None, max_length=500)


def audit(session: Session, principal: Principal, kind: str, entity: UUID, action: str,
          version: int) -> None:  # fmt: skip
    session.add(
        AuditEvent(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            entity_type=kind,
            entity_id=entity,
            action=action[:30],
            entity_version=version,
        )
    )


def owned(session: Session, principal: Principal, model: Any, record_id: UUID | None,
          label: str) -> Any:  # fmt: skip
    if record_id is None:
        return None
    record = session.scalar(
        select(model).where(
            model.id == record_id, model.organization_id == principal.organization_id
        )
    )
    if record is None or not getattr(record, "active", True):
        raise ApiError(422, "REFERENCE_INVALID", f"This {label} is not available.")
    return record


def trip_locked(session: Session, principal: Principal, trip_id: UUID) -> Trip:
    trip = session.scalar(
        select(Trip)
        .where(Trip.id == trip_id, Trip.organization_id == principal.organization_id)
        .with_for_update()
    )
    if trip is None:
        raise ApiError(404, "NOT_FOUND", "This trip is not available in your organization.")
    return trip


def allocate(session: Session, principal: Principal, trip: Trip, item: Allocation) -> None:
    shipment = locked(session, principal, item.shipment_id)
    if shipment.status not in ASSIGNABLE_SHIPMENT:
        raise ApiError(
            409, "SHIPMENT_CLOSED", f"{shipment.internal_ref} is {shipment.status.lower()}."
        )
    current = session.scalar(select(TripShipment).where(TripShipment.shipment_id == shipment.id))
    if current is not None:
        if current.trip_id == trip.id:
            raise ApiError(409, "ALREADY_ON_TRIP", f"{shipment.internal_ref} is on this trip.")
        other = session.get(Trip, current.trip_id)
        raise ApiError(
            409,
            "ON_ANOTHER_TRIP",
            f"{shipment.internal_ref} is already on {other.trip_number if other else 'a trip'}. "
            "Remove it there first.",
        )
    position = (
        session.scalar(
            select(func.coalesce(func.max(TripShipment.position), 0)).where(
                TripShipment.trip_id == trip.id
            )
        )
        or 0
    ) + 1
    session.add(
        TripShipment(
            organization_id=principal.organization_id,
            trip_id=trip.id,
            shipment_id=shipment.id,
            commitment=item.commitment,
            position=position,
        )
    )
    audit(session, principal, "shipment", shipment.id, f"TRIP_{item.commitment}", shipment.version)


def _sum(values: list[Decimal | None]) -> tuple[Decimal, int]:
    known = [v for v in values if v is not None]
    return sum(known, Decimal(0)), len(values) - len(known)


def shipment_load(session: Session, shipment_id: UUID) -> dict[str, Any]:
    lines = session.scalars(select(CargoLine).where(CargoLine.shipment_id == shipment_id)).all()
    pallets, pallets_unknown = _sum([line.pallets for line in lines])
    spots, spots_unknown = _sum([line.floor_spots for line in lines])
    weight, weight_unknown = _sum([line.weight_lb for line in lines])
    return {
        "pallets": pallets,
        "floor_spots": spots,
        "weight_lb": weight,
        "unknown": {
            "pallets": pallets_unknown + (0 if lines else 1),
            "floor_spots": spots_unknown + (0 if lines else 1),
            "weight_lb": weight_unknown + (0 if lines else 1),
        },
    }


def trip_detail(session: Session, trip: Trip) -> dict[str, Any]:
    rows = session.execute(
        select(TripShipment, Shipment)
        .join(Shipment, Shipment.id == TripShipment.shipment_id)
        .where(TripShipment.trip_id == trip.id)
        .order_by(TripShipment.position)
    ).all()
    vehicle = session.get(Vehicle, trip.vehicle_id) if trip.vehicle_id else None
    driver = session.get(Driver, trip.driver_id) if trip.driver_id else None
    shipments: list[dict[str, Any]] = []
    totals: dict[str, dict[str, Decimal]] = {
        "confirmed": {"pallets": Decimal(0), "floor_spots": Decimal(0), "weight_lb": Decimal(0)},
        "with_tentative": {
            "pallets": Decimal(0), "floor_spots": Decimal(0), "weight_lb": Decimal(0)
        },
    }  # fmt: skip
    unknown = 0
    stops: list[dict[str, Any]] = []
    for allocation, shipment in rows:
        load = shipment_load(session, shipment.id)
        if shipment.status != "CANCELLED":
            for key in ("pallets", "floor_spots", "weight_lb"):
                totals["with_tentative"][key] += load[key]
                if allocation.commitment == "CONFIRMED":
                    totals["confirmed"][key] += load[key]
            unknown += sum(1 for value in load["unknown"].values() if value)
        refs = session.scalars(
            select(ShipmentReference.raw_value).where(ShipmentReference.shipment_id == shipment.id)
        ).all()
        shipments.append(
            {
                "shipment_id": str(shipment.id),
                "internal_ref": shipment.internal_ref,
                "status": shipment.status,
                "commitment": allocation.commitment,
                "position": allocation.position,
                "references": list(refs),
                "load": {k: (str(v) if isinstance(v, Decimal) else v) for k, v in load.items()},
            }
        )
        stop_rows = session.execute(
            select(ShipmentStop, Location, Appointment)
            .outerjoin(Location, Location.id == ShipmentStop.location_id)
            .outerjoin(
                Appointment,
                (Appointment.stop_id == ShipmentStop.id) & Appointment.active.is_(True),
            )
            .where(ShipmentStop.shipment_id == shipment.id)
            .order_by(ShipmentStop.sequence)
        ).all()
        for stop, location, appointment in stop_rows:
            when = appointment.utc_start or appointment.utc_end if appointment else None
            stops.append(
                {
                    "shipment_ref": shipment.internal_ref,
                    "commitment": allocation.commitment,
                    "stop_type": stop.stop_type,
                    "place": (location.name if location else stop.unresolved_location),
                    "city": f"{location.city}, {location.state}"
                    if location and location.city
                    else None,
                    "appointment_utc": when.isoformat() if when else None,
                    "timezone": site_zone(location)
                    or (appointment.timezone if appointment else None),
                    "appointment_kind": appointment.kind if appointment else "UNKNOWN",
                }
            )
    stops.sort(key=lambda item: (item["appointment_utc"] is None, item["appointment_utc"] or ""))
    capacity = {
        "floor_spots": str(vehicle.floor_spots) if vehicle and vehicle.floor_spots else None,
        "payload_lb": str(vehicle.payload_lb) if vehicle and vehicle.payload_lb else None,
    }

    def over(scope: str) -> list[str]:
        flags = []
        if vehicle and vehicle.floor_spots and totals[scope]["floor_spots"] > vehicle.floor_spots:
            flags.append("FLOOR_SPOTS")
        if vehicle and vehicle.payload_lb and totals[scope]["weight_lb"] > vehicle.payload_lb:
            flags.append("WEIGHT")
        return flags

    changes = session.scalars(
        select(TripDriverChange)
        .where(TripDriverChange.trip_id == trip.id)
        .order_by(TripDriverChange.occurred_at.desc())
    ).all()
    names = {
        d.id: d.name
        for d in session.scalars(
            select(Driver).where(
                Driver.id.in_(
                    [c.from_driver_id for c in changes] + [c.to_driver_id for c in changes]
                )
            )
        )
    }
    return {
        "id": str(trip.id),
        "trip_number": trip.trip_number,
        "status": trip.status,
        "version": trip.version,
        "notes": trip.notes,
        "miles": str(trip.miles) if trip.miles is not None else None,
        "vehicle": {"id": str(vehicle.id), "name": vehicle.name, "category": vehicle.category}
        if vehicle
        else None,
        "driver": {"id": str(driver.id), "name": driver.name} if driver else None,
        "shipments": shipments,
        "stops": stops,
        "load": {
            "confirmed": {k: str(v) for k, v in totals["confirmed"].items()},
            "with_tentative": {k: str(v) for k, v in totals["with_tentative"].items()},
            "capacity": capacity,
            "over_capacity_confirmed": over("confirmed"),
            "over_capacity_with_tentative": over("with_tentative"),
            "shipments_with_unknown_quantities": unknown,
        },
        "driver_changes": [
            {
                "occurred_at": c.occurred_at.isoformat(),
                "reason": c.reason,
                "from_driver": names.get(c.from_driver_id) if c.from_driver_id else None,
                "to_driver": names.get(c.to_driver_id) if c.to_driver_id else None,
                "location_text": c.location_text,
                "notes": c.notes,
            }
            for c in changes
        ],
    }


@router.get("/trips")
def list_trips(
    principal: CurrentUser,
    session: Database,
    status: TripStatus | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=100),
) -> dict[str, object]:
    conditions = [Trip.organization_id == principal.organization_id]
    if status:
        conditions.append(Trip.status == status)
    total = session.scalar(select(func.count()).select_from(Trip).where(*conditions)) or 0
    trips = session.scalars(
        select(Trip).where(*conditions).order_by(Trip.created_at.desc()).offset(offset).limit(limit)
    ).all()
    items = []
    for trip in trips:
        data = trip_detail(session, trip)
        items.append(
            {key: data[key] for key in ("id", "trip_number", "status", "vehicle", "driver", "load")}
            | {
                "confirmed": sum(s["commitment"] == "CONFIRMED" for s in data["shipments"]),
                "tentative": sum(s["commitment"] == "TENTATIVE" for s in data["shipments"]),
                "references": [s["internal_ref"] for s in data["shipments"]],
            }
        )
    return {"items": items, "total": total, "offset": offset, "limit": limit}


@router.post("/trips", status_code=201)
def create_trip(payload: TripInput, principal: Writer, session: Database) -> dict[str, Any]:
    writer_for_shipments(principal)
    lock_schedule(session, principal.organization_id)
    check_resources(session, principal.organization_id, payload.driver_id, payload.vehicle_id)
    owned(session, principal, Vehicle, payload.vehicle_id, "vehicle")
    owned(session, principal, Driver, payload.driver_id, "driver")
    number = session.scalar(select(TRIP_NUMBERS.next_value()))
    trip = Trip(
        organization_id=principal.organization_id,
        trip_number=f"TR-{number:06d}",
        vehicle_id=payload.vehicle_id,
        driver_id=payload.driver_id,
        notes=payload.notes or None,
        created_by=principal.user_id,
    )
    session.add(trip)
    session.flush()
    for item in payload.shipments:
        allocate(session, principal, trip, item)
    audit(session, principal, "trip", trip.id, "CREATED", 1)
    session.commit()
    return trip_detail(session, trip)


@router.get("/trips/{trip_id}")
def get_trip(trip_id: UUID, principal: CurrentUser, session: Database) -> dict[str, Any]:
    trip = session.scalar(
        select(Trip).where(Trip.id == trip_id, Trip.organization_id == principal.organization_id)
    )
    if trip is None:
        raise ApiError(404, "NOT_FOUND", "This trip is not available in your organization.")
    return trip_detail(session, trip)


@router.patch("/trips/{trip_id}")
def update_trip(
    trip_id: UUID, payload: TripUpdate, principal: Writer, session: Database
) -> dict[str, Any]:
    writer_for_shipments(principal)
    lock_schedule(session, principal.organization_id)
    trip = trip_locked(session, principal, trip_id)
    if payload.version != trip.version:
        raise ApiError(409, "STALE_VERSION", "This trip changed. Reload it before saving again.")
    fields = payload.model_fields_set
    if ("driver_id" in fields and payload.driver_id != trip.driver_id) or (
        "vehicle_id" in fields and payload.vehicle_id != trip.vehicle_id
    ):
        if trip.status != "PLANNED":
            raise ApiError(
                409,
                "USE_DRIVER_CHANGE",
                "After dispatch, change the driver or truck with a recorded reason.",
            )
        if "driver_id" in fields:
            owned(session, principal, Driver, payload.driver_id, "driver")
            trip.driver_id = payload.driver_id
        if "vehicle_id" in fields:
            owned(session, principal, Vehicle, payload.vehicle_id, "vehicle")
            trip.vehicle_id = payload.vehicle_id
        if trip.plan_state == "PUBLISHED":
            # The published revision stays as it was; the plan must be published again for the
            # new truck or driver (capacity and requirements depend on them, ADR 0025).
            trip.plan_state = "DRAFT"
            audit(session, principal, "trip", trip.id, "PLAN_REOPENED", trip.version + 1)
    if "notes" in fields:
        trip.notes = payload.notes or None
    if "miles" in fields:
        trip.miles = payload.miles
    if payload.status and payload.status != trip.status:
        if payload.status not in TRIP_TRANSITIONS.get(trip.status, set()):
            raise ApiError(
                409,
                "INVALID_TRANSITION",
                f"A {trip.status.lower()} trip cannot become {payload.status.lower()}.",
            )
        if payload.status == "DISPATCHED" and not (trip.driver_id and trip.vehicle_id):
            raise ApiError(422, "NOT_READY", "Assign a driver and a truck before dispatch.")
        if payload.status == "DISPATCHED" and trip.plan_state == "DRAFT":
            raise ApiError(
                409, "PLAN_NOT_PUBLISHED", "Publish the load plan before dispatching this trip."
            )
        if payload.status == "DISPATCHED":
            from app.execution import before_dispatch

            check_freight_rules(session, trip)
            before_dispatch(session, principal, trip)
        if payload.status == "COMPLETED":
            from app.execution import before_complete

            before_complete(session, trip)
        if payload.status == "CANCELLED":
            from app.execution import before_cancel
            from app.trip_plans import release_trip_reservations

            before_cancel(session, trip)

            release_trip_reservations(session, trip, f"Trip {trip.trip_number} cancelled")
        trip.status = payload.status
    if trip.status in OPEN_TRIP:
        check_resources(
            session, principal.organization_id, trip.driver_id, trip.vehicle_id, trip_id=trip.id
        )
    trip.version += 1
    trip.updated_at = datetime.now(UTC)
    audit(session, principal, "trip", trip.id, payload.status or "UPDATED", trip.version)
    session.commit()
    return trip_detail(session, trip)


def check_freight_rules(session: Session, trip: Trip) -> None:
    """Dispatch re-checks permissions, requirements and capacity on current data (ADR 0025).

    The caller holds the organization's schedule lock, which shipment edits, couplings and
    other dispatches also take, so the data cannot change between this check and the commit.
    """
    from app.dispatch_rules import legacy_blockers
    from app.trip_plans import plan_view

    if trip.plan_state == "PUBLISHED":
        blockers = plan_view(session, trip)["blockers"]
        code = "PLAN_BLOCKED"
    else:
        blockers = legacy_blockers(session, trip)
        code = "DISPATCH_BLOCKED"
    if blockers:
        raise ApiError(409, code, "Resolve before dispatch: " + " ".join(blockers))


@router.post("/trips/{trip_id}/shipments", status_code=201)
def add_shipment(
    trip_id: UUID, payload: Allocation, principal: Writer, session: Database
) -> dict[str, Any]:
    writer_for_shipments(principal)
    trip = trip_locked(session, principal, trip_id)
    if trip.status not in OPEN_TRIP:
        raise ApiError(409, "TRIP_CLOSED", f"{trip.trip_number} is {trip.status.lower()}.")
    allocate(session, principal, trip, payload)
    trip.version += 1
    session.commit()
    return trip_detail(session, trip)


@router.patch("/trips/{trip_id}/shipments/{shipment_id}")
def set_commitment(
    trip_id: UUID, shipment_id: UUID, payload: CommitmentInput, principal: Writer,
    session: Database,
) -> dict[str, Any]:  # fmt: skip
    writer_for_shipments(principal)
    trip = trip_locked(session, principal, trip_id)
    allocation = session.scalar(
        select(TripShipment).where(
            TripShipment.trip_id == trip.id, TripShipment.shipment_id == shipment_id
        )
    )
    if allocation is None:
        raise ApiError(404, "NOT_FOUND", "This shipment is not on the trip.")
    allocation.commitment = payload.commitment
    trip.version += 1
    audit(session, principal, "shipment", shipment_id, f"TRIP_{payload.commitment}", trip.version)
    session.commit()
    return trip_detail(session, trip)


@router.delete("/trips/{trip_id}/shipments/{shipment_id}")
def remove_shipment(
    trip_id: UUID, shipment_id: UUID, principal: Writer, session: Database
) -> dict[str, Any]:
    writer_for_shipments(principal)
    trip = trip_locked(session, principal, trip_id)
    allocation = session.scalar(
        select(TripShipment).where(
            TripShipment.trip_id == trip.id, TripShipment.shipment_id == shipment_id
        )
    )
    if allocation is None:
        raise ApiError(404, "NOT_FOUND", "This shipment is not on the trip.")
    session.delete(allocation)
    trip.version += 1
    audit(session, principal, "shipment", shipment_id, "TRIP_REMOVED", trip.version)
    session.commit()
    return trip_detail(session, trip)


@router.post("/trips/{trip_id}/driver-changes", status_code=201)
def change_driver(
    trip_id: UUID, payload: DriverChangeInput, principal: Writer, session: Database
) -> dict[str, Any]:
    """Recovery / reassignment: keeps who had the load, who takes it, why, where and when."""
    writer_for_shipments(principal)
    lock_schedule(session, principal.organization_id)
    trip = trip_locked(session, principal, trip_id)
    if trip.status not in OPEN_TRIP:
        raise ApiError(409, "TRIP_CLOSED", f"{trip.trip_number} is {trip.status.lower()}.")
    if payload.to_driver_id is None and payload.to_vehicle_id is None:
        raise ApiError(422, "NOTHING_CHANGES", "Choose the new driver, the new truck or both.")
    owned(session, principal, Driver, payload.to_driver_id, "driver")
    owned(session, principal, Vehicle, payload.to_vehicle_id, "vehicle")
    new_driver = payload.to_driver_id if payload.to_driver_id else trip.driver_id
    new_vehicle = payload.to_vehicle_id if payload.to_vehicle_id else trip.vehicle_id
    check_resources(session, principal.organization_id, new_driver, new_vehicle, trip_id=trip.id)
    if new_driver == trip.driver_id and new_vehicle == trip.vehicle_id:
        raise ApiError(422, "NOTHING_CHANGES", "That driver and truck are already on the trip.")
    occurred = payload.occurred_at or datetime.now(UTC)
    if occurred.tzinfo is None:
        raise ApiError(422, "TIME_ZONE_REQUIRED", "Give the change time with a time zone.")
    session.add(
        TripDriverChange(
            organization_id=principal.organization_id,
            trip_id=trip.id,
            from_driver_id=trip.driver_id,
            to_driver_id=new_driver,
            from_vehicle_id=trip.vehicle_id,
            to_vehicle_id=new_vehicle,
            reason=payload.reason,
            location_text=payload.location_text or None,
            notes=payload.notes or None,
            occurred_at=occurred,
            actor_id=principal.user_id,
        )
    )
    trip.driver_id, trip.vehicle_id = new_driver, new_vehicle
    trip.version += 1
    trip.updated_at = datetime.now(UTC)
    audit(session, principal, "trip", trip.id, f"DRIVER_{payload.reason}", trip.version)
    session.commit()
    return trip_detail(session, trip)


# --- shipment-level dispatch view and actions ---------------------------------------


def charges_for(session: Session, shipment_id: UUID) -> list[dict[str, Any]]:
    return [
        {
            "id": str(c.id),
            "kind": c.kind,
            "direction": c.direction,
            "label": c.label,
            "amount": str(c.amount),
            "currency": c.currency,
            "source": c.source,
            "notes": c.notes,
            "created_at": c.created_at.isoformat(),
        }
        for c in session.scalars(
            select(ShipmentCharge)
            .where(ShipmentCharge.shipment_id == shipment_id)
            .order_by(ShipmentCharge.created_at)
        )
    ]


@router.get("/shipments/{shipment_id}/dispatch")
def shipment_dispatch(
    shipment_id: UUID, principal: CurrentUser, session: Database
) -> dict[str, Any]:
    shipment = session.scalar(
        select(Shipment).where(
            Shipment.id == shipment_id, Shipment.organization_id == principal.organization_id
        )
    )
    if shipment is None:
        raise ApiError(404, "NOT_FOUND", "This shipment is not available in your organization.")
    allocation = session.scalar(select(TripShipment).where(TripShipment.shipment_id == shipment.id))
    trip = session.get(Trip, allocation.trip_id) if allocation else None
    charges = charges_for(session, shipment.id)
    total = sum(
        (Decimal(c["amount"]) for c in charges if c["direction"] == "RECEIVABLE"), Decimal(0)
    )
    costs = sum((Decimal(c["amount"]) for c in charges if c["direction"] == "PAYABLE"), Decimal(0))
    miles = shipment.loaded_miles
    return {
        "trip": trip_detail(session, trip) if trip else None,
        "commitment": allocation.commitment if allocation else None,
        "charges": charges,
        "charges_total": str(total),
        "costs_total": str(costs),
        "loaded_miles": str(miles) if miles is not None else None,
        "miles_source": shipment.miles_source,
        "rpm": str((total / miles).quantize(Decimal("0.01"))) if miles else None,
        "load": {
            k: (str(v) if isinstance(v, Decimal) else v)
            for k, v in shipment_load(session, shipment.id).items()
        },
    }


@router.post("/shipments/{shipment_id}/charges", status_code=201)
def add_charge(
    shipment_id: UUID, payload: ChargeInput, principal: Writer, session: Database
) -> dict[str, Any]:
    writer_for_shipments(principal)
    shipment = locked(session, principal, shipment_id)
    if shipment.status == "CLOSED":
        raise ApiError(409, "SHIPMENT_CLOSED", "Charges of a closed shipment are final.")
    session.add(
        ShipmentCharge(
            organization_id=principal.organization_id,
            shipment_id=shipment.id,
            kind=payload.kind,
            direction="PAYABLE" if payload.kind in PAYABLE_KINDS else "RECEIVABLE",
            label=payload.label or None,
            amount=payload.amount,
            source=payload.source,
            notes=payload.notes or None,
            actor_id=principal.user_id,
        )
    )
    audit(session, principal, "shipment", shipment.id, f"CHARGE_{payload.kind}", shipment.version)
    session.commit()
    return shipment_dispatch(shipment.id, principal, session)


@router.delete("/shipments/{shipment_id}/charges/{charge_id}")
def delete_charge(
    shipment_id: UUID, charge_id: UUID, principal: Writer, session: Database
) -> dict[str, Any]:
    writer_for_shipments(principal)
    shipment = locked(session, principal, shipment_id)
    charge = session.scalar(
        select(ShipmentCharge).where(
            ShipmentCharge.id == charge_id, ShipmentCharge.shipment_id == shipment.id
        )
    )
    if charge is None:
        raise ApiError(404, "NOT_FOUND", "This charge is not on the shipment.")
    if shipment.status == "CLOSED" or charge.kind == "TONU":
        raise ApiError(409, "CHARGE_FINAL", "This charge can no longer be removed.")
    session.delete(charge)
    audit(session, principal, "shipment", shipment.id, "CHARGE_REMOVED", shipment.version)
    session.commit()
    return shipment_dispatch(shipment.id, principal, session)


@router.post("/shipments/{shipment_id}/tonu")
def truck_order_not_used(
    shipment_id: UUID, payload: TonuInput, principal: Writer, session: Database
) -> dict[str, Any]:
    """Broker cancelled after the truck was dispatched: cancel and record TONU revenue."""
    writer_for_shipments(principal)
    shipment = locked(session, principal, shipment_id)
    if payload.version != shipment.version:
        raise ApiError(409, "STALE_VERSION", "This shipment changed. Reload it first.")
    if shipment.status not in {"BOOKED", "ACTIVE"}:
        raise ApiError(409, "TONU_NOT_ALLOWED", "TONU applies to a booked or active shipment only.")
    session.add(
        ShipmentCharge(
            organization_id=principal.organization_id,
            shipment_id=shipment.id,
            kind="TONU",
            label="Truck ordered, not used",
            amount=payload.amount,
            source="MANUAL",
            notes=payload.notes or None,
            actor_id=principal.user_id,
        )
    )
    shipment.status = "CANCELLED"
    shipment.version += 1
    shipment.updated_at = datetime.now(UTC)
    audit(session, principal, "shipment", shipment.id, "TONU", shipment.version)
    session.commit()
    return shipment_dispatch(shipment.id, principal, session)


@router.put("/shipments/{shipment_id}/miles")
def set_miles(
    shipment_id: UUID, payload: MilesInput, principal: Writer, session: Database
) -> dict[str, Any]:
    """Loaded miles of the shipment, from the rate con, a truck route or typed in."""
    writer_for_shipments(principal)
    shipment = locked(session, principal, shipment_id)
    shipment.loaded_miles = payload.miles
    shipment.miles_source = payload.source if payload.miles is not None else None
    audit(session, principal, "shipment", shipment.id, "MILES", shipment.version)
    session.commit()
    return shipment_dispatch(shipment.id, principal, session)
