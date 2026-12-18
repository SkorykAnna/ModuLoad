"""Organization-scoped reference data and local access. No freight/custody tables."""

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
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import Base

EMAIL_CHECK = "email IS NULL OR email ~ '^[^@[:space:]]+@[^@[:space:]]+[.][^@[:space:]]+$'"


class User(Base):
    __tablename__ = "users"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    username: Mapped[str] = mapped_column(String(100), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    password_change_required: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # Per-user UI appearance (ADR 0014): LIGHT, DARK or SYSTEM (follow the device).
    ui_theme: Mapped[str] = mapped_column(String(10), server_default=text("'SYSTEM'"))
    # Shown in the account menu and the user list (ADR 0023). Nothing is ever emailed.
    full_name: Mapped[str | None] = mapped_column(String(100))
    email: Mapped[str | None] = mapped_column(String(254))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("ui_theme IN ('LIGHT', 'DARK', 'SYSTEM')", name="ui_theme_known"),
        CheckConstraint(EMAIL_CHECK, name="email_format"),
    )


class Membership(Base):
    __tablename__ = "memberships"
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True
    )
    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), primary_key=True
    )
    roles: Mapped[list[str]] = mapped_column(JSONB)
    # True: every facility of the organization; False: only rows in membership_facilities.
    all_facilities: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    __table_args__ = (
        CheckConstraint(
            "jsonb_typeof(roles) = 'array' AND jsonb_array_length(roles) > 0",
            name="roles_nonempty",
        ),
        CheckConstraint(
            'roles <@ \'["OWNER", "ADMIN", "DISPATCHER", "ACCOUNTING", "HR", '
            '"SAFETY", "WAREHOUSE", "READ_ONLY"]\'::jsonb',
            name="roles_known",
        ),
        # One owner per organization (ADR 0022); ownership moves only by transfer.
        Index(
            "uq_memberships_one_owner",
            "organization_id",
            unique=True,
            postgresql_where=text("roles ? 'OWNER'"),
        ),
    )


class MembershipFacility(Base):
    __tablename__ = "membership_facilities"
    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID] = mapped_column(primary_key=True)
    location_id: Mapped[UUID] = mapped_column(primary_key=True)
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "organization_id"],
            ["memberships.user_id", "memberships.organization_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "location_id"],
            ["locations.organization_id", "locations.id"],
            ondelete="RESTRICT",
        ),
    )


class LoginThrottle(Base):
    """Failed sign-in counters keyed by a SHA-256 of username or client address."""

    __tablename__ = "login_throttle"
    key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    failures: Mapped[int] = mapped_column(Integer)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint("failures >= 0", name="failures_nonnegative"),)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column()
    organization_id: Mapped[UUID] = mapped_column()
    csrf_token: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "organization_id"],
            ["memberships.user_id", "memberships.organization_id"],
            ondelete="RESTRICT",
        ),
    )


class ReferenceRecord(Base):
    __abstract__ = True
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    origin: Mapped[str] = mapped_column(String(30), server_default="MANUAL")
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Party(ReferenceRecord):
    __tablename__ = "parties"
    roles: Mapped[list[str]] = mapped_column(JSONB)
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint("version > 0", name="version_positive"),
        CheckConstraint(
            "jsonb_typeof(roles) = 'array' AND jsonb_array_length(roles) > 0", name="roles_nonempty"
        ),
    )


class Location(ReferenceRecord):
    __tablename__ = "locations"
    kind: Mapped[str] = mapped_column(String(20))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(2))
    timezone: Mapped[str | None] = mapped_column(String(64))
    address_line: Mapped[str | None] = mapped_column(String(200))
    address_line2: Mapped[str | None] = mapped_column(String(100))
    postal_code: Mapped[str | None] = mapped_column(String(10))
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    # GEOCODED: matched from the full address (ADR 0012); NOT_FOUND / FAILED: lookup gave no
    # match / did not answer; NONE: incomplete address; MANUAL: legacy typed coordinates.
    # DEMO_POINT: authored approximate synthetic point for demo sites (ADR 0018); the street
    # address is fictional and not verified at those coordinates.
    geocode_status: Mapped[str] = mapped_column(String(10), server_default="NONE")
    geocode_source: Mapped[str | None] = mapped_column(String(200))
    coordinate_precision: Mapped[str | None] = mapped_column(String(30))
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint("version > 0", name="version_positive"),
        CheckConstraint("kind IN ('CITY', 'FACILITY', 'UNRESOLVED')", name="valid_kind"),
        CheckConstraint("(latitude IS NULL) = (longitude IS NULL)", name="coordinates_paired"),
        CheckConstraint(
            "latitude IS NULL OR (latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)",
            name="coordinates_range",
        ),
        CheckConstraint(
            "geocode_status IN ('NONE', 'MANUAL', 'GEOCODED', 'NOT_FOUND', 'FAILED', 'DEMO_POINT') "
            "AND (geocode_status IN ('MANUAL', 'GEOCODED', 'DEMO_POINT')) = (latitude IS NOT NULL)",
            name="geocode_status_valid",
        ),
        CheckConstraint(
            "postal_code IS NULL OR postal_code ~ '^[0-9]{5}(-[0-9]{4})?$'",
            name="postal_code_format",
        ),
        CheckConstraint(
            "coordinate_precision IS NULL OR coordinate_precision IN "
            "('ADDRESS_RANGE', 'ROOFTOP', 'APPROXIMATE_CITY_POINT', 'UNKNOWN')",
            name="precision_valid",
        ),
    )


