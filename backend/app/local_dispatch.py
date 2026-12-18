"""Versioned local task plans, transportation legs and explicit actual events."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import commands
from app.auth import CurrentUser, Principal, Writer
from app.crews import IdempotencyKey, Strict, audit, aware, need_writer
from app.custody import (
    lock_cargo,
    pickup_site,
    require_origin_quantity,
    reserve_from_unit,
    storage_sites,
)
from app.db.inventory_models import HandlingUnit, InventoryMovement, InventoryReservation
from app.db.operation_models import LocalTask, TaskEvent, TransportLeg
from app.db.reference_models import Driver, Location, Vehicle
from app.db.session import Database
from app.db.shipment_models import CargoLine, Shipment
from app.documents import pickup_stops_at, require_pickup_papers
from app.errors import ApiError
from app.scheduling import check_resources, lock_schedule
from app.timezones import site_zone

router = APIRouter(prefix="/api/v1/local-tasks", tags=["Local dispatch"])


class LegInput(Strict):
    shipment_id: UUID
    cargo_line_id: UUID
    origin_id: UUID
    destination_id: UUID
    expected_quantity: Decimal = Field(gt=0, le=1000000, decimal_places=2)
    # Required when the leg leaves one of our warehouses: the handling unit it takes freight from.
    unit_id: UUID | None = None


class TaskInput(Strict):
    title: str = Field(min_length=1, max_length=200)
    task_type: Literal["PICKUP", "DELIVERY", "TRANSFER", "MAINTENANCE", "TRAILER_MOVE"]
    planned_start: datetime
    planned_end: datetime
    driver_id: UUID | None = None
    vehicle_id: UUID | None = None
    notes: str | None = Field(default=None, max_length=4000)
    legs: list[LegInput] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def interval(self) -> "TaskInput":
        self.planned_start, self.planned_end = aware(self.planned_start), aware(self.planned_end)
        if self.planned_end <= self.planned_start:
            raise ValueError("End must follow start.")
        if len({leg.cargo_line_id for leg in self.legs}) != len(self.legs):
            raise ValueError("Use one leg per cargo line in a task.")
        return self


class TaskAction(Strict):
    version: int = Field(ge=1)
    action: Literal["ASSIGN", "DISPATCH", "CANCEL"]
    driver_id: UUID | None = None
    vehicle_id: UUID | None = None
    reason: str | None = Field(default=None, max_length=2000)


class EventInput(Strict):
    version: int = Field(ge=1)
    kind: Literal["ARRIVAL", "PICKUP", "DEPARTURE", "COMPLETE", "FAIL"]
    occurred_at: datetime
    leg_id: UUID | None = None
    quantity: Decimal | None = Field(default=None, gt=0, le=1000000, decimal_places=2)
    notes: str | None = Field(default=None, max_length=2000)


def owned(session: Session, principal: Principal, model: Any, record_id: UUID) -> Any:
    record = session.scalar(
        select(model).where(
            model.id == record_id, model.organization_id == principal.organization_id
        )
    )
    if record is None or not getattr(record, "active", True):
        raise ApiError(422, "REFERENCE_INVALID", "Choose an active record from this organization.")
    return record


def task_for(
    session: Session, principal: Principal, task_id: UUID, version: int | None = None
) -> LocalTask:
    query = select(LocalTask).where(
        LocalTask.id == task_id, LocalTask.organization_id == principal.organization_id
    )
    task = session.scalar(query.with_for_update() if version is not None else query)
    if task is None:
        raise ApiError(404, "NOT_FOUND", "This local task is not available.")
    if version is not None and task.version != version:
        raise ApiError(409, "STALE_VERSION", "This task changed. Reload it before saving.")
    return task


def detail(session: Session, task: LocalTask) -> dict[str, Any]:
    events = session.scalars(
        select(TaskEvent)
        .where(TaskEvent.task_id == task.id)
        .order_by(TaskEvent.occurred_at, TaskEvent.recorded_at)
    ).all()
    legs = session.scalars(select(TransportLeg).where(TransportLeg.task_id == task.id)).all()
    picked = {
        leg.id: sum(
            (e.quantity or Decimal(0) for e in events if e.leg_id == leg.id and e.kind == "PICKUP"),
            Decimal(0),
        )
        for leg in legs
    }
    result = {column.name: getattr(task, column.name) for column in task.__table__.columns}
    result = {
        key: value.astimezone(UTC).isoformat()
        if isinstance(value, datetime)
        else str(value)
        if isinstance(value, UUID)
        else value
        for key, value in result.items()
    }
    result["legs"] = [
        {
            "id": str(leg.id),
            "shipment_id": str(leg.shipment_id),
            "cargo_line_id": str(leg.cargo_line_id),
            "origin_id": str(leg.origin_id),
            "destination_id": str(leg.destination_id),
            "expected_quantity": str(leg.expected_quantity),
            "unit_id": str(leg.unit_id) if leg.unit_id else None,
            "picked_quantity": str(picked[leg.id]),
            "pending_quantity": str(leg.expected_quantity - picked[leg.id]),
        }
        for leg in legs
    ]
    # Planned and actual times read in the zone of the first pickup site (ADR 0021).
    origin = session.get(Location, legs[0].origin_id) if legs else None
    result["timezone"] = site_zone(origin)
    result["events"] = [
        {
            "id": str(e.id),
            "kind": e.kind,
            "leg_id": str(e.leg_id) if e.leg_id else None,
            "quantity": str(e.quantity) if e.quantity is not None else None,
            "occurred_at": e.occurred_at.astimezone(UTC).isoformat(),
            "notes": e.notes,
        }
        for e in events
    ]
    return result


def finish(
    session: Session, principal: Principal, task: LocalTask, key: str, fingerprint: str, action: str
) -> dict[str, Any]:
    session.flush()
    audit(session, principal, "local_task", task.id, action, task.version)
    result = detail(session, task)
    commands.remember(session, principal, key, fingerprint, result)
    session.commit()
    return result


@router.get("")
def list_tasks(
    principal: CurrentUser,
    session: Database,
    start: datetime | None = None,
    end: datetime | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
) -> dict[str, Any]:
    conditions = [LocalTask.organization_id == principal.organization_id]
    if start:
        conditions.append(LocalTask.planned_end > aware(start))
    if end:
        conditions.append(LocalTask.planned_start < aware(end))
    total = session.scalar(select(func.count()).select_from(LocalTask).where(*conditions))
    tasks = session.scalars(
        select(LocalTask)
        .where(*conditions)
        .order_by(LocalTask.planned_start, LocalTask.id)
        .offset(offset)
        .limit(limit)
    )
    return {
        "items": [detail(session, task) for task in tasks],
        "total": total,
        "offset": offset,
        "limit": limit,
    }


@router.get("/{task_id}")
def get_task(task_id: UUID, principal: CurrentUser, session: Database) -> dict[str, Any]:
    return detail(session, task_for(session, principal, task_id))


@router.post("", status_code=201)
def create_task(
    payload: TaskInput, request: Request, principal: Writer, session: Database, key: IdempotencyKey
) -> dict[str, Any]:
    need_writer(principal)
    fingerprint = commands.fingerprint(
        request.method, request.url.path, payload.model_dump(mode="json")
    )
    stored = commands.begin(session, principal, key, fingerprint)
    if stored is not None:
        return dict(stored)
    lock_schedule(session, principal.organization_id)
    for model, record_id in ((Driver, payload.driver_id), (Vehicle, payload.vehicle_id)):
        if record_id:
            owned(session, principal, model, record_id)
    check_resources(
        session,
        principal.organization_id,
        payload.driver_id,
        payload.vehicle_id,
        payload.planned_start,
        payload.planned_end,
    )
    if payload.task_type in {"MAINTENANCE", "TRAILER_MOVE"} and payload.legs:
        raise ApiError(422, "TASK_TYPE_INVALID", "Service tasks do not carry shipment legs.")
    task = LocalTask(
        organization_id=principal.organization_id,
        created_by=principal.user_id,
        state="ASSIGNED" if payload.driver_id and payload.vehicle_id else "DRAFT",
        **payload.model_dump(exclude={"legs"}),
    )
    session.add(task)
    session.flush()
    # Cargo rows are locked in a fixed order: receipts, plans and other tasks wait (ADR 0025).
    cargo_rows = lock_cargo(
        session, principal.organization_id, [item.cargo_line_id for item in payload.legs]
    )
    storage = storage_sites(session, {item.origin_id for item in payload.legs})
    from_shipper: dict[UUID, Decimal] = {}
    new_legs: list[TransportLeg] = []
    for item in payload.legs:
        shipment = owned(session, principal, Shipment, item.shipment_id)
        cargo = cargo_rows.get(item.cargo_line_id)
        if (
            cargo is None
            or cargo.shipment_id != shipment.id
            or shipment.status
            in {
                "CANCELLED",
                "CLOSED",
                "DELIVERED",
            }
        ):
            raise ApiError(422, "CARGO_INVALID", "Choose cargo from an open shipment.")
        if cargo.quantity is None or item.expected_quantity > cargo.quantity:
            raise ApiError(
                422, "QUANTITY_INVALID", "Confirm cargo quantity before planning this leg."
            )
        for location_id in (item.origin_id, item.destination_id):
            owned(session, principal, Location, location_id)
        if item.origin_id == item.destination_id:
            raise ApiError(422, "LOCATIONS_IDENTICAL", "Origin and destination must differ.")
        reservation_id = None
        if item.unit_id is not None:
            reservation_id = reserve_from_unit(
                session,
                principal,
                item.unit_id,
                cargo.id,
                item.origin_id,
                item.expected_quantity,
                f"Local task {task.title}"[:200],
            )
        elif item.origin_id in storage and item.origin_id != pickup_site(session, cargo):
            raise ApiError(
                422,
                "UNIT_REQUIRED",
                "Freight leaving one of our warehouses comes from a handling unit: choose it.",
            )
        else:
            from_shipper[cargo.id] = from_shipper.get(cargo.id, Decimal(0)) + item.expected_quantity
        new_legs.append(
            TransportLeg(
                organization_id=principal.organization_id,
                task_id=task.id,
                reservation_id=reservation_id,
                **item.model_dump(),
            )
        )
    # Checked before the new legs exist, so they are not counted against themselves.
    for cargo_id, wanted in from_shipper.items():
        require_origin_quantity(session, cargo_rows[cargo_id], wanted)
    session.add_all(new_legs)
    return finish(session, principal, task, key, fingerprint, "CREATE")


@router.post("/{task_id}/actions")
def act(
    task_id: UUID,
    payload: TaskAction,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, Any]:
    need_writer(principal)
    fingerprint = commands.fingerprint(
        request.method, request.url.path, payload.model_dump(mode="json")
    )
    stored = commands.begin(session, principal, key, fingerprint)
    if stored is not None:
        return dict(stored)
    lock_schedule(session, principal.organization_id)
    task = task_for(session, principal, task_id, payload.version)
    if payload.action == "CANCEL":
        if task.state not in {"DRAFT", "ASSIGNED"} or not payload.reason:
            raise ApiError(
                409,
                "INVALID_TRANSITION",
                "Cancel only before dispatch, with a reason. After dispatch record an "
                "actual failure.",
            )
        task.state = "CANCELLED"
        task.notes = f"{task.notes or ''}\nCancellation: {payload.reason}".strip()
        release_leg_reservations(session, task, "Local task cancelled")
    else:
        if task.state not in {"DRAFT", "ASSIGNED"}:
            raise ApiError(
                409,
                "INVALID_TRANSITION",
                "Only a draft or assigned task can be assigned or dispatched.",
            )
        if payload.action == "ASSIGN":
            if not payload.driver_id or not payload.vehicle_id:
                raise ApiError(422, "RESOURCES_REQUIRED", "Choose both a driver and a vehicle.")
            owned(session, principal, Driver, payload.driver_id)
            owned(session, principal, Vehicle, payload.vehicle_id)
            task.driver_id, task.vehicle_id = payload.driver_id, payload.vehicle_id
        if not task.driver_id or not task.vehicle_id:
            raise ApiError(
                422, "RESOURCES_REQUIRED", "Assign a driver and a vehicle before dispatch."
            )
        check_resources(
            session,
            principal.organization_id,
            task.driver_id,
            task.vehicle_id,
            task.planned_start,
            task.planned_end,
            task_id=task.id,
        )
        if (
            payload.action == "DISPATCH"
            and task.task_type in {"PICKUP", "DELIVERY", "TRANSFER"}
            and not session.scalar(
                select(TransportLeg.id).where(TransportLeg.task_id == task.id).limit(1)
            )
        ):
            raise ApiError(422, "CARGO_REQUIRED", "A freight task needs at least one cargo leg.")
        task.state = "ASSIGNED" if payload.action == "ASSIGN" else "DISPATCHED"
    task.version += 1
    return finish(session, principal, task, key, fingerprint, payload.action)


@router.post("/{task_id}/events", status_code=201)
def record_event(
    task_id: UUID,
    payload: EventInput,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, Any]:
    need_writer(principal)
    fingerprint = commands.fingerprint(
        request.method, request.url.path, payload.model_dump(mode="json")
    )
    stored = commands.begin(session, principal, key, fingerprint)
    if stored is not None:
        return dict(stored)
    lock_schedule(session, principal.organization_id)
    task = task_for(session, principal, task_id, payload.version)
    if task.state not in {"DISPATCHED", "IN_PROGRESS"}:
        raise ApiError(
            409,
            "INVALID_TRANSITION",
            "Dispatch the task before recording execution; closed history cannot be overwritten.",
        )
    occurred = aware(payload.occurred_at)
    if occurred > datetime.now(UTC) + timedelta(minutes=15):
        raise ApiError(422, "FUTURE_TIME", "An actual event cannot be in the future.")
    previous = session.scalar(
        select(func.max(TaskEvent.occurred_at)).where(TaskEvent.task_id == task.id)
    )
    if previous and occurred < previous:
        raise ApiError(422, "EVENT_ORDER", "Actual events must follow the recorded event time.")
    leg = (
        session.scalar(
            select(TransportLeg).where(
                TransportLeg.id == payload.leg_id, TransportLeg.task_id == task.id
            )
        )
        if payload.leg_id
        else None
    )
    if payload.leg_id and leg is None:
        raise ApiError(422, "LEG_INVALID", "Choose a cargo leg belonging to this task.")
    if payload.kind == "PICKUP":
        if leg is None or payload.quantity is None:
            raise ApiError(
                422, "QUANTITY_REQUIRED", "Select a cargo leg and actual picked quantity."
            )
        picked = session.scalar(
            select(func.coalesce(func.sum(TaskEvent.quantity), 0)).where(
                TaskEvent.leg_id == leg.id, TaskEvent.kind == "PICKUP"
            )
        )
        if (picked or Decimal(0)) + payload.quantity > leg.expected_quantity:
            raise ApiError(
                409, "QUANTITY_EXCEEDED", "Picked quantity exceeds the expected leg quantity."
            )
        if leg.unit_id is not None:
            load_leg_unit(session, principal, leg, payload.quantity, occurred)
        elif leg.origin_id in storage_sites(session, {leg.origin_id}) and (
            leg.origin_id != pickup_site(session, session.get_one(CargoLine, leg.cargo_line_id))
        ):
            raise ApiError(
                409,
                "UNIT_REQUIRED",
                "This leg leaves a warehouse without a handling unit. Cancel it and plan it "
                "again from the unit, so stock is not counted twice.",
            )
        else:
            # A pickup at the shipper is a pickup of the shipment's stop: the same BOL and
            # cargo photo rule applies as for a stop confirmation or a trip (ADR 0025).
            for shipper_stop in pickup_stops_at(session, leg.shipment_id, leg.origin_id):
                require_pickup_papers(session, shipper_stop)
    elif payload.quantity is not None:
        raise ApiError(422, "QUANTITY_UNEXPECTED", "Only pickup events record picked quantity.")
    if payload.kind == "COMPLETE" and any(
        Decimal(leg["pending_quantity"]) > 0 for leg in detail(session, task)["legs"]
    ):
        raise ApiError(
            409,
            "PARTIAL_PICKUP",
            "Unpicked freight remains. Record the remaining pickup or an explicit failure.",
        )
    if payload.kind == "FAIL" and not payload.notes:
        raise ApiError(
            422, "REASON_REQUIRED", "Explain the failure; picked freight stays recorded."
        )
    session.add(
        TaskEvent(
            organization_id=principal.organization_id,
            task_id=task.id,
            actor_id=principal.user_id,
            **payload.model_dump(exclude={"version", "occurred_at"}),
            occurred_at=occurred,
        )
    )
    if payload.kind == "FAIL":
        release_leg_reservations(session, task, "Local task failed")
    task.state = {"COMPLETE": "COMPLETED", "FAIL": "FAILED"}.get(payload.kind, "IN_PROGRESS")
    task.version += 1
    return finish(session, principal, task, key, fingerprint, payload.kind)


def load_leg_unit(
    session: Session, principal: Principal, leg: TransportLeg, amount: Decimal, occurred: datetime
) -> None:
    """A pickup at our warehouse takes the freight out of its unit, against the reservation."""
    unit = session.scalar(
        select(HandlingUnit).where(HandlingUnit.id == leg.unit_id).with_for_update()
    )
    reservation = (
        session.get(InventoryReservation, leg.reservation_id, with_for_update=True)
        if leg.reservation_id
        else None
    )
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


def release_leg_reservations(session: Session, task: LocalTask, reason: str) -> None:
    from app.trip_plans import release_reservation

    for reservation_id in session.scalars(
        select(TransportLeg.reservation_id).where(
            TransportLeg.task_id == task.id, TransportLeg.reservation_id.is_not(None)
        )
    ):
        release_reservation(session, reservation_id, reason)
