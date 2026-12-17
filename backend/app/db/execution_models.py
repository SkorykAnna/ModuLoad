"""Trip execution: freight custody events, dispatch manifests and proof of delivery (R6 step 5).

Every quantity that changes hands is an explicit, append-only event confirmed by a person.
Nothing here is derived from simulated GPS or crew status (master spec FR-05 / FR-07).
"""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import Base

FREIGHT_EVENTS = ("LOAD", "PICKUP", "DELIVER", "SHORT", "DAMAGE", "REFUSE", "RETURN")


class TripFreightEvent(Base):
    """LOAD / PICKUP put freight on board; DELIVER / SHORT / DAMAGE resolve it at delivery;
    REFUSE keeps it on board for a return or replan; RETURN brings it back into a warehouse."""

    __tablename__ = "trip_freight_events"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    trip_id: Mapped[UUID] = mapped_column(index=True)
    allocation_id: Mapped[UUID] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(10))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    location_id: Mapped[UUID] = mapped_column()
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    __table_args__ = (
        ForeignKeyConstraint(["organization_id", "trip_id"], ["trips.organization_id", "trips.id"]),
        ForeignKeyConstraint(
            ["organization_id", "allocation_id"],
            ["trip_allocations.organization_id", "trip_allocations.id"],
            name="fk_trip_freight_events_allocation",
        ),
        ForeignKeyConstraint(
            ["organization_id", "location_id"],
            ["locations.organization_id", "locations.id"],
            name="fk_trip_freight_events_location",
        ),
        CheckConstraint(
            "kind IN ('LOAD', 'PICKUP', 'DELIVER', 'SHORT', 'DAMAGE', 'REFUSE', 'RETURN')",
            name="kind_valid",
        ),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint(
            "kind IN ('LOAD', 'PICKUP', 'DELIVER') OR length(trim(coalesce(notes, ''))) > 0",
            name="notes_required",
        ),
    )


class TripManifest(Base):
    """The immutable picture of what left with the truck at each dispatch."""

    __tablename__ = "trip_manifests"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    trip_id: Mapped[UUID] = mapped_column(index=True)
    plan_revision: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        ForeignKeyConstraint(["organization_id", "trip_id"], ["trips.organization_id", "trips.id"]),
    )


class ShipmentPod(Base):
    """Proof of delivery received for a shipment; separate from the delivery itself."""

    __tablename__ = "shipment_pods"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column()
    shipment_id: Mapped[UUID] = mapped_column(index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    document_reference: Mapped[str] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "shipment_id"], ["shipments.organization_id", "shipments.id"]
        ),
        CheckConstraint("length(trim(document_reference)) > 0", name="reference_not_blank"),
    )
