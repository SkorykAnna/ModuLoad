"""mixed_fleet_resources

Revision ID: 0003_fleet
Revises: 0002_references
"""

import sqlalchemy as sa
from alembic import op

revision = "0003_fleet"
down_revision = "0002_references"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Composite FKs below need these unique keys first.
    op.create_unique_constraint(
        op.f("uq_equipment_profiles_organization_id"),
        "equipment_profiles",
        ["organization_id", "id"],
    )
    op.create_unique_constraint(
        op.f("uq_parties_organization_id"), "parties", ["organization_id", "id"]
    )
    op.create_table(
        "drivers",
        sa.Column("ownership", sa.String(length=20), nullable=False),
        sa.Column("carrier_party_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("origin", sa.String(length=30), server_default="MANUAL", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "ownership <> 'CONTRACTED' OR carrier_party_id IS NOT NULL",
            name=op.f("ck_drivers_contracted_carrier_required"),
        ),
        sa.CheckConstraint(
            "ownership IN ('COMPANY', 'CONTRACTED')", name=op.f("ck_drivers_ownership_valid")
        ),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_drivers_name_not_blank")),
        sa.CheckConstraint("version > 0", name=op.f("ck_drivers_version_positive")),
        sa.ForeignKeyConstraint(
            ["organization_id", "carrier_party_id"],
            ["parties.organization_id", "parties.id"],
            name=op.f("fk_drivers_organization_id_parties"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_drivers_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_drivers")),
    )
    op.create_index(
        op.f("ix_drivers_carrier_party_id"), "drivers", ["carrier_party_id"], unique=False
    )
    op.create_index(
        op.f("ix_drivers_organization_id"), "drivers", ["organization_id"], unique=False
    )
    op.create_table(
        "vehicles",
        sa.Column("ownership", sa.String(length=20), nullable=False),
        sa.Column("carrier_party_id", sa.Uuid(), nullable=True),
        sa.Column("profile_id", sa.Uuid(), nullable=True),
        sa.Column("category", sa.String(length=30), server_default="UNKNOWN", nullable=False),
        sa.Column("nominal_length_in", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("internal_length_in", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("internal_width_in", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("internal_height_in", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("door_width_in", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("door_height_in", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("wheel_well_width_in", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("floor_spots", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("payload_lb", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("gvwr_lb", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("gcwr_lb", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column(
            "measurement_status", sa.String(length=30), server_default="UNVERIFIED", nullable=False
        ),
        sa.Column("measurement_source", sa.String(length=1000), nullable=True),
        sa.Column("reviewed_on", sa.Date(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("origin", sa.String(length=30), server_default="MANUAL", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "category IN ('UNKNOWN', 'TRAILER', 'TRACTOR', 'STRAIGHT_TRUCK', "
            "'SMALL_STRAIGHT', 'SPRINTER', 'CARGO_VAN')",
            name=op.f("ck_vehicles_category_valid"),
        ),
        sa.CheckConstraint(
            "measurement_status = 'UNVERIFIED' OR (measurement_source IS NOT NULL "
            "AND length(trim(measurement_source)) > 0 AND reviewed_on IS NOT NULL)",
            name=op.f("ck_vehicles_measurement_evidence_required"),
        ),
        sa.CheckConstraint(
            "measurement_status IN ('UNVERIFIED', 'CATALOG', 'UNIT_CONFIRMED')",
            name=op.f("ck_vehicles_measurement_status_valid"),
        ),
        sa.CheckConstraint(
            "ownership <> 'CONTRACTED' OR carrier_party_id IS NOT NULL",
            name=op.f("ck_vehicles_contracted_carrier_required"),
        ),
        sa.CheckConstraint(
            "ownership IN ('COMPANY', 'CONTRACTED')", name=op.f("ck_vehicles_ownership_valid")
        ),
        sa.CheckConstraint(
            "door_height_in IS NULL OR door_height_in > 0",
            name=op.f("ck_vehicles_door_height_in_positive"),
        ),
        sa.CheckConstraint(
            "door_width_in IS NULL OR door_width_in > 0",
            name=op.f("ck_vehicles_door_width_in_positive"),
        ),
        sa.CheckConstraint(
            "floor_spots IS NULL OR floor_spots > 0", name=op.f("ck_vehicles_floor_spots_positive")
        ),
        sa.CheckConstraint(
            "gcwr_lb IS NULL OR gcwr_lb > 0", name=op.f("ck_vehicles_gcwr_lb_positive")
        ),
        sa.CheckConstraint(
            "gvwr_lb IS NULL OR gvwr_lb > 0", name=op.f("ck_vehicles_gvwr_lb_positive")
        ),
        sa.CheckConstraint(
            "internal_height_in IS NULL OR internal_height_in > 0",
            name=op.f("ck_vehicles_internal_height_in_positive"),
        ),
        sa.CheckConstraint(
            "internal_length_in IS NULL OR internal_length_in > 0",
            name=op.f("ck_vehicles_internal_length_in_positive"),
        ),
        sa.CheckConstraint(
            "internal_width_in IS NULL OR internal_width_in > 0",
            name=op.f("ck_vehicles_internal_width_in_positive"),
        ),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_vehicles_name_not_blank")),
        sa.CheckConstraint(
            "nominal_length_in IS NULL OR nominal_length_in > 0",
            name=op.f("ck_vehicles_nominal_length_in_positive"),
        ),
        sa.CheckConstraint(
            "payload_lb IS NULL OR payload_lb > 0", name=op.f("ck_vehicles_payload_lb_positive")
        ),
        sa.CheckConstraint("version > 0", name=op.f("ck_vehicles_version_positive")),
        sa.CheckConstraint(
            "wheel_well_width_in IS NULL OR wheel_well_width_in > 0",
            name=op.f("ck_vehicles_wheel_well_width_in_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "carrier_party_id"],
            ["parties.organization_id", "parties.id"],
            name=op.f("fk_vehicles_organization_id_parties"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "profile_id"],
            ["equipment_profiles.organization_id", "equipment_profiles.id"],
            name=op.f("fk_vehicles_organization_id_equipment_profiles"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_vehicles_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vehicles")),
    )
    op.create_index(
        op.f("ix_vehicles_carrier_party_id"), "vehicles", ["carrier_party_id"], unique=False
    )
    op.create_index(
        op.f("ix_vehicles_organization_id"), "vehicles", ["organization_id"], unique=False
    )
    op.create_index(op.f("ix_vehicles_profile_id"), "vehicles", ["profile_id"], unique=False)
    op.add_column(
        "equipment_profiles",
        sa.Column("category", sa.String(length=30), server_default="UNKNOWN", nullable=False),
    )
    op.add_column(
        "equipment_profiles",
        sa.Column("internal_height_in", sa.Numeric(precision=10, scale=2), nullable=True),
    )
    op.add_column(
        "equipment_profiles",
        sa.Column("door_width_in", sa.Numeric(precision=10, scale=2), nullable=True),
    )
    op.add_column(
        "equipment_profiles",
        sa.Column("door_height_in", sa.Numeric(precision=10, scale=2), nullable=True),
    )
    op.add_column(
        "equipment_profiles",
        sa.Column("wheel_well_width_in", sa.Numeric(precision=10, scale=2), nullable=True),
    )
    op.add_column(
        "equipment_profiles", sa.Column("gvwr_lb", sa.Numeric(precision=12, scale=2), nullable=True)
    )
    op.add_column(
        "equipment_profiles", sa.Column("gcwr_lb", sa.Numeric(precision=12, scale=2), nullable=True)
    )
    op.add_column(
        "equipment_profiles",
        sa.Column(
            "measurement_status", sa.String(length=30), server_default="UNVERIFIED", nullable=False
        ),
    )
    op.add_column(
        "equipment_profiles", sa.Column("measurement_source", sa.String(length=1000), nullable=True)
    )
    op.add_column("equipment_profiles", sa.Column("reviewed_on", sa.Date(), nullable=True))


def downgrade() -> None:
    raise RuntimeError("Destructive rollback requires a reviewed migration and explicit approval")
