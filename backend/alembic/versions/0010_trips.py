"""Trips with confirmed/tentative shipments, driver changes and shipment charges (ADR 0015).

Revision ID: 0010_trips
Revises: 0009_addresses
"""

import sqlalchemy as sa
from alembic import op

revision = "0010_trips"
down_revision = "0009_addresses"
branch_labels = None
depends_on = None

NEW_TABLES = ("trips", "trip_shipments", "trip_driver_changes", "shipment_charges")


def upgrade() -> None:
    op.create_unique_constraint(
        op.f("uq_drivers_organization_id"), "drivers", ["organization_id", "id"]
    )
    op.execute(sa.schema.CreateSequence(sa.Sequence("trip_number_seq")))
    op.create_table(
        "trips",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("trip_number", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="PLANNED", nullable=False),
        sa.Column("vehicle_id", sa.Uuid(), nullable=True),
        sa.Column("driver_id", sa.Uuid(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('PLANNED', 'DISPATCHED', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED')",
            name=op.f("ck_trips_status_valid"),
        ),
        sa.CheckConstraint("version > 0", name=op.f("ck_trips_version_positive")),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_trips_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"],
            name=op.f("fk_trips_organization_id_organizations"), ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "vehicle_id"], ["vehicles.organization_id", "vehicles.id"],
            name=op.f("fk_trips_organization_id_vehicles"), ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "driver_id"], ["drivers.organization_id", "drivers.id"],
            name=op.f("fk_trips_organization_id_drivers"), ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trips")),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_trips_organization_id")),
        sa.UniqueConstraint("organization_id", "trip_number", name="uq_trips_trip_number"),
    )  # fmt: skip
    op.create_index(op.f("ix_trips_organization_id"), "trips", ["organization_id"])
    op.create_table(
        "trip_shipments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("trip_id", sa.Uuid(), nullable=False),
        sa.Column("shipment_id", sa.Uuid(), nullable=False),
        sa.Column("commitment", sa.String(length=20), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "commitment IN ('CONFIRMED', 'TENTATIVE')",
            name=op.f("ck_trip_shipments_commitment_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "trip_id"], ["trips.organization_id", "trips.id"],
            name=op.f("fk_trip_shipments_organization_id_trips"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "shipment_id"], ["shipments.organization_id", "shipments.id"],
            name=op.f("fk_trip_shipments_organization_id_shipments"), ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trip_shipments")),
        sa.UniqueConstraint("shipment_id", name="uq_trip_shipments_shipment"),
    )  # fmt: skip
    op.create_index(op.f("ix_trip_shipments_trip_id"), "trip_shipments", ["trip_id"])
    op.create_table(
        "trip_driver_changes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("trip_id", sa.Uuid(), nullable=False),
        sa.Column("from_driver_id", sa.Uuid(), nullable=True),
        sa.Column("to_driver_id", sa.Uuid(), nullable=True),
        sa.Column("from_vehicle_id", sa.Uuid(), nullable=True),
        sa.Column("to_vehicle_id", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.String(length=30), nullable=False),
        sa.Column("location_text", sa.String(length=300), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "reason IN ('BREAKDOWN', 'LOAD_SOLD', 'HOS', 'DRIVER_UNAVAILABLE', 'OTHER')",
            name=op.f("ck_trip_driver_changes_reason_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["users.id"], name=op.f("fk_trip_driver_changes_actor_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "trip_id"], ["trips.organization_id", "trips.id"],
            name=op.f("fk_trip_driver_changes_organization_id_trips"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trip_driver_changes")),
    )  # fmt: skip
    op.create_index(op.f("ix_trip_driver_changes_trip_id"), "trip_driver_changes", ["trip_id"])
    op.create_table(
        "shipment_charges",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("shipment_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("label", sa.String(length=100), nullable=True),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default="USD", nullable=False),
        sa.Column("source", sa.String(length=20), server_default="MANUAL", nullable=False),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "kind IN ('LINEHAUL', 'ACCESSORIAL', 'TONU')",
            name=op.f("ck_shipment_charges_kind_valid"),
        ),
        sa.CheckConstraint(
            "source IN ('MANUAL', 'RATECON')", name=op.f("ck_shipment_charges_source_valid")
        ),
        sa.CheckConstraint("currency = 'USD'", name=op.f("ck_shipment_charges_currency_usd")),
        sa.CheckConstraint("amount >= 0", name=op.f("ck_shipment_charges_amount_not_negative")),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["users.id"], name=op.f("fk_shipment_charges_actor_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "shipment_id"], ["shipments.organization_id", "shipments.id"],
            name=op.f("fk_shipment_charges_organization_id_shipments"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shipment_charges")),
    )  # fmt: skip
    op.create_index(op.f("ix_shipment_charges_shipment_id"), "shipment_charges", ["shipment_id"])
    for table in NEW_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    tables = ", ".join(NEW_TABLES)
    op.execute(
        f"""
        DO $$
        DECLARE api_role text;
        BEGIN
          FOREACH api_role IN ARRAY ARRAY['anon', 'authenticated'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = api_role) THEN
              EXECUTE format('REVOKE ALL ON {tables} FROM %I', api_role);
              EXECUTE format('REVOKE ALL ON SEQUENCE trip_number_seq FROM %I', api_role);
            END IF;
          END LOOP;
        END $$;
        """
    )


def downgrade() -> None:
    for table in reversed(NEW_TABLES):
        op.drop_table(table)
    op.execute(sa.schema.DropSequence(sa.Sequence("trip_number_seq")))
    op.drop_constraint(op.f("uq_drivers_organization_id"), "drivers", type_="unique")
