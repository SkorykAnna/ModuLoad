"""Add shipment documents (rate confirmations, BOLs, cargo photos, PODs).

Revision ID: 0019_documents
Revises: 0018_execution
"""

from alembic import op
from sqlalchemy.schema import CreateIndex, CreateTable, DropTable

from app.db.snapshots import r0019

revision = "0019_documents"
down_revision = "0018_execution"
branch_labels = None
depends_on = None


def upgrade() -> None:
    table = r0019.Base.metadata.tables["shipment_documents"]
    op.execute(CreateTable(table))
    for index in sorted(table.indexes, key=lambda item: item.name or ""):
        op.execute(CreateIndex(index))
    op.execute('ALTER TABLE "shipment_documents" ENABLE ROW LEVEL SECURITY')
    op.execute("""DO $$ BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON TABLE "shipment_documents" FROM anon;
      END IF;
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON TABLE "shipment_documents" FROM authenticated;
      END IF;
    END $$""")


def downgrade() -> None:
    op.execute(DropTable(r0019.Base.metadata.tables["shipment_documents"]))
