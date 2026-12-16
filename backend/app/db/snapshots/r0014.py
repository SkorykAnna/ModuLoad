"""FROZEN SNAPSHOT for migration 0014 — do not edit; change app/db/scenario_models.py.

Shipment resource requirements, carrier responsibility and the demo manifest (ADR 0018, R4–R5).

A carrier assignment records who is responsible for executing a shipment; it is not a
trip, a dispatch or an approved cost. The manifest records what the explicit synthetic
seed created, so a rerun never overwrites edited fixtures.
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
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


for _name in ("organizations", "users", "shipments", "parties", "drivers", "vehicles"):
    Table(
        _name, Base.metadata, Column("id", Uuid, primary_key=True), Column("organization_id", Uuid)
    )

REQUIREMENT = "('REQUIRED', 'NOT_REQUIRED', 'UNKNOWN')"


class ShipmentRequirement(Base):
    """What the truck and driver must bring for one shipment; unknown stays UNKNOWN."""

    __tablename__ = "shipment_requirements"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    shipment_id: Mapped[UUID] = mapped_column()
    required_features: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'"))
    min_straps: Mapped[int | None] = mapped_column(Integer)
    min_blankets: Mapped[int | None] = mapped_column(Integer)
    tracking: Mapped[str] = mapped_column(String(15), server_default="UNKNOWN")
    team: Mapped[str] = mapped_column(String(15), server_default="UNKNOWN")
    hazmat: Mapped[str] = mapped_column(String(15), server_default="UNKNOWN")
    twic: Mapped[str] = mapped_column(String(15), server_default="UNKNOWN")
    ppe: Mapped[str] = mapped_column(String(15), server_default="UNKNOWN")
    notes: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("shipment_id", name="uq_shipment_requirements_shipment"),
        ForeignKeyConstraint(
            ["organization_id", "shipment_id"],
            ["shipments.organization_id", "shipments.id"],
            ondelete="RESTRICT",
            name="fk_org_shipment_id_shipments",
        ),
        CheckConstraint("jsonb_typeof(required_features) = 'array'", name="features_array"),
        *(
            CheckConstraint(f"{column} IN {REQUIREMENT}", name=f"{column}_valid")
            for column in ("tracking", "team", "hazmat", "twic", "ppe")
        ),
        CheckConstraint(
            "coalesce(min_straps, 0) >= 0 AND coalesce(min_blankets, 0) >= 0",
            name="counts_nonnegative",
        ),
        CheckConstraint("version > 0", name="version_positive"),
    )


class CarrierAssignment(Base):
    """Responsibility for executing a shipment: own fleet proposal or an external carrier.

    History is kept: a change replaces the current row. External resource details may stay
    unknown ("Carrier assigned; resource details pending").
    """

    __tablename__ = "shipment_carrier_assignments"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    shipment_id: Mapped[UUID] = mapped_column()
    mode: Mapped[str] = mapped_column(String(20))
    carrier_party_id: Mapped[UUID | None] = mapped_column()
    vehicle_id: Mapped[UUID | None] = mapped_column()
    driver_id: Mapped[UUID | None] = mapped_column()
    second_driver_id: Mapped[UUID | None] = mapped_column()
    state: Mapped[str] = mapped_column(String(10))
    revision: Mapped[int] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(20), server_default="MANUAL")
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "shipment_id"],
            ["shipments.organization_id", "shipments.id"],
            ondelete="RESTRICT",
            name="fk_org_shipment_id_shipments",
        ),
        ForeignKeyConstraint(
            ["organization_id", "carrier_party_id"],
            ["parties.organization_id", "parties.id"],
            ondelete="RESTRICT",
            name="fk_org_carrier_party_id_parties",
        ),
        ForeignKeyConstraint(
            ["organization_id", "vehicle_id"],
            ["vehicles.organization_id", "vehicles.id"],
            ondelete="RESTRICT",
            name="fk_org_vehicle_id_vehicles",
        ),
        ForeignKeyConstraint(
            ["organization_id", "driver_id"],
            ["drivers.organization_id", "drivers.id"],
            ondelete="RESTRICT",
            name="fk_org_driver_id_drivers",
        ),
        ForeignKeyConstraint(
            ["organization_id", "second_driver_id"],
            ["drivers.organization_id", "drivers.id"],
            ondelete="RESTRICT",
            name="fk_org_second_driver_id_drivers",
        ),
        CheckConstraint("mode IN ('COMPANY_FLEET', 'EXTERNAL_CARRIER')", name="mode_valid"),
        CheckConstraint(
            "(mode = 'EXTERNAL_CARRIER') = (carrier_party_id IS NOT NULL)",
            name="carrier_for_external",
        ),
        CheckConstraint(
            "state IN ('PROPOSED', 'PENDING', 'ACCEPTED', 'REPLACED', 'CANCELLED')",
            name="state_valid",
        ),
        CheckConstraint(
            "second_driver_id IS NULL OR second_driver_id <> driver_id", name="distinct_drivers"
        ),  # fmt: skip
        CheckConstraint("source IN ('MANUAL', 'DEMO_SYNTHETIC')", name="source_valid"),
        CheckConstraint("revision > 0", name="revision_positive"),
        Index(
            "uq_shipment_carrier_assignments_current",
            "shipment_id",
            unique=True,
            postgresql_where=text("state IN ('PROPOSED', 'PENDING', 'ACCEPTED')"),
        ),
    )


class DemoManifest(Base):
    """What an explicit synthetic seed run created (codes → IDs + seeded-value fingerprints)."""

    __tablename__ = "demo_scenario_manifests"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT")
    )
    dataset: Mapped[str] = mapped_column(String(40))
    base_date: Mapped[date] = mapped_column(Date)
    demo_as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    entries: Mapped[dict[str, Any]] = mapped_column(JSONB)
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    __table_args__ = (
        UniqueConstraint("organization_id", "dataset", name="uq_demo_manifests_dataset"),
    )
