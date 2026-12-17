"""Deny managed Data API access to application tables.

Revision ID: 0004_rls
Revises: 0003_fleet

Supabase exposes the public schema through its anon/authenticated Data API.
ModuLoad reaches PostgreSQL only through its own backend role, so application
tables enable row level security without policies and revoke those API roles.
Locally the roles do not exist and the table owner is unaffected by RLS.
"""

from alembic import op

revision = "0004_rls"
down_revision = "0003_fleet"
branch_labels = None
depends_on = None

TABLES = (
    "alembic_version",
    "organizations",
    "users",
    "memberships",
    "auth_sessions",
    "parties",
    "locations",
    "equipment_profiles",
    "drivers",
    "vehicles",
    "audit_events",
    "command_receipts",
)


def upgrade() -> None:
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    tables = ", ".join(TABLES)
    op.execute(
        f"""
        DO $$
        DECLARE api_role text;
        BEGIN
          FOREACH api_role IN ARRAY ARRAY['anon', 'authenticated'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = api_role) THEN
              EXECUTE format('REVOKE ALL ON {tables} FROM %I', api_role);
            END IF;
          END LOOP;
        END $$;
        """
    )


def downgrade() -> None:
    raise RuntimeError("Removing Data API protection requires a reviewed migration")
