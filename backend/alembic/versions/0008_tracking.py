"""Location coordinates and provider-neutral tracking.

Revision ID: 0008_tracking
Revises: 0007_shipments
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008_tracking"
down_revision = "0007_shipments"
branch_labels = None
depends_on = None

NEW_TABLES = ("tracking_sessions", "tracking_events")


def upgrade() -> None:
    op.add_column("locations", sa.Column("address_line", sa.String(length=200), nullable=True))
    op.add_column("locations", sa.Column("postal_code", sa.String(length=10), nullable=True))
    op.add_column(
        "locations", sa.Column("latitude", sa.Numeric(precision=9, scale=6), nullable=True)
    )
    op.add_column(
        "locations", sa.Column("longitude", sa.Numeric(precision=9, scale=6), nullable=True)
    )
    op.add_column(
        "locations",
        sa.Column("geocode_status", sa.String(length=10), server_default="NONE", nullable=False),
    )
    op.add_column("locations", sa.Column("geocode_source", sa.String(length=200), nullable=True))
    op.create_check_constraint(
        op.f("ck_locations_coordinates_paired"),
        "locations",
        "(latitude IS NULL) = (longitude IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_locations_coordinates_range"),
        "locations",
        "latitude IS NULL OR (latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)",
    )
    op.create_check_constraint(
        op.f("ck_locations_geocode_status_valid"),
        "locations",
        "geocode_status IN ('NONE', 'MANUAL', 'GEOCODED') "
        "AND (geocode_status = 'NONE') = (latitude IS NULL)",
    )
    op.create_unique_constraint(
        op.f("uq_vehicles_organization_id"), "vehicles", ["organization_id", "id"]
    )
    op.create_table(
        "tracking_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("shipment_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="ACTIVE", nullable=False),
        sa.Column("external_id", sa.String(length=100), nullable=False),
        sa.Column("vehicle_id", sa.Uuid(), nullable=True),
        sa.Column("progress", sa.Integer(), server_default="0", nullable=False),
        sa.Column("simulated", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("started_by", sa.Uuid(), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("progress >= 0", name=op.f("ck_tracking_sessions_progress_nonnegative")),
        sa.CheckConstraint(
            "provider IN ('MACROPOINT_SIM', 'TRUCKER_TOOLS_SIM', 'ELD_SIM')",
            name=op.f("ck_tracking_sessions_provider_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'STOPPED')", name=op.f("ck_tracking_sessions_status_valid")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "shipment_id"],
            ["shipments.organization_id", "shipments.id"],
            name=op.f("fk_tracking_sessions_organization_id_shipments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "vehicle_id"],
            ["vehicles.organization_id", "vehicles.id"],
            name=op.f("fk_tracking_sessions_organization_id_vehicles"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["started_by"],
            ["users.id"],
            name=op.f("fk_tracking_sessions_started_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tracking_sessions")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_tracking_sessions_organization_id")
        ),
        sa.UniqueConstraint("provider", "external_id", name="uq_tracking_sessions_external"),
    )
    op.create_index(
        "uq_tracking_sessions_one_active",
        "tracking_sessions",
        ["shipment_id"],
        unique=True,
        postgresql_where=sa.text("status = 'ACTIVE'"),
    )
    op.create_table(
        "tracking_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("shipment_id", sa.Uuid(), nullable=False),
        sa.Column("stop_id", sa.Uuid(), nullable=True),
        sa.Column("event_type", sa.String(length=10), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("latitude", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("longitude", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("eta_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column("external_id", sa.String(length=100), nullable=False),
        sa.Column("raw", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint(
            "event_type IN ('PING', 'ARRIVED', 'DEPARTED')",
            name=op.f("ck_tracking_events_event_type_valid"),
        ),
        sa.CheckConstraint(
            "latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180",
            name=op.f("ck_tracking_events_coordinates_range"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "session_id"],
            ["tracking_sessions.organization_id", "tracking_sessions.id"],
            name=op.f("fk_tracking_events_organization_id_tracking_sessions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["shipment_id", "stop_id"],
            ["shipment_stops.shipment_id", "shipment_stops.id"],
            name=op.f("fk_tracking_events_shipment_id_shipment_stops"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tracking_events")),
        sa.UniqueConstraint("session_id", "external_id", name="uq_tracking_events_external"),
    )
    op.create_index(
        "ix_tracking_events_shipment_time",
        "tracking_events",
        ["shipment_id", "occurred_at"],
        unique=False,
    )
    for table in NEW_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        DO $$
        DECLARE api_role text;
        BEGIN
          FOREACH api_role IN ARRAY ARRAY['anon', 'authenticated'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = api_role) THEN
              EXECUTE format('REVOKE ALL ON tracking_sessions, tracking_events FROM %I', api_role);
            END IF;
          END LOOP;
        END $$;
        """
    )


def downgrade() -> None:
    raise RuntimeError("Tracking history cannot be dropped without a reviewed migration")
