"""FROZEN SNAPSHOT for migration 0013 — do not edit; change app/db/directory_models.py.

Resource directories (ADR 0018, plan docs/RESOURCE_DIRECTORY_DEVELOPMENT_PLAN.md).

R1 site and party profiles; R2 contacts, typed traits, credentials and area
preferences; R3 resource status events, crew assignments and couplings.
All rows are organization-scoped with composite same-organization foreign keys.
"""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSTZRANGE, ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from sqlalchemy import Column, MetaData, Table, Uuid
from sqlalchemy.orm import DeclarativeBase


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


# Existing tables, only so foreign keys can be rendered (never created from here).
for _name in ("organizations", "users", "locations", "parties", "drivers", "vehicles"):
    Table(
        _name, Base.metadata, Column("id", Uuid, primary_key=True), Column("organization_id", Uuid)
    )


def _in(column: str, values: tuple[str, ...], nullable: bool = False) -> str:
    listed = ", ".join(f"'{value}'" for value in values)
    rule = f"{column} IN ({listed})"
    return f"{column} IS NULL OR {rule}" if nullable else rule


def _org_fk(column: str, table: str) -> ForeignKeyConstraint:
    # Explicit name: the convention would give two FKs of one table to the same target
    # (e.g. tractor_id and trailer_id → vehicles) the same name.
    return ForeignKeyConstraint(
        ["organization_id", column],
        [f"{table}.organization_id", f"{table}.id"],
        ondelete="RESTRICT",
        name=f"fk_org_{column}_{table}"[:63],
    )


SITE_CAPABILITIES = ("SHIPPER", "RECEIVER", "WAREHOUSE", "CROSS_DOCK")
TRISTATE = ("YES", "NO", "UNKNOWN")
REQUIREMENT = ("REQUIRED", "NOT_REQUIRED", "UNKNOWN")
OWNERSHIP = ("COMPANY", "EXTERNAL", "UNKNOWN")
FEE_MODES = ("FREE", "PAID", "MIXED", "UNKNOWN")
COST = ("LOW", "HIGH", "UNKNOWN")
SPEED = ("FAST", "SLOW", "UNKNOWN")
APPROVAL = ("APPROVED", "PENDING", "NOT_APPROVED", "UNKNOWN")
CHANNELS = ("EMAIL", "PHONE", "TELEGRAM", "WHATSAPP", "OTHER")
CHANNEL_POLICY = ("ANY", "PREFERRED", "ONLY")


class SiteProfile(Base):
    """What a physical site does and its rules: shipper/receiver and/or warehouse/cross-dock.

    One location keeps one identity whatever its capabilities. Registering a warehouse
    creates no storage capacity, bins or inventory.
    """

    __tablename__ = "site_profiles"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    location_id: Mapped[UUID] = mapped_column()
    capabilities: Mapped[list[str]] = mapped_column(JSONB)
    operator_party_id: Mapped[UUID | None] = mapped_column()
    shipping_hours: Mapped[str | None] = mapped_column(String(200))
    receiving_hours: Mapped[str | None] = mapped_column(String(200))
    appointment_instructions: Mapped[str | None] = mapped_column(Text)
    access_instructions: Mapped[str | None] = mapped_column(Text)
    long_loading: Mapped[str] = mapped_column(String(10), server_default="UNKNOWN")
    long_unloading: Mapped[str] = mapped_column(String(10), server_default="UNKNOWN")
    typical_load_minutes: Mapped[int | None] = mapped_column(Integer)
    typical_unload_minutes: Mapped[int | None] = mapped_column(Integer)
    dock_high_only: Mapped[str] = mapped_column(String(15), server_default="UNKNOWN")
    liftgate_required: Mapped[str] = mapped_column(String(15), server_default="UNKNOWN")
    strict_appointment: Mapped[str] = mapped_column(String(15), server_default="UNKNOWN")
    poc_only: Mapped[str] = mapped_column(String(15), server_default="UNKNOWN")
    airport: Mapped[str] = mapped_column(String(10), server_default="UNKNOWN")
    escort_required: Mapped[str] = mapped_column(String(15), server_default="UNKNOWN")
    ownership: Mapped[str | None] = mapped_column(String(10))
    fee_mode: Mapped[str | None] = mapped_column(String(10))
    fee_rate: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    fee_unit: Mapped[str | None] = mapped_column(String(40))
    cost_assessment: Mapped[str | None] = mapped_column(String(10))
    handling_speed: Mapped[str | None] = mapped_column(String(10))
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("location_id", name="uq_site_profiles_location"),
        _org_fk("location_id", "locations"),
        _org_fk("operator_party_id", "parties"),
        CheckConstraint(
            "jsonb_typeof(capabilities) = 'array' AND jsonb_array_length(capabilities) > 0",
            name="capabilities_nonempty",
        ),
        CheckConstraint(_in("long_loading", TRISTATE), name="long_loading_valid"),
        CheckConstraint(_in("long_unloading", TRISTATE), name="long_unloading_valid"),
        CheckConstraint(_in("airport", TRISTATE), name="airport_valid"),
        *(
            CheckConstraint(_in(column, REQUIREMENT), name=f"{column}_valid")
            for column in (
                "dock_high_only",
                "liftgate_required",
                "strict_appointment",
                "poc_only",
                "escort_required",
            )
        ),
        CheckConstraint(_in("ownership", OWNERSHIP, nullable=True), name="ownership_valid"),
        CheckConstraint(_in("fee_mode", FEE_MODES, nullable=True), name="fee_mode_valid"),
        CheckConstraint(_in("cost_assessment", COST, nullable=True), name="cost_valid"),
        CheckConstraint(_in("handling_speed", SPEED, nullable=True), name="speed_valid"),
        CheckConstraint("fee_rate IS NULL OR fee_rate >= 0", name="fee_rate_nonnegative"),
        CheckConstraint(
            "coalesce(typical_load_minutes, 0) >= 0 AND coalesce(typical_unload_minutes, 0) >= 0",
            name="minutes_nonnegative",
        ),
        CheckConstraint("version > 0", name="version_positive"),
    )


