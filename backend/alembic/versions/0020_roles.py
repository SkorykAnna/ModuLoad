"""Owner and new roles; change requests waiting for an admin (ADR 0022).

Revision ID: 0020_roles
Revises: 0019_documents
"""

from alembic import op
from sqlalchemy.schema import CreateIndex, CreateTable, DropTable

from app.db.snapshots import r0020

revision = "0020_roles"
down_revision = "0019_documents"
branch_labels = None
depends_on = None

OLD_ROLES = """roles <@ '["ADMIN", "DISPATCHER", "READ_ONLY"]'::jsonb"""
NEW_ROLES = (
    """roles <@ '["OWNER", "ADMIN", "DISPATCHER", "ACCOUNTING", "HR", "SAFETY", """
    """"WAREHOUSE", "READ_ONLY"]'::jsonb"""
)


def upgrade() -> None:
    op.execute("ALTER TABLE memberships DROP CONSTRAINT ck_memberships_roles_known")
    op.execute(
        f"ALTER TABLE memberships ADD CONSTRAINT ck_memberships_roles_known CHECK ({NEW_ROLES})"
    )
    # The longest-standing active admin of each organization becomes its owner.
    op.execute("""
        UPDATE memberships m
        SET roles = coalesce(
            (SELECT jsonb_agg(r) FROM jsonb_array_elements_text(m.roles) r WHERE r <> 'ADMIN'),
            '[]'::jsonb
        ) || '["OWNER"]'::jsonb
        FROM (
            SELECT DISTINCT ON (ms.organization_id) ms.organization_id, ms.user_id
            FROM memberships ms JOIN users u ON u.id = ms.user_id
            WHERE ms.roles ? 'ADMIN' AND u.active
            ORDER BY ms.organization_id, u.created_at, u.username
        ) first_admin
        WHERE m.organization_id = first_admin.organization_id
          AND m.user_id = first_admin.user_id
          AND NOT EXISTS (
              SELECT 1 FROM memberships o
              WHERE o.organization_id = m.organization_id AND o.roles ? 'OWNER'
          )
    """)
    op.execute(
        "CREATE UNIQUE INDEX uq_memberships_one_owner ON memberships (organization_id) "
        "WHERE roles ? 'OWNER'"
    )
    table = r0020.Base.metadata.tables["change_requests"]
    op.execute(CreateTable(table))
    for index in sorted(table.indexes, key=lambda item: item.name or ""):
        op.execute(CreateIndex(index))
    op.execute('ALTER TABLE "change_requests" ENABLE ROW LEVEL SECURITY')
    op.execute("""DO $$ BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON TABLE "change_requests" FROM anon;
      END IF;
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON TABLE "change_requests" FROM authenticated;
      END IF;
    END $$""")


def downgrade() -> None:
    op.execute(DropTable(r0020.Base.metadata.tables["change_requests"]))
    op.execute("DROP INDEX uq_memberships_one_owner")
    op.execute("""
        UPDATE memberships
        SET roles = coalesce(
            (SELECT jsonb_agg(DISTINCT CASE WHEN r = 'OWNER' THEN 'ADMIN' ELSE r END)
             FROM jsonb_array_elements_text(roles) r
             WHERE r IN ('OWNER', 'ADMIN', 'DISPATCHER', 'READ_ONLY')),
            '["READ_ONLY"]'::jsonb
        )
    """)
    op.execute("ALTER TABLE memberships DROP CONSTRAINT ck_memberships_roles_known")
    op.execute(
        f"ALTER TABLE memberships ADD CONSTRAINT ck_memberships_roles_known CHECK ({OLD_ROLES})"
    )
