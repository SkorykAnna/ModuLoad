"""Resource statuses, crew assignments and tractor–trailer couplings (ADR 0018, R3).

Current truck ↔ driver on both cards is one projection of crew history; statuses are
independent axes (service, movement, duty, availability). Nothing here creates shipment
pickup/delivery events or HOS facts. PostgreSQL exclusion constraints refuse
overlapping committed intervals for one vehicle or one driver.
"""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import commands
from app.approvals import gate
from app.auth import CurrentUser, Principal, Writer
from app.catalog import FEATURES
from app.db.directory_models import (
    STATUS_AXES,
    CrewAssignment,
    CrewMember,
    DriverAreaPreference,
    EntityTrait,
    ResourceStatusEvent,
    VehicleCoupling,
)
from app.db.operation_models import LocalTask
from app.db.reference_models import AuditEvent, Driver, Party, Vehicle
from app.db.session import Database
from app.errors import ApiError
from app.permissions import can_write
from app.scheduling import lock_schedule

router = APIRouter(prefix="/api/v1", tags=["Resources"])
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]
CANDIDATE_CAP = 2000


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def now() -> datetime:
    return datetime.now(UTC)


def aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ApiError(422, "TIMEZONE_REQUIRED", "Send times with a UTC offset.")
    return value.astimezone(UTC)


def audit(session: Session, principal: Principal, kind: str, entity: UUID, action: str,
          version: int = 1) -> None:  # fmt: skip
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


def need_writer(principal: Principal) -> None:
    if not (can_write(principal.roles, "drivers") and can_write(principal.roles, "vehicles")):
        raise ApiError(403, "ROLE_FORBIDDEN", "Your role cannot change crews or statuses.")


def crew_summary(session: Session, verb: str, vehicle_id: UUID) -> str:
    vehicle = session.get(Vehicle, vehicle_id)
    return f"{verb} on {vehicle.name if vehicle else 'a truck'}"


def assignment_summary(session: Session, verb: str, assignment_id: UUID) -> str:
    assignment = session.get(CrewAssignment, assignment_id)
    return crew_summary(session, verb, assignment.vehicle_id) if assignment else verb


# ------------------------------------------------------------------ projection


def status_at(
    session: Session, column: Any, ids: list[UUID], as_of: datetime
) -> dict[UUID, dict[str, dict[str, Any]]]:
    """Latest event per target and axis at `as_of`; a correction replaces the event it corrects."""
    out: dict[UUID, dict[str, dict[str, Any]]] = defaultdict(dict)
    if not ids:
        return out
    corrected = select(ResourceStatusEvent.corrects_event_id).where(
        ResourceStatusEvent.corrects_event_id.is_not(None)
    )
    rows = session.scalars(
        select(ResourceStatusEvent)
        .where(
            column.in_(ids),
            ResourceStatusEvent.effective_at <= as_of,
            ResourceStatusEvent.id.not_in(corrected),
        )
        .order_by(ResourceStatusEvent.effective_at.desc(), ResourceStatusEvent.recorded_at.desc())
    )
    for event in rows:
        target = getattr(event, column.key)
        if event.axis not in out[target]:
            out[target][event.axis] = {
                "value": event.value,
                "effective_at": event.effective_at.isoformat(),
                "available_from": event.available_from.isoformat()
                if event.available_from
                else None,
                "source": event.source,
                "reason": event.reason,
            }
    return out


def unknown_status(axis: str) -> dict[str, Any]:
    return {"value": "UNKNOWN", "effective_at": None, "available_from": None, "source": None,
            "reason": None}  # fmt: skip


def current_crews(
    session: Session, vehicle_ids: list[UUID] | None, driver_ids: list[UUID] | None, as_of: datetime
) -> list[tuple[CrewAssignment, list[tuple[CrewMember, Driver]]]]:
    """Assignments actually in force at `as_of` (activated, not ended). Planned ones are not."""
    query = select(CrewAssignment).where(
        CrewAssignment.state.in_(("ACTIVE", "ENDED")),
        CrewAssignment.actual_start <= as_of,
        or_(CrewAssignment.actual_end.is_(None), CrewAssignment.actual_end > as_of),
    )
    if vehicle_ids is not None:
        query = query.where(CrewAssignment.vehicle_id.in_(vehicle_ids or [None]))
    if driver_ids is not None:
        query = query.where(
            CrewAssignment.id.in_(
                select(CrewMember.assignment_id).where(
                    CrewMember.driver_id.in_(driver_ids or [None])
                )
            )
        )
    assignments = session.scalars(query).all()
    return attach_members(session, assignments)


def attach_members(
    session: Session, assignments: Any
) -> list[tuple[CrewAssignment, list[tuple[CrewMember, Driver]]]]:
    ids = [a.id for a in assignments]
    members: dict[UUID, list[tuple[CrewMember, Driver]]] = defaultdict(list)
    if ids:
        for member, driver in session.execute(
            select(CrewMember, Driver)
            .join(Driver, Driver.id == CrewMember.driver_id)
            .where(CrewMember.assignment_id.in_(ids))
            .order_by(CrewMember.slot)
        ).all():
            members[member.assignment_id].append((member, driver))
    return [(a, members[a.id]) for a in assignments]