class EquipmentMeasures:
    category: Mapped[str] = mapped_column(String(30), server_default="UNKNOWN")
    nominal_length_in: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    internal_length_in: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    internal_width_in: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    internal_height_in: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    door_width_in: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    door_height_in: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    wheel_well_width_in: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    floor_spots: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    payload_lb: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    gvwr_lb: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    gcwr_lb: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    measurement_status: Mapped[str] = mapped_column(String(30), server_default="UNVERIFIED")
    measurement_source: Mapped[str | None] = mapped_column(String(1000))
    reviewed_on: Mapped[date | None] = mapped_column(Date)


def equipment_constraints() -> tuple[CheckConstraint, ...]:
    return (
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint("version > 0", name="version_positive"),
        CheckConstraint(
            "category IN ('UNKNOWN', 'TRAILER', 'TRACTOR', 'STRAIGHT_TRUCK', "
            "'SMALL_STRAIGHT', 'SPRINTER', 'CARGO_VAN')",
            name="category_valid",
        ),
        CheckConstraint(
            "measurement_status IN ('UNVERIFIED', 'CATALOG', 'UNIT_CONFIRMED')",
            name="measurement_status_valid",
        ),
        CheckConstraint(
            "measurement_status = 'UNVERIFIED' OR "
            "(measurement_source IS NOT NULL AND length(trim(measurement_source)) > 0 "
            "AND reviewed_on IS NOT NULL)",
            name="measurement_evidence_required",
        ),
        *(
            CheckConstraint(f"{field} IS NULL OR {field} > 0", name=f"{field}_positive")
            for field in (
                "nominal_length_in",
                "internal_length_in",
                "internal_width_in",
                "internal_height_in",
                "door_width_in",
                "door_height_in",
                "wheel_well_width_in",
                "floor_spots",
                "payload_lb",
                "gvwr_lb",
                "gcwr_lb",
            )
        ),
    )


class EquipmentProfile(EquipmentMeasures, ReferenceRecord):
    __tablename__ = "equipment_profiles"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        *equipment_constraints(),
    )


def resource_constraints() -> tuple[CheckConstraint | ForeignKeyConstraint, ...]:
    return (
        CheckConstraint("ownership IN ('COMPANY', 'CONTRACTED')", name="ownership_valid"),
        CheckConstraint(
            "ownership <> 'CONTRACTED' OR carrier_party_id IS NOT NULL",
            name="contracted_carrier_required",
        ),
        ForeignKeyConstraint(
            ["organization_id", "carrier_party_id"],
            ["parties.organization_id", "parties.id"],
            ondelete="RESTRICT",
        ),
    )


class Driver(ReferenceRecord):
    __tablename__ = "drivers"
    ownership: Mapped[str] = mapped_column(String(20))
    carrier_party_id: Mapped[UUID | None] = mapped_column(index=True)
    pay_type: Mapped[str | None] = mapped_column(String(20))
    pay_rate: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint(
            "pay_type IS NULL OR pay_type IN ('PER_MILE', 'PERCENT', 'FLAT_PER_LOAD')",
            name="pay_type_valid",
        ),
        CheckConstraint("(pay_type IS NULL) = (pay_rate IS NULL)", name="pay_pair"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint("version > 0", name="version_positive"),
        *resource_constraints(),
    )


class Vehicle(EquipmentMeasures, ReferenceRecord):
    __tablename__ = "vehicles"
    ownership: Mapped[str] = mapped_column(String(20))
    carrier_party_id: Mapped[UUID | None] = mapped_column(index=True)
    profile_id: Mapped[UUID | None] = mapped_column(index=True)
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        *equipment_constraints(),
        *resource_constraints(),
        ForeignKeyConstraint(
            ["organization_id", "profile_id"],
            ["equipment_profiles.organization_id", "equipment_profiles.id"],
            ondelete="RESTRICT",
        ),
    )


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT")
    )
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[UUID] = mapped_column()
    action: Mapped[str] = mapped_column(String(30))
    entity_version: Mapped[int] = mapped_column(Integer)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class CommandReceipt(Base):
    __tablename__ = "command_receipts"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column()
    organization_id: Mapped[UUID] = mapped_column()
    key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict[str, object]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", "key"),
        ForeignKeyConstraint(
            ["user_id", "organization_id"],
            ["memberships.user_id", "memberships.organization_id"],
            ondelete="RESTRICT",
        ),
    )
