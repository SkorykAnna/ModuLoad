"""Add local tasks, transportation legs and actual event history.

Revision ID: 0015_local_dispatch
Revises: 0014_scenarios
"""

from alembic import op
from sqlalchemy.schema import CreateIndex, CreateTable, DropTable

from app.db.snapshots import r0015

revision = "0015_local_dispatch"
down_revision = "0014_scenarios"
branch_labels = None
depends_on = None
TABLES = ("local_tasks", "transport_legs", "local_task_events")


def upgrade() -> None:
    op.create_unique_constraint("uq_cargo_lines_shipment_id", "cargo_lines", ["shipment_id", "id"])
    for name in TABLES:
        table = r0015.Base.metadata.tables[name]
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
        op.execute(DropTable(r0015.Base.metadata.tables[name]))
    op.drop_constraint("uq_cargo_lines_shipment_id", "cargo_lines", type_="unique")
