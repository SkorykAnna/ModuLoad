"""Change requests that wait for an admin (ADR 0022).

A dispatcher may ask for changes to driver and truck records, crews and warehouse sites, but
not make them. ``gate()`` runs at the top of each such endpoint:

- a role that may make the change directly goes on as usual;
- a role that may only ask has the call stored as a change request (202, nothing changed);
- an admin who approves sends the stored call again with ``X-Change-Request: <id>``; the call
  passes every usual check under the admin's name and closes the request in the same
  transaction. If the record changed meanwhile, the usual version check refuses it and the
  admin rejects the request instead.
"""

import hashlib
import json
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import CurrentUser, Principal, Writer
from app.db.approval_models import ChangeRequest
from app.db.reference_models import AuditEvent, User
from app.db.session import Database
from app.errors import ApiError, ApprovalRequested
from app.permissions import is_admin, needs_approval

router = APIRouter(prefix="/api/v1/approvals", tags=["Approvals"])
HEADER = "X-Change-Request"


def body_hash(body: dict[str, Any]) -> str:
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def gate(
    session: Session,
    principal: Principal,
    request: Request,
    body: BaseModel | dict[str, Any] | None,
    *,
    area: str,
    entity_type: str,
    entity_id: UUID | None,
    summary: str,
) -> None:
    """Let the call through, queue it for approval, or close the request it approves."""
    data = (
        body.model_dump(mode="json", exclude_unset=True)
        if isinstance(body, BaseModel)
        else (body or {})
    )
    method = request.method
    path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    approving = request.headers.get(HEADER)
    if approving:
        approve(session, principal, approving, method, path, data)
        return
    if not needs_approval(principal.roles, area):
        return
    digest = body_hash(data)
    same = session.scalar(
        select(ChangeRequest).where(
            ChangeRequest.organization_id == principal.organization_id,
            ChangeRequest.requested_by == principal.user_id,
            ChangeRequest.state == "PENDING",
            ChangeRequest.method == method,
            ChangeRequest.path == path,
            ChangeRequest.body_hash == digest,
        )
    )
    if same is None:
        same = ChangeRequest(
            organization_id=principal.organization_id,
            area=area,
            entity_type=entity_type,
            entity_id=entity_id,
            summary=summary[:300],
            method=method,
            path=path,
            body=data,
            body_hash=digest,
            requested_by=principal.user_id,
        )
        session.add(same)
        session.flush()
        session.add(
            AuditEvent(
                organization_id=principal.organization_id,
                actor_id=principal.user_id,
                entity_type="change_request",
                entity_id=same.id,
                action="REQUEST",
                entity_version=1,
            )
        )
    request_id = str(same.id)
    session.commit()
    raise ApprovalRequested(
        202,
        "APPROVAL_REQUESTED",
        "Sent to an admin for approval. Nothing changes until it is approved.",
        request_id,
    )


def approve(
    session: Session,
    principal: Principal,
    raw_id: str,
    method: str,
    path: str,
    data: dict[str, Any],
) -> None:
    if not is_admin(principal.roles):
        raise ApiError(403, "ADMIN_REQUIRED", "Only an owner or admin approves change requests.")
    try:
        request_id = UUID(raw_id)
    except ValueError:
        raise ApiError(422, "CHANGE_REQUEST_INVALID", "Unknown change request.") from None
    item = session.scalar(
        select(ChangeRequest)
        .where(
            ChangeRequest.id == request_id,
            ChangeRequest.organization_id == principal.organization_id,
        )
        .with_for_update()
    )
    if item is None:
        raise ApiError(404, "NOT_FOUND", "This change request is not available.")
    if item.state != "PENDING":
        raise ApiError(409, "CHANGE_REQUEST_CLOSED", "This change request is already closed.")
    if (item.method, item.path, item.body_hash) != (method, path, body_hash(data)):
        raise ApiError(
            409, "CHANGE_REQUEST_MISMATCH", "This call is not the change that was requested."
        )
    decide(session, principal, item, "APPROVED", None)


