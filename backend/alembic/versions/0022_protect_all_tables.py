"""Row level security and no Data API grants on every application table (ADR 0007).

Revision ID: 0022_protect_all_tables
Revises: 0021_user_profile

Migrations 0009 and 0011–0014 created tables without the ADR 0007 treatment, so a local or
fresh database had 17 tables without RLS (contact_methods and driver_credentials among them).
This migration enables RLS on every table and partitioned table of the migration's schema and
revokes all privileges of the Supabase Data API roles on its tables and sequences, when those
roles exist. It is idempotent: tables that already have RLS are unchanged.

RLS without policies does not affect the table owner, which is the backend role locally and on
the hosted stand, so the application keeps working. No policy is added.
"""

from alembic import op

revision = "0022_protect_all_tables"
down_revision = "0021_user_profile"
branch_labels = None
depends_on = None

PROTECT = """
DO $$
DECLARE
  item record;
  api_role text;
BEGIN
  FOR item IN
    SELECT c.relname
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = current_schema() AND c.relkind IN ('r', 'p') AND NOT c.relrowsecurity
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', item.relname);
  END LOOP;
  FOREACH api_role IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = api_role) THEN
      FOR item IN
        SELECT c.relname, c.relkind
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = current_schema() AND c.relkind IN ('r', 'p', 'S')
      LOOP
        IF item.relkind = 'S' THEN
          EXECUTE format('REVOKE ALL ON SEQUENCE %I FROM %I', item.relname, api_role);
        ELSE
          EXECUTE format('REVOKE ALL ON TABLE %I FROM %I', item.relname, api_role);
        END IF;
      END LOOP;
    END IF;
  END LOOP;
END $$;
"""


def upgrade() -> None:
    op.execute(PROTECT)


def downgrade() -> None:
    # Removing protection would reopen the Data API; it needs its own reviewed migration.
    raise RuntimeError("Removing table protection requires a reviewed migration")
