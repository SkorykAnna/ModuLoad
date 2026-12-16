"""Full street addresses; coordinates only from address geocoding (ADR 0012);
per-user UI theme (ADR 0014).

Revision ID: 0009_addresses
Revises: 0008_tracking
"""

import sqlalchemy as sa
from alembic import op

revision = "0009_addresses"
down_revision = "0008_tracking"
branch_labels = None
depends_on = None

OLD_STATUS = (
    "geocode_status IN ('NONE', 'MANUAL', 'GEOCODED') "
    "AND (geocode_status = 'NONE') = (latitude IS NULL)"
)
NEW_STATUS = (
    "geocode_status IN ('NONE', 'MANUAL', 'GEOCODED', 'NOT_FOUND', 'FAILED') "
    "AND (geocode_status IN ('MANUAL', 'GEOCODED')) = (latitude IS NOT NULL)"
)


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("ui_theme", sa.String(length=10), server_default="SYSTEM", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_users_ui_theme_known"), "users", "ui_theme IN ('LIGHT', 'DARK', 'SYSTEM')"
    )
    op.add_column("locations", sa.Column("address_line2", sa.String(length=100), nullable=True))
    op.drop_constraint(op.f("ck_locations_geocode_status_valid"), "locations", type_="check")
    op.create_check_constraint(op.f("ck_locations_geocode_status_valid"), "locations", NEW_STATUS)
    # NOT VALID: existing rows keep whatever was typed before; new writes must match.
    op.execute(
        "ALTER TABLE locations ADD CONSTRAINT ck_locations_postal_code_format "
        "CHECK (postal_code IS NULL OR postal_code ~ '^[0-9]{5}(-[0-9]{4})?$') NOT VALID"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_locations_postal_code_format"), "locations", type_="check")
    op.execute(
        "UPDATE locations SET latitude = NULL, longitude = NULL, geocode_source = NULL, "
        "geocode_status = 'NONE' WHERE geocode_status IN ('NOT_FOUND', 'FAILED')"
    )
    op.drop_constraint(op.f("ck_locations_geocode_status_valid"), "locations", type_="check")
    op.create_check_constraint(op.f("ck_locations_geocode_status_valid"), "locations", OLD_STATUS)
    op.drop_column("locations", "address_line2")
    op.drop_constraint(op.f("ck_users_ui_theme_known"), "users", type_="check")
    op.drop_column("users", "ui_theme")
