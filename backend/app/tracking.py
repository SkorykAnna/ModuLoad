"""Shipment map and tracking API (Phase 2b). Simulated providers only (ADR 0009)."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import CurrentUser, Principal, Writer
from app.db.reference_models import AuditEvent, Location, Vehicle
from app.db.session import Database
from app.db.shipment_models import Shipment, ShipmentStop
from app.db.tracking_models import TrackingEvent, TrackingSession
from app.errors import ApiError
from app.geocoding import is_mappable
from app.permissions import can_write
from app.tracking_providers import PROVIDERS, STEPS_PER_LEG, Point, simulate_step

router = APIRouter(prefix="/api/v1/shipments/{shipment_id}/tracking", tags=["Tracking"])


class StartInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Literal["MACROPOINT_SIM", "TRUCKER_TOOLS_SIM", "ELD_SIM"]
    vehicle_id: UUID | None = None


def shipment_for(session: Session, principal: Principal, shipment_id: UUID) -> Shipment:
    shipment = session.scalar(
        select(Shipment).where(
            Shipment.id == shipment_id, Shipment.organization_id == principal.organization_id
        )
    )
    if shipment is None:
        raise ApiError(404, "NOT_FOUND", "This shipment is not available in your organization.")
    return shipment


def route_for(session: Session, shipment: Shipment) -> list[dict[str, Any]]:
    rows = session.execute(
        select(ShipmentStop, Location)
        .outerjoin(Location, Location.id == ShipmentStop.location_id)
        .where(ShipmentStop.shipment_id == shipment.id)
        .order_by(ShipmentStop.sequence)
    ).all()
    return [
        {
            "stop_id": str(stop.id),
            "sequence": stop.sequence,
            "stop_type": stop.stop_type,
            "name": location.name if location else stop.unresolved_location,
            "latitude": str(location.latitude) if is_mappable(location) and location else None,
            "longitude": str(location.longitude) if is_mappable(location) and location else None,
        }
        for stop, location in rows
    ]


def overview(session: Session, shipment: Shipment) -> dict[str, Any]:
    sessions = session.scalars(
        select(TrackingSession)
        .where(TrackingSession.shipment_id == shipment.id)
        .order_by(TrackingSession.started_at.desc())
    ).all()
    events = session.scalars(
        select(TrackingEvent)
        .where(TrackingEvent.shipment_id == shipment.id)
        .order_by(TrackingEvent.occurred_at, TrackingEvent.external_id)
    ).all()
    route = route_for(session, shipment)
    return {
        "route": route,
        "route_mappable": len(route) >= 2 and all(stop["latitude"] for stop in route),
        "providers": [
            {"code": code, "label": provider.label} for code, provider in PROVIDERS.items()
        ],
        "sessions": [
            {
                "id": str(item.id),
                "provider": item.provider,
                "label": PROVIDERS[item.provider].label,
                "status": item.status,
                "external_id": item.external_id,
                "vehicle_id": str(item.vehicle_id) if item.vehicle_id else None,
                "simulated": item.simulated,
                "progress": item.progress,
                "steps_total": max(0, len(item.route if item.route is not None else route) - 1)
                * STEPS_PER_LEG,
                "started_at": item.started_at.isoformat(),
                "stopped_at": item.stopped_at.isoformat() if item.stopped_at else None,
            }
            for item in sessions
        ],
        "events": [
            {
                "id": str(event.id),
                "session_id": str(event.session_id),
                "event_type": event.event_type,
                "occurred_at": event.occurred_at.isoformat(),
                "latitude": str(event.latitude),
                "longitude": str(event.longitude),
                "stop_id": str(event.stop_id) if event.stop_id else None,
                "eta_utc": event.eta_utc.isoformat() if event.eta_utc else None,
                "external_id": event.external_id,
            }
            for event in events
        ],
    }


def require_writer(principal: Principal) -> None:
    if not can_write(principal.roles, "shipments"):
        raise ApiError(403, "ROLE_FORBIDDEN", "Your role cannot change tracking.")


def audit(session: Session, principal: Principal, session_id: UUID, action: str) -> None:
    session.add(
        AuditEvent(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            entity_type="tracking_session",
            entity_id=session_id,
            action=action,
            entity_version=1,
        )
    )


def active_session(
    session: Session, principal: Principal, shipment: Shipment, session_id: UUID
) -> TrackingSession:
    item = session.scalar(
        select(TrackingSession)
        .where(
            TrackingSession.id == session_id,
            TrackingSession.shipment_id == shipment.id,
            TrackingSession.organization_id == principal.organization_id,
        )
        .with_for_update()
    )
    if item is None:
        raise ApiError(404, "NOT_FOUND", "This tracking session is not available.")
    if item.status != "ACTIVE":
        raise ApiError(409, "TRACKING_STOPPED", "This tracking session has already stopped.")
    return item


@router.get("")
def get_tracking(shipment_id: UUID, principal: CurrentUser, session: Database) -> dict[str, Any]:
    return overview(session, shipment_for(session, principal, shipment_id))


@router.post("", status_code=201)
def start_tracking(
    shipment_id: UUID, payload: StartInput, principal: Writer, session: Database
) -> dict[str, Any]:
    require_writer(principal)
    shipment = shipment_for(session, principal, shipment_id)
    if shipment.status not in {"BOOKED", "ACTIVE"}:
        raise ApiError(409, "NOT_TRACKABLE", "Start tracking on a booked or active shipment.")
    route = route_for(session, shipment)
    if len(route) < 2 or not all(stop["latitude"] for stop in route):
        raise ApiError(
            422, "ROUTE_NOT_MAPPABLE", "Every stop needs a location with coordinates first."
        )
    if payload.vehicle_id is not None and (
        session.scalar(
            select(Vehicle.id).where(
                Vehicle.id == payload.vehicle_id,
                Vehicle.organization_id == principal.organization_id,
            )
        )
        is None
    ):
        raise ApiError(422, "INVALID_VEHICLE", "Choose a vehicle from your organization.")
    if session.scalar(
        select(TrackingSession.id).where(
            TrackingSession.shipment_id == shipment.id, TrackingSession.status == "ACTIVE"
        )
    ):
        raise ApiError(409, "TRACKING_ACTIVE", "Stop the current tracking session first.")
    item = TrackingSession(
        organization_id=principal.organization_id,
        shipment_id=shipment.id,
        route=[
            {
                "stop_id": stop["stop_id"],
                "latitude": stop["latitude"],
                "longitude": stop["longitude"],
            }
            for stop in route
        ],
        provider=payload.provider,
        external_id=f"{shipment.internal_ref}-{uuid4().hex[:8]}",
        vehicle_id=payload.vehicle_id,
        started_by=principal.user_id,
    )
    session.add(item)
    session.flush()
    audit(session, principal, item.id, "START")
    session.commit()
    return overview(session, shipment)


class AdvanceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_progress: int = Field(
        ge=0, description="The progress the client saw; makes retries safe"
    )


def frozen_route(session: Session, shipment: Shipment, item: TrackingSession) -> list[Point]:
    stops = item.route if item.route is not None else route_for(session, shipment)
    return [
        Point(UUID(stop["stop_id"]), Decimal(stop["latitude"]), Decimal(stop["longitude"]))
        for stop in stops
        if stop["latitude"]
    ]


@router.post("/{session_id}/advance")
def advance_tracking(
    shipment_id: UUID,
    session_id: UUID,
    payload: AdvanceInput,
    principal: Writer,
    session: Database,
) -> dict[str, Any]:
    """Simulator only: deliver the provider's next feed update, as a webhook would.

    A retried request (same expected_progress after the step was applied) returns the
    current state instead of advancing again.
    """
    require_writer(principal)
    shipment = shipment_for(session, principal, shipment_id)
    item = active_session(session, principal, shipment, session_id)
    if item.progress > payload.expected_progress:
        return overview(session, shipment)
    if item.progress < payload.expected_progress:
        raise ApiError(409, "STALE_PROGRESS", "Reload tracking: this session is behind your view.")
    route = frozen_route(session, shipment, item)
    total = (len(route) - 1) * STEPS_PER_LEG
    if item.progress > total:
        raise ApiError(
            409, "TRACKING_COMPLETE", "The simulated trip already reached the last stop."
        )
    for event in simulate_step(
        PROVIDERS[item.provider], item.external_id, item.started_at, item.progress, route
    ):
        exists = session.scalar(
            select(TrackingEvent.id).where(
                TrackingEvent.session_id == item.id,
                TrackingEvent.external_id == event.external_id,
            )
        )
        if exists is None:
            session.add(
                TrackingEvent(
                    organization_id=principal.organization_id,
                    session_id=item.id,
                    shipment_id=shipment.id,
                    stop_id=event.stop_id,
                    event_type=event.event_type,
                    occurred_at=event.occurred_at,
                    latitude=event.latitude,
                    longitude=event.longitude,
                    eta_utc=event.eta_utc,
                    external_id=event.external_id,
                    raw=event.raw,
                )
            )
    item.progress += 1
    session.commit()
    return overview(session, shipment)


@router.post("/{session_id}/stop")
def stop_tracking(
    shipment_id: UUID, session_id: UUID, principal: Writer, session: Database
) -> dict[str, Any]:
    require_writer(principal)
    shipment = shipment_for(session, principal, shipment_id)
    item = active_session(session, principal, shipment, session_id)
    item.status = "STOPPED"
    item.stopped_at = datetime.now(UTC)
    audit(session, principal, item.id, "STOP")
    session.commit()
    return overview(session, shipment)
