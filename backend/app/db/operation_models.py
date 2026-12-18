"""Local dispatch plans and append-only actual events (ADR 0019)."""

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
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import Base


class LocalTask(Base):
    __tablename__ = "local_tasks"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    task_type: Mapped[str] = mapped_column(String(20))
    state: Mapped[str] = mapped_column(String(20), default="DRAFT", server_default="DRAFT")
    planned_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    planned_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    driver_id: Mapped[UUID | None] = mapped_column()
    vehicle_id: Mapped[UUID | None] = mapped_column()
    notes: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "driver_id"], ["drivers.organization_id", "drivers.id"]
        ),
        ForeignKeyConstraint(
            ["organization_id", "vehicle_id"], ["vehicles.organization_id", "vehicles.id"]
        ),
        CheckConstraint("planned_end > planned_start", name="interval_valid"),
        CheckConstraint("version > 0", name="version_positive"),
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
        CheckConstraint(
            "task_type IN ('PICKUP', 'DELIVERY', 'TRANSFER', 'MAINTENANCE', 'TRAILER_MOVE')",
            name="type_valid",
        ),
        CheckConstraint(
            "state IN ('DRAFT', 'ASSIGNED', 'DISPATCHED', 'IN_PROGRESS', 'COMPLETED', "
            "'FAILED', 'CANCELLED')",
            name="state_valid",
        ),
    )


class TransportLeg(Base):
    __tablename__ = "transport_legs"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    task_id: Mapped[UUID] = mapped_column(index=True)
    shipment_id: Mapped[UUID] = mapped_column()
    cargo_line_id: Mapped[UUID] = mapped_column()
    origin_id: Mapped[UUID] = mapped_column()
    destination_id: Mapped[UUID] = mapped_column()
    expected_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    # A leg leaving one of our warehouses takes its freight from a handling unit through a
    # reservation (ADR 0025); a leg from a shipper's site has neither.
    unit_id: Mapped[UUID | None] = mapped_column()
    reservation_id: Mapped[UUID | None] = mapped_column()
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("task_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "unit_id"],
            ["handling_units.organization_id", "handling_units.id"],
            name="fk_transport_legs_unit",
            use_alter=True,  # legs → units → receipts → legs is a cycle
        ),
        ForeignKeyConstraint(
            ["organization_id", "reservation_id"],
            ["inventory_reservations.organization_id", "inventory_reservations.id"],
            name="fk_transport_legs_reservation",
            use_alter=True,
        ),
        CheckConstraint("(unit_id IS NULL) = (reservation_id IS NULL)", name="unit_reserved"),
        ForeignKeyConstraint(
            ["shipment_id", "cargo_line_id"],
            ["cargo_lines.shipment_id", "cargo_lines.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "task_id"], ["local_tasks.organization_id", "local_tasks.id"]
        ),
        ForeignKeyConstraint(
            ["organization_id", "shipment_id"], ["shipments.organization_id", "shipments.id"]
        ),
        ForeignKeyConstraint(
            ["organization_id", "origin_id"], ["locations.organization_id", "locations.id"]
        ),
        ForeignKeyConstraint(
            ["organization_id", "destination_id"],
            ["locations.organization_id", "locations.id"],
            name="fk_transport_legs_destination",
        ),
        UniqueConstraint("task_id", "cargo_line_id", name="uq_transport_legs_task_cargo"),
        CheckConstraint("expected_quantity > 0", name="quantity_positive"),
        CheckConstraint("origin_id <> destination_id", name="locations_distinct"),
    )


class TaskEvent(Base):
    __tablename__ = "local_task_events"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    task_id: Mapped[UUID] = mapped_column(index=True)
    leg_id: Mapped[UUID | None] = mapped_column()
    kind: Mapped[str] = mapped_column(String(20))
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "task_id"], ["local_tasks.organization_id", "local_tasks.id"]
        ),
        ForeignKeyConstraint(
            ["organization_id", "leg_id"], ["transport_legs.organization_id", "transport_legs.id"]
        ),
        ForeignKeyConstraint(
            ["task_id", "leg_id"], ["transport_legs.task_id", "transport_legs.id"]
        ),
        CheckConstraint(
            "kind IN ('ARRIVAL', 'PICKUP', 'DEPARTURE', 'COMPLETE', 'FAIL')", name="kind_valid"
        ),
        CheckConstraint(
            "(kind = 'PICKUP' AND quantity > 0 AND leg_id IS NOT NULL) OR (kind <> "
            "'PICKUP' AND quantity IS NULL)",
            name="quantity_valid",
        ),
    )
