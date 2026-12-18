"""Freight rules shared by plan publish and dispatch (ADR 0025).

One set of checks decides whether freight may move together on a truck:

- Consolidation: freight of different shipments sharing a segment (or a legacy trip) needs
  `consolidation_permission = true` on every one of them. Unknown is not a permission.
- Split: a shipment without `split_permission = true` travels whole: every cargo line of it on
  this trip carries its full known quantity.
- Hard requirements: explicitly required equipment, team, TWIC / hazmat, tracking, straps and
  blankets must be satisfied (unknown blocks); known facts that rule a resource out (truck out
  of service, driver unavailable, broker not approved, avoided area, operating scope, missing
  POC) block as well.
- Capacity: payload and weight must be known and sufficient. A published plan checks it per
  segment (trip_plans.plan_view); a legacy trip without a plan checks the whole load.

Publish uses these rules through plan_view; dispatch evaluates them again on current data
under the organization's schedule lock, so a change after publish cannot slip through.
"""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.reference_models import Vehicle
from app.db.shipment_models import CargoLine, Shipment
from app.db.trip_models import Trip, TripShipment
from app.scenarios import FEATURE_CODES, cargo_unit, resource_check

# Explicit shipment requirements: anything short of SATISFIED blocks.
REQUIRED_CODES = {*FEATURE_CODES, "STRAPS", "BLANKETS", "TEAM", "TWIC", "HAZMAT", "TRACKING"}
# Capacity is checked by the plan per segment (or by the legacy load check below).
CAPACITY_CODES = {"PAYLOAD", "CARGO_SPACE"}


def label(shipment: Shipment) -> str:
    return shipment.internal_ref


def consolidation_blockers(groups: list[set[UUID]], shipments: dict[UUID, Shipment]) -> list[str]:
    """`groups`: the shipments that share each segment (or the whole legacy trip)."""
    blockers = []
    for group in groups:
        if len(group) < 2:
            continue
        for shipment_id in sorted(group, key=str):
            shipment = shipments[shipment_id]
            if shipment.consolidation_permission is not True:
                state = "unknown" if shipment.consolidation_permission is None else "refused"
                blockers.append(
                    f"{label(shipment)}: consolidation permission is {state}; it cannot share "
                    "the truck with other shipments."
                )
    return blockers


def split_blockers(
    session: Session, shipments: dict[UUID, Shipment], carried: dict[UUID, Decimal]
) -> list[str]:
    """`carried`: quantity of each cargo line this trip carries."""
    blockers = []
    for shipment in shipments.values():
        if shipment.split_permission is True:
            continue
        for line in session.scalars(select(CargoLine).where(CargoLine.shipment_id == shipment.id)):
            name = line.commodity or "Cargo"
            if line.quantity is None:
                blockers.append(
                    f"{label(shipment)}: {name} quantity unknown; a shipment without split "
                    "permission must travel whole."
                )
            elif carried.get(line.id, Decimal(0)) != line.quantity:
                blockers.append(
                    f"{label(shipment)}: {name} has {carried.get(line.id, Decimal(0)):f} of "
                    f"{line.quantity:f} {line.quantity_unit} on this trip; it has no split "
                    "permission."
                )
    return blockers


def requirement_blockers(
    session: Session, trip: Trip, shipments: dict[UUID, Shipment]
) -> list[str]:
    if trip.vehicle_id is None:
        return []
    at = datetime.now(UTC)
    drivers = [trip.driver_id] if trip.driver_id else None
    blockers = []
    for shipment in shipments.values():
        result = resource_check(session, None, shipment, None, at, trip.vehicle_id, drivers)
        for check in result["checks"]:
            if check["code"] in CAPACITY_CODES or check["result"] == "SATISFIED":
                continue
            explicit = check["code"] in REQUIRED_CODES
            if (explicit or check["result"] == "UNSATISFIED") and check["blocks_approval"]:
                blockers.append(f"{label(shipment)}: {check['message']}")
    return blockers


def legacy_blockers(session: Session, trip: Trip) -> list[str]:
    """A trip without a load plan carries its shipments whole; the same rules apply."""
    rows = session.scalars(
        select(Shipment)
        .join(TripShipment, TripShipment.shipment_id == Shipment.id)
        .where(TripShipment.trip_id == trip.id, Shipment.status != "CANCELLED")
        .order_by(Shipment.id)
        .with_for_update(of=Shipment, read=True)
    ).all()
    shipments = {row.id: row for row in rows}
    if not shipments:
        return []  # an empty move carries no freight, so no freight rule applies
    blockers = consolidation_blockers([set(shipments)], shipments)
    lines = list(session.scalars(select(CargoLine).where(CargoLine.shipment_id.in_(shipments))))
    weights = [line.weight_lb for line in lines]
    unit, why = (None, "no truck assigned")
    if trip.vehicle_id:
        vehicle = session.get(Vehicle, trip.vehicle_id)
        if vehicle is not None:
            unit, why = cargo_unit(session, vehicle, datetime.now(UTC))
    if unit is None:
        blockers.append(f"Capacity unknown: {why}.")
    elif unit.payload_lb is None:
        blockers.append("Payload of the cargo unit is unknown.")
    if not lines or any(weight is None for weight in weights):
        blockers.append("Cargo weight unknown on this trip.")
    elif unit is not None and unit.payload_lb is not None:
        total = sum((w for w in weights if w is not None), Decimal(0))
        if total > unit.payload_lb:
            blockers.append(f"{total:f} lb exceeds the {unit.payload_lb:f} lb payload.")
    blockers += requirement_blockers(session, trip, shipments)
    return list(dict.fromkeys(blockers))
