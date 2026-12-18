"""Physical custody of cargo: where a quantity is, and who has already promised it (ADR 0025).

A cargo line of Q units starts at the shipper. Freight leaves the shipper in exactly one of
three ways, and every way counts against the same Q:

- a local leg from the shipper's site (its expected quantity while open, what was actually
  picked up once it failed or completed);
- a trip allocation picked up en route at the shipper's site (planned while the trip is open,
  actually picked up once it closed);
- a DIRECT warehouse receipt: freight that reached our dock outside our tracked transport.

After that, a quantity moves between custodians without touching Q again: a warehouse unit
loses stock when a trip or a local leg loads it (always through a reservation), and a warehouse
gains stock only from a leg pickup, a trip delivery or a return that was not received yet.
That is why the rule is not a global sum of receipts: the same freight may legitimately be
received at several warehouses one after another.

Every command that creates such a promise locks the cargo line first, so concurrent requests
are checked one after another and the loser changes nothing.
"""

from collections.abc import Iterable
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import Principal
from app.db.directory_models import SiteProfile
from app.db.execution_models import TripFreightEvent
from app.db.inventory_models import HandlingUnit, InventoryReservation, WarehouseReceipt
from app.db.operation_models import LocalTask, TaskEvent, TransportLeg
from app.db.plan_models import TripAllocation
from app.db.shipment_models import CargoLine, ShipmentStop
from app.db.trip_models import Trip
from app.errors import ApiError
from app.permissions import facility_allowed

STORAGE = ("WAREHOUSE", "CROSS_DOCK")
OPEN_TRIPS = ("PLANNED", "DISPATCHED", "IN_PROGRESS")
ZERO = Decimal(0)
CENT = Decimal("0.01")


def qty(value: Decimal) -> str:
    return str(Decimal(value).quantize(CENT))


def lock_cargo(
    session: Session, organization_id: UUID, cargo_ids: Iterable[UUID]
) -> dict[UUID, CargoLine]:
    """Lock cargo lines in a fixed order so two commands never wait on each other."""
    ids = sorted(set(cargo_ids), key=str)
    if not ids:
        return {}
    rows = session.scalars(
        select(CargoLine)
        .where(CargoLine.id.in_(ids), CargoLine.organization_id == organization_id)
        .order_by(CargoLine.id)
        .with_for_update()
    ).all()
    return {row.id: row for row in rows}


def storage_sites(session: Session, location_ids: Iterable[UUID]) -> set[UUID]:
    ids = set(location_ids)
    if not ids:
        return set()
    rows = session.execute(
        select(SiteProfile.location_id, SiteProfile.capabilities).where(
            SiteProfile.location_id.in_(ids)
        )
    )
    return {location for location, caps in rows if set(STORAGE) & set(caps)}


def pickup_site(session: Session, cargo: CargoLine) -> UUID | None:
    return session.scalar(
        select(ShipmentStop.location_id).where(ShipmentStop.id == cargo.pickup_stop_id)
    )


def origin_committed(
    session: Session, cargo_id: UUID, *, exclude_trip_id: UUID | None = None
) -> Decimal:
    """Quantity that has left, or is promised to leave, the shipper by any route."""
    total = ZERO
    picked_on_legs = dict(
        session.execute(
            select(TaskEvent.leg_id, func.sum(TaskEvent.quantity))
            .join(TransportLeg, TransportLeg.id == TaskEvent.leg_id)
            .where(TransportLeg.cargo_line_id == cargo_id, TaskEvent.kind == "PICKUP")
            .group_by(TaskEvent.leg_id)
        )
        .tuples()
        .all()
    )
    for leg, state in session.execute(
        select(TransportLeg, LocalTask.state)
        .join(LocalTask, LocalTask.id == TransportLeg.task_id)
        .where(
            TransportLeg.cargo_line_id == cargo_id,
            TransportLeg.unit_id.is_(None),
            LocalTask.state != "CANCELLED",
        )
    ).tuples():
        picked = Decimal(picked_on_legs.get(leg.id) or 0)
        total += picked if state in ("FAILED", "COMPLETED") else max(leg.expected_quantity, picked)
    picked_on_trips = dict(
        session.execute(
            select(TripFreightEvent.allocation_id, func.sum(TripFreightEvent.quantity))
            .join(TripAllocation, TripAllocation.id == TripFreightEvent.allocation_id)
            .where(TripAllocation.cargo_line_id == cargo_id, TripFreightEvent.kind == "PICKUP")
            .group_by(TripFreightEvent.allocation_id)
        )
        .tuples()
        .all()
    )
    query = (
        select(TripAllocation, Trip.status)
        .join(Trip, Trip.id == TripAllocation.trip_id)
        .where(TripAllocation.cargo_line_id == cargo_id, TripAllocation.unit_id.is_(None))
    )
    if exclude_trip_id is not None:
        query = query.where(TripAllocation.trip_id != exclude_trip_id)
    for allocation, status in session.execute(query).tuples():
        picked = Decimal(picked_on_trips.get(allocation.id) or 0)
        total += max(allocation.quantity, picked) if status in OPEN_TRIPS else picked
    direct = session.scalar(
        select(func.coalesce(func.sum(WarehouseReceipt.quantity), 0)).where(
            WarehouseReceipt.cargo_line_id == cargo_id, WarehouseReceipt.source == "DIRECT"
        )
    )
    return total + Decimal(direct or 0)


