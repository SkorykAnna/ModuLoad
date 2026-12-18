"""Idempotent commands shared by directories and shipments.

A client sends an Idempotency-Key with each change. The same key with the same request
returns the stored response; the same key with a different request is a conflict. The
advisory lock makes two concurrent retries of one key run one after the other.

Callers check the caller's current role and record scope (organization, facility, owner)
BEFORE `begin`: a stored response is history of what this user could see, and a replay must
not show it to someone who has since lost access. Where a response depends on what the role
may see (contact values), the caller re-renders it instead of returning the stored copy.
"""

import hashlib
import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import Principal
from app.db.reference_models import CommandReceipt
from app.errors import ApiError


def fingerprint(method: str, path: str, payload: Any) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256((method + path + body).encode()).hexdigest()


def begin(session: Session, principal: Principal, key: str, request_hash: str) -> Any | None:
    """Lock the key; return the stored response for a replay, or None to run the command."""
    lock = int.from_bytes(
        hashlib.sha256(f"{principal.organization_id}:{principal.user_id}:{key}".encode()).digest()[
            :8
        ],
        signed=True,
    )
    session.execute(select(func.pg_advisory_xact_lock(lock)))
    existing = session.scalar(
        select(CommandReceipt).where(
            CommandReceipt.organization_id == principal.organization_id,
            CommandReceipt.user_id == principal.user_id,
            CommandReceipt.key == key,
        )
    )
    if existing is None:
        return None
    if existing.request_hash != request_hash:
        raise ApiError(
            409, "IDEMPOTENCY_CONFLICT", "This action key was used for a different change."
        )
    return existing.response


def remember(
    session: Session, principal: Principal, key: str, request_hash: str, response: Any
) -> None:
    session.add(
        CommandReceipt(
            organization_id=principal.organization_id,
            user_id=principal.user_id,
            key=key,
            request_hash=request_hash,
            response=response,
        )
    )
