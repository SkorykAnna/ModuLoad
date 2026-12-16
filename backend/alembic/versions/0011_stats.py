"""Loaded/trip miles, driver pay terms and payable charges for dashboards (ADR 0016).

Revision ID: 0011_stats
Revises: 0010_trips
"""

import sqlalchemy as sa
from alembic import op

revision = "0011_stats"
down_revision = "0010_trips"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shipments", sa.Column("loaded_miles", sa.Numeric(10, 1), nullable=True))
    op.add_column("shipments", sa.Column("miles_source", sa.String(length=10), nullable=True))
    op.create_check_constraint(
        op.f("ck_shipments_miles_source_valid"),
        "shipments",
        "miles_source IS NULL OR miles_source IN ('MANUAL', 'RATECON', 'ROUTE')",
    )
    op.create_check_constraint(
        op.f("ck_shipments_miles_pair"),
        "shipments",
        "(loaded_miles IS NULL) = (miles_source IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_shipments_miles_not_negative"),
        "shipments",
        "loaded_miles IS NULL OR loaded_miles >= 0",
    )
    op.add_column("trips", sa.Column("miles", sa.Numeric(10, 1), nullable=True))
    op.create_check_constraint(
        op.f("ck_trips_miles_not_negative"), "trips", "miles IS NULL OR miles >= 0"
    )
    op.add_column("drivers", sa.Column("pay_type", sa.String(length=20), nullable=True))
    op.add_column("drivers", sa.Column("pay_rate", sa.Numeric(12, 4), nullable=True))
    op.create_check_constraint(
        op.f("ck_drivers_pay_type_valid"),
        "drivers",
        "pay_type IS NULL OR pay_type IN ('PER_MILE', 'PERCENT', 'FLAT_PER_LOAD')",
    )
    op.create_check_constraint(
        op.f("ck_drivers_pay_pair"), "drivers", "(pay_type IS NULL) = (pay_rate IS NULL)"
    )
    op.add_column(
        "shipment_charges",
        sa.Column("direction", sa.String(length=10), server_default="RECEIVABLE", nullable=False),
    )
    op.drop_constraint(op.f("ck_shipment_charges_kind_valid"), "shipment_charges", type_="check")
    op.create_check_constraint(
        op.f("ck_shipment_charges_kind_valid"),
        "shipment_charges",
        "kind IN ('LINEHAUL', 'ACCESSORIAL', 'TONU', 'WAREHOUSE', 'OTHER_COST')",
    )
    op.create_check_constraint(
        op.f("ck_shipment_charges_direction_valid"),
        "shipment_charges",
        "direction IN ('RECEIVABLE', 'PAYABLE')",
    )
    op.create_check_constraint(
        op.f("ck_shipment_charges_direction_matches_kind"),
        "shipment_charges",
        "(direction = 'PAYABLE') = (kind IN ('WAREHOUSE', 'OTHER_COST'))",
    )


def downgrade() -> None:
    op.execute("DELETE FROM shipment_charges WHERE direction = 'PAYABLE'")
    op.drop_constraint(
        op.f("ck_shipment_charges_direction_matches_kind"), "shipment_charges", type_="check"
    )
    op.drop_constraint(
        op.f("ck_shipment_charges_direction_valid"), "shipment_charges", type_="check"
    )
    op.drop_constraint(op.f("ck_shipment_charges_kind_valid"), "shipment_charges", type_="check")
    op.create_check_constraint(
        op.f("ck_shipment_charges_kind_valid"),
        "shipment_charges",
        "kind IN ('LINEHAUL', 'ACCESSORIAL', 'TONU')",
    )
    op.drop_column("shipment_charges", "direction")
    op.drop_constraint(op.f("ck_drivers_pay_pair"), "drivers", type_="check")
    op.drop_constraint(op.f("ck_drivers_pay_type_valid"), "drivers", type_="check")
    op.drop_column("drivers", "pay_rate")
    op.drop_column("drivers", "pay_type")
    op.drop_constraint(op.f("ck_trips_miles_not_negative"), "trips", type_="check")
    op.drop_column("trips", "miles")
    for name in ("miles_not_negative", "miles_pair", "miles_source_valid"):
        op.drop_constraint(op.f(f"ck_shipments_{name}"), "shipments", type_="check")
    op.drop_column("shipments", "miles_source")
    op.drop_column("shipments", "loaded_miles")
