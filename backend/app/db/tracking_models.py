"""Tracking sessions and normalized location events (Phase 2b).

Providers (MacroPoint, Trucker Tools, ELD) are reached through adapters; until real
accounts exist, simulators produce provider-shaped payloads marked as simulated."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import Base

PROVIDERS = ("MACROPOINT_SIM", "TRUCKER_TOOLS_SIM", "ELD_SIM")


class TrackingSession(Base):
    __tablename__ = "tracking_sessions"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    shipment_id: Mapped[UUID] = mapped_column()
    provider: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(10), server_default="ACTIVE")
    external_id: Mapped[str] = mapped_column(String(100))
    vehicle_id: Mapped[UUID | None] = mapped_column()
    # Simulator progress; real adapters would keep a provider cursor instead.
    progress: Mapped[int] = mapped_column(Integer, server_default="0")
    # Route frozen when tracking starts; later stop edits do not move a running session.
    route: Mapped[list[dict[str, str]] | None] = mapped_column(JSONB)
    simulated: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    started_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("provider", "external_id", name="uq_tracking_sessions_external"),
        ForeignKeyConstraint(
            ["organization_id", "shipment_id"],
            ["shipments.organization_id", "shipments.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "vehicle_id"],
            ["vehicles.organization_id", "vehicles.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "provider IN ('MACROPOINT_SIM', 'TRUCKER_TOOLS_SIM', 'ELD_SIM')", name="provider_valid"
        ),
        CheckConstraint("status IN ('ACTIVE', 'STOPPED')", name="status_valid"),
        CheckConstraint("progress >= 0", name="progress_nonnegative"),
        Index(
            "uq_tracking_sessions_one_active",
            "shipment_id",
            unique=True,
            postgresql_where=text("status = 'ACTIVE'"),
        ),
    )


class TrackingEvent(Base):
    __tablename__ = "tracking_events"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    session_id: Mapped[UUID] = mapped_column()
    shipment_id: Mapped[UUID] = mapped_column()
    stop_id: Mapped[UUID | None] = mapped_column()
    event_type: Mapped[str] = mapped_column(String(10))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    latitude: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    eta_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Provider event id: re-delivered events are ignored, never duplicated.
    external_id: Mapped[str] = mapped_column(String(100))
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB)
    __table_args__ = (
        UniqueConstraint("session_id", "external_id", name="uq_tracking_events_external"),
        ForeignKeyConstraint(
            ["organization_id", "session_id"],
            ["tracking_sessions.organization_id", "tracking_sessions.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["shipment_id", "stop_id"],
            ["shipment_stops.shipment_id", "shipment_stops.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("event_type IN ('PING', 'ARRIVED', 'DEPARTED')", name="event_type_valid"),
        CheckConstraint(
            "latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180",
            name="coordinates_range",
        ),
        Index("ix_tracking_events_shipment_time", "shipment_id", "occurred_at"),
    )
