"""Shipments aggregate (Phase 2a): commercial record, references, stops, appointment
revisions and expected cargo lines. Physical custody, trips and inventory are separate."""

from datetime import datetime
from decimal import Decimal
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
    Sequence,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import Base

SHIPMENT_NUMBERS = Sequence("shipment_number_seq", metadata=Base.metadata)
STATUSES = ("DRAFT", "BOOKED", "ACTIVE", "DELIVERED", "CLOSED", "CANCELLED")
SERVICE_TYPES = ("UNKNOWN", "STANDARD", "DIRECT_PARTIAL", "WAREHOUSE_CONSOLIDATION")
REFERENCE_TYPES = ("BROKER_LOAD", "CUSTOMER", "PO", "BOL", "PICKUP", "DELIVERY", "OTHER")
APPOINTMENT_KINDS = ("UNKNOWN", "EXACT", "WINDOW", "BY", "FCFS")
QUANTITY_UNITS = ("PALLET", "PIECE", "CARTON", "CRATE", "OTHER")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


class Shipment(Base):
    __tablename__ = "shipments"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), index=True
    )
    internal_ref: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), server_default="DRAFT")
    service_type: Mapped[str] = mapped_column(String(30), server_default="UNKNOWN")
    booking_party_id: Mapped[UUID | None] = mapped_column()
    # None = not yet agreed with the customer; never assumed permitted.
    consolidation_permission: Mapped[bool | None] = mapped_column(Boolean)
    split_permission: Mapped[bool | None] = mapped_column(Boolean)
    notes: Mapped[str | None] = mapped_column(Text)
    # Loaded miles of this shipment and where they came from (ADR 0016).
    loaded_miles: Mapped[Decimal | None] = mapped_column(Numeric(10, 1))
    miles_source: Mapped[str | None] = mapped_column(String(10))
    # Commercial booking label (FTL / LTL / partial); never a permission to co-load.
    booking_label: Mapped[str] = mapped_column(String(10), server_default="UNKNOWN")
    # Planned distance estimate, separate from loaded miles (plan §10); unknown stays null.
    planned_distance_mi: Mapped[Decimal | None] = mapped_column(Numeric(10, 1))
    distance_source: Mapped[str | None] = mapped_column(String(20))
    distance_as_of: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    origin: Mapped[str] = mapped_column(String(30), server_default="MANUAL")
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "internal_ref", name="uq_shipments_internal_ref"),
        ForeignKeyConstraint(
            ["organization_id", "booking_party_id"],
            ["parties.organization_id", "parties.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(_in("status", STATUSES), name="status_valid"),
        CheckConstraint(_in("service_type", SERVICE_TYPES), name="service_type_valid"),
        CheckConstraint("version > 0", name="version_positive"),
        CheckConstraint(
            "miles_source IS NULL OR miles_source IN ('MANUAL', 'RATECON', 'ROUTE')",
            name="miles_source_valid",
        ),
        CheckConstraint("(loaded_miles IS NULL) = (miles_source IS NULL)", name="miles_pair"),
        CheckConstraint("loaded_miles IS NULL OR loaded_miles >= 0", name="miles_not_negative"),
        CheckConstraint(
            "booking_label IN ('FTL', 'LTL', 'PARTIAL', 'UNKNOWN')", name="booking_label_valid"
        ),
        CheckConstraint(
            "distance_source IS NULL OR distance_source IN "
            "('MANUAL_ESTIMATE', 'DEMO_SYNTHETIC', 'ROUTING_PROVIDER')",
            name="distance_source_valid",
        ),
        CheckConstraint(
            "(planned_distance_mi IS NULL) = (distance_source IS NULL)", name="distance_pair"
        ),
        CheckConstraint(
            "planned_distance_mi IS NULL OR planned_distance_mi >= 0", name="distance_nonnegative"
        ),
    )


class ShipmentReference(Base):
    __tablename__ = "shipment_references"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    shipment_id: Mapped[UUID] = mapped_column()
    ref_type: Mapped[str] = mapped_column(String(20))
    issuer_party_id: Mapped[UUID | None] = mapped_column()
    raw_value: Mapped[str] = mapped_column(String(100))
    normalized_value: Mapped[str] = mapped_column(String(100))
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "shipment_id"],
            ["shipments.organization_id", "shipments.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "issuer_party_id"],
            ["parties.organization_id", "parties.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(_in("ref_type", REFERENCE_TYPES), name="ref_type_valid"),
        CheckConstraint("length(normalized_value) > 0", name="normalized_not_blank"),
        Index("ix_shipment_references_lookup", "organization_id", "normalized_value"),
    )


class ShipmentStop(Base):
    __tablename__ = "shipment_stops"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    shipment_id: Mapped[UUID] = mapped_column()
    sequence: Mapped[int] = mapped_column(Integer)
    stop_type: Mapped[str] = mapped_column(String(10))
    location_id: Mapped[UUID | None] = mapped_column()
    unresolved_location: Mapped[str | None] = mapped_column(String(300))
    instructions: Mapped[str | None] = mapped_column(Text)
    service_duration_min: Mapped[int | None] = mapped_column(Integer)
    __table_args__ = (
        UniqueConstraint("shipment_id", "id"),
        UniqueConstraint(
            "shipment_id",
            "sequence",
            name="uq_shipment_stops_sequence",
            deferrable=True,
            initially="DEFERRED",
        ),
        ForeignKeyConstraint(
            ["organization_id", "shipment_id"],
            ["shipments.organization_id", "shipments.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "location_id"],
            ["locations.organization_id", "locations.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("stop_type IN ('PICKUP', 'DELIVERY')", name="stop_type_valid"),
        CheckConstraint("sequence > 0", name="sequence_positive"),
        CheckConstraint(
            "location_id IS NOT NULL OR length(trim(coalesce(unresolved_location, ''))) > 0",
            name="location_present",
        ),
        CheckConstraint(
            "service_duration_min IS NULL OR service_duration_min >= 0", name="service_nonnegative"
        ),
    )


class Appointment(Base):
    """Immutable revisions: a change adds a new revision; the original stays."""

    __tablename__ = "appointments"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    stop_id: Mapped[UUID] = mapped_column(ForeignKey("shipment_stops.id", ondelete="CASCADE"))
    revision: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(10))
    local_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    local_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    timezone: Mapped[str | None] = mapped_column(String(64))
    utc_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    utc_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    raw: Mapped[str | None] = mapped_column(String(200))
    reason: Mapped[str | None] = mapped_column(String(300))
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("stop_id", "revision", name="uq_appointments_revision"),
        Index(
            "uq_appointments_one_active",
            "stop_id",
            unique=True,
            postgresql_where=text("active"),
        ),
        CheckConstraint(_in("kind", APPOINTMENT_KINDS), name="kind_valid"),
        CheckConstraint("revision > 0", name="revision_positive"),
        CheckConstraint(
            "local_start IS NULL OR local_end IS NULL OR local_end >= local_start",
            name="window_ordered",
        ),
    )


class CargoLine(Base):
    __tablename__ = "cargo_lines"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    shipment_id: Mapped[UUID] = mapped_column()
    pickup_stop_id: Mapped[UUID] = mapped_column()
    delivery_stop_id: Mapped[UUID] = mapped_column()
    commodity: Mapped[str | None] = mapped_column(String(200))
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    quantity_unit: Mapped[str] = mapped_column(String(10), server_default="PALLET")
    pallets: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    floor_spots: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    linear_in: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    weight_lb: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    # Expected size of one piece / handling unit (inches); expected ≠ measured.
    piece_length_in: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    piece_width_in: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    piece_height_in: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    stackable: Mapped[bool | None] = mapped_column(Boolean)
    raw_quantity: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        UniqueConstraint("shipment_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "shipment_id"],
            ["shipments.organization_id", "shipments.id"],
            ondelete="RESTRICT",
        ),
        # Composite keys keep both stops inside the same shipment.
        ForeignKeyConstraint(
            ["shipment_id", "pickup_stop_id"],
            ["shipment_stops.shipment_id", "shipment_stops.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["shipment_id", "delivery_stop_id"],
            ["shipment_stops.shipment_id", "shipment_stops.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("pickup_stop_id <> delivery_stop_id", name="distinct_stops"),
        CheckConstraint(_in("quantity_unit", QUANTITY_UNITS), name="quantity_unit_valid"),
        CheckConstraint(
            "coalesce(quantity, 0) >= 0 AND coalesce(pallets, 0) >= 0 "
            "AND coalesce(floor_spots, 0) >= 0 AND coalesce(linear_in, 0) >= 0 "
            "AND coalesce(weight_lb, 0) >= 0",
            name="measures_nonnegative",
        ),
        CheckConstraint(
            "coalesce(piece_length_in, 1) > 0 AND coalesce(piece_width_in, 1) > 0 "
            "AND coalesce(piece_height_in, 1) > 0",
            name="piece_positive",
        ),
    )


CONFIRMATION_EVENTS = ("PICKED_UP", "DELIVERED")


class StopConfirmation(Base):
    """What actually happened at a stop, entered by a person (ADR 0017).

    Plans and simulated tracking never create these. A correction adds a new row and
    deactivates the previous one, so the history stays.
    """

    __tablename__ = "stop_confirmations"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    shipment_id: Mapped[UUID] = mapped_column()
    stop_id: Mapped[UUID] = mapped_column()
    event: Mapped[str] = mapped_column(String(12))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    local_time: Mapped[datetime] = mapped_column(DateTime(timezone=False))
    timezone: Mapped[str] = mapped_column(String(64))
    pod_reference: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    recorded_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "shipment_id"],
            ["shipments.organization_id", "shipments.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["shipment_id", "stop_id"],
            ["shipment_stops.shipment_id", "shipment_stops.id"],
            ondelete="RESTRICT",
        ),
        Index(
            "uq_stop_confirmations_one_active",
            "stop_id",
            "event",
            unique=True,
            postgresql_where=text("active"),
        ),
        CheckConstraint(_in("event", CONFIRMATION_EVENTS), name="event_valid"),
    )
