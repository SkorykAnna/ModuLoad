"""Add warehouse receipts, handling units, the inventory ledger and reservations.

Revision ID: 0016_inventory
Revises: 0015_local_dispatch
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.schema import CreateIndex, CreateTable, DropTable

from app.db.snapshots import r0016

revision = "0016_inventory"
down_revision = "0015_local_dispatch"
branch_labels = None
depends_on = None
TABLES = (
    "warehouse_receipts",
    "handling_units",
    "inventory_movements",
    "inventory_reservations",
)


def upgrade() -> None:
    op.execute(sa.schema.CreateSequence(sa.Sequence("handling_unit_number_seq")))
    for name in TABLES:
        table = r0016.Base.metadata.tables[name]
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
        op.execute(DropTable(r0016.Base.metadata.tables[name]))
    op.execute(sa.schema.DropSequence(sa.Sequence("handling_unit_number_seq")))
