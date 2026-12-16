"""Shipment requirements, carrier assignments, planned distance, piece sizes and the
demo scenario manifest (ADR 0018, R4–R5).

Revision ID: 0014_scenarios
Revises: 0013_directories
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.schema import CreateIndex, CreateTable, DropTable

from app.db.snapshots import r0014

revision = "0014_scenarios"
down_revision = "0013_directories"
branch_labels = None
depends_on = None

TABLES = ("shipment_requirements", "shipment_carrier_assignments", "demo_scenario_manifests")


def upgrade() -> None:
    op.add_column(
        "shipments",
        sa.Column("booking_label", sa.String(10), server_default="UNKNOWN", nullable=False),
    )
    op.add_column("shipments", sa.Column("planned_distance_mi", sa.Numeric(10, 1), nullable=True))
    op.add_column("shipments", sa.Column("distance_source", sa.String(20), nullable=True))
    op.add_column(
        "shipments", sa.Column("distance_as_of", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_shipments_booking_label_valid"),
        "shipments",
        "booking_label IN ('FTL', 'LTL', 'PARTIAL', 'UNKNOWN')",
    )
    op.create_check_constraint(
        op.f("ck_shipments_distance_source_valid"),
        "shipments",
        "distance_source IS NULL OR distance_source IN "
        "('MANUAL_ESTIMATE', 'DEMO_SYNTHETIC', 'ROUTING_PROVIDER')",
    )
    op.create_check_constraint(
        op.f("ck_shipments_distance_pair"),
        "shipments",
        "(planned_distance_mi IS NULL) = (distance_source IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_shipments_distance_nonnegative"),
        "shipments",
        "planned_distance_mi IS NULL OR planned_distance_mi >= 0",
    )
    for column in ("piece_length_in", "piece_width_in", "piece_height_in"):
        op.add_column("cargo_lines", sa.Column(column, sa.Numeric(10, 2), nullable=True))
    op.create_check_constraint(
        op.f("ck_cargo_lines_piece_positive"),
        "cargo_lines",
        "coalesce(piece_length_in, 1) > 0 AND coalesce(piece_width_in, 1) > 0 "
        "AND coalesce(piece_height_in, 1) > 0",
    )
    tables = r0014.Base.metadata.tables
    for name in TABLES:
        table = tables[name]
        op.execute(CreateTable(table))
        for index in sorted(table.indexes, key=lambda item: item.name or ""):
            op.execute(CreateIndex(index))


def downgrade() -> None:
    tables = r0014.Base.metadata.tables
    for name in reversed(TABLES):
        op.execute(DropTable(tables[name]))
    op.drop_constraint(op.f("ck_cargo_lines_piece_positive"), "cargo_lines", type_="check")
    for column in ("piece_height_in", "piece_width_in", "piece_length_in"):
        op.drop_column("cargo_lines", column)
    for name in ("distance_nonnegative", "distance_pair", "distance_source_valid",
                 "booking_label_valid"):  # fmt: skip
        op.drop_constraint(op.f(f"ck_shipments_{name}"), "shipments", type_="check")
    for column in ("distance_as_of", "distance_source", "planned_distance_mi", "booking_label"):
        op.drop_column("shipments", column)
