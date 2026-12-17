"""Frozen migration 0019 metadata. Do not edit; change document_models.py instead."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, deferred, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


for name in ("organizations", "users", "shipments", "shipment_stops"):
    Table(
        name,
        Base.metadata,
        Column("id", Uuid, primary_key=True),
        Column("organization_id", Uuid),
        Column("shipment_id", Uuid),
    )

DOCUMENT_KINDS = ("RATE_CON", "BOL", "CARGO_PHOTO", "POD", "OTHER")


class ShipmentDocument(Base):
    __tablename__ = "shipment_documents"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    shipment_id: Mapped[UUID] = mapped_column(index=True)
    stop_id: Mapped[UUID | None] = mapped_column()
    kind: Mapped[str] = mapped_column(String(20))
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(50))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    notes: Mapped[str | None] = mapped_column(Text)
    uploaded_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    active: Mapped[bool] = mapped_column(Boolean, server_default="true")
    removed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removal_reason: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "shipment_id"], ["shipments.organization_id", "shipments.id"]
        ),
        ForeignKeyConstraint(
            ["shipment_id", "stop_id"],
            ["shipment_stops.shipment_id", "shipment_stops.id"],
            name="fk_shipment_documents_stop",
        ),
        CheckConstraint(
            "kind IN ('RATE_CON', 'BOL', 'CARGO_PHOTO', 'POD', 'OTHER')", name="kind_valid"
        ),
        CheckConstraint(
            "content_type IN ('application/pdf', 'image/jpeg', 'image/png', 'image/webp')",
            name="content_type_valid",
        ),
        CheckConstraint("size_bytes > 0 AND size_bytes <= 4194304", name="size_valid"),
        CheckConstraint("length(trim(filename)) > 0", name="filename_not_blank"),
        CheckConstraint(
            "active OR (removed_at IS NOT NULL AND length(trim(coalesce(removal_reason, ''))) > 0)",
            name="removal_explained",
        ),
    )