def crew_out(assignment: CrewAssignment, members: list[tuple[CrewMember, Driver]],
             vehicle: Vehicle | None = None) -> dict[str, Any]:  # fmt: skip
    return {
        "id": str(assignment.id),
        "vehicle_id": str(assignment.vehicle_id),
        "vehicle": vehicle.name if vehicle else None,
        "kind": assignment.kind,
        "state": assignment.state,
        "planned_start": iso(assignment.planned_start),
        "planned_end": iso(assignment.planned_end),
        "actual_start": iso(assignment.actual_start),
        "actual_end": iso(assignment.actual_end),
        "reason": assignment.reason,
        "end_reason": assignment.end_reason,
        "replaces_id": str(assignment.replaces_id) if assignment.replaces_id else None,
        "source": assignment.source,
        "version": assignment.version,
        "members": [
            {"driver_id": str(d.id), "name": d.name, "slot": m.slot, "ownership": d.ownership}
            for m, d in members
        ],
        "blockers": crew_blockers(assignment.kind, [m.driver_id for m, _ in members]),
    }


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def crew_blockers(kind: str, driver_ids: list[UUID]) -> list[str]:
    if len(set(driver_ids)) != len(driver_ids):
        return ["The same driver is listed twice."]
    if kind == "SOLO" and len(driver_ids) != 1:
        return ["A solo crew needs exactly one driver."]
    if kind == "TRUE_TEAM" and len(driver_ids) != 2:
        return ["A true team needs exactly two different drivers."]
    return []


def vehicle_state(session: Session, vehicle: Vehicle, as_of: datetime) -> dict[str, Any]:
    statuses = status_at(session, ResourceStatusEvent.vehicle_id, [vehicle.id], as_of)[vehicle.id]
    crews = current_crews(session, [vehicle.id], None, as_of)
    future = attach_members(
        session,
        session.scalars(
            select(CrewAssignment)
            .where(
                CrewAssignment.vehicle_id == vehicle.id,
                or_(
                    CrewAssignment.state == "DRAFT",
                    CrewAssignment.state == "PLANNED",
                    and_(CrewAssignment.state == "ACTIVE", CrewAssignment.actual_start > as_of),
                ),
            )
            .order_by(CrewAssignment.planned_start)
        ).all(),
    )
    history = attach_members(
        session,
        session.scalars(
            select(CrewAssignment)
            .where(CrewAssignment.vehicle_id == vehicle.id)
            .order_by(
                func.coalesce(CrewAssignment.actual_start, CrewAssignment.planned_start)
                .desc()
                .nulls_last(),
                CrewAssignment.created_at.desc(),
            )
            .limit(30)
        ).all(),
    )
    coupling = coupling_at(session, vehicle, as_of)
    return {
        "as_of": as_of.isoformat(),
        "service": statuses.get("SERVICE", unknown_status("SERVICE")),
        "movement": statuses.get("MOVEMENT", unknown_status("MOVEMENT")),
        "crew": crew_out(*crews[0]) if crews else None,
        "assignment": crews[0][0].kind if crews else "UNASSIGNED",
        "future": [crew_out(a, m) for a, m in future],
        "history": [crew_out(a, m) for a, m in history],
        "status_history": status_history(session, ResourceStatusEvent.vehicle_id, vehicle.id),
        "coupling": coupling,
        "cargo_space_from": cargo_space_from(vehicle, coupling),
        "warnings": vehicle_warnings(statuses, crews),
    }


def vehicle_warnings(statuses: dict[str, dict[str, Any]], crews: list[Any]) -> list[str]:
    warnings = []
    service = statuses.get("SERVICE", {}).get("value")
    movement = statuses.get("MOVEMENT", {}).get("value")
    if service in ("MAINTENANCE", "OUT_OF_SERVICE") and movement == "IN_TRANSIT":
        warnings.append("Conflict: maintenance recorded while the vehicle shows in transit.")
    if service in ("MAINTENANCE", "OUT_OF_SERVICE") and crews:
        warnings.append("Crew still assigned while the vehicle is not in service.")
    return warnings


def cargo_space_from(vehicle: Vehicle, coupling: dict[str, Any] | None) -> str:
    if vehicle.category == "TRACTOR":
        return "TRAILER" if coupling else "NONE"
    return "SELF"


def status_history(session: Session, column: Any, target: UUID) -> list[dict[str, Any]]:
    return [
        {
            "id": str(e.id),
            "axis": e.axis,
            "value": e.value,
            "effective_at": e.effective_at.isoformat(),
            "recorded_at": e.recorded_at.isoformat() if e.recorded_at else None,
            "available_from": iso(e.available_from),
            "source": e.source,
            "reason": e.reason,
            "corrects_event_id": str(e.corrects_event_id) if e.corrects_event_id else None,
        }
        for e in session.scalars(
            select(ResourceStatusEvent)
            .where(column == target)
            .order_by(
                ResourceStatusEvent.effective_at.desc(), ResourceStatusEvent.recorded_at.desc()
            )
            .limit(50)
        )
    ]


