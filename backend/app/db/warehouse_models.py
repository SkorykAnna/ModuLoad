"""Physical receiving, homogeneous handling-unit lots and custody ledger."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Integer, Numeric, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import Base


class WarehouseReceipt(Base):
    __tablename__ = "warehouse_receipts"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    leg_id: Mapped[UUID] = mapped_column()
    facility_id: Mapped[UUID] = mapped_column()
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    notes: Mapped[str | None] = mapped_column(String(2000))
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(["organization_id", "leg_id"], ["transport_legs.organization_id", "transport_legs.id"]),
        ForeignKeyConstraint(["organization_id", "facility_id"], ["locations.organization_id", "locations.id"]),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )


class HandlingUnit(Base):
    """A homogeneous lot; reservations specify disjoint quantities, never entire shipments."""

    __tablename__ = "handling_units"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    receipt_id: Mapped[UUID] = mapped_column()
    facility_id: Mapped[UUID] = mapped_column()
    shipment_id: Mapped[UUID] = mapped_column()
    cargo_line_id: Mapped[UUID] = mapped_column()
    bin_label: Mapped[str] = mapped_column(String(80))
    quantity_unit: Mapped[str] = mapped_column(String(10))
    received_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    on_hand: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    reserved: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    loaded: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    delivered: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    held: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    condition: Mapped[str] = mapped_column(String(20))
    weight_per_unit_lb: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    spots_per_unit: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(["organization_id", "receipt_id"], ["warehouse_receipts.organization_id", "warehouse_receipts.id"]),
        ForeignKeyConstraint(["organization_id", "facility_id"], ["locations.organization_id", "locations.id"]),
        ForeignKeyConstraint(["organization_id", "shipment_id"], ["shipments.organization_id", "shipments.id"]),
        ForeignKeyConstraint(["shipment_id", "cargo_line_id"], ["cargo_lines.shipment_id", "cargo_lines.id"]),
        CheckConstraint("received_quantity > 0 AND on_hand >= 0 AND reserved >= 0 AND loaded >= 0 AND delivered >= 0 AND reserved <= on_hand", name="balances_valid"),
        CheckConstraint("condition IN ('GOOD', 'DAMAGED', 'UNKNOWN')", name="condition_valid"),
        CheckConstraint("coalesce(weight_per_unit_lb, 0) >= 0 AND coalesce(spots_per_unit, 0) >= 0", name="measures_valid"),
        CheckConstraint("version > 0 AND length(trim(bin_label)) > 0", name="details_valid"),
    )


class InventoryMovement(Base):
    __tablename__ = "inventory_movements"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    handling_unit_id: Mapped[UUID] = mapped_column(index=True)
    trip_id: Mapped[UUID | None] = mapped_column()
    kind: Mapped[str] = mapped_column(String(20))
    on_hand_delta: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    reserved_delta: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    loaded_delta: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    delivered_delta: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    bin_label: Mapped[str] = mapped_column(String(80))
    reason: Mapped[str] = mapped_column(String(2000))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        ForeignKeyConstraint(["organization_id", "handling_unit_id"], ["handling_units.organization_id", "handling_units.id"]),
        ForeignKeyConstraint(["organization_id", "trip_id"], ["trips.organization_id", "trips.id"]),
        CheckConstraint("kind IN ('RECEIVE', 'MOVE', 'HOLD', 'RELEASE_HOLD', 'ADJUST', 'RESERVE', 'RELEASE', 'STAGE', 'LOAD', 'UNLOAD', 'DELIVER', 'RETURN')", name="kind_valid"),
        CheckConstraint("length(trim(reason)) > 0", name="reason_required"),
    )


class InventoryReservation(Base):
    __tablename__ = "inventory_reservations"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    handling_unit_id: Mapped[UUID] = mapped_column()
    trip_id: Mapped[UUID] = mapped_column()
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    state: Mapped[str] = mapped_column(String(20), default="RESERVED", server_default="RESERVED")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(["organization_id", "handling_unit_id"], ["handling_units.organization_id", "handling_units.id"]),
        ForeignKeyConstraint(["organization_id", "trip_id"], ["trips.organization_id", "trips.id"]),
        CheckConstraint("quantity > 0 AND version > 0", name="quantity_valid"),
        CheckConstraint("state IN ('RESERVED', 'STAGED', 'LOADED', 'DELIVERED', 'RELEASED', 'RETURNED')", name="state_valid"),
    )
