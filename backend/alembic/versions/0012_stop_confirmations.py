"""Stop confirmations (actual pickup / delivery by a person) and frozen tracking routes (ADR 0017).

Revision ID: 0012_confirmations
Revises: 0011_stats
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0012_confirmations"
down_revision = "0011_stats"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "stop_confirmations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("shipment_id", sa.Uuid(), nullable=False),
        sa.Column("stop_id", sa.Uuid(), nullable=False),
        sa.Column("event", sa.String(length=12), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("local_time", sa.DateTime(timezone=False), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("pod_reference", sa.String(length=100), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "event IN ('PICKED_UP', 'DELIVERED')", name=op.f("ck_stop_confirmations_event_valid")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "shipment_id"],
            ["shipments.organization_id", "shipments.id"],
            name=op.f("fk_stop_confirmations_organization_id_shipments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["shipment_id", "stop_id"],
            ["shipment_stops.shipment_id", "shipment_stops.id"],
            name=op.f("fk_stop_confirmations_shipment_id_shipment_stops"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by"],
            ["users.id"],
            name=op.f("fk_stop_confirmations_recorded_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stop_confirmations")),
    )
    op.create_index(
        "uq_stop_confirmations_one_active",
        "stop_confirmations",
        ["stop_id", "event"],
        unique=True,
        postgresql_where=sa.text("active"),
    )

    op.add_column("tracking_sessions", sa.Column("route", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("tracking_sessions", "route")
    op.drop_index("uq_stop_confirmations_one_active", table_name="stop_confirmations")
    op.drop_table("stop_confirmations")