def driver_state(session: Session, driver: Driver, as_of: datetime) -> dict[str, Any]:
    statuses = status_at(session, ResourceStatusEvent.driver_id, [driver.id], as_of)[driver.id]
    crews = current_crews(session, None, [driver.id], as_of)
    current = None
    if crews:
        assignment, members = crews[0]
        vehicle = session.get(Vehicle, assignment.vehicle_id)
        current = crew_out(assignment, members, vehicle)
        current["slot"] = next(m.slot for m, d in members if d.id == driver.id)
    in_planned = select(CrewMember.assignment_id).where(CrewMember.driver_id == driver.id)
    future = []
    for assignment, members in attach_members(
        session,
        session.scalars(
            select(CrewAssignment)
            .where(
                CrewAssignment.id.in_(in_planned),
                or_(
                    CrewAssignment.state.in_(("DRAFT", "PLANNED")),
                    and_(CrewAssignment.state == "ACTIVE", CrewAssignment.actual_start > as_of),
                ),
            )
            .order_by(CrewAssignment.planned_start)
        ).all(),
    ):
        future.append(crew_out(assignment, members, session.get(Vehicle, assignment.vehicle_id)))
    history = []
    for assignment, members in attach_members(
        session,
        session.scalars(
            select(CrewAssignment)
            .where(CrewAssignment.id.in_(in_planned))
            .order_by(
                func.coalesce(CrewAssignment.actual_start, CrewAssignment.planned_start)
                .desc()
                .nulls_last(),
                CrewAssignment.created_at.desc(),
            )
            .limit(30)
        ).all(),
    ):
        history.append(crew_out(assignment, members, session.get(Vehicle, assignment.vehicle_id)))
    return {
        "as_of": as_of.isoformat(),
        "duty": statuses.get("DUTY", unknown_status("DUTY")),
        "availability": statuses.get("AVAILABILITY", unknown_status("AVAILABILITY")),
        "current": current,
        "future": future,
        "history": history,
        "status_history": status_history(session, ResourceStatusEvent.driver_id, driver.id),
    }


def load(session: Session, principal: Principal, model: Any, record_id: UUID) -> Any:
    record = session.scalar(
        select(model).where(
            model.id == record_id, model.organization_id == principal.organization_id
        )
    )
    if record is None:
        raise ApiError(404, "NOT_FOUND", "This record is not available in your organization.")
    return record


@router.get("/resources/demo-clock")
def demo_clock(principal: CurrentUser, session: Database) -> dict[str, Any]:
    """The synthetic dataset's anchor time, so lists can show "Demo as of …" (plan §13.2)."""
    from app.db.scenario_models import DemoManifest

    row = session.scalar(
        select(DemoManifest).where(
            DemoManifest.organization_id == principal.organization_id, DemoManifest.active
        )
    )
    if row is None:
        return {"dataset": None, "demo_as_of": None, "base_date": None}
    return {
        "dataset": row.dataset,
        "demo_as_of": row.demo_as_of.astimezone(UTC).isoformat(),
        "base_date": row.base_date.isoformat(),
    }


@router.get("/resources/vehicles/{vehicle_id}/state")
def get_vehicle_state(
    vehicle_id: UUID, principal: CurrentUser, session: Database, as_of: datetime | None = None
) -> dict[str, Any]:
    vehicle = load(session, principal, Vehicle, vehicle_id)
    return vehicle_state(session, vehicle, aware(as_of) if as_of else now())


@router.get("/resources/drivers/{driver_id}/state")
def get_driver_state(
    driver_id: UUID, principal: CurrentUser, session: Database, as_of: datetime | None = None
) -> dict[str, Any]:
    driver = load(session, principal, Driver, driver_id)
    return driver_state(session, driver, aware(as_of) if as_of else now())


# -------------------------------------------------------------- status events


class StatusInput(Strict):
    target: str = Field(max_length=80, description="vehicle:<id> or driver:<id>")
    axis: Literal["SERVICE", "MOVEMENT", "DUTY", "AVAILABILITY"]
    value: str = Field(max_length=25)
    effective_at: datetime
    available_from: datetime | None = None
    reason: str | None = Field(default=None, max_length=1000)
    corrects_event_id: UUID | None = None

    @model_validator(mode="after")
    def valid(self) -> "StatusInput":
        if self.value not in STATUS_AXES[self.axis]:
            raise ValueError(f"{self.axis} cannot be {self.value}")
        return self


@router.post("/resources/status-events", status_code=201)
def record_status(
    payload: StatusInput,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, Any]:
    """Manual status with explicit effective time and source; history is kept, never edited."""
    need_writer(principal)
    kind, _, raw = payload.target.partition(":")
    if kind not in ("vehicle", "driver"):
        raise ApiError(422, "INVALID_TARGET", "Statuses belong to a vehicle or a driver.")
    target_id = UUID(raw)
    allowed = ("SERVICE", "MOVEMENT") if kind == "vehicle" else ("DUTY", "AVAILABILITY")
    if payload.axis not in allowed:
        raise ApiError(422, "INVALID_AXIS", f"A {kind} has no {payload.axis.lower()} status.")
    request_hash = commands.fingerprint(
        request.method, request.url.path, payload.model_dump(mode="json")
    )
    stored = commands.begin(session, principal, key, request_hash)
    if stored is not None:
        return dict(stored)
    record = load(session, principal, Vehicle if kind == "vehicle" else Driver, target_id)
    effective = aware(payload.effective_at)
    if effective > now() + timedelta(minutes=15):
        raise ApiError(422, "FUTURE_TIME", "A status takes effect now or in the past.")
    if payload.corrects_event_id is not None:
        corrected = session.scalar(
            select(ResourceStatusEvent).where(
                ResourceStatusEvent.id == payload.corrects_event_id,
                ResourceStatusEvent.organization_id == principal.organization_id,
                getattr(ResourceStatusEvent, f"{kind}_id") == record.id,
                ResourceStatusEvent.axis == payload.axis,
            )
        )
        if corrected is None:
            raise ApiError(422, "INVALID_CORRECTION", "Correct an event of the same status.")
    event = ResourceStatusEvent(
        organization_id=principal.organization_id,
        axis=payload.axis,
        value=payload.value,
        effective_at=effective,
        available_from=aware(payload.available_from) if payload.available_from else None,
        reason=payload.reason,
        corrects_event_id=payload.corrects_event_id,
        recorded_by=principal.user_id,
        **{f"{kind}_id": record.id},
    )
    session.add(event)
    session.flush()
    audit(session, principal, f"{kind}_status", record.id, f"{payload.axis}_SET")
    state = (
        vehicle_state(session, record, now())
        if kind == "vehicle"
        else driver_state(session, record, now())
    )
    commands.remember(session, principal, key, request_hash, state)
    session.commit()
    return state


