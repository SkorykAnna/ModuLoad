"""Ordered trip stops, quantity-level allocations and published plan revisions (R6 step 4).

A trip plan is a sequence of stops and the freight picked up and delivered at them. Warehouse
freight is allocated from a handling unit through an inventory reservation; en-route freight
comes straight from a shipment cargo line. Publishing freezes a revision snapshot; later edits
create a new draft and never rewrite a published revision.
"""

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
    Integer,
    Numeric,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import Base


class TripStop(Base):
    __tablename__ = "trip_stops"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    trip_id: Mapped[UUID] = mapped_column(index=True)
    position: Mapped[int] = mapped_column(Integer)
    location_id: Mapped[UUID] = mapped_column()
    planned_arrival: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked: Mapped[bool] = mapped_column(Boolean, server_default="false")
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("trip_id", "id"),
        UniqueConstraint(
            "trip_id",
            "position",
            name="uq_trip_stops_position",
            deferrable=True,
            initially="DEFERRED",
        ),
        ForeignKeyConstraint(["organization_id", "trip_id"], ["trips.organization_id", "trips.id"]),
        ForeignKeyConstraint(
            ["organization_id", "location_id"], ["locations.organization_id", "locations.id"]
        ),
        CheckConstraint("position >= 0", name="position_valid"),
    )


class TripAllocation(Base):
    __tablename__ = "trip_allocations"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    trip_id: Mapped[UUID] = mapped_column(index=True)
    shipment_id: Mapped[UUID] = mapped_column(index=True)
    cargo_line_id: Mapped[UUID] = mapped_column(index=True)
    unit_id: Mapped[UUID | None] = mapped_column(index=True)
    reservation_id: Mapped[UUID | None] = mapped_column()
    pickup_stop_id: Mapped[UUID] = mapped_column()
    delivery_stop_id: Mapped[UUID] = mapped_column()
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(["organization_id", "trip_id"], ["trips.organization_id", "trips.id"]),
        ForeignKeyConstraint(
            ["trip_id", "pickup_stop_id"],
            ["trip_stops.trip_id", "trip_stops.id"],
            name="fk_trip_allocations_pickup_stop",
        ),
        ForeignKeyConstraint(
            ["trip_id", "delivery_stop_id"],
            ["trip_stops.trip_id", "trip_stops.id"],
            name="fk_trip_allocations_delivery_stop",
        ),
        ForeignKeyConstraint(
            ["organization_id", "shipment_id"], ["shipments.organization_id", "shipments.id"]
        ),
        ForeignKeyConstraint(
            ["shipment_id", "cargo_line_id"],
            ["cargo_lines.shipment_id", "cargo_lines.id"],
            name="fk_trip_allocations_cargo_line",
        ),
        ForeignKeyConstraint(
            ["organization_id", "unit_id"],
            ["handling_units.organization_id", "handling_units.id"],
            name="fk_trip_allocations_unit",
        ),
        ForeignKeyConstraint(
            ["organization_id", "reservation_id"],
            ["inventory_reservations.organization_id", "inventory_reservations.id"],
            name="fk_trip_allocations_reservation",
        ),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("pickup_stop_id <> delivery_stop_id", name="stops_distinct"),
        CheckConstraint(
            "(unit_id IS NULL AND reservation_id IS NULL) OR "
            "(unit_id IS NOT NULL AND reservation_id IS NOT NULL)",
            name="reservation_matches_unit",
        ),
    )


class TripPlanRevision(Base):
    """An immutable published plan: stops, allocations and segment loads at publish time."""

    __tablename__ = "trip_plan_revisions"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    trip_id: Mapped[UUID] = mapped_column(index=True)
    revision: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    __table_args__ = (
        UniqueConstraint("trip_id", "revision", name="uq_trip_plan_revisions_revision"),
        ForeignKeyConstraint(["organization_id", "trip_id"], ["trips.organization_id", "trips.id"]),
        CheckConstraint("revision > 0", name="revision_positive"),
    )
