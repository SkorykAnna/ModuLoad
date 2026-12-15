"""Database-backed sign-in throttling; works across stateless serverless instances."""

import hashlib
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.db.reference_models import LoginThrottle
from app.errors import ApiError

WINDOW = timedelta(minutes=15)
LIMITS = {"user": 10, "address": 30}

# One atomic upsert per key: a failure outside the window restarts the count,
# and reaching the limit locks the key for one window.
RECORD_FAILURE = text(
    """
    INSERT INTO login_throttle (key_hash, failures, window_started_at, locked_until)
    VALUES (:key, 1, :now, CASE WHEN :limit <= 1 THEN CAST(:now AS timestamptz) + :window END)
    ON CONFLICT (key_hash) DO UPDATE SET
      failures = CASE
        WHEN login_throttle.window_started_at < CAST(:now AS timestamptz) - :window THEN 1
        ELSE login_throttle.failures + 1 END,
      window_started_at = CASE
        WHEN login_throttle.window_started_at < CAST(:now AS timestamptz) - :window THEN :now
        ELSE login_throttle.window_started_at END,
      locked_until = CASE
        WHEN login_throttle.window_started_at >= CAST(:now AS timestamptz) - :window
             AND login_throttle.failures + 1 >= :limit
        THEN CAST(:now AS timestamptz) + :window
        ELSE login_throttle.locked_until END
    """
)


def client_address(request: Request, hosted: bool) -> str:
    if hosted:
        # Set by Vercel's edge; a client cannot supply its own value for these.
        for header in ("x-vercel-forwarded-for", "x-real-ip"):
            value = request.headers.get(header, "").split(",")[0].strip()
            if value:
                return value
    return request.client.host if request.client else "unknown"


def throttle_keys(username: str, address: str) -> dict[str, str]:
    def digest(kind: str, value: str) -> str:
        return hashlib.sha256(f"{kind}:{value}".encode()).hexdigest()

    return {"user": digest("user", username), "address": digest("address", address)}


def ensure_not_locked(session: Session, keys: dict[str, str], now: datetime) -> None:
    locked: list[datetime] = [
        until
        for until in session.scalars(
            select(LoginThrottle.locked_until).where(
                LoginThrottle.key_hash.in_(keys.values()), LoginThrottle.locked_until > now
            )
        )
        if until is not None
    ]
    if locked:
        minutes = max(1, int((max(locked) - now).total_seconds() // 60) + 1)
        raise ApiError(
            429,
            "TOO_MANY_ATTEMPTS",
            f"Too many failed sign-in attempts. Try again in {minutes} min.",
        )


def record_failure(session: Session, keys: dict[str, str], now: datetime) -> None:
    for kind, key in keys.items():
        session.execute(
            RECORD_FAILURE, {"key": key, "now": now, "window": WINDOW, "limit": LIMITS[kind]}
        )
    session.commit()


def clear_user(session: Session, keys: dict[str, str]) -> None:
    session.execute(delete(LoginThrottle).where(LoginThrottle.key_hash == keys["user"]))


def utcnow() -> datetime:
    return datetime.now(UTC)