# ---------------------------------------------------------- crew assignments


class MemberInput(Strict):
    driver_id: UUID
    slot: Literal["PRIMARY", "SECONDARY"] = "PRIMARY"


class CrewInput(Strict):
    vehicle_id: UUID
    kind: Literal["SOLO", "TRUE_TEAM"]
    members: list[MemberInput] = Field(default=[], max_length=2)
    state: Literal["DRAFT", "PLANNED", "ACTIVE"] = "PLANNED"
    planned_start: datetime | None = None
    planned_end: datetime | None = None
    effective_at: datetime | None = None
    reason: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def shape(self) -> "CrewInput":
        if self.state == "PLANNED" and self.planned_start is None:
            raise ValueError("A planned assignment needs its start")
        if len({m.slot for m in self.members}) != len(self.members):
            raise ValueError("Use the primary and secondary slot once each")
        return self


class Versioned(Strict):
    version: int = Field(ge=1)


class ActivateInput(Versioned):
    effective_at: datetime | None = None


class EndInput(Versioned):
    effective_at: datetime | None = None
    reason: str | None = Field(default=None, max_length=1000)


class ReassignInput(Versioned):
    kind: Literal["SOLO", "TRUE_TEAM"]
    members: list[MemberInput] = Field(min_length=1, max_length=2)
    effective_at: datetime | None = None
    reason: str = Field(min_length=1, max_length=1000)


def period(start: datetime | None, end: datetime | None) -> Range[datetime] | None:
    return Range(start, end, bounds="[)") if start is not None else None


def sync_members(session: Session, assignment: CrewAssignment) -> None:
    for member in session.scalars(
        select(CrewMember).where(CrewMember.assignment_id == assignment.id)
    ):
        member.state = assignment.state
        member.period = assignment.period


def validate_crew(
    session: Session,
    principal: Principal,
    vehicle: Vehicle,
    kind: str,
    members: list[MemberInput],
    at: datetime,
    activating: bool,
) -> list[Driver]:
    blockers = crew_blockers(kind, [m.driver_id for m in members])
    if blockers:
        raise ApiError(422, "CREW_INCOMPLETE", blockers[0])
    if kind == "TRUE_TEAM" and {m.slot for m in members} != {"PRIMARY", "SECONDARY"}:
        raise ApiError(422, "CREW_INCOMPLETE", "A team has one primary and one secondary slot.")
    if not vehicle.active:
        raise ApiError(409, "VEHICLE_ARCHIVED", "This vehicle is archived.")
    if vehicle.category == "TRAILER":
        raise ApiError(422, "NO_CREW_ON_TRAILER", "Crew the tractor; a trailer has no driver.")
    drivers = [load(session, principal, Driver, m.driver_id) for m in members]
    for driver in drivers:
        if not driver.active:
            raise ApiError(409, "DRIVER_ARCHIVED", f"{driver.name} is archived.")
        same_owner = driver.ownership == vehicle.ownership and (
            vehicle.ownership == "COMPANY" or driver.carrier_party_id == vehicle.carrier_party_id
        )
        if not same_owner:
            # How cross-owner crews may be agreed is OPEN (plan §7.3 item 11).
            raise ApiError(
                409,
                "CROSS_OWNER_CREW",
                f"{driver.name} and {vehicle.name} belong to different operators.",
            )
    if activating:
        service = status_at(session, ResourceStatusEvent.vehicle_id, [vehicle.id], at)[vehicle.id]
        if service.get("SERVICE", {}).get("value") in ("MAINTENANCE", "OUT_OF_SERVICE"):
            raise ApiError(
                409, "VEHICLE_NOT_IN_SERVICE", f"{vehicle.name} is in maintenance / out of service."
            )
        availability = status_at(
            session, ResourceStatusEvent.driver_id, [d.id for d in drivers], at
        )
        for driver in drivers:
            if availability[driver.id].get("AVAILABILITY", {}).get("value") == "UNAVAILABLE":
                raise ApiError(409, "DRIVER_UNAVAILABLE", f"{driver.name} is unavailable.")
    return drivers


def flush_or_conflict(session: Session) -> None:
    try:
        session.flush()
    except IntegrityError as error:
        session.rollback()
        code = getattr(getattr(error, "orig", None), "sqlstate", None)
        if code == "23P01":
            raise ApiError(
                409,
                "CREW_CONFLICT",
                "A vehicle or driver is already committed for an overlapping time. "
                "End or set the planned end of the other assignment first.",
            ) from None
        raise


def locked_assignment(
    session: Session, principal: Principal, assignment_id: UUID
) -> CrewAssignment:
    assignment = session.scalar(
        select(CrewAssignment)
        .where(
            CrewAssignment.id == assignment_id,
            CrewAssignment.organization_id == principal.organization_id,
        )
        .with_for_update()
    )
    if assignment is None:
        raise ApiError(404, "NOT_FOUND", "This assignment is not available.")
    return assignment


def finish(
    session: Session, principal: Principal, assignment: CrewAssignment, action: str,
    key: str | None = None, request_hash: str | None = None,
) -> dict[str, Any]:  # fmt: skip
    audit(session, principal, "crew_assignment", assignment.id, action, assignment.version)
    vehicle = session.get(Vehicle, assignment.vehicle_id)
    result = crew_out(*attach_members(session, [assignment])[0], vehicle)
    if key and request_hash:
        commands.remember(session, principal, key, request_hash, result)
    session.commit()
    return result


