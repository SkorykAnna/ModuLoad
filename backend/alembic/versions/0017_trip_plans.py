"""Add ordered trip stops, quantity-level allocations and published plan revisions.

Revision ID: 0017_trip_plans
Revises: 0016_inventory
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.schema import CreateIndex, CreateTable, DropTable

from app.db.snapshots import r0017

revision = "0017_trip_plans"
down_revision = "0016_inventory"
branch_labels = None
depends_on = None
TABLES = ("trip_stops", "trip_allocations", "trip_plan_revisions")


def upgrade() -> None:
    op.add_column(
        "trips", sa.Column("plan_state", sa.String(10), server_default="NONE", nullable=False)
    )
    op.add_column(
        "trips", sa.Column("plan_revision", sa.Integer(), server_default="0", nullable=False)
    )
    op.create_check_constraint(
        op.f("ck_trips_plan_state_valid"), "trips", "plan_state IN ('NONE', 'DRAFT', 'PUBLISHED')"
    )
    op.create_check_constraint(op.f("ck_trips_plan_revision_valid"), "trips", "plan_revision >= 0")
    for name in TABLES:
        table = r0017.Base.metadata.tables[name]
        op.execute(CreateTable(table))
        for index in sorted(table.indexes, key=lambda item: item.name or ""):
            op.execute(CreateIndex(index))
        op.execute(f'ALTER TABLE "{name}" ENABLE ROW LEVEL SECURITY')
        op.execute(f"""DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            REVOKE ALL ON TABLE "{name}" FROM anon;
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            REVOKE ALL ON TABLE "{name}" FROM authenticated;
          END IF;
        END $$""")


def downgrade() -> None:
    for name in reversed(TABLES):
        op.execute(DropTable(r0017.Base.metadata.tables[name]))
    op.drop_constraint(op.f("ck_trips_plan_revision_valid"), "trips", type_="check")
    op.drop_constraint(op.f("ck_trips_plan_state_valid"), "trips", type_="check")
    op.drop_column("trips", "plan_revision")
    op.drop_column("trips", "plan_state")
