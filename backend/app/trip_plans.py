"""Trip load plans: ordered stops, allocations and segment capacity (plan R6 step 4).

Master spec FR-04 / §5.3:
- Freight is allocated by quantity, never as a whole shipment row.
- Warehouse freight comes from a handling unit through an inventory reservation, so one unit
  can never be promised to two trips beyond its stock.
- En-route freight is picked up at the shipment's own pickup site; the same cargo can never be
  committed twice (other trips, local legs and direct receipts are counted).
- Capacity is checked on every segment between consecutive stops: a delivery frees space that
  the next pickup can use.
- Save keeps an incomplete draft. Publish requires the hard constraints and freezes an immutable
  revision. A dispatched trip is never re-planned here.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import CurrentUser, Principal, Writer
from app.crews import Strict, aware
from app.db.directory_models import SiteProfile
from app.db.inventory_models import HandlingUnit, InventoryReservation, WarehouseReceipt
from app.db.operation_models import LocalTask, TaskEvent, TransportLeg
from app.db.plan_models import TripAllocation, TripPlanRevision, TripStop
from app.db.reference_models import Location, Vehicle
from app.db.session import Database
from app.db.shipment_models import CargoLine, Shipment, ShipmentStop
from app.db.trip_models import Trip
from app.errors import ApiError
from app.permissions import facility_allowed
from app.scenarios import cargo_unit
from app.shipments import writer_for_shipments
from app.timezones import site_zone
from app.trips import audit, trip_locked
from app.warehouse import STORAGE, balances, qty

router = APIRouter(prefix="/api/v1/trips", tags=["Trip plans"])
OPEN_TRIPS = ("PLANNED", "DISPATCHED", "IN_PROGRESS")
# Nominal floor spots: 48 x 40 in pallets loaded two wide along the inside length.
SPOT_DEPTH_IN = Decimal(48)


class StopInput(Strict):
    id: UUID | None = None
    location_id: UUID
    planned_arrival: datetime | None = None
    locked: bool = False


class AllocationInput(Strict):
    id: UUID | None = None
    shipment_id: UUID
    cargo_line_id: UUID
    unit_id: UUID | None = None
    pickup_stop: int = Field(ge=0, lt=30)
    delivery_stop: int = Field(ge=0, lt=30)
    quantity: Decimal = Field(gt=0, le=1000000, decimal_places=2)


class PlanInput(Strict):
    version: int = Field(ge=1)
    stops: list[StopInput] = Field(default_factory=list, max_length=30)
    allocations: list[AllocationInput] = Field(default_factory=list, max_length=100)


class PublishInput(Strict):
    version: int = Field(ge=1)


# ------------------------------------------------------------------ helpers


def trip_for(session: Session, principal: Principal, trip_id: UUID) -> Trip:
    trip = session.scalar(
        select(Trip).where(Trip.id == trip_id, Trip.organization_id == principal.organization_id)
    )
    if trip is None:
        raise ApiError(404, "NOT_FOUND", "This trip is not available in your organization.")
    return trip


def storage_sites(session: Session, location_ids: set[UUID]) -> set[UUID]:
    if not location_ids:
        return set()
    rows = session.execute(
        select(SiteProfile.location_id, SiteProfile.capabilities).where(
            SiteProfile.location_id.in_(location_ids)
        )
    )
    return {location for location, caps in rows if set(STORAGE) & set(caps)}


def committed_elsewhere(session: Session, cargo: CargoLine, trip_id: UUID) -> Decimal:
    """Cargo already promised outside this trip: other trips, local legs, direct receipts."""
    trips = session.scalar(
        select(func.coalesce(func.sum(TripAllocation.quantity), 0))
        .join(Trip, Trip.id == TripAllocation.trip_id)
        .where(
            TripAllocation.cargo_line_id == cargo.id,
            TripAllocation.unit_id.is_(None),
            TripAllocation.trip_id != trip_id,
            Trip.status.in_(OPEN_TRIPS + ("COMPLETED",)),
        )
    )
    legs = Decimal(0)
    for leg, state in session.execute(
        select(TransportLeg, LocalTask.state)
        .join(LocalTask, LocalTask.id == TransportLeg.task_id)
        .where(TransportLeg.cargo_line_id == cargo.id, LocalTask.state != "CANCELLED")
    ).tuples():
        if state == "FAILED":
            legs += Decimal(
                session.scalar(
                    select(func.coalesce(func.sum(TaskEvent.quantity), 0)).where(
                        TaskEvent.leg_id == leg.id, TaskEvent.kind == "PICKUP"
                    )
                )
                or 0
            )
        else:
            legs += leg.expected_quantity
    direct_receipts = session.scalar(
        select(func.coalesce(func.sum(WarehouseReceipt.quantity), 0)).where(
            WarehouseReceipt.cargo_line_id == cargo.id, WarehouseReceipt.leg_id.is_(None)
        )
    )
    return Decimal(trips or 0) + legs + Decimal(direct_receipts or 0)


def share(cargo: CargoLine, quantity: Decimal, total: Decimal | None) -> Decimal | None:
    if total is None or cargo.quantity in (None, 0):
        return None
    return total * quantity / cargo.quantity  # type: ignore[operator]


def plan_view(session: Session, trip: Trip) -> dict[str, Any]:
    stops = list(
        session.scalars(
            select(TripStop).where(TripStop.trip_id == trip.id).order_by(TripStop.position)
        )
    )
    allocations = list(
        session.scalars(
            select(TripAllocation)
            .where(TripAllocation.trip_id == trip.id)
            .order_by(TripAllocation.id)
        )
    )
    position = {stop.id: stop.position for stop in stops}
    locations = {
        row.id: row
        for row in session.scalars(
            select(Location).where(Location.id.in_({s.location_id for s in stops} or {None}))
        )
    }
    cargo = {
        row.id: row
        for row in session.scalars(
            select(CargoLine).where(
                CargoLine.id.in_({a.cargo_line_id for a in allocations} or {None})
            )
        )
    }
    refs = dict(
        session.execute(
            select(Shipment.id, Shipment.internal_ref).where(
                Shipment.id.in_({a.shipment_id for a in allocations} or {None})
            )
        )
        .tuples()
        .all()
    )
    labels = dict(
        session.execute(
            select(HandlingUnit.id, HandlingUnit.label).where(
                HandlingUnit.id.in_({a.unit_id for a in allocations if a.unit_id} or {None})
            )
        )
        .tuples()
        .all()
    )
    blockers: list[str] = []
    warnings: list[str] = []
    unit: Vehicle | None = None
    unit_note = "no truck assigned"
    if trip.vehicle_id:
        vehicle = session.get(Vehicle, trip.vehicle_id)
        if vehicle is not None:
            unit, unit_note = cargo_unit(session, vehicle, datetime.now(UTC))
    payload = unit.payload_lb if unit else None
    spots_cap = (
        (Decimal(unit.internal_length_in) // SPOT_DEPTH_IN) * 2
        if unit and unit.internal_length_in
        else None
    )
    if unit is None:
        blockers.append(f"Capacity unknown: {unit_note}.")
    elif payload is None:
        blockers.append("Payload of the cargo unit is unknown.")
    rows = []
    loads = []
    for a in allocations:
        line = cargo[a.cargo_line_id]
        weight = share(line, a.quantity, line.weight_lb)
        spots = share(line, a.quantity, line.floor_spots or line.pallets)
        if weight is None:
            blockers.append(f"{refs.get(a.shipment_id)}: cargo weight unknown.")
        loads.append((position[a.pickup_stop_id], position[a.delivery_stop_id], weight, spots))
        rows.append(
            {
                "id": str(a.id),
                "shipment_id": str(a.shipment_id),
                "shipment_ref": refs.get(a.shipment_id),
                "cargo_line_id": str(a.cargo_line_id),
                "commodity": line.commodity,
                "quantity_unit": line.quantity_unit,
                "unit_id": str(a.unit_id) if a.unit_id else None,
                "unit_label": labels.get(a.unit_id) if a.unit_id else None,
                "source": "WAREHOUSE" if a.unit_id else "EN_ROUTE",
                "pickup_stop": position[a.pickup_stop_id],
                "delivery_stop": position[a.delivery_stop_id],
                "quantity": qty(a.quantity),
                "weight_lb": qty(weight) if weight is not None else None,
                "spots": qty(spots) if spots is not None else None,
            }
        )
    segments = []
    for k in range(max(len(stops) - 1, 0)):
        aboard = [load for load in loads if load[0] <= k < load[1]]
        weights = [w for _, _, w, _ in aboard]
        spot_values = [s for _, _, _, s in aboard]
        weight = sum((w for w in weights if w is not None), Decimal(0))
        spots = sum((s for s in spot_values if s is not None), Decimal(0))
        status = "OK"
        if payload is not None and weight > payload:
            status = "OVER"
            blockers.append(f"Segment {k + 1}: {qty(weight)} lb exceeds {qty(payload)} lb.")
        elif payload is None or None in weights:
            status = "UNKNOWN"
        if spots_cap is not None and spots > spots_cap:
            status = "OVER"
            blockers.append(f"Segment {k + 1}: {qty(spots)} floor spots exceed {spots_cap}.")
        if None in spot_values:
            warnings.append(f"Segment {k + 1}: floor spots of some freight are unknown.")
        segments.append(
            {
                "from_stop": k,
                "to_stop": k + 1,
                "allocations": len(aboard),
                "weight_lb": qty(weight),
                "payload_lb": qty(payload) if payload is not None else None,
                "spots": qty(spots),
                "spot_capacity": str(spots_cap) if spots_cap is not None else None,
                "status": status,
            }
        )
    if len(stops) < 2:
        blockers.append("A plan needs at least two stops.")
    if not allocations:
        blockers.append("Allocate freight before publishing.")
    used = {load[0] for load in loads} | {load[1] for load in loads}
    for stop in stops:
        if stop.position not in used:
            warnings.append(f"Stop {stop.position + 1} has no pickup or delivery.")
    if spots_cap is not None:
        warnings.append("Floor spots assume 48 × 40 in pallets two wide; actual loading decides.")
    revisions = session.execute(
        select(TripPlanRevision.revision, TripPlanRevision.published_at)
        .where(TripPlanRevision.trip_id == trip.id)
        .order_by(TripPlanRevision.revision)
    ).all()
    return {
        "trip_id": str(trip.id),
        "trip_number": trip.trip_number,
        "status": trip.status,
        "version": trip.version,
        "plan_state": trip.plan_state,
        "plan_revision": trip.plan_revision,
        "cargo_unit": unit.name if unit else None,
        "stops": [
            {
                "id": str(s.id),
                "position": s.position,
                "location_id": str(s.location_id),
                "location_name": locations[s.location_id].name,
                "city": locations[s.location_id].city,
                "state": locations[s.location_id].state,
                "timezone": site_zone(locations[s.location_id]),
                "planned_arrival": s.planned_arrival.astimezone(UTC).isoformat()
                if s.planned_arrival
                else None,
                "locked": s.locked,
            }
            for s in stops
        ],
        "allocations": rows,
        "segments": segments,
        "blockers": list(dict.fromkeys(blockers)),
        "warnings": list(dict.fromkeys(warnings)),
        "revisions": [
            {"revision": number, "published_at": at.astimezone(UTC).isoformat()}
            for number, at in revisions
        ],
    }


def release_reservation(session: Session, reservation_id: UUID | None, reason: str) -> None:
    if reservation_id is None:
        return
    reservation = session.get(InventoryReservation, reservation_id, with_for_update=True)
    if reservation is not None and reservation.state == "ACTIVE":
        reservation.state = "RELEASED"
        reservation.released_at = datetime.now(UTC)
        reservation.release_reason = reason
        unit = session.get(HandlingUnit, reservation.unit_id)
        if unit is not None:
            unit.version += 1


def release_trip_reservations(session: Session, trip: Trip, reason: str) -> None:
    """Called when a trip is cancelled: promised warehouse stock becomes available again."""
    for reservation_id in session.scalars(
        select(TripAllocation.reservation_id).where(
            TripAllocation.trip_id == trip.id, TripAllocation.reservation_id.is_not(None)
        )
    ):
        release_reservation(session, reservation_id, reason)


# ------------------------------------------------------------------ endpoints


@router.get("/{trip_id}/plan")
def get_plan(trip_id: UUID, principal: CurrentUser, session: Database) -> dict[str, Any]:
    return plan_view(session, trip_for(session, principal, trip_id))


@router.get("/{trip_id}/plan/revisions/{revision}")
def get_revision(
    trip_id: UUID, revision: int, principal: CurrentUser, session: Database
) -> dict[str, Any]:
    trip = trip_for(session, principal, trip_id)
    row = session.scalar(
        select(TripPlanRevision).where(
            TripPlanRevision.trip_id == trip.id, TripPlanRevision.revision == revision
        )
    )
    if row is None:
        raise ApiError(404, "NOT_FOUND", "This plan revision does not exist.")
    return {"revision": row.revision, "published_at": row.published_at.isoformat(), **row.snapshot}


@router.put("/{trip_id}/plan")
def save_plan(
    trip_id: UUID, payload: PlanInput, principal: Writer, session: Database
) -> dict[str, Any]:
    writer_for_shipments(principal)
    trip = trip_locked(session, principal, trip_id)
    if trip.version != payload.version:
        raise ApiError(409, "STALE_VERSION", "This trip changed. Reload it before saving again.")
    if trip.status != "PLANNED":
        raise ApiError(
            409, "PLAN_LOCKED", f"{trip.trip_number} is {trip.status.lower()}; its plan is final."
        )
    from app.db.execution_models import TripFreightEvent

    if session.scalar(select(TripFreightEvent.id).where(TripFreightEvent.trip_id == trip.id)):
        raise ApiError(
            409,
            "PLAN_IN_EXECUTION",
            "Freight of this plan is already on board; record its outcome instead of re-planning.",
        )
    org = principal.organization_id
    existing_stops = {
        s.id: s for s in session.scalars(select(TripStop).where(TripStop.trip_id == trip.id))
    }
    existing_allocations = {
        a.id: a
        for a in session.scalars(select(TripAllocation).where(TripAllocation.trip_id == trip.id))
    }
    # ---- stops
    location_ids = {stop.location_id for stop in payload.stops}
    active = set(
        session.scalars(
            select(Location.id).where(
                Location.id.in_(location_ids or {None}),
                Location.organization_id == org,
                Location.active,
            )
        )
    )
    if location_ids - active:
        raise ApiError(422, "REFERENCE_INVALID", "Choose active locations of this organization.")
    kept_stop_ids = {stop.id for stop in payload.stops if stop.id}
    if kept_stop_ids - existing_stops.keys():
        raise ApiError(422, "STOP_INVALID", "A stop does not belong to this trip.")
    for stop_id, stop in existing_stops.items():
        if not stop.locked:
            continue
        index = next((i for i, s in enumerate(payload.stops) if s.id == stop_id), None)
        sent = payload.stops[index] if index is not None else None
        if sent is None or (
            sent.locked and (index != stop.position or sent.location_id != stop.location_id)
        ):
            raise ApiError(
                409, "STOP_LOCKED", f"Stop {stop.position + 1} is locked. Unlock it first."
            )
    for stop_in in payload.stops:
        if stop_in.planned_arrival is not None:
            stop_in.planned_arrival = aware(stop_in.planned_arrival)
    # ---- allocations: validate before writing anything
    storage = storage_sites(session, location_ids)
    cargo_ids = {a.cargo_line_id for a in payload.allocations}
    cargo = {
        row.id: row
        for row in session.scalars(
            select(CargoLine).where(
                CargoLine.id.in_(cargo_ids or {None}), CargoLine.organization_id == org
            )
        )
    }
    pickup_sites = dict(
        session.execute(
            select(ShipmentStop.id, ShipmentStop.location_id).where(
                ShipmentStop.id.in_(
                    {c.pickup_stop_id for c in cargo.values()}
                    | {c.delivery_stop_id for c in cargo.values()}
                    or {None}
                )
            )
        )
        .tuples()
        .all()
    )
    direct_totals: dict[UUID, Decimal] = {}
    for item in payload.allocations:
        line = cargo.get(item.cargo_line_id)
        if line is None or line.shipment_id != item.shipment_id:
            raise ApiError(422, "CARGO_INVALID", "Choose a cargo line of this shipment.")
        if item.pickup_stop >= len(payload.stops) or item.delivery_stop >= len(payload.stops):
            raise ApiError(422, "STOP_INVALID", "An allocation refers to a missing stop.")
        if item.pickup_stop >= item.delivery_stop:
            raise ApiError(422, "STOP_ORDER", "Freight must be picked up before it is delivered.")
        pickup_at = payload.stops[item.pickup_stop].location_id
        deliver_at = payload.stops[item.delivery_stop].location_id
        if deliver_at != pickup_sites.get(line.delivery_stop_id) and deliver_at not in storage:
            raise ApiError(
                422,
                "DELIVERY_MISMATCH",
                "Deliver freight to its consignee or to a warehouse / cross-dock.",
            )
        if item.unit_id is None:
            if pickup_at != pickup_sites.get(line.pickup_stop_id):
                raise ApiError(
                    422,
                    "PICKUP_MISMATCH",
                    "En-route freight is picked up at the shipment's pickup site; freight in a "
                    "warehouse is allocated from its handling unit.",
                )
            if line.quantity is None:
                raise ApiError(422, "QUANTITY_UNKNOWN", "Confirm the cargo quantity first.")
            direct_totals[line.id] = direct_totals.get(line.id, Decimal(0)) + item.quantity
    for line_id, total in direct_totals.items():
        line = cargo[line_id]
        free = Decimal(line.quantity or 0) - committed_elsewhere(session, line, trip.id)
        if total > free:
            raise ApiError(
                409,
                "QUANTITY_EXCEEDED",
                f"Only {qty(max(free, Decimal(0)))} {line.quantity_unit} of this cargo are not "
                "committed elsewhere (other trips, local legs or warehouse receipts).",
            )
    # ---- write: removed allocations first, releasing their reservations
    kept_allocation_ids = {a.id for a in payload.allocations if a.id}
    if kept_allocation_ids - existing_allocations.keys():
        raise ApiError(422, "ALLOCATION_INVALID", "An allocation does not belong to this trip.")
    for allocation_id, allocation in existing_allocations.items():
        if allocation_id not in kept_allocation_ids:
            release_reservation(session, allocation.reservation_id, "Removed from the trip plan")
            session.delete(allocation)
    session.flush()
    stop_rows: list[TripStop] = []
    for index, stop_in in enumerate(payload.stops):
        stop_row = existing_stops.get(stop_in.id) if stop_in.id else None
        if stop_row is None:
            stop_row = TripStop(organization_id=org, trip_id=trip.id)
            session.add(stop_row)
        stop_row.position, stop_row.location_id = index, stop_in.location_id
        stop_row.planned_arrival, stop_row.locked = stop_in.planned_arrival, stop_in.locked
        stop_rows.append(stop_row)
    session.flush()
    purpose = f"Trip {trip.trip_number}"
    for item in payload.allocations:
        row = existing_allocations.get(item.id) if item.id else None
        same_claim = (
            row is not None
            and row.unit_id == item.unit_id
            and row.quantity == item.quantity
            and row.reservation_id is not None
        )
        reservation_id = row.reservation_id if row is not None and same_claim else None
        if row is not None and not same_claim:
            release_reservation(session, row.reservation_id, "Trip plan changed")
            session.flush()
        if item.unit_id is not None and not same_claim:
            # Reserve before the allocation row is written: it must never hold a unit
            # without its reservation.
            reservation_id = reserve_unit(session, principal, item, stop_rows, purpose)
        if row is None:
            row = TripAllocation(organization_id=org, trip_id=trip.id)
            session.add(row)
        row.shipment_id, row.cargo_line_id = item.shipment_id, item.cargo_line_id
        row.pickup_stop_id = stop_rows[item.pickup_stop].id
        row.delivery_stop_id = stop_rows[item.delivery_stop].id
        row.unit_id, row.quantity = item.unit_id, item.quantity
        row.reservation_id = reservation_id
        session.flush()
    # Stops that left the plan go last: no remaining allocation refers to them now.
    for stop_id, stop in existing_stops.items():
        if stop_id not in kept_stop_ids:
            session.delete(stop)
    session.flush()
    trip.plan_state = "DRAFT" if payload.stops or payload.allocations else "NONE"
    trip.version += 1
    trip.updated_at = datetime.now(UTC)
    audit(session, principal, "trip", trip.id, "PLAN_SAVED", trip.version)
    session.commit()
    return plan_view(session, trip)


def reserve_unit(
    session: Session,
    principal: Principal,
    item: AllocationInput,
    stops: list[TripStop],
    purpose: str,
) -> UUID:
    unit = session.scalar(
        select(HandlingUnit)
        .where(
            HandlingUnit.id == item.unit_id,
            HandlingUnit.organization_id == principal.organization_id,
        )
        .with_for_update()
    )
    if unit is None or not facility_allowed(
        principal.all_facilities, principal.facility_ids, unit.facility_id
    ):
        raise ApiError(422, "UNIT_INVALID", "This handling unit is not available to you.")
    if unit.cargo_line_id != item.cargo_line_id:
        raise ApiError(422, "UNIT_INVALID", "This handling unit holds different cargo.")
    if stops[item.pickup_stop].location_id != unit.facility_id:
        raise ApiError(
            422, "PICKUP_MISMATCH", f"{unit.label} is stored at another site than this pickup."
        )
    session.flush()
    available = balances(session, [unit.id])[unit.id]["available"]
    if item.quantity > available:
        raise ApiError(
            409,
            "QUANTITY_EXCEEDED",
            f"{unit.label}: only {qty(available)} {unit.quantity_unit} are available; held "
            "freight and freight promised to another trip cannot be allocated.",
        )
    reservation = InventoryReservation(
        organization_id=principal.organization_id,
        unit_id=unit.id,
        quantity=item.quantity,
        purpose=purpose,
        created_by=principal.user_id,
    )
    session.add(reservation)
    unit.version += 1
    session.flush()
    return reservation.id


@router.post("/{trip_id}/plan/publish")
def publish_plan(
    trip_id: UUID, payload: PublishInput, principal: Writer, session: Database
) -> dict[str, Any]:
    writer_for_shipments(principal)
    trip = trip_locked(session, principal, trip_id)
    if trip.version != payload.version:
        raise ApiError(409, "STALE_VERSION", "This trip changed. Reload it before publishing.")
    if trip.status != "PLANNED":
        raise ApiError(409, "PLAN_LOCKED", "Only a planned trip can publish its plan.")
    if trip.plan_state != "DRAFT":
        raise ApiError(409, "NOTHING_TO_PUBLISH", "Save a changed plan before publishing.")
    view = plan_view(session, trip)
    if view["blockers"]:
        raise ApiError(
            409,
            "PLAN_BLOCKED",
            "Resolve the plan blockers before publishing: " + " ".join(view["blockers"]),
        )
    trip.plan_revision += 1
    trip.plan_state = "PUBLISHED"
    trip.version += 1
    trip.updated_at = datetime.now(UTC)
    snapshot = {key: view[key] for key in ("stops", "allocations", "segments", "warnings")}
    snapshot["cargo_unit"] = view["cargo_unit"]
    session.add(
        TripPlanRevision(
            organization_id=principal.organization_id,
            trip_id=trip.id,
            revision=trip.plan_revision,
            snapshot=snapshot,
            actor_id=principal.user_id,
        )
    )
    audit(session, principal, "trip", trip.id, "PLAN_PUBLISHED", trip.version)
    session.commit()
    return plan_view(session, trip)