@router.post("/resources/crew-assignments", status_code=201)
def create_crew(
    payload: CrewInput, request: Request, principal: Writer, session: Database, key: IdempotencyKey
) -> dict[str, Any]:
    need_writer(principal)
    gate(
        session,
        principal,
        request,
        payload,
        area="crews",
        entity_type="crew",
        entity_id=None,
        summary=crew_summary(session, "Seat a new crew", payload.vehicle_id),
    )
    request_hash = commands.fingerprint(
        request.method, request.url.path, payload.model_dump(mode="json")
    )
    stored = commands.begin(session, principal, key, request_hash)
    if stored is not None:
        return dict(stored)
    vehicle = load(session, principal, Vehicle, payload.vehicle_id)
    planned_start = aware(payload.planned_start) if payload.planned_start else None
    planned_end = aware(payload.planned_end) if payload.planned_end else None
    effective = aware(payload.effective_at) if payload.effective_at else now()
    if payload.state != "DRAFT":
        validate_crew(
            session, principal, vehicle, payload.kind, payload.members,
            effective if payload.state == "ACTIVE" else (planned_start or effective),
            activating=payload.state == "ACTIVE",
        )  # fmt: skip
    else:
        for member in payload.members:
            load(session, principal, Driver, member.driver_id)
    if planned_end and planned_start and planned_end <= planned_start:
        raise ApiError(422, "INVALID_INTERVAL", "The planned end must be after the start.")
    assignment = CrewAssignment(
        organization_id=principal.organization_id,
        vehicle_id=vehicle.id,
        kind=payload.kind,
        state=payload.state,
        planned_start=planned_start,
        planned_end=planned_end,
        actual_start=effective if payload.state == "ACTIVE" else None,
        reason=payload.reason,
        created_by=principal.user_id,
    )
    if payload.state == "PLANNED":
        assignment.period = period(planned_start, planned_end)
    elif payload.state == "ACTIVE":
        assignment.period = period(effective, planned_end)
    session.add(assignment)
    flush_or_conflict(session)
    for member in payload.members:
        session.add(
            CrewMember(
                organization_id=principal.organization_id,
                assignment_id=assignment.id,
                driver_id=member.driver_id,
                slot=member.slot,
                state=assignment.state,
                period=assignment.period,
            )
        )
    flush_or_conflict(session)
    return finish(session, principal, assignment, f"CREATE_{payload.state}", key, request_hash)


@router.post("/resources/crew-assignments/{assignment_id}/activate")
def activate_crew(
    assignment_id: UUID,
    payload: ActivateInput,
    request: Request,
    principal: Writer,
    session: Database,
) -> dict[str, Any]:
    """A separate manual step with its own effective time; not a pickup or dispatch."""
    need_writer(principal)
    gate(
        session,
        principal,
        request,
        payload,
        area="crews",
        entity_type="crew",
        entity_id=assignment_id,
        summary=assignment_summary(session, "Activate a crew", assignment_id),
    )
    assignment = locked_assignment(session, principal, assignment_id)
    if assignment.version != payload.version:
        raise ApiError(409, "STALE_VERSION", "This assignment changed. Reload it.")
    if assignment.state not in ("DRAFT", "PLANNED"):
        raise ApiError(
            409, "INVALID_TRANSITION", "Only a draft or planned assignment is activated."
        )
    effective = aware(payload.effective_at) if payload.effective_at else now()
    vehicle = load(session, principal, Vehicle, assignment.vehicle_id)
    members = [
        MemberInput(driver_id=m.driver_id, slot=m.slot)
        for m in session.scalars(
            select(CrewMember).where(CrewMember.assignment_id == assignment.id)
        )
    ]
    validate_crew(session, principal, vehicle, assignment.kind, members, effective, activating=True)
    assignment.state = "ACTIVE"
    assignment.actual_start = effective
    assignment.period = period(effective, assignment.planned_end)
    assignment.version += 1
    sync_members(session, assignment)
    flush_or_conflict(session)
    return finish(session, principal, assignment, "ACTIVATE")


@router.post("/resources/crew-assignments/{assignment_id}/end")
def end_crew(
    assignment_id: UUID, payload: EndInput, request: Request, principal: Writer, session: Database
) -> dict[str, Any]:
    """Frees the truck and driver(s); history stays, cargo custody is untouched."""
    need_writer(principal)
    gate(
        session,
        principal,
        request,
        payload,
        area="crews",
        entity_type="crew",
        entity_id=assignment_id,
        summary=assignment_summary(session, "End a crew", assignment_id),
    )
    assignment = locked_assignment(session, principal, assignment_id)
    if assignment.version != payload.version:
        raise ApiError(409, "STALE_VERSION", "This assignment changed. Reload it.")
    if assignment.state != "ACTIVE":
        raise ApiError(409, "INVALID_TRANSITION", "Only an active assignment can end.")
    effective = aware(payload.effective_at) if payload.effective_at else now()
    if assignment.actual_start is None or effective <= assignment.actual_start:
        raise ApiError(422, "INVALID_INTERVAL", "The end must be after the start.")
    assignment.state = "ENDED"
    assignment.actual_end = effective
    assignment.end_reason = payload.reason
    assignment.period = period(assignment.actual_start, effective)
    assignment.version += 1
    sync_members(session, assignment)
    flush_or_conflict(session)
    return finish(session, principal, assignment, "END")