class PartyProfile(Base):
    """Broker / carrier working profile: approval, communication channels, service notes."""

    __tablename__ = "party_profiles"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    party_id: Mapped[UUID] = mapped_column()
    approval_status: Mapped[str] = mapped_column(String(15), server_default="UNKNOWN")
    do_not_use: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    do_not_use_reason: Mapped[str | None] = mapped_column(Text)
    allowed_channels: Mapped[list[str] | None] = mapped_column(JSONB)
    channel_policy: Mapped[str] = mapped_column(String(10), server_default="ANY")
    service_areas: Mapped[str | None] = mapped_column(Text)
    service_notes: Mapped[str | None] = mapped_column(Text)
    account_reference: Mapped[str | None] = mapped_column(String(100))
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("party_id", name="uq_party_profiles_party"),
        _org_fk("party_id", "parties"),
        CheckConstraint(_in("approval_status", APPROVAL), name="approval_valid"),
        CheckConstraint(_in("channel_policy", CHANNEL_POLICY), name="channel_policy_valid"),
        CheckConstraint(
            "allowed_channels IS NULL OR jsonb_typeof(allowed_channels) = 'array'",
            name="channels_array",
        ),
        CheckConstraint(
            "channel_policy = 'ANY' OR "
            "(allowed_channels IS NOT NULL AND jsonb_array_length(allowed_channels) > 0)",
            name="channel_policy_needs_channels",
        ),
        CheckConstraint(
            "NOT do_not_use OR length(trim(coalesce(do_not_use_reason, ''))) > 0",
            name="do_not_use_reason",
        ),
        CheckConstraint("version > 0", name="version_positive"),
    )


# ---------------------------------------------------------------- R2: contacts


CONTACT_KINDS = ("PHONE", "EMAIL", "TELEGRAM", "WHATSAPP", "OTHER")
METHOD_LABELS = ("PRIMARY", "BACKUP", "OTHER")
PURPOSES = (
    "GENERAL",
    "DISPATCH",
    "AFTER_HOURS",
    "SHIPPING",
    "RECEIVING",
    "APPOINTMENTS",
    "SECURITY",
    "ACCOUNTING",
    "SELF",
)
VERIFICATION = ("UNKNOWN", "REVIEWED")


