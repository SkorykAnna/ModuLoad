"""Shipment documents: upload, list, open and remove (ADR 0020).

- Kinds: RATE_CON (PDF), BOL, CARGO_PHOTO (image), POD, OTHER.
- The file type is read from the file's own bytes, never from its name or the browser's word.
  Only PDF, JPEG, PNG and WebP up to 4 MB are kept (the hosted platform accepts 4.5 MB).
- A BOL and a cargo photo belong to a pickup stop, a POD to a delivery stop; with a single
  stop of that kind the stop is taken by itself.
- Opening a file needs a role that may change shipments: documents carry names, addresses and
  signatures, which read-only users do not see.
- Removing keeps the row, who removed it and why. A BOL or photo behind a recorded pickup and a
  POD of a closed shipment cannot be removed while it is the only one of its kind.
- A pickup is recorded by any of three paths (ADR 0025): a stop confirmation, a trip pickup at
  the shipper, or a local leg pickup at the shipper. Each path takes the stop row lock before it
  checks the papers, and removal takes the same lock (and the shipment lock for a POD), so a
  pickup and a removal can never both succeed against each other.
"""

import hashlib
import re
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import commands
from app.auth import CurrentUser, Principal, Writer
from app.crews import IdempotencyKey, Strict
from app.db.document_models import DOCUMENT_KINDS, ShipmentDocument
from app.db.reference_models import AuditEvent
from app.db.session import Database
from app.db.shipment_models import Shipment, ShipmentStop, StopConfirmation
from app.errors import ApiError
from app.permissions import can_open_documents, can_write

router = APIRouter(prefix="/api/v1/shipments", tags=["Shipment documents"])
MAX_BYTES = 4 * 1024 * 1024
FILE_POLICY = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"
Kind = Literal["RATE_CON", "BOL", "CARGO_PHOTO", "POD", "OTHER"]
EXTENSIONS = {
    "application/pdf": "pdf",
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}
STOP_KIND = {"BOL": "PICKUP", "CARGO_PHOTO": "PICKUP", "POD": "DELIVERY"}
LABELS = {
    "RATE_CON": "rate confirmation",
    "BOL": "BOL",
    "CARGO_PHOTO": "cargo photo",
    "POD": "POD",
    "OTHER": "document",
}


class RemoveInput(Strict):
    reason: str = Field(min_length=1, max_length=2000)


