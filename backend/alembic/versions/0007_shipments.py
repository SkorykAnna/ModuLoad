"""Shipments, references, stops, appointment revisions and cargo lines.

Revision ID: 0007_shipments
Revises: 0006_users_roles
"""

import sqlalchemy as sa
from alembic import op

revision = "0007_shipments"
down_revision = "0006_users_roles"
branch_labels = None
depends_on = None

NEW_TABLES = (
    "shipments",
    "shipment_references",
    "shipment_stops",
    "appointments",
    "cargo_lines",
)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def upgrade() -> None:
    op.execute(sa.schema.CreateSequence(sa.Sequence("shipment_number_seq")))
    op.create_table(
        "shipments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("internal_ref", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="DRAFT", nullable=False),
        sa.Column("service_type", sa.String(length=30), server_default="UNKNOWN", nullable=False),
        sa.Column("booking_party_id", sa.Uuid(), nullable=True),
        sa.Column("consolidation_permission", sa.Boolean(), nullable=True),
        sa.Column("split_permission", sa.Boolean(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("origin", sa.String(length=30), server_default="MANUAL", nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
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
            _in(
                "service_type", ("UNKNOWN", "STANDARD", "DIRECT_PARTIAL", "WAREHOUSE_CONSOLIDATION")
            ),
            name=op.f("ck_shipments_service_type_valid"),
        ),
        sa.CheckConstraint(
            _in("status", ("DRAFT", "BOOKED", "ACTIVE", "DELIVERED", "CLOSED", "CANCELLED")),
            name=op.f("ck_shipments_status_valid"),
        ),
        sa.CheckConstraint("version > 0", name=op.f("ck_shipments_version_positive")),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_shipments_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "booking_party_id"],
            ["parties.organization_id", "parties.id"],
            name=op.f("fk_shipments_organization_id_parties"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_shipments_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shipments")),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_shipments_organization_id")),
        sa.UniqueConstraint("organization_id", "internal_ref", name="uq_shipments_internal_ref"),
    )
    op.create_index(
        op.f("ix_shipments_organization_id"), "shipments", ["organization_id"], unique=False
    )
    op.create_table(
        "shipment_references",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("shipment_id", sa.Uuid(), nullable=False),
        sa.Column("ref_type", sa.String(length=20), nullable=False),
        sa.Column("issuer_party_id", sa.Uuid(), nullable=True),
        sa.Column("raw_value", sa.String(length=100), nullable=False),
        sa.Column("normalized_value", sa.String(length=100), nullable=False),
        sa.CheckConstraint(
            "length(normalized_value) > 0",
            name=op.f("ck_shipment_references_normalized_not_blank"),
        ),
        sa.CheckConstraint(
            _in(
                "ref_type",
                ("BROKER_LOAD", "CUSTOMER", "PO", "BOL", "PICKUP", "DELIVERY", "OTHER"),
            ),
            name=op.f("ck_shipment_references_ref_type_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "issuer_party_id"],
            ["parties.organization_id", "parties.id"],
            name=op.f("fk_shipment_references_organization_id_parties"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "shipment_id"],
            ["shipments.organization_id", "shipments.id"],
            name=op.f("fk_shipment_references_organization_id_shipments"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shipment_references")),
    )
    op.create_index(
        "ix_shipment_references_lookup",
        "shipment_references",
        ["organization_id", "normalized_value"],
        unique=False,
    )
    op.create_table(
        "shipment_stops",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("shipment_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("stop_type", sa.String(length=10), nullable=False),
        sa.Column("location_id", sa.Uuid(), nullable=True),
        sa.Column("unresolved_location", sa.String(length=300), nullable=True),
        sa.Column("instructions", sa.Text(), nullable=True),
        sa.Column("service_duration_min", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "location_id IS NOT NULL OR length(trim(coalesce(unresolved_location, ''))) > 0",
            name=op.f("ck_shipment_stops_location_present"),
        ),
        sa.CheckConstraint("sequence > 0", name=op.f("ck_shipment_stops_sequence_positive")),
        sa.CheckConstraint(
            "service_duration_min IS NULL OR service_duration_min >= 0",
            name=op.f("ck_shipment_stops_service_nonnegative"),
        ),
        sa.CheckConstraint(
            "stop_type IN ('PICKUP', 'DELIVERY')", name=op.f("ck_shipment_stops_stop_type_valid")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "location_id"],
            ["locations.organization_id", "locations.id"],
            name=op.f("fk_shipment_stops_organization_id_locations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "shipment_id"],
            ["shipments.organization_id", "shipments.id"],
            name=op.f("fk_shipment_stops_organization_id_shipments"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shipment_stops")),
        sa.UniqueConstraint("shipment_id", "id", name=op.f("uq_shipment_stops_shipment_id")),
        sa.UniqueConstraint(
            "shipment_id",
            "sequence",
            name="uq_shipment_stops_sequence",
            deferrable=True,
            initially="DEFERRED",
        ),
    )
    op.create_table(
        "appointments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("stop_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("local_start", sa.DateTime(timezone=False), nullable=True),
        sa.Column("local_end", sa.DateTime(timezone=False), nullable=True),
        sa.Column("timezone", sa.String(length=64), nullable=True),
        sa.Column("utc_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("utc_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("raw", sa.String(length=200), nullable=True),
        sa.Column("reason", sa.String(length=300), nullable=True),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            _in("kind", ("UNKNOWN", "EXACT", "WINDOW", "BY", "FCFS")),
            name=op.f("ck_appointments_kind_valid"),
        ),
        sa.CheckConstraint("revision > 0", name=op.f("ck_appointments_revision_positive")),
        sa.CheckConstraint(
            "local_start IS NULL OR local_end IS NULL OR local_end >= local_start",
            name=op.f("ck_appointments_window_ordered"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_appointments_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["stop_id"],
            ["shipment_stops.id"],
            name=op.f("fk_appointments_stop_id_shipment_stops"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_appointments")),
        sa.UniqueConstraint("stop_id", "revision", name="uq_appointments_revision"),
    )
    op.create_index(
        "uq_appointments_one_active",
        "appointments",
        ["stop_id"],
        unique=True,
        postgresql_where=sa.text("active"),
    )
    op.create_table(
        "cargo_lines",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("shipment_id", sa.Uuid(), nullable=False),
        sa.Column("pickup_stop_id", sa.Uuid(), nullable=False),
        sa.Column("delivery_stop_id", sa.Uuid(), nullable=False),
        sa.Column("commodity", sa.String(length=200), nullable=True),
        sa.Column("quantity", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("quantity_unit", sa.String(length=10), server_default="PALLET", nullable=False),
        sa.Column("pallets", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("floor_spots", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("linear_in", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("weight_lb", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("stackable", sa.Boolean(), nullable=True),
        sa.Column("raw_quantity", sa.String(length=200), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "pickup_stop_id <> delivery_stop_id", name=op.f("ck_cargo_lines_distinct_stops")
        ),
        sa.CheckConstraint(
            "coalesce(quantity, 0) >= 0 AND coalesce(pallets, 0) >= 0 "
            "AND coalesce(floor_spots, 0) >= 0 AND coalesce(linear_in, 0) >= 0 "
            "AND coalesce(weight_lb, 0) >= 0",
            name=op.f("ck_cargo_lines_measures_nonnegative"),
        ),
        sa.CheckConstraint(
            _in("quantity_unit", ("PALLET", "PIECE", "CARTON", "CRATE", "OTHER")),
            name=op.f("ck_cargo_lines_quantity_unit_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "shipment_id"],
            ["shipments.organization_id", "shipments.id"],
            name=op.f("fk_cargo_lines_organization_id_shipments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["shipment_id", "delivery_stop_id"],
            ["shipment_stops.shipment_id", "shipment_stops.id"],
            name=op.f("fk_cargo_lines_shipment_id_shipment_stops"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["shipment_id", "pickup_stop_id"],
            ["shipment_stops.shipment_id", "shipment_stops.id"],
            name="fk_cargo_lines_pickup_stop",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cargo_lines")),
    )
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
              EXECUTE format('REVOKE ALL ON SEQUENCE shipment_number_seq FROM %I', api_role);
            END IF;
          END LOOP;
        END $$;
        """
    )


def downgrade() -> None:
    raise RuntimeError("Shipment history cannot be dropped without a reviewed migration")