class ContactPerson(Base):
    """A person or desk (e.g. "Dispatch desk"); one identity can serve several owners."""

    __tablename__ = "contact_people"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT")
    )
    display_name: Mapped[str] = mapped_column(String(200))
    title: Mapped[str | None] = mapped_column(String(100))
    preferred_channel: Mapped[str | None] = mapped_column(String(10))
    notes: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    verification: Mapped[str] = mapped_column(String(10), server_default="UNKNOWN")
    origin: Mapped[str] = mapped_column(String(30), server_default="MANUAL")
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("length(trim(display_name)) > 0", name="name_not_blank"),
        CheckConstraint(
            _in("preferred_channel", CONTACT_KINDS, nullable=True), name="channel_valid"
        ),
        CheckConstraint(_in("verification", VERIFICATION), name="verification_valid"),
        CheckConstraint("version > 0", name="version_positive"),
    )


class ContactMethod(Base):
    __tablename__ = "contact_methods"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    contact_id: Mapped[UUID] = mapped_column()
    kind: Mapped[str] = mapped_column(String(10))
    value: Mapped[str] = mapped_column(String(200))
    normalized_value: Mapped[str] = mapped_column(String(200))
    extension: Mapped[str | None] = mapped_column(String(20))
    label: Mapped[str] = mapped_column(String(10), server_default="OTHER")
    priority: Mapped[int] = mapped_column(Integer, server_default="100")
    hours: Mapped[str | None] = mapped_column(String(200))
    timezone: Mapped[str | None] = mapped_column(String(64))
    notes: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    verification: Mapped[str] = mapped_column(String(10), server_default="UNKNOWN")
    __table_args__ = (
        _org_fk("contact_id", "contact_people"),
        CheckConstraint(_in("kind", CONTACT_KINDS), name="kind_valid"),
        CheckConstraint(_in("label", METHOD_LABELS), name="label_valid"),
        CheckConstraint(_in("verification", VERIFICATION), name="verification_valid"),
        CheckConstraint("length(trim(value)) > 0", name="value_not_blank"),
        # One primary per contact and channel (a POC may still have a primary phone and email).
        Index(
            "uq_contact_methods_primary",
            "contact_id",
            "kind",
            unique=True,
            postgresql_where=text("label = 'PRIMARY' AND active"),
        ),
        Index("ix_contact_methods_lookup", "organization_id", "normalized_value"),
    )


class ContactLink(Base):
    """Typed link from a contact to exactly one broker/carrier party, site or driver."""

    __tablename__ = "contact_links"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    contact_id: Mapped[UUID] = mapped_column()
    party_id: Mapped[UUID | None] = mapped_column()
    location_id: Mapped[UUID | None] = mapped_column()
    driver_id: Mapped[UUID | None] = mapped_column()
    purpose: Mapped[str] = mapped_column(String(15), server_default="GENERAL")
    primary_for_purpose: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    is_designated_poc: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        _org_fk("contact_id", "contact_people"),
        _org_fk("party_id", "parties"),
        _org_fk("location_id", "locations"),
        _org_fk("driver_id", "drivers"),
        CheckConstraint(
            "num_nonnulls(party_id, location_id, driver_id) = 1", name="exactly_one_owner"
        ),
        CheckConstraint(_in("purpose", PURPOSES), name="purpose_valid"),
        *(
            Index(
                f"uq_contact_links_primary_{owner}",
                f"{owner}_id",
                "purpose",
                unique=True,
                postgresql_where=text(f"{owner}_id IS NOT NULL AND primary_for_purpose AND active"),
            )
            for owner in ("party", "location", "driver")
        ),
        *(
            Index(
                f"uq_contact_links_{owner}_contact",
                f"{owner}_id",
                "contact_id",
                "purpose",
                unique=True,
                postgresql_where=text(f"{owner}_id IS NOT NULL"),
            )
            for owner in ("party", "location", "driver")
        ),
    )


# ------------------------------------------------------- R2: typed traits catalog


TRAIT_SCOPES = ("VEHICLE", "DRIVER", "PARTY", "LOCATION")
VALUE_TYPES = ("PRESENCE", "PRESENCE_COUNT", "PRESENCE_ITEMS", "CHOICE", "TAG")


class FeatureDefinition(Base):
    """Catalog of typed capabilities and review tags (global, versioned with the code)."""

    __tablename__ = "feature_definitions"
    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    scope: Mapped[str] = mapped_column(String(10))
    label: Mapped[str] = mapped_column(String(100))
    value_type: Mapped[str] = mapped_column(String(20))
    allowed_values: Mapped[list[str] | None] = mapped_column(JSONB)
    number_label: Mapped[str | None] = mapped_column(String(60))
    supports_strength: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    requires_note: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    help_text: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, server_default="100")
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    __table_args__ = (
        CheckConstraint(_in("scope", TRAIT_SCOPES), name="scope_valid"),
        CheckConstraint(_in("value_type", VALUE_TYPES), name="value_type_valid"),
    )


