"""Week / month operations dashboard (ADR 0016).

Definitions (shown in the UI too):
- A shipment's date is its first pickup appointment (UTC), else when it was created.
- Loads: shipments that are booked, active, delivered or closed. Drafts are left out;
  cancelled shipments count only as TONU.
- Revenue: receivable charges (linehaul, accessorials, TONU). Costs: payable charges.
- RPM: revenue / loaded miles, over shipments whose miles are known only.
- Dispatcher: the user who created the shipment.
- Driver earnings follow the driver's pay terms on trips assigned to them; unknown
  terms or miles leave earnings unknown, never 0.
"""

from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import func, select

from app.auth import CurrentUser
from app.db.reference_models import Driver, User
from app.db.session import Database
from app.db.shipment_models import Appointment, Shipment, ShipmentStop
from app.db.trip_models import ShipmentCharge, Trip, TripShipment

router = APIRouter(prefix="/api/v1/dashboard", tags=["Dashboard"])
LOAD_STATUSES = {"BOOKED", "ACTIVE", "DELIVERED", "CLOSED"}
ZERO = Decimal(0)


def _rpm(revenue: Decimal, miles: Decimal) -> str | None:
    return str((revenue / miles).quantize(Decimal("0.01"))) if miles > 0 else None


def _s(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.01")))


@router.get("")
def dashboard(
    principal: CurrentUser,
    session: Database,
    period: Literal["week", "month"] = "week",
    today: date | None = None,
) -> dict[str, Any]:
    days = 7 if period == "week" else 30
    end_day = today or datetime.now(UTC).date()
    start = datetime.combine(end_day - timedelta(days=days - 1), time.min, UTC)
    end = datetime.combine(end_day + timedelta(days=1), time.min, UTC)
    previous_start = start - timedelta(days=days)
    org = principal.organization_id

    first_pickup = (
        select(
            ShipmentStop.shipment_id.label("shipment_id"),
            func.min(func.coalesce(Appointment.utc_start, Appointment.utc_end)).label("at"),
        )
        .join(Appointment, Appointment.stop_id == ShipmentStop.id)
        .where(Appointment.active.is_(True), ShipmentStop.stop_type == "PICKUP")
        .group_by(ShipmentStop.shipment_id)
        .subquery()
    )
    service_at = func.coalesce(first_pickup.c.at, Shipment.created_at)
    rows = session.execute(
        select(Shipment, service_at)
        .outerjoin(first_pickup, first_pickup.c.shipment_id == Shipment.id)
        .where(
            Shipment.organization_id == org,
            Shipment.status != "DRAFT",
            service_at >= previous_start,
            service_at < end,
        )
    ).all()
    ids = [shipment.id for shipment, _ in rows]
    revenue: dict[UUID, Decimal] = defaultdict(lambda: ZERO)
    costs: dict[UUID, Decimal] = defaultdict(lambda: ZERO)
    warehouse: dict[UUID, Decimal] = defaultdict(lambda: ZERO)
    tonu: set[UUID] = set()
    if ids:
        for charge in session.scalars(
            select(ShipmentCharge).where(ShipmentCharge.shipment_id.in_(ids))
        ):
            if charge.direction == "RECEIVABLE":
                revenue[charge.shipment_id] += charge.amount
            else:
                costs[charge.shipment_id] += charge.amount
                if charge.kind == "WAREHOUSE":
                    warehouse[charge.shipment_id] += charge.amount
            if charge.kind == "TONU":
                tonu.add(charge.shipment_id)

    def in_period(at: datetime, current: bool) -> bool:
        return (start <= at < end) if current else (previous_start <= at < start)

    def counted(shipment: Shipment) -> bool:
        return shipment.status in LOAD_STATUSES or shipment.id in tonu

    def totals(current: bool) -> dict[str, Any]:
        selected = [s for s, at in rows if in_period(at, current) and counted(s)]
        loads = [s for s in selected if s.status in LOAD_STATUSES]
        rev = sum((revenue[s.id] for s in selected), ZERO)
        with_miles = [s for s in selected if s.loaded_miles]
        miles = sum((s.loaded_miles or ZERO for s in with_miles), ZERO)
        rev_with_miles = sum((revenue[s.id] for s in with_miles), ZERO)
        wh = sum((warehouse[s.id] for s in selected), ZERO)
        wh_loads = [s for s in selected if warehouse[s.id] > 0]
        return {
            "loads": len(loads),
            "tonu": sum(1 for s in selected if s.id in tonu),
            "revenue": _s(rev),
            "costs": _s(sum((costs[s.id] for s in selected), ZERO)),
            "loaded_miles": str(miles),
            "rpm": _rpm(rev_with_miles, miles),
            "miles_coverage": {"with_miles": len(with_miles), "total": len(selected)},
            "warehouse_cost": _s(wh),
            "warehouse_cost_per_load": _s(wh / len(wh_loads)) if wh_loads else None,
            "loads_with_warehouse_cost": len(wh_loads),
        }

    current_rows = [(s, at) for s, at in rows if in_period(at, True) and counted(s)]
    series = []
    for offset in range(days):
        day = (start + timedelta(days=offset)).date()
        on_day = [s for s, at in current_rows if at.date() == day]
        day_miles = sum((s.loaded_miles or ZERO for s in on_day if s.loaded_miles), ZERO)
        day_rev_miles = sum((revenue[s.id] for s in on_day if s.loaded_miles), ZERO)
        series.append(
            {
                "date": day.isoformat(),
                "loads": sum(1 for s in on_day if s.status in LOAD_STATUSES),
                "revenue": _s(sum((revenue[s.id] for s in on_day), ZERO)),
                "loaded_miles": str(day_miles),
                "rpm": _rpm(day_rev_miles, day_miles),
            }
        )

    users = {
        user.id: user.username
        for user in session.scalars(
            select(User).where(User.id.in_({s.created_by for s, _ in current_rows}))
        )
    }
    by_dispatcher: dict[UUID, list[Shipment]] = defaultdict(list)
    for shipment, _ in current_rows:
        by_dispatcher[shipment.created_by].append(shipment)
    dispatchers = []
    for user_id, shipments in by_dispatcher.items():
        rev = sum((revenue[s.id] for s in shipments), ZERO)
        with_miles = [s for s in shipments if s.loaded_miles]
        miles = sum((s.loaded_miles or ZERO for s in with_miles), ZERO)
        dispatchers.append(
            {
                "dispatcher": users.get(user_id, "unknown"),
                "loads": sum(1 for s in shipments if s.status in LOAD_STATUSES),
                "revenue": _s(rev),
                "loaded_miles": str(miles),
                "rpm": _rpm(sum((revenue[s.id] for s in with_miles), ZERO), miles),
            }
        )
    dispatchers.sort(key=lambda d: Decimal(str(d["revenue"])), reverse=True)

    current_ids = {s.id: s for s, _ in current_rows}
    allocations = (
        session.execute(
            select(TripShipment, Trip)
            .join(Trip, Trip.id == TripShipment.trip_id)
            .where(
                Trip.organization_id == org,
                TripShipment.shipment_id.in_(list(current_ids)),
                TripShipment.commitment == "CONFIRMED",
                Trip.status != "CANCELLED",
                Trip.driver_id.is_not(None),
            )
        ).all()
        if current_ids
        else []
    )
    trips_by_driver: dict[UUID, dict[UUID, Trip]] = defaultdict(dict)
    loads_by_trip: dict[UUID, list[Shipment]] = defaultdict(list)
    for allocation, trip in allocations:
        assert trip.driver_id is not None
        trips_by_driver[trip.driver_id][trip.id] = trip
        loads_by_trip[trip.id].append(current_ids[allocation.shipment_id])
    drivers = {
        d.id: d for d in session.scalars(select(Driver).where(Driver.id.in_(list(trips_by_driver))))
    }
    driver_rows = []
    pay_total = ZERO
    pay_unknown = 0
    for driver_id, trips in trips_by_driver.items():
        driver = drivers.get(driver_id)
        loads = [s for trip_id in trips for s in loads_by_trip[trip_id]]
        rev = sum((revenue[s.id] for s in loads), ZERO)
        miles = ZERO
        estimated = False
        for trip_id, trip in trips.items():
            if trip.miles is not None:
                miles += trip.miles
            else:
                miles += sum((s.loaded_miles or ZERO for s in loads_by_trip[trip_id]), ZERO)
                estimated = True
        earnings: Decimal | None = None
        if driver and driver.pay_type and driver.pay_rate is not None:
            if driver.pay_type == "PER_MILE":
                earnings = driver.pay_rate * miles if miles > 0 else None
            elif driver.pay_type == "PERCENT":
                earnings = driver.pay_rate / 100 * rev
            else:
                earnings = driver.pay_rate * sum(1 for s in loads if s.status in LOAD_STATUSES)
        if earnings is None:
            pay_unknown += 1
        else:
            pay_total += earnings
        driver_rows.append(
            {
                "driver": driver.name if driver else "unknown",
                "ownership": driver.ownership if driver else None,
                "pay_type": driver.pay_type if driver else None,
                "trips": len(trips),
                "loads": sum(1 for s in loads if s.status in LOAD_STATUSES),
                "miles": str(miles),
                "miles_estimated": estimated,
                "revenue": _s(rev),
                "earnings": _s(earnings) if earnings is not None else None,
            }
        )
    driver_rows.sort(key=lambda d: Decimal(str(d["miles"])), reverse=True)

    warehouse_rows = sorted(
        (
            {
                "shipment_id": str(s.id),
                "internal_ref": s.internal_ref,
                "warehouse_cost": _s(warehouse[s.id]),
                "revenue": _s(revenue[s.id]),
            }
            for s, _ in current_rows
            if warehouse[s.id] > 0
        ),
        key=lambda r: Decimal(r["warehouse_cost"]),
        reverse=True,
    )[:10]

    return {
        "period": period,
        "start": start.date().isoformat(),
        "end": end_day.isoformat(),
        "current": totals(True) | {"driver_pay": _s(pay_total), "driver_pay_unknown": pay_unknown},
        "previous": totals(False),
        "series": series,
        "dispatchers": dispatchers,
        "drivers": driver_rows,
        "warehouse": warehouse_rows,
    }