def require_origin_quantity(
    session: Session,
    cargo: CargoLine,
    wanted: Decimal,
    *,
    exclude_trip_id: UUID | None = None,
) -> None:
    """Refuse a new promise from the shipper beyond the quantity that is still there."""
    if cargo.quantity is None:
        raise ApiError(422, "QUANTITY_UNKNOWN", "Confirm the cargo quantity on the shipment first.")
    free = cargo.quantity - origin_committed(session, cargo.id, exclude_trip_id=exclude_trip_id)
    if wanted > free:
        raise ApiError(
            409,
            "QUANTITY_EXCEEDED",
            f"Only {qty(max(free, ZERO))} {cargo.quantity_unit} of this cargo are still at the "
            "shipper and not promised elsewhere (local legs, trips or direct receipts).",
        )


def reserve_from_unit(
    session: Session,
    principal: Principal,
    unit_id: UUID,
    cargo_line_id: UUID,
    site_id: UUID,
    quantity: Decimal,
    purpose: str,
) -> UUID:
    """Reserve part of a warehouse unit; the unit row is locked so stock is never promised twice."""
    from app.warehouse import balances

    unit = session.scalar(
        select(HandlingUnit)
        .where(
            HandlingUnit.id == unit_id, HandlingUnit.organization_id == principal.organization_id
        )
        .with_for_update()
    )
    if unit is None or not facility_allowed(
        principal.all_facilities, principal.facility_ids, unit.facility_id
    ):
        raise ApiError(422, "UNIT_INVALID", "This handling unit is not available to you.")
    if unit.cargo_line_id != cargo_line_id:
        raise ApiError(422, "UNIT_INVALID", "This handling unit holds different cargo.")
    if unit.facility_id != site_id:
        raise ApiError(
            422, "PICKUP_MISMATCH", f"{unit.label} is stored at another site than this pickup."
        )
    session.flush()
    available = balances(session, [unit.id])[unit.id]["available"]
    if quantity > available:
        raise ApiError(
            409,
            "QUANTITY_EXCEEDED",
            f"{unit.label}: only {qty(available)} {unit.quantity_unit} are available; held "
            "freight and freight promised elsewhere cannot be allocated.",
        )
    reservation = InventoryReservation(
        organization_id=principal.organization_id,
        unit_id=unit.id,
        quantity=quantity,
        purpose=purpose,
        created_by=principal.user_id,
    )
    session.add(reservation)
    unit.version += 1
    session.flush()
    return reservation.id


def require_quantities_cover_custody(session: Session, cargo_lines: Iterable[CargoLine]) -> None:
    """A cargo quantity cannot drop below what left, or is promised to leave, the shipper."""
    for line in cargo_lines:
        committed = origin_committed(session, line.id)
        if committed > 0 and (line.quantity is None or line.quantity < committed):
            raise ApiError(
                409,
                "QUANTITY_COMMITTED",
                f"{line.commodity or 'Cargo'}: {qty(committed)} {line.quantity_unit} are already "
                "picked up, received or promised to legs and trips. Correct those first.",
            )