class EntityTrait(Base):
    """One typed value of a catalog definition for exactly one vehicle, driver, party or site.

    Unknown stays null (presence UNKNOWN, quantity null), never 0.
    """

    __tablename__ = "entity_traits"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    code: Mapped[str] = mapped_column(ForeignKey("feature_definitions.code", ondelete="RESTRICT"))
    vehicle_id: Mapped[UUID | None] = mapped_column()
    driver_id: Mapped[UUID | None] = mapped_column()
    party_id: Mapped[UUID | None] = mapped_column()
    location_id: Mapped[UUID | None] = mapped_column()
    presence: Mapped[str | None] = mapped_column(String(10))
    quantity: Mapped[int | None] = mapped_column(Integer)
    items: Mapped[list[str] | None] = mapped_column(JSONB)
    choice: Mapped[str | None] = mapped_column(String(30))
    strength: Mapped[str | None] = mapped_column(String(10))
    number_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    note: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(20), server_default="MANUAL")
    reviewed_on: Mapped[date | None] = mapped_column(Date)
    recorded_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        _org_fk("vehicle_id", "vehicles"),
        _org_fk("driver_id", "drivers"),
        _org_fk("party_id", "parties"),
        _org_fk("location_id", "locations"),
        CheckConstraint(
            "num_nonnulls(vehicle_id, driver_id, party_id, location_id) = 1",
            name="exactly_one_target",
        ),
        CheckConstraint(_in("presence", TRISTATE, nullable=True), name="presence_valid"),
        CheckConstraint(
            _in("strength", ("PREFERRED", "REQUIRED"), nullable=True), name="strength_valid"
        ),
        CheckConstraint("quantity IS NULL OR quantity >= 0", name="quantity_nonnegative"),
        CheckConstraint(
            "quantity IS NULL OR quantity = 0 OR presence = 'YES'", name="quantity_needs_yes"
        ),
        CheckConstraint(
            "presence IS DISTINCT FROM 'NO' OR coalesce(quantity, 0) = 0", name="no_means_zero"
        ),  # fmt: skip
        CheckConstraint("source IN ('MANUAL', 'DEMO_SYNTHETIC', 'REVIEW')", name="source_valid"),
        *(
            Index(
                f"uq_entity_traits_{target}",
                "code",
                f"{target}_id",
                unique=True,
                postgresql_where=text(f"{target}_id IS NOT NULL"),
            )
            for target in ("vehicle", "driver", "party", "location")
        ),
    )


CREDENTIAL_TYPES = ("HAZMAT", "TWIC", "WORK_AUTHORIZATION")
DOCUMENT_STATUS = ("NOT_RECORDED", "PENDING_REVIEW", "VERIFIED", "EXPIRED", "NOT_HELD")
WORK_STATUS = ("US_CITIZEN", "PERMANENT_RESIDENT", "WORK_AUTHORIZED", "NOT_AUTHORIZED", "UNKNOWN")


class DriverCredential(Base):
    """Restricted: work authorization is Admin-only; no document numbers or scans."""

    __tablename__ = "driver_credentials"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    driver_id: Mapped[UUID] = mapped_column()
    credential_type: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    evidence_status: Mapped[str] = mapped_column(String(12), server_default="UNVERIFIED")
    expires_on: Mapped[date | None] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(20), server_default="MANUAL")
    notes: Mapped[str | None] = mapped_column(Text)
    recorded_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("driver_id", "credential_type", name="uq_driver_credentials_type"),
        _org_fk("driver_id", "drivers"),
        CheckConstraint(_in("credential_type", CREDENTIAL_TYPES), name="type_valid"),
        CheckConstraint(
            f"(credential_type = 'WORK_AUTHORIZATION' AND {_in('status', WORK_STATUS)}) OR "
            f"(credential_type <> 'WORK_AUTHORIZATION' AND {_in('status', DOCUMENT_STATUS)})",
            name="status_matches_type",
        ),
        CheckConstraint(
            "evidence_status IN ('UNVERIFIED', 'REVIEWED')", name="evidence_status_valid"
        ),
        CheckConstraint("source IN ('MANUAL', 'DEMO_SYNTHETIC')", name="source_valid"),
    )


