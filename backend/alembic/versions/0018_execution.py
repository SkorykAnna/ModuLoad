"""Trip execution: freight custody events, dispatch manifests, proof of delivery; LOAD in the
inventory ledger and consumed reservations.

Revision ID: 0018_execution
Revises: 0017_trip_plans
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.schema import CreateIndex, CreateTable, DropTable

from app.db.snapshots import r0018

revision = "0018_execution"
down_revision = "0017_trip_plans"
branch_labels = None
depends_on = None
TABLES = ("trip_freight_events", "trip_manifests", "shipment_pods")
MOVES = "'RECEIVE', 'ADJUST_IN', 'ADJUST_OUT', 'HOLD', 'RELEASE_HOLD', 'MOVE'"


def replace_check(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def upgrade() -> None:
    op.add_column("inventory_movements", sa.Column("reservation_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_inventory_movements_reservation"),
        "inventory_movements",
        "inventory_reservations",
        ["organization_id", "reservation_id"],
        ["organization_id", "id"],
    )
    replace_check("inventory_movements", "kind_valid", f"kind IN ({MOVES}, 'LOAD')")
    replace_check(
        "inventory_movements",
        "reason_required",
        "kind IN ('RECEIVE', 'MOVE', 'LOAD') OR length(trim(coalesce(reason, ''))) > 0",
    )
    op.create_check_constraint(
        op.f("ck_inventory_movements_load_has_reservation"),
        "inventory_movements",
        "(kind = 'LOAD') = (reservation_id IS NOT NULL)",
    )
    replace_check(
        "inventory_reservations", "state_valid", "state IN ('ACTIVE', 'RELEASED', 'CONSUMED')"
    )
    replace_check(
        "inventory_reservations",
        "release_consistent",
        "(state = 'RELEASED') = (released_at IS NOT NULL)",
    )
    for name in TABLES:
        table = r0018.Base.metadata.tables[name]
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
        op.execute(DropTable(r0018.Base.metadata.tables[name]))
    replace_check(
        "inventory_reservations",
        "release_consistent",
        "(state = 'ACTIVE' AND released_at IS NULL) OR "
        "(state = 'RELEASED' AND released_at IS NOT NULL)",
    )
    replace_check("inventory_reservations", "state_valid", "state IN ('ACTIVE', 'RELEASED')")
    op.drop_constraint(
        op.f("ck_inventory_movements_load_has_reservation"), "inventory_movements", type_="check"
    )
    replace_check(
        "inventory_movements",
        "reason_required",
        "kind IN ('RECEIVE', 'MOVE') OR length(trim(coalesce(reason, ''))) > 0",
    )
    replace_check("inventory_movements", "kind_valid", f"kind IN ({MOVES})")
    op.drop_constraint(
        op.f("fk_inventory_movements_reservation"), "inventory_movements", type_="foreignkey"
    )
    op.drop_column("inventory_movements", "reservation_id")
