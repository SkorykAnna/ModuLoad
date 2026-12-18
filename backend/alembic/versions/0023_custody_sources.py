"""Where received freight came from, and warehouse stock behind local legs (ADR 0025).

Revision ID: 0023_custody_sources
Revises: 0022_protect_all_tables

- warehouse_receipts.source: DIRECT (from outside our tracked transport), LEG (a local leg),
  TRIP (a trip delivered it to this site) or RETURN (refused freight returned from a trip).
  Existing rows are classified from what they already record: a leg means LEG, the note that
  execution writes for returns means RETURN, anything else stays DIRECT.
- warehouse_receipts.allocation_id: the trip allocation for TRIP and new RETURN receipts.
- transport_legs.unit_id / reservation_id: a leg that leaves one of our warehouses takes its
  freight from a handling unit through a reservation, like a trip allocation does.
All changes are additive; no row is removed or rewritten beyond the classification above.
"""

import sqlalchemy as sa
from alembic import op

revision = "0023_custody_sources"
down_revision = "0022_protect_all_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "warehouse_receipts",
        sa.Column("source", sa.String(length=10), server_default="DIRECT", nullable=False),
    )
    op.add_column("warehouse_receipts", sa.Column("allocation_id", sa.Uuid(), nullable=True))
    op.execute("UPDATE warehouse_receipts SET source = 'LEG' WHERE leg_id IS NOT NULL")
    op.execute(
        "UPDATE warehouse_receipts SET source = 'RETURN' "
        "WHERE leg_id IS NULL AND notes LIKE 'Returned from trip %'"
    )
    op.create_check_constraint(
        op.f("ck_warehouse_receipts_source_valid"),
        "warehouse_receipts",
        "source IN ('DIRECT', 'LEG', 'TRIP', 'RETURN')",
    )
    op.create_check_constraint(
        op.f("ck_warehouse_receipts_source_link"),
        "warehouse_receipts",
        "((source = 'LEG') = (leg_id IS NOT NULL)) "
        "AND (source <> 'TRIP' OR allocation_id IS NOT NULL) "
        "AND (source IN ('TRIP', 'RETURN') OR allocation_id IS NULL)",
    )
    op.create_foreign_key(
        "fk_warehouse_receipts_allocation",
        "warehouse_receipts",
        "trip_allocations",
        ["organization_id", "allocation_id"],
        ["organization_id", "id"],
    )
    op.create_index(
        op.f("ix_warehouse_receipts_allocation_id"), "warehouse_receipts", ["allocation_id"]
    )
    op.add_column("transport_legs", sa.Column("unit_id", sa.Uuid(), nullable=True))
    op.add_column("transport_legs", sa.Column("reservation_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_transport_legs_unit",
        "transport_legs",
        "handling_units",
        ["organization_id", "unit_id"],
        ["organization_id", "id"],
    )
    op.create_foreign_key(
        "fk_transport_legs_reservation",
        "transport_legs",
        "inventory_reservations",
        ["organization_id", "reservation_id"],
        ["organization_id", "id"],
    )
    op.create_check_constraint(
        op.f("ck_transport_legs_unit_reserved"),
        "transport_legs",
        "(unit_id IS NULL) = (reservation_id IS NULL)",
    )


def downgrade() -> None:
    raise RuntimeError("Custody sources are history; removing them needs a reviewed migration")
