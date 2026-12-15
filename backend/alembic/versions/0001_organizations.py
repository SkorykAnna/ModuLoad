"""Local demo organization baseline. No source data or operational entities."""

import sqlalchemy as sa
from alembic import op

revision = "0001_organizations"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("demo_mode", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_organizations_name_not_blank")),
        sa.CheckConstraint(
            "length(trim(timezone)) > 0", name=op.f("ck_organizations_timezone_not_blank")
        ),
        sa.CheckConstraint("demo_mode = true", name=op.f("ck_organizations_demo_only")),
        sa.PrimaryKeyConstraint("id", name="pk_organizations"),
    )


def downgrade() -> None:
    raise RuntimeError("Dropping organizations is destructive; explicit approval is required")