class DriverAreaPreference(Base):
    """Allowed / preferred / avoided cities or states (e.g. avoid El Paso, TX and Laredo, TX)."""

    __tablename__ = "driver_area_preferences"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    driver_id: Mapped[UUID] = mapped_column()
    region_kind: Mapped[str] = mapped_column(String(10))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(2))
    mode: Mapped[str] = mapped_column(String(10))
    reason: Mapped[str] = mapped_column(String(20), server_default="OTHER")
    notes: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        _org_fk("driver_id", "drivers"),
        CheckConstraint("region_kind IN ('CITY', 'STATE')", name="region_kind_valid"),
        CheckConstraint("(region_kind = 'CITY') = (city IS NOT NULL)", name="city_matches_kind"),
        CheckConstraint("mode IN ('ALLOW', 'PREFER', 'AVOID')", name="mode_valid"),
        CheckConstraint("reason IN ('BORDER_AREA', 'OTHER')", name="reason_valid"),
        Index(
            "uq_driver_area_preferences_region",
            "driver_id",
            "region_kind",
            text("coalesce(lower(city), '')"),
            "state",
            unique=True,
        ),
    )


# ------------------------------------------------- R3: statuses and crew assignments


STATUS_AXES = {
    "SERVICE": ("AVAILABLE", "MAINTENANCE", "OUT_OF_SERVICE", "UNKNOWN"),
    "MOVEMENT": ("PARKED", "IN_TRANSIT", "AT_STOP", "UNKNOWN"),
    "DUTY": ("RESTING", "IDLE", "DRIVING", "ON_DUTY_NOT_DRIVING", "UNKNOWN"),
    "AVAILABILITY": ("AVAILABLE", "UNAVAILABLE", "UNKNOWN"),
}
VEHICLE_AXES = ("SERVICE", "MOVEMENT")
DRIVER_AXES = ("DUTY", "AVAILABILITY")


def _axis_rule() -> str:
    parts = [
        f"(axis = '{axis}' AND {_in('value', values)})" for axis, values in STATUS_AXES.items()
    ]
    return " OR ".join(parts)


class ResourceStatusEvent(Base):
    """Manual or synthetic status of a vehicle or a driver on one independent axis.

    Not a shipment event: a status never marks pickup, delivery or HOS facts.
    """

    __tablename__ = "resource_status_events"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    vehicle_id: Mapped[UUID | None] = mapped_column()
    driver_id: Mapped[UUID | None] = mapped_column()
    axis: Mapped[str] = mapped_column(String(15))
    value: Mapped[str] = mapped_column(String(25))
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    available_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(20), server_default="MANUAL")
    corrects_event_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("resource_status_events.id", ondelete="RESTRICT")
    )
    recorded_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    __table_args__ = (
        _org_fk("vehicle_id", "vehicles"),
        _org_fk("driver_id", "drivers"),
        CheckConstraint("num_nonnulls(vehicle_id, driver_id) = 1", name="exactly_one_target"),
        CheckConstraint(
            f"(vehicle_id IS NOT NULL AND {_in('axis', VEHICLE_AXES)}) OR "
            f"(driver_id IS NOT NULL AND {_in('axis', DRIVER_AXES)})",
            name="axis_matches_target",
        ),
        CheckConstraint(_axis_rule(), name="value_matches_axis"),
        CheckConstraint("source IN ('MANUAL', 'DEMO_SYNTHETIC')", name="source_valid"),
        Index("ix_resource_status_vehicle", "vehicle_id", "axis", "effective_at"),
        Index("ix_resource_status_driver", "driver_id", "axis", "effective_at"),
    )


CREW_KINDS = ("SOLO", "TRUE_TEAM")
CREW_STATES = ("DRAFT", "PLANNED", "ACTIVE", "ENDED", "CANCELLED")
# Committed intervals (PLANNED, ACTIVE, ENDED) may not overlap for one vehicle or driver.
COMMITTED = "state IN ('PLANNED', 'ACTIVE', 'ENDED')"


