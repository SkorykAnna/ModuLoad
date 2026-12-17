"""Frozen migration 0016 metadata. Do not edit; change inventory_models.py instead."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    MetaData,
    Numeric,
    Sequence,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


for name in ("organizations", "users", "locations", "shipments", "cargo_lines", "transport_legs"):
    Table(
        name,
        Base.metadata,
        Column("id", Uuid, primary_key=True),
        Column("organization_id", Uuid),
        Column("shipment_id", Uuid),
    )

HU_NUMBERS = Sequence("handling_unit_number_seq", metadata=Base.metadata)
MOVEMENT_KINDS = ("RECEIVE", "ADJUST_IN", "ADJUST_OUT", "HOLD", "RELEASE_HOLD", "MOVE")


class WarehouseReceipt(Base):
    __tablename__ = "warehouse_receipts"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(index=True)
    facility_id: Mapped[UUID] = mapped_column()
    shipment_id: Mapped[UUID] = mapped_column()
    cargo_line_id: Mapped[UUID] = mapped_column()
    leg_id: Mapped[UUID | None] = mapped_column(index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    damaged_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), server_default="0")
    quantity_unit: Mapped[str] = mapped_column(String(20))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "facility_id"], ["locations.organization_id", "locations.id"]
        ),
        ForeignKeyConstraint(
            ["organization_id", "shipment_id"], ["shipments.organization_id", "shipments.id"]
        ),
        ForeignKeyConstraint(
            ["shipment_id", "cargo_line_id"],
            ["cargo_lines.shipment_id", "cargo_lines.id"],
            ondelete="RESTRICT",
            name="fk_warehouse_receipts_cargo_line",
        ),
        ForeignKeyConstraint(
            ["organization_id", "leg_id"],
            ["transport_legs.organization_id", "transport_legs.id"],
            name="fk_warehouse_receipts_leg",
        ),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint(
            "damaged_quantity >= 0 AND damaged_quantity <= quantity", name="damaged_valid"
        ),
    )


class HandlingUnit(Base):
    """A homogeneous lot; reservations take disjoint quantities, never a whole shipment."""

    __tablename__ = "handling_units"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(index=True)
    receipt_id: Mapped[UUID] = mapped_column()
    facility_id: Mapped[UUID] = mapped_column(index=True)
    shipment_id: Mapped[UUID] = mapped_column(index=True)
    cargo_line_id: Mapped[UUID] = mapped_column()
    label: Mapped[str] = mapped_column(String(20))
    quantity_unit: Mapped[str] = mapped_column(String(20))
    bin: Mapped[str | None] = mapped_column(String(40))
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "label", name="uq_handling_units_label"),
        UniqueConstraint("receipt_id", name="uq_handling_units_receipt"),
        ForeignKeyConstraint(
            ["organization_id", "receipt_id"],
            ["warehouse_receipts.organization_id", "warehouse_receipts.id"],
        ),
        ForeignKeyConstraint(
            ["organization_id", "facility_id"],
            ["locations.organization_id", "locations.id"],
            name="fk_handling_units_facility",
        ),
        ForeignKeyConstraint(
            ["shipment_id", "cargo_line_id"],
            ["cargo_lines.shipment_id", "cargo_lines.id"],
            ondelete="RESTRICT",
            name="fk_handling_units_cargo_line",
        ),
        CheckConstraint("version > 0", name="version_positive"),
    )


class InventoryMovement(Base):
    """Append-only physical ledger. Corrections are new movements, never edits."""

    __tablename__ = "inventory_movements"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    unit_id: Mapped[UUID] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(20))
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    bin: Mapped[str | None] = mapped_column(String(40))
    reason: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "unit_id"],
            ["handling_units.organization_id", "handling_units.id"],
        ),
        CheckConstraint(
            "kind IN ('RECEIVE', 'ADJUST_IN', 'ADJUST_OUT', 'HOLD', 'RELEASE_HOLD', 'MOVE')",
            name="kind_valid",
        ),
        CheckConstraint(
            "(kind = 'MOVE' AND quantity IS NULL AND bin IS NOT NULL) OR "
            "(kind <> 'MOVE' AND quantity > 0)",
            name="quantity_valid",
        ),
        CheckConstraint(
            "kind IN ('RECEIVE', 'MOVE') OR length(trim(coalesce(reason, ''))) > 0",
            name="reason_required",
        ),
    )


class InventoryReservation(Base):
    """Claims part of a unit for a purpose. The unit does not move until it is loaded."""

    __tablename__ = "inventory_reservations"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    unit_id: Mapped[UUID] = mapped_column(index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    purpose: Mapped[str] = mapped_column(String(200))
    state: Mapped[str] = mapped_column(String(10), server_default="ACTIVE")
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    release_reason: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "unit_id"],
            ["handling_units.organization_id", "handling_units.id"],
        ),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("length(trim(purpose)) > 0", name="purpose_not_blank"),
        CheckConstraint("state IN ('ACTIVE', 'RELEASED')", name="state_valid"),
        CheckConstraint(
            "(state = 'ACTIVE' AND released_at IS NULL) OR "
            "(state = 'RELEASED' AND released_at IS NOT NULL)",
            name="release_consistent",
        ),
    )
