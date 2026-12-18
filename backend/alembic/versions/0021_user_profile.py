"""Optional full name and email on users, for the account menu (ADR 0023).

Revision ID: 0021_user_profile
Revises: 0020_roles
"""

import sqlalchemy as sa
from alembic import op

revision = "0021_user_profile"
down_revision = "0020_roles"
branch_labels = None
depends_on = None

EMAIL = "email IS NULL OR email ~ '^[^@[:space:]]+@[^@[:space:]]+[.][^@[:space:]]+$'"


def upgrade() -> None:
    op.add_column("users", sa.Column("full_name", sa.String(length=100), nullable=True))
    op.add_column("users", sa.Column("email", sa.String(length=254), nullable=True))
    op.create_check_constraint(op.f("ck_users_email_format"), "users", EMAIL)


def downgrade() -> None:
    op.drop_constraint(op.f("ck_users_email_format"), "users", type_="check")
    op.drop_column("users", "email")
    op.drop_column("users", "full_name")