class CrewAssignment(Base):
    """Who crews a power unit over an interval: one solo driver or exactly two (true team).

    Current truck/driver on both cards is a projection of this history; there are no
    separate current-driver / current-vehicle columns to keep in sync.
    """

    __tablename__ = "crew_assignments"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    vehicle_id: Mapped[UUID] = mapped_column()
    kind: Mapped[str] = mapped_column(String(10))
    state: Mapped[str] = mapped_column(String(10))
    planned_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    planned_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    actual_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    actual_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    period: Mapped[object | None] = mapped_column(TSTZRANGE)
    reason: Mapped[str | None] = mapped_column(Text)
    end_reason: Mapped[str | None] = mapped_column(Text)
    replaces_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("crew_assignments.id", ondelete="RESTRICT")
    )
    source: Mapped[str] = mapped_column(String(20), server_default="MANUAL")
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        _org_fk("vehicle_id", "vehicles"),
        CheckConstraint(_in("kind", CREW_KINDS), name="kind_valid"),
        CheckConstraint(_in("state", CREW_STATES), name="state_valid"),
        CheckConstraint("source IN ('MANUAL', 'DEMO_SYNTHETIC')", name="source_valid"),
        CheckConstraint(
            "state NOT IN ('PLANNED', 'ACTIVE', 'ENDED') OR period IS NOT NULL",
            name="committed_has_period",
        ),
        CheckConstraint(
            "state NOT IN ('ACTIVE', 'ENDED') OR actual_start IS NOT NULL",
            name="active_has_start",
        ),
        CheckConstraint("state <> 'ENDED' OR actual_end IS NOT NULL", name="ended_has_end"),
        CheckConstraint(
            "actual_end IS NULL OR actual_end > actual_start", name="actual_interval_ordered"
        ),
        CheckConstraint(
            "planned_end IS NULL OR planned_start IS NULL OR planned_end > planned_start",
            name="planned_interval_ordered",
        ),
        CheckConstraint("version > 0", name="version_positive"),
        ExcludeConstraint(
            ("vehicle_id", "="),
            ("period", "&&"),
            name="ex_crew_assignments_vehicle_overlap",
            using="gist",
            where=text(COMMITTED),
        ),
    )


class CrewMember(Base):
    __tablename__ = "crew_assignment_members"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    assignment_id: Mapped[UUID] = mapped_column()
    driver_id: Mapped[UUID] = mapped_column()
    slot: Mapped[str] = mapped_column(String(10))
    # Copies of the assignment's state/period so PostgreSQL can refuse double booking.
    state: Mapped[str] = mapped_column(String(10))
    period: Mapped[object | None] = mapped_column(TSTZRANGE)
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "assignment_id"],
            ["crew_assignments.organization_id", "crew_assignments.id"],
            ondelete="CASCADE",
        ),
        _org_fk("driver_id", "drivers"),
        UniqueConstraint("assignment_id", "driver_id", name="uq_crew_members_driver"),
        UniqueConstraint("assignment_id", "slot", name="uq_crew_members_slot"),
        CheckConstraint("slot IN ('PRIMARY', 'SECONDARY')", name="slot_valid"),
        ExcludeConstraint(
            ("driver_id", "="),
            ("period", "&&"),
            name="ex_crew_members_driver_overlap",
            using="gist",
            where=text(COMMITTED),
        ),
    )


class VehicleCoupling(Base):
    """A tractor pulling a trailer; cargo space comes from the trailer only."""

    __tablename__ = "vehicle_couplings"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    tractor_id: Mapped[UUID] = mapped_column()
    trailer_id: Mapped[UUID] = mapped_column()
    state: Mapped[str] = mapped_column(String(10))
    actual_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actual_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    period: Mapped[object] = mapped_column(TSTZRANGE)
    reason: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(20), server_default="MANUAL")
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    __table_args__ = (
        _org_fk("tractor_id", "vehicles"),
        _org_fk("trailer_id", "vehicles"),
        CheckConstraint("tractor_id <> trailer_id", name="distinct_units"),
        CheckConstraint("state IN ('ACTIVE', 'ENDED')", name="state_valid"),
        CheckConstraint("source IN ('MANUAL', 'DEMO_SYNTHETIC')", name="source_valid"),
        CheckConstraint("actual_end IS NULL OR actual_end > actual_start", name="ordered"),
        ExcludeConstraint(
            ("tractor_id", "="), ("period", "&&"), name="ex_couplings_tractor", using="gist"
        ),
        ExcludeConstraint(
            ("trailer_id", "="), ("period", "&&"), name="ex_couplings_trailer", using="gist"
        ),
    )
