"""Shared local/OTR assignment serialization; legacy trips have unknown intervals."""

import hashlib
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.operation_models import LocalTask
from app.db.trip_models import Trip
from app.errors import ApiError

OPEN_TASKS = ("ASSIGNED", "DISPATCHED", "IN_PROGRESS")
OPEN_TRIPS = ("PLANNED", "DISPATCHED", "IN_PROGRESS")


def lock_schedule(session: Session, organization_id: UUID) -> None:
    key = int.from_bytes(
        hashlib.sha256(f"schedule:{organization_id}".encode()).digest()[:8], signed=True
    )
    session.execute(select(func.pg_advisory_xact_lock(key)))


def check_resources(
    session: Session,
    organization_id: UUID,
    driver_id: UUID | None,
    vehicle_id: UUID | None,
    start: datetime | None = None,
    end: datetime | None = None,
    task_id: UUID | None = None,
    trip_id: UUID | None = None,
) -> None:
    """Call under lock_schedule, before any assignment mutation."""
    if driver_id is None and vehicle_id is None:
        return
    task_matches = []
    trip_matches = []
    if driver_id:
        task_matches.append(LocalTask.driver_id == driver_id)
        trip_matches.append(Trip.driver_id == driver_id)
    if vehicle_id:
        task_matches.append(LocalTask.vehicle_id == vehicle_id)
        trip_matches.append(Trip.vehicle_id == vehicle_id)
    tasks = select(LocalTask.id).where(
        LocalTask.organization_id == organization_id,
        LocalTask.state.in_(OPEN_TASKS),
        or_(*task_matches),
    )
    if task_id:
        tasks = tasks.where(LocalTask.id != task_id)
    if start is not None and end is not None:
        tasks = tasks.where(LocalTask.planned_start < end, LocalTask.planned_end > start)
    trips = select(Trip.id).where(
        Trip.organization_id == organization_id,
        Trip.status.in_(OPEN_TRIPS),
        or_(*trip_matches),
    )
    if trip_id:
        trips = trips.where(Trip.id != trip_id)
    if session.scalar(tasks.limit(1)) or session.scalar(trips.limit(1)):
        raise ApiError(
            409,
            "RESOURCE_BOOKED",
            "Driver or vehicle is assigned to overlapping local work or an open trip. "
            "Release that assignment first.",
        )
