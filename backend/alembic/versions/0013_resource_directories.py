"""Resource directories R1–R3: site/party profiles, contacts, typed traits, credentials,
area preferences, resource statuses, crew assignments, couplings (ADR 0018).

Tables are rendered from the frozen snapshot app/db/snapshots/r0013.py, so
`alembic upgrade --sql` yields exactly the DDL that runs in tests and on the hosted DB.

Revision ID: 0013_directories
Revises: 0012_confirmations
"""

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.schema import CreateIndex, CreateTable, DropTable

from app.db.snapshots import catalog_0013, r0013

revision = "0013_directories"
down_revision = "0012_confirmations"
branch_labels = None
depends_on = None

TABLES = (
    "site_profiles",
    "party_profiles",
    "contact_people",
    "contact_methods",
    "contact_links",
    "feature_definitions",
    "entity_traits",
    "driver_credentials",
    "driver_area_preferences",
    "resource_status_events",
    "crew_assignments",
    "crew_assignment_members",
    "vehicle_couplings",
)
OLD_GEOCODE_RULE = (
    "geocode_status IN ('NONE', 'MANUAL', 'GEOCODED', 'NOT_FOUND', 'FAILED') "
    "AND (geocode_status IN ('MANUAL', 'GEOCODED')) = (latitude IS NOT NULL)"
)
NEW_GEOCODE_RULE = (
    "geocode_status IN ('NONE', 'MANUAL', 'GEOCODED', 'NOT_FOUND', 'FAILED', 'DEMO_POINT') "
    "AND (geocode_status IN ('MANUAL', 'GEOCODED', 'DEMO_POINT')) = (latitude IS NOT NULL)"
)


def literal(value: object) -> str:
    """SQL literal that also renders in `alembic upgrade --sql` (offline) mode."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, list):
        return "'" + json.dumps(value).replace("'", "''") + "'::jsonb"
    return "'" + str(value).replace("'", "''") + "'"


def insert_feature(feature: dict[str, object]) -> str:
    columns = ", ".join(feature)
    values = ", ".join(literal(value) for value in feature.values())
    return f"INSERT INTO feature_definitions ({columns}) VALUES ({values})"


def upgrade() -> None:
    # Exclusion constraints on (uuid, tstzrange) need btree_gist (a trusted extension).
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.add_column("locations", sa.Column("coordinate_precision", sa.String(30), nullable=True))
    op.create_check_constraint(
        op.f("ck_locations_precision_valid"),
        "locations",
        "coordinate_precision IS NULL OR coordinate_precision IN "
        "('ADDRESS_RANGE', 'ROOFTOP', 'APPROXIMATE_CITY_POINT', 'UNKNOWN')",
    )
    op.execute(
        "UPDATE locations SET coordinate_precision = 'ADDRESS_RANGE' "
        "WHERE geocode_status = 'GEOCODED'"
    )
    op.drop_constraint(op.f("ck_locations_geocode_status_valid"), "locations", type_="check")
    op.create_check_constraint(
        op.f("ck_locations_geocode_status_valid"), "locations", NEW_GEOCODE_RULE
    )
    tables = r0013.Base.metadata.tables
    for name in TABLES:
        table = tables[name]
        op.execute(CreateTable(table))
        for index in sorted(table.indexes, key=lambda item: item.name or ""):
            op.execute(CreateIndex(index))
    for feature in catalog_0013.FEATURES:
        op.execute(insert_feature(feature))


def downgrade() -> None:
    tables = r0013.Base.metadata.tables
    for name in reversed(TABLES):
        op.execute(DropTable(tables[name]))
    op.drop_constraint(op.f("ck_locations_geocode_status_valid"), "locations", type_="check")
    op.execute(
        "UPDATE locations SET latitude = NULL, longitude = NULL, geocode_status = 'NONE', "
        "geocode_source = NULL WHERE geocode_status = 'DEMO_POINT'"
    )
    op.create_check_constraint(
        op.f("ck_locations_geocode_status_valid"), "locations", OLD_GEOCODE_RULE
    )
    op.drop_constraint(op.f("ck_locations_precision_valid"), "locations", type_="check")
    op.drop_column("locations", "coordinate_precision")