def sniff(data: bytes) -> str | None:
    """The real type of a file, from its first bytes."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def clean_name(name: str | None, kind: str, content_type: str) -> str:
    base = re.split(r"[\\/]", name or "")[-1]
    base = re.sub(r"[\x00-\x1f\x7f\"<>|*?:]", "", base).strip(" .")[:200]
    return base or f"{kind.lower()}.{EXTENSIONS[content_type]}"


def shipment_of(session: Session, principal: Principal, shipment_id: UUID) -> Shipment:
    shipment = session.scalar(
        select(Shipment).where(
            Shipment.id == shipment_id, Shipment.organization_id == principal.organization_id
        )
    )
    if shipment is None:
        raise ApiError(404, "NOT_FOUND", "This shipment is not available.")
    return shipment


def need_writer(principal: Principal) -> None:
    if not can_write(principal.roles, "shipments"):
        raise ApiError(403, "ROLE_FORBIDDEN", "Your role cannot work with shipment documents.")


def document_out(document: ShipmentDocument) -> dict[str, Any]:
    return {
        "id": str(document.id),
        "shipment_id": str(document.shipment_id),
        "stop_id": str(document.stop_id) if document.stop_id else None,
        "kind": document.kind,
        "filename": document.filename,
        "content_type": document.content_type,
        "size_bytes": document.size_bytes,
        "notes": document.notes,
        "uploaded_at": document.uploaded_at.astimezone(UTC).isoformat(),
        "active": document.active,
        "removed_at": document.removed_at.astimezone(UTC).isoformat()
        if document.removed_at
        else None,
        "removal_reason": document.removal_reason,
    }


def active_kinds(session: Session, stop_id: UUID) -> set[str]:
    """Document kinds on file for one stop."""
    return set(
        session.scalars(
            select(ShipmentDocument.kind).where(
                ShipmentDocument.stop_id == stop_id, ShipmentDocument.active
            )
        )
    )


def missing_for_pickup(session: Session, stop_id: UUID) -> str | None:
    """What a pickup still needs before it can be confirmed (BOL and a cargo photo)."""
    have = active_kinds(session, stop_id)
    missing = [LABELS[k] for k in ("BOL", "CARGO_PHOTO") if k not in have]
    if missing:
        return f"Upload the {' and the '.join(missing)} for this pickup first."
    return None


def require_pickup_papers(session: Session, stop_id: UUID) -> None:
    """Lock the pickup stop, then insist on its BOL and cargo photo (every pickup path)."""
    session.execute(select(ShipmentStop.id).where(ShipmentStop.id == stop_id).with_for_update())
    missing = missing_for_pickup(session, stop_id)
    if missing:
        raise ApiError(409, "DOCUMENTS_REQUIRED", missing)


def pickup_stops_at(session: Session, shipment_id: UUID, location_id: UUID) -> list[UUID]:
    return list(
        session.scalars(
            select(ShipmentStop.id)
            .where(
                ShipmentStop.shipment_id == shipment_id,
                ShipmentStop.stop_type == "PICKUP",
                ShipmentStop.location_id == location_id,
            )
            .order_by(ShipmentStop.id)
        )
    )


def pickup_recorded(session: Session, stop: ShipmentStop) -> bool:
    """Has freight been picked up at this stop by any path?"""
    from app.db.execution_models import TripFreightEvent
    from app.db.operation_models import TaskEvent, TransportLeg
    from app.db.plan_models import TripAllocation

    if session.scalar(
        select(StopConfirmation.id).where(
            StopConfirmation.stop_id == stop.id,
            StopConfirmation.event == "PICKED_UP",
            StopConfirmation.active,
        )
    ):
        return True
    if stop.location_id is None:
        return False
    on_trip = session.scalar(
        select(TripFreightEvent.id)
        .join(TripAllocation, TripAllocation.id == TripFreightEvent.allocation_id)
        .where(
            TripAllocation.shipment_id == stop.shipment_id,
            TripFreightEvent.kind == "PICKUP",
            TripFreightEvent.location_id == stop.location_id,
        )
        .limit(1)
    )
    local = session.scalar(
        select(TaskEvent.id)
        .join(TransportLeg, TransportLeg.id == TaskEvent.leg_id)
        .where(
            TransportLeg.shipment_id == stop.shipment_id,
            TransportLeg.origin_id == stop.location_id,
            TransportLeg.unit_id.is_(None),
            TaskEvent.kind == "PICKUP",
        )
        .limit(1)
    )
    return bool(on_trip or local)


def audit(session: Session, principal: Principal, shipment: Shipment, action: str) -> None:
    session.add(
        AuditEvent(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            entity_type="shipment",
            entity_id=shipment.id,
            action=action,
            entity_version=shipment.version,
        )
    )


@router.get("/{shipment_id}/documents")
def list_documents(shipment_id: UUID, principal: CurrentUser, session: Database) -> dict[str, Any]:
    shipment_of(session, principal, shipment_id)
    rows = session.scalars(
        select(ShipmentDocument)
        .where(ShipmentDocument.shipment_id == shipment_id)
        .order_by(ShipmentDocument.uploaded_at)
    )
    return {"items": [document_out(d) for d in rows]}


@router.post("/{shipment_id}/documents", status_code=201)
async def upload_document(
    shipment_id: UUID,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
    kind: Annotated[Kind, Query()],
    stop_id: Annotated[UUID | None, Query()] = None,
    filename: str | None = Query(default=None, max_length=300),
    notes: str | None = Query(default=None, max_length=2000),
) -> dict[str, Any]:
    need_writer(principal)
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_BYTES:
        raise ApiError(413, "FILE_TOO_LARGE", "The file is larger than 4 MB.")
    data = await request.body()
    if not data:
        raise ApiError(422, "FILE_EMPTY", "Choose a file to upload.")
    if len(data) > MAX_BYTES:
        raise ApiError(413, "FILE_TOO_LARGE", "The file is larger than 4 MB.")
    digest = hashlib.sha256(data).hexdigest()
    fingerprint = commands.fingerprint(
        request.method,
        request.url.path,
        {"kind": kind, "stop_id": str(stop_id), "sha256": digest, "notes": notes},
    )
    # Access is checked before a stored response can be replayed (current role and records).
    shipment = shipment_of(session, principal, shipment_id)
    stored = commands.begin(session, principal, key, fingerprint)
    if stored is not None:
        return dict(stored)
    content_type = sniff(data)
    if content_type is None:
        raise ApiError(415, "FILE_TYPE", "Upload a PDF, JPEG, PNG or WebP file.")
    if kind == "RATE_CON" and content_type != "application/pdf":
        raise ApiError(415, "FILE_TYPE", "A rate confirmation is uploaded as a PDF.")
    if kind == "CARGO_PHOTO" and not content_type.startswith("image/"):
        raise ApiError(415, "FILE_TYPE", "A cargo photo is a JPEG, PNG or WebP image.")
    stops = list(
        session.scalars(select(ShipmentStop).where(ShipmentStop.shipment_id == shipment.id))
    )
    wanted = STOP_KIND.get(kind)
    if stop_id is not None:
        stop = next((s for s in stops if s.id == stop_id), None)
        if stop is None:
            raise ApiError(422, "STOP_INVALID", "This stop is not on the shipment.")
        if wanted and stop.stop_type != wanted:
            raise ApiError(
                422, "STOP_INVALID", f"A {LABELS[kind]} belongs to a {wanted.lower()} stop."
            )
    elif wanted:
        candidates = [s for s in stops if s.stop_type == wanted]
        if len(candidates) != 1:
            raise ApiError(
                422, "STOP_REQUIRED", f"Choose the {wanted.lower()} stop for this {LABELS[kind]}."
            )
        stop_id = candidates[0].id
    document = ShipmentDocument(
        organization_id=principal.organization_id,
        shipment_id=shipment.id,
        stop_id=stop_id,
        kind=kind,
        filename=clean_name(filename, kind, content_type),
        content_type=content_type,
        size_bytes=len(data),
        sha256=digest,
        content=data,
        notes=(notes or "").strip() or None,
        uploaded_by=principal.user_id,
    )
    session.add(document)
    session.flush()
    audit(session, principal, shipment, f"DOCUMENT_{kind}")
    result = document_out(document)
    commands.remember(session, principal, key, fingerprint, result)
    session.commit()
    return result


@router.get("/{shipment_id}/documents/{document_id}/file")
def open_document(
    shipment_id: UUID, document_id: UUID, principal: CurrentUser, session: Database
) -> Response:
    if not can_open_documents(principal.roles):  # paperwork carries names and signatures
        raise ApiError(403, "ROLE_FORBIDDEN", "Your role cannot open shipment documents.")
    shipment_of(session, principal, shipment_id)
    document = session.scalar(
        select(ShipmentDocument).where(
            ShipmentDocument.id == document_id, ShipmentDocument.shipment_id == shipment_id
        )
    )
    if document is None:
        raise ApiError(404, "NOT_FOUND", "This document is not available.")
    return Response(
        content=document.content,
        media_type=document.content_type,
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(document.filename)}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": FILE_POLICY,
        },
    )


@router.post("/{shipment_id}/documents/{document_id}/remove")
def remove_document(
    shipment_id: UUID,
    document_id: UUID,
    payload: RemoveInput,
    principal: Writer,
    session: Database,
) -> dict[str, Any]:
    need_writer(principal)
    shipment_of(session, principal, shipment_id)
    # The shipment row serializes with closing (POD); the stop row with pickups (BOL, photo).
    shipment = session.scalar(select(Shipment).where(Shipment.id == shipment_id).with_for_update())
    assert shipment is not None
    document = session.scalar(
        select(ShipmentDocument)
        .where(ShipmentDocument.id == document_id, ShipmentDocument.shipment_id == shipment_id)
        .with_for_update()
    )
    if document is None:
        raise ApiError(404, "NOT_FOUND", "This document is not available.")
    if not document.active:
        raise ApiError(409, "ALREADY_REMOVED", "This document was already removed.")
    if document.kind == "POD" and shipment.status == "CLOSED":
        raise ApiError(409, "DOCUMENT_IN_USE", "The POD of a closed shipment stays on file.")
    if document.kind in ("BOL", "CARGO_PHOTO") and document.stop_id:
        stop = session.scalar(
            select(ShipmentStop).where(ShipmentStop.id == document.stop_id).with_for_update()
        )
        confirmed = stop is not None and pickup_recorded(session, stop)
        same = session.scalar(
            select(ShipmentDocument.id).where(
                ShipmentDocument.stop_id == document.stop_id,
                ShipmentDocument.kind == document.kind,
                ShipmentDocument.active,
                ShipmentDocument.id != document.id,
            )
        )
        if confirmed and not same:
            raise ApiError(
                409,
                "DOCUMENT_IN_USE",
                f"This pickup is recorded; upload another {LABELS[document.kind]} first.",
            )
    document.active = False
    document.removed_at = datetime.now(UTC)
    document.removed_by = principal.user_id
    document.removal_reason = payload.reason.strip()
    audit(session, principal, shipment, "DOCUMENT_REMOVED")
    session.commit()
    return document_out(document)


__all__ = [
    "DOCUMENT_KINDS",
    "missing_for_pickup",
    "pickup_stops_at",
    "require_pickup_papers",
    "router",
]