@router.post("/resources/crew-assignments/{assignment_id}/cancel")
def cancel_crew(
    assignment_id: UUID, payload: EndInput, request: Request, principal: Writer, session: Database
) -> dict[str, Any]:
    need_writer(principal)
    gate(
        session,
        principal,
        request,
        payload,
        area="crews",
        entity_type="crew",
        entity_id=assignment_id,
        summary=assignment_summary(session, "Cancel a planned crew", assignment_id),
    )
    assignment = locked_assignment(session, principal, assignment_id)
    if assignment.version != payload.version:
        raise ApiError(409, "STALE_VERSION", "This assignment changed. Reload it.")
    if assignment.state not in ("DRAFT", "PLANNED"):
        raise ApiError(409, "INVALID_TRANSITION", "End an active assignment instead.")
    assignment.state = "CANCELLED"
    assignment.end_reason = payload.reason
    assignment.version += 1
    sync_members(session, assignment)
    flush_or_conflict(session)
    return finish(session, principal, assignment, "CANCEL")


@router.post("/resources/crew-assignments/{assignment_id}/reassign", status_code=201)
def reassign_crew(
    assignment_id: UUID,
    payload: ReassignInput,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, Any]:
    """Atomically end the current crew and start the new one on the same vehicle."""
    need_writer(principal)
    gate(
        session,
        principal,
        request,
        payload,
        area="crews",
        entity_type="crew",
        entity_id=assignment_id,
        summary=assignment_summary(session, "Move a driver / change the crew", assignment_id),
    )
    request_hash = commands.fingerprint(
        request.method, request.url.path, payload.model_dump(mode="json")
    )
    stored = commands.begin(session, principal, key, request_hash)
    if stored is not None:
        return dict(stored)
    old = locked_assignment(session, principal, assignment_id)
    if old.version != payload.version:
        raise ApiError(409, "STALE_VERSION", "This assignment changed. Reload it.")
    if old.state != "ACTIVE":
        raise ApiError(409, "INVALID_TRANSITION", "Only an active assignment is reassigned.")
    effective = aware(payload.effective_at) if payload.effective_at else now()
    if old.actual_start is None or effective <= old.actual_start:
        raise ApiError(422, "INVALID_INTERVAL", "The change must be after the current start.")
    vehicle = load(session, principal, Vehicle, old.vehicle_id)
    old.state = "ENDED"
    old.actual_end = effective
    old.end_reason = payload.reason
    old.period = period(old.actual_start, effective)
    old.version += 1
    sync_members(session, old)
    flush_or_conflict(session)
    validate_crew(session, principal, vehicle, payload.kind, payload.members, effective, True)
    new = CrewAssignment(
        organization_id=principal.organization_id,
        vehicle_id=vehicle.id,
        kind=payload.kind,
        state="ACTIVE",
        planned_end=old.planned_end,
        actual_start=effective,
        period=period(effective, old.planned_end),
        reason=payload.reason,
        replaces_id=old.id,
        created_by=principal.user_id,
    )
    session.add(new)
    flush_or_conflict(session)
    for member in payload.members:
        session.add(
            CrewMember(
                organization_id=principal.organization_id,
                assignment_id=new.id,
                driver_id=member.driver_id,
                slot=member.slot,
                state="ACTIVE",
                period=new.period,
            )
        )
    flush_or_conflict(session)
    audit(session, principal, "crew_assignment", old.id, "END_REASSIGN", old.version)
    return finish(session, principal, new, "REASSIGN", key, request_hash)


def has_commitments(session: Session, kind: str, record_id: UUID) -> bool:
    """Archiving an assigned truck or driver must not silently break its crew."""
    if kind in {"vehicles", "drivers"}:
        column = LocalTask.vehicle_id if kind == "vehicles" else LocalTask.driver_id
        if session.scalar(
            select(LocalTask.id)
            .where(
                column == record_id, LocalTask.state.in_(("ASSIGNED", "DISPATCHED", "IN_PROGRESS"))
            )
            .limit(1)
        ):
            return True
    if kind == "vehicles":
        return bool(
            session.scalar(
                select(CrewAssignment.id).where(
                    CrewAssignment.vehicle_id == record_id,
                    CrewAssignment.state.in_(("PLANNED", "ACTIVE")),
                )
            )
        )
    if kind == "drivers":
        return bool(
            session.scalar(
                select(CrewMember.id).where(
                    CrewMember.driver_id == record_id, CrewMember.state.in_(("PLANNED", "ACTIVE"))
                )
            )
        )
    return False


# ------------------------------------------------------------------ couplings


class CouplingInput(Strict):
    tractor_id: UUID
    trailer_id: UUID
    effective_at: datetime | None = None
    reason: str | None = Field(default=None, max_length=1000)


def coupling_at(session: Session, vehicle: Vehicle, as_of: datetime) -> dict[str, Any] | None:
    item = session.scalar(
        select(VehicleCoupling).where(
            or_(VehicleCoupling.tractor_id == vehicle.id, VehicleCoupling.trailer_id == vehicle.id),
            VehicleCoupling.actual_start <= as_of,
            or_(VehicleCoupling.actual_end.is_(None), VehicleCoupling.actual_end > as_of),
        )
    )
    if item is None:
        return None
    tractor = session.get(Vehicle, item.tractor_id)
    trailer = session.get(Vehicle, item.trailer_id)
    return {
        "id": str(item.id),
        "tractor_id": str(item.tractor_id),
        "tractor": tractor.name if tractor else None,
        "trailer_id": str(item.trailer_id),
        "trailer": trailer.name if trailer else None,
        "actual_start": item.actual_start.isoformat(),
        "version": item.version,
    }


