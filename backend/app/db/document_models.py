"""Shipment documents: rate confirmations, bills of lading, cargo photos and PODs (ADR 0020).

Files are kept in PostgreSQL (no public bucket, the same in local and hosted mode). A document
is never edited; removing one keeps its row with who removed it and why.
"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    LargeBinary,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, deferred, mapped_column

from app.db.models import Base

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
