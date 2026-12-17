"""Trips, shipment allocations, driver changes and shipment charges (ADR 0015).

A trip is one truck run; each rate confirmation stays its own shipment. A shipment is on
at most one trip at a time, either CONFIRMED (it is going) or TENTATIVE (planned partial
that may not go: it reserves space but is shown as uncertain).
"""

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    Sequence,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import Base

TRIP_NUMBERS = Sequence("trip_number_seq", metadata=Base.metadata)
TRIP_STATUSES = ("PLANNED", "DISPATCHED", "IN_PROGRESS", "COMPLETED", "CANCELLED")
COMMITMENTS = ("CONFIRMED", "TENTATIVE")
CHANGE_REASONS = ("BREAKDOWN", "LOAD_SOLD", "HOS", "DRIVER_UNAVAILABLE", "OTHER")
CHARGE_KINDS = ("LINEHAUL", "ACCESSORIAL", "TONU", "WAREHOUSE", "OTHER_COST")
DIRECTIONS = ("RECEIVABLE", "PAYABLE")
CHARGE_SOURCES = ("MANUAL", "RATECON")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Trip(Base):
    __tablename__ = "trips"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), index=True
    )
    trip_number: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), server_default="PLANNED")
    vehicle_id: Mapped[UUID | None] = mapped_column()
    driver_id: Mapped[UUID | None] = mapped_column()
    notes: Mapped[str | None] = mapped_column(Text)
    # Total miles of the truck run (manual or route); driver per-mile pay uses this.
    miles: Mapped[Decimal | None] = mapped_column(Numeric(10, 1))
    # Load plan (R6 step 4): NONE (legacy shipment list only), DRAFT or PUBLISHED.
    plan_state: Mapped[str] = mapped_column(String(10), server_default="NONE")
    plan_revision: Mapped[int] = mapped_column(Integer, server_default="0")
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "trip_number", name="uq_trips_trip_number"),
        ForeignKeyConstraint(
            ["organization_id", "vehicle_id"],
            ["vehicles.organization_id", "vehicles.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "driver_id"],
            ["drivers.organization_id", "drivers.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(_in("status", TRIP_STATUSES), name="status_valid"),
        CheckConstraint("version > 0", name="version_positive"),
        CheckConstraint("miles IS NULL OR miles >= 0", name="miles_not_negative"),
        CheckConstraint("plan_state IN ('NONE', 'DRAFT', 'PUBLISHED')", name="plan_state_valid"),
        CheckConstraint("plan_revision >= 0", name="plan_revision_valid"),
    )


class TripShipment(Base):
    __tablename__ = "trip_shipments"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    trip_id: Mapped[UUID] = mapped_column(index=True)
    shipment_id: Mapped[UUID] = mapped_column()
    commitment: Mapped[str] = mapped_column(String(20))
    position: Mapped[int] = mapped_column(Integer)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("shipment_id", name="uq_trip_shipments_shipment"),
        ForeignKeyConstraint(
            ["organization_id", "trip_id"],
            ["trips.organization_id", "trips.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "shipment_id"],
            ["shipments.organization_id", "shipments.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(_in("commitment", COMMITMENTS), name="commitment_valid"),
    )


class TripDriverChange(Base):
    __tablename__ = "trip_driver_changes"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    trip_id: Mapped[UUID] = mapped_column(index=True)
    from_driver_id: Mapped[UUID | None] = mapped_column()
    to_driver_id: Mapped[UUID | None] = mapped_column()
    from_vehicle_id: Mapped[UUID | None] = mapped_column()
    to_vehicle_id: Mapped[UUID | None] = mapped_column()
    reason: Mapped[str] = mapped_column(String(30))
    location_text: Mapped[str | None] = mapped_column(String(300))
    notes: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "trip_id"],
            ["trips.organization_id", "trips.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(_in("reason", CHANGE_REASONS), name="reason_valid"),
    )


class ShipmentCharge(Base):
    __tablename__ = "shipment_charges"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    shipment_id: Mapped[UUID] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(20))
    # RECEIVABLE: revenue from the broker/customer; PAYABLE: our cost (e.g. warehouse).
    direction: Mapped[str] = mapped_column(
        String(10), default="RECEIVABLE", server_default="RECEIVABLE"
    )
    label: Mapped[str | None] = mapped_column(String(100))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3), server_default="USD")
    source: Mapped[str] = mapped_column(String(20), server_default="MANUAL")
    notes: Mapped[str | None] = mapped_column(String(500))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "shipment_id"],
            ["shipments.organization_id", "shipments.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(_in("kind", CHARGE_KINDS), name="kind_valid"),
        CheckConstraint(_in("direction", DIRECTIONS), name="direction_valid"),
        CheckConstraint(
            "(direction = 'PAYABLE') = (kind IN ('WAREHOUSE', 'OTHER_COST'))",
            name="direction_matches_kind",
        ),
        CheckConstraint(_in("source", CHARGE_SOURCES), name="source_valid"),
        CheckConstraint("currency = 'USD'", name="currency_usd"),
        CheckConstraint("amount >= 0", name="amount_not_negative"),
    )