@router.post("/resources/couplings", status_code=201)
def couple(payload: CouplingInput, principal: Writer, session: Database) -> dict[str, Any]:
    need_writer(principal)
    lock_schedule(session, principal.organization_id)  # a dispatch reads couplings (ADR 0025)
    tractor = load(session, principal, Vehicle, payload.tractor_id)
    trailer = load(session, principal, Vehicle, payload.trailer_id)
    if tractor.category != "TRACTOR" or trailer.category != "TRAILER":
        raise ApiError(422, "INVALID_COUPLING", "Couple a tractor with a trailer.")
    effective = aware(payload.effective_at) if payload.effective_at else now()
    item = VehicleCoupling(
        organization_id=principal.organization_id,
        tractor_id=tractor.id,
        trailer_id=trailer.id,
        state="ACTIVE",
        actual_start=effective,
        period=Range(effective, None, bounds="[)"),
        reason=payload.reason,
        created_by=principal.user_id,
    )
    session.add(item)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise ApiError(409, "COUPLING_CONFLICT", "One of these units is already coupled.") from None
    audit(session, principal, "vehicle_coupling", item.id, "COUPLE")
    result = coupling_at(session, tractor, effective)
    session.commit()
    return result or {}


@router.post("/resources/couplings/{coupling_id}/end")
def uncouple(
    coupling_id: UUID, payload: EndInput, principal: Writer, session: Database
) -> dict[str, Any]:
    need_writer(principal)
    lock_schedule(session, principal.organization_id)  # a dispatch reads couplings (ADR 0025)
    item = session.scalar(
        select(VehicleCoupling)
        .where(
            VehicleCoupling.id == coupling_id,
            VehicleCoupling.organization_id == principal.organization_id,
        )
        .with_for_update()
    )
    if item is None:
        raise ApiError(404, "NOT_FOUND", "This coupling is not available.")
    if item.version != payload.version or item.state != "ACTIVE":
        raise ApiError(409, "STALE_VERSION", "This coupling changed. Reload it.")
    effective = aware(payload.effective_at) if payload.effective_at else now()
    if effective <= item.actual_start:
        raise ApiError(422, "INVALID_INTERVAL", "The end must be after the start.")
    item.state = "ENDED"
    item.actual_end = effective
    item.period = Range(item.actual_start, effective, bounds="[)")
    item.version += 1
    session.flush()
    audit(session, principal, "vehicle_coupling", item.id, "UNCOUPLE", item.version)
    session.commit()
    return {"id": str(item.id), "state": item.state}


# ------------------------------------------------------------ fleet directories


def paginate(items: list[dict[str, Any]], offset: int, limit: int) -> dict[str, Any]:
    return {"items": items[offset : offset + limit], "total": len(items), "offset": offset,
            "limit": limit}  # fmt: skip


FEATURE_LABELS = {feature["code"]: feature["label"] for feature in FEATURES}


@router.get("/directory/trucks")
def directory_trucks(
    principal: CurrentUser,
    session: Database,
    ownership: Literal["COMPANY", "CONTRACTED", "ALL"] = "COMPANY",
    carrier_id: UUID | None = None,
    q: str = Query(default="", max_length=200),
    service: Literal["AVAILABLE", "MAINTENANCE", "OUT_OF_SERVICE", "UNKNOWN"] | None = None,
    movement: Literal["PARKED", "IN_TRANSIT", "AT_STOP", "UNKNOWN"] | None = None,
    crew: Literal["UNASSIGNED", "SOLO", "TRUE_TEAM"] | None = None,
    feature: str | None = Query(default=None, max_length=40),
    category: str | None = Query(default=None, max_length=30),
    include_inactive: bool = False,
    as_of: datetime | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=100),
) -> dict[str, Any]:
    at = aware(as_of) if as_of else now()
    query = select(Vehicle).where(Vehicle.organization_id == principal.organization_id)
    if ownership != "ALL":
        query = query.where(Vehicle.ownership == ownership)
    if carrier_id:
        query = query.where(Vehicle.carrier_party_id == carrier_id)
    if category:
        query = query.where(Vehicle.category == category)
    if not include_inactive:
        query = query.where(Vehicle.active.is_(True))
    if q.strip():
        query = query.where(Vehicle.name.icontains(q.strip(), autoescape=True))
    if feature:
        query = query.where(
            select(EntityTrait.id)
            .where(
                EntityTrait.vehicle_id == Vehicle.id,
                EntityTrait.code == feature,
                or_(EntityTrait.presence == "YES", EntityTrait.choice.is_not(None)),
            )
            .exists()
        )
    vehicles = session.scalars(query.order_by(Vehicle.name, Vehicle.id).limit(CANDIDATE_CAP)).all()
    ids = [v.id for v in vehicles]
    statuses = status_at(session, ResourceStatusEvent.vehicle_id, ids, at)
    crews = {a.vehicle_id: (a, m) for a, m in current_crews(session, ids, None, at)}
    features: dict[UUID, list[dict[str, Any]]] = defaultdict(list)
    if ids:
        for trait in session.scalars(select(EntityTrait).where(EntityTrait.vehicle_id.in_(ids))):
            if trait.vehicle_id and (
                trait.presence == "YES" or trait.choice not in (None, "UNKNOWN")
            ):
                features[trait.vehicle_id].append(
                    {
                        "code": trait.code,
                        "label": FEATURE_LABELS.get(trait.code, trait.code),
                        "quantity": trait.quantity,
                        "choice": trait.choice,
                    }
                )
    carriers = carrier_names(session, {v.carrier_party_id for v in vehicles if v.carrier_party_id})
    items = []
    for v in vehicles:
        s = statuses.get(v.id, {})
        service_value = s.get("SERVICE", {}).get("value", "UNKNOWN")
        movement_value = s.get("MOVEMENT", {}).get("value", "UNKNOWN")
        assignment = crews.get(v.id)
        crew_kind = assignment[0].kind if assignment else "UNASSIGNED"
        if service and service_value != service:
            continue
        if movement and movement_value != movement:
            continue
        if crew and crew_kind != crew:
            continue
        items.append(
            {
                "id": str(v.id),
                "name": v.name,
                "category": v.category,
                "ownership": v.ownership,
                "carrier": carriers.get(v.carrier_party_id) if v.carrier_party_id else None,
                "active": v.active,
                "cargo_length_in": num(v.internal_length_in),
                "cargo_width_in": num(v.internal_width_in),
                "cargo_height_in": num(v.internal_height_in),
                "payload_lb": num(v.payload_lb),
                "measurement_status": v.measurement_status,
                "service": service_value,
                "movement": movement_value,
                "crew": crew_kind,
                "drivers": [d.name for _, d in assignment[1]] if assignment else [],
                "features": features.get(v.id, []),
            }
        )
    return {**paginate(items, offset, limit), "as_of": at.isoformat()}


