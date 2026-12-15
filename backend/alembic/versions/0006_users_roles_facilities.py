"""Dispatcher role, facility scope and forced password change.

Revision ID: 0006_users_roles
Revises: 0005_login_throttle
"""

import sqlalchemy as sa
from alembic import op

revision = "0006_users_roles"
down_revision = "0005_login_throttle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "password_change_required",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.add_column(
        "memberships",
        sa.Column("all_facilities", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_memberships_roles_known"),
        "memberships",
        """roles <@ '["ADMIN", "DISPATCHER", "READ_ONLY"]'::jsonb""",
    )
    op.create_unique_constraint(
        op.f("uq_locations_organization_id"), "locations", ["organization_id", "id"]
    )
    op.create_table(
        "membership_facilities",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("location_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "location_id"],
            ["locations.organization_id", "locations.id"],
            name=op.f("fk_membership_facilities_organization_id_locations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "organization_id"],
            ["memberships.user_id", "memberships.organization_id"],
            name=op.f("fk_membership_facilities_user_id_memberships"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "user_id", "organization_id", "location_id", name=op.f("pk_membership_facilities")
        ),
    )
    op.execute("ALTER TABLE membership_facilities ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        DO $$
        DECLARE api_role text;
        BEGIN
          FOREACH api_role IN ARRAY ARRAY['anon', 'authenticated'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = api_role) THEN
              EXECUTE format('REVOKE ALL ON membership_facilities FROM %I', api_role);
            END IF;
          END LOOP;
        END $$;
        """
    )


def downgrade() -> None:
    raise RuntimeError("Removing roles and facility scope requires a reviewed migration")