def decide(
    session: Session, principal: Principal, item: ChangeRequest, state: str, note: str | None
) -> None:
    item.state = state
    item.decided_by = principal.user_id
    item.decided_at = datetime.now(UTC)
    item.decision_note = note
    session.add(
        AuditEvent(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            entity_type="change_request",
            entity_id=item.id,
            action=state,
            entity_version=1,
        )
    )
    session.flush()


def out(item: ChangeRequest, names: dict[UUID, str]) -> dict[str, Any]:
    return {
        "id": str(item.id),
        "area": item.area,
        "entity_type": item.entity_type,
        "entity_id": str(item.entity_id) if item.entity_id else None,
        "summary": item.summary,
        "method": item.method,
        "path": item.path,
        "body": item.body,
        "state": item.state,
        "requested_by": names.get(item.requested_by),
        "requested_at": item.requested_at.astimezone(UTC).isoformat(),
        "decided_by": names.get(item.decided_by) if item.decided_by else None,
        "decided_at": item.decided_at.astimezone(UTC).isoformat() if item.decided_at else None,
        "decision_note": item.decision_note,
    }


@router.get("")
def list_requests(
    principal: CurrentUser,
    session: Database,
    state: Literal["PENDING", "APPROVED", "REJECTED", "CANCELLED", "ALL"] = "PENDING",
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> dict[str, Any]:
    """Admins see the organization's queue; everyone else sees their own requests."""
    base = [ChangeRequest.organization_id == principal.organization_id]
    if not is_admin(principal.roles):
        base.append(ChangeRequest.requested_by == principal.user_id)
    conditions = [*base, ChangeRequest.state == state] if state != "ALL" else base
    items = session.scalars(
        select(ChangeRequest)
        .where(*conditions)
        .order_by(ChangeRequest.requested_at.desc())
        .limit(limit)
    ).all()
    people = {i.requested_by for i in items} | {i.decided_by for i in items if i.decided_by}
    names = (
        {
            user_id: username
            for user_id, username in session.execute(
                select(User.id, User.username).where(User.id.in_(people))
            )
        }
        if people
        else {}
    )
    pending = session.scalar(
        select(func.count())
        .select_from(ChangeRequest)
        .where(*base, ChangeRequest.state == "PENDING")
    )
    return {"items": [out(i, names) for i in items], "pending": pending or 0}


class Decision(BaseModel):
    note: str = Field(min_length=1, max_length=1000)


def owned_request(session: Session, principal: Principal, request_id: UUID) -> ChangeRequest:
    item = session.scalar(
        select(ChangeRequest)
        .where(
            ChangeRequest.id == request_id,
            ChangeRequest.organization_id == principal.organization_id,
        )
        .with_for_update()
    )
    if item is None:
        raise ApiError(404, "NOT_FOUND", "This change request is not available.")
    if item.state != "PENDING":
        raise ApiError(409, "CHANGE_REQUEST_CLOSED", "This change request is already closed.")
    return item


@router.post("/{request_id}/reject")
def reject(
    request_id: UUID, payload: Decision, principal: Writer, session: Database
) -> dict[str, Any]:
    if not is_admin(principal.roles):
        raise ApiError(403, "ADMIN_REQUIRED", "Only an owner or admin decides change requests.")
    item = owned_request(session, principal, request_id)
    decide(session, principal, item, "REJECTED", payload.note.strip())
    session.commit()
    return {"id": str(item.id), "state": item.state}


@router.post("/{request_id}/cancel")
def cancel(request_id: UUID, principal: Writer, session: Database) -> dict[str, Any]:
    item = owned_request(session, principal, request_id)
    if item.requested_by != principal.user_id:
        raise ApiError(403, "NOT_YOURS", "Only the person who asked can withdraw a request.")
    decide(session, principal, item, "CANCELLED", None)
    session.commit()
    return {"id": str(item.id), "state": item.state}
