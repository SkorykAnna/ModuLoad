"""Change requests: edits a role may only ask for, waiting for an admin (ADR 0022).

The request keeps the API call exactly as it was sent (method, path, JSON body). Approving it
means an admin sends that same call; it then passes every usual check (versions, validation)
under the admin's name, and the request is closed in the same transaction.
"""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import Base

REQUEST_STATES = ("PENDING", "APPROVED", "REJECTED", "CANCELLED")


class ChangeRequest(Base):
    __tablename__ = "change_requests"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(index=True)
    area: Mapped[str] = mapped_column(String(30))
    entity_type: Mapped[str] = mapped_column(String(30))
    entity_id: Mapped[UUID | None] = mapped_column()
    summary: Mapped[str] = mapped_column(String(300))
    method: Mapped[str] = mapped_column(String(10))
    path: Mapped[str] = mapped_column(String(300))
    body: Mapped[dict[str, Any]] = mapped_column(JSONB)
    body_hash: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(10), server_default="PENDING")
    requested_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    decided_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        CheckConstraint(
            "state IN ('PENDING', 'APPROVED', 'REJECTED', 'CANCELLED')", name="state_valid"
        ),
        CheckConstraint("method IN ('POST', 'PUT', 'PATCH')", name="method_valid"),
        CheckConstraint(
            "(state = 'PENDING') = (decided_at IS NULL)", name="decision_matches_state"
        ),
        CheckConstraint(
            "state <> 'REJECTED' OR length(trim(coalesce(decision_note, ''))) > 0",
            name="rejection_explained",
        ),
    )