@router.get("/directory/drivers")
def directory_drivers(
    principal: CurrentUser,
    session: Database,
    ownership: Literal["COMPANY", "CONTRACTED", "ALL"] = "COMPANY",
    carrier_id: UUID | None = None,
    q: str = Query(default="", max_length=200),
    duty: Literal["RESTING", "IDLE", "DRIVING", "ON_DUTY_NOT_DRIVING", "UNKNOWN"] | None = None,
    availability: Literal["AVAILABLE", "UNAVAILABLE", "UNKNOWN"] | None = None,
    assigned: Literal["yes", "no"] | None = None,
    include_inactive: bool = False,
    as_of: datetime | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=100),
) -> dict[str, Any]:
    at = aware(as_of) if as_of else now()
    query = select(Driver).where(Driver.organization_id == principal.organization_id)
    if ownership != "ALL":
        query = query.where(Driver.ownership == ownership)
    if carrier_id:
        query = query.where(Driver.carrier_party_id == carrier_id)
    if not include_inactive:
        query = query.where(Driver.active.is_(True))
    if q.strip():
        query = query.where(Driver.name.icontains(q.strip(), autoescape=True))
    drivers = session.scalars(query.order_by(Driver.name, Driver.id).limit(CANDIDATE_CAP)).all()
    ids = [d.id for d in drivers]
    statuses = status_at(session, ResourceStatusEvent.driver_id, ids, at)
    by_driver: dict[UUID, tuple[CrewAssignment, str, Vehicle | None]] = {}
    for assignment, members in current_crews(session, None, ids, at):
        vehicle = session.get(Vehicle, assignment.vehicle_id)
        for member, driver in members:
            by_driver[driver.id] = (assignment, member.slot, vehicle)
    scope: dict[UUID, dict[str, Any]] = {}
    avoided: dict[UUID, list[str]] = defaultdict(list)
    if ids:
        for trait in session.scalars(
            select(EntityTrait).where(
                EntityTrait.driver_id.in_(ids), EntityTrait.code == "OPERATING_SCOPE"
            )
        ):
            if trait.driver_id:
                scope[trait.driver_id] = {"choice": trait.choice, "strength": trait.strength}
        for area in session.scalars(
            select(DriverAreaPreference).where(
                DriverAreaPreference.driver_id.in_(ids), DriverAreaPreference.mode == "AVOID"
            )
        ):
            avoided[area.driver_id].append(
                f"{area.city}, {area.state}" if area.city else area.state
            )
    carriers = carrier_names(session, {d.carrier_party_id for d in drivers if d.carrier_party_id})
    items = []
    for d in drivers:
        s = statuses.get(d.id, {})
        duty_value = s.get("DUTY", {}).get("value", "UNKNOWN")
        availability_value = s.get("AVAILABILITY", {}).get("value", "UNKNOWN")
        current = by_driver.get(d.id)
        if duty and duty_value != duty:
            continue
        if availability and availability_value != availability:
            continue
        if assigned == "yes" and not current:
            continue
        if assigned == "no" and current:
            continue
        items.append(
            {
                "id": str(d.id),
                "name": d.name,
                "ownership": d.ownership,
                "carrier": carriers.get(d.carrier_party_id) if d.carrier_party_id else None,
                "active": d.active,
                "duty": duty_value,
                "availability": availability_value,
                "available_from": s.get("AVAILABILITY", {}).get("available_from")
                or s.get("DUTY", {}).get("available_from"),
                "vehicle": current[2].name if current and current[2] else None,
                "vehicle_id": str(current[2].id) if current and current[2] else None,
                "crew": current[0].kind if current else "UNASSIGNED",
                "slot": current[1] if current else None,
                "operating_scope": scope.get(d.id),
                "avoids": avoided.get(d.id, []),
            }
        )
    return {**paginate(items, offset, limit), "as_of": at.isoformat()}


def carrier_names(session: Session, ids: set[UUID]) -> dict[UUID, str]:
    if not ids:
        return {}
    return dict(
        session.execute(select(Party.id, Party.name).where(Party.id.in_(ids))).tuples().all()
    )


def num(value: Any) -> str | None:
    return None if value is None else format(value.normalize(), "f")
