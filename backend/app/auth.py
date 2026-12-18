import hashlib
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy import select, update

from app.db.models import Organization
from app.db.reference_models import AuthSession, Membership, MembershipFacility, User
from app.db.session import Database
from app.errors import ApiError
from app.permissions import WRITE_ACCESS, can_read, is_admin
from app.throttle import (
    clear_user,
    client_address,
    ensure_not_locked,
    record_failure,
    throttle_keys,
    utcnow,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Local authentication"])
PASSWORDS = PasswordHasher()
COOKIE = "moduload_session"
SESSION_HOURS = 8
# Equal-cost verification for a nonexistent username; never an actual account password.
DUMMY_HASH = PASSWORDS.hash(secrets.token_urlsafe(32))


def token_hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=1, max_length=1024)
    organization_id: UUID | None = None


class Identity(BaseModel):
    username: str
    organization_id: UUID
    organization_name: str
    roles: list[str]
    csrf_token: str
    all_facilities: bool
    facility_ids: list[UUID]
    password_change_required: bool
    ui_theme: Literal["LIGHT", "DARK", "SYSTEM"] = "SYSTEM"
    full_name: str | None = None
    email: str | None = None


EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ProfileInput(BaseModel):
    """Name and email shown in the account menu and the user list. Blank clears a field."""

    model_config = ConfigDict(extra="forbid")
    full_name: str | None = Field(default=None, max_length=100)
    email: str | None = Field(default=None, max_length=254)

    @field_validator("full_name")
    @classmethod
    def tidy_name(cls, value: str | None) -> str | None:
        value = " ".join((value or "").split())
        return value or None

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str | None) -> str | None:
        value = (value or "").strip().lower()
        if not value:
            return None
        if not EMAIL.fullmatch(value):
            raise ValueError("Enter an email like name@example.com")
        return value


class PreferencesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ui_theme: Literal["LIGHT", "DARK", "SYSTEM"]


class PasswordChangeInput(BaseModel):
    current_password: SecretStr = Field(min_length=1, max_length=1024)
    new_password: SecretStr = Field(min_length=12, max_length=1024)


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    organization_id: UUID
    username: str
    roles: tuple[str, ...]
    session_hash: str
    csrf_token: str
    all_facilities: bool = True
    facility_ids: tuple[UUID, ...] = ()
    password_change_required: bool = False


def facility_ids_for(session: Database, user_id: UUID, organization_id: UUID) -> tuple[UUID, ...]:
    return tuple(
        session.scalars(
            select(MembershipFacility.location_id)
            .where(
                MembershipFacility.user_id == user_id,
                MembershipFacility.organization_id == organization_id,
            )
            .order_by(MembershipFacility.location_id)
        )
    )


def authenticated(request: Request, session: Database) -> Principal:
    cookie = request.cookies.get(COOKIE)
    if not cookie or len(cookie) > 200:
        raise ApiError(401, "AUTH_REQUIRED", "Sign in to continue.")
    row = session.execute(
        select(AuthSession, User, Membership)
        .join(User, User.id == AuthSession.user_id)
        .join(
            Membership,
            (Membership.user_id == AuthSession.user_id)
            & (Membership.organization_id == AuthSession.organization_id),
        )
        .where(
            AuthSession.token_hash == token_hash(cookie),
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > datetime.now(UTC),
            User.active.is_(True),
        )
    ).first()
    if row is None:
        raise ApiError(401, "AUTH_REQUIRED", "Your session expired. Sign in again.")
    auth_session, user, membership = row
    return Principal(
        user.id,
        membership.organization_id,
        user.username,
        tuple(membership.roles),
        auth_session.token_hash,
        auth_session.csrf_token,
        membership.all_facilities,
        ()
        if membership.all_facilities
        else facility_ids_for(session, user.id, membership.organization_id),
        user.password_change_required,
    )


SignedIn = Annotated[Principal, Depends(authenticated)]


def active_user(principal: SignedIn) -> Principal:
    if principal.password_change_required:
        raise ApiError(403, "PASSWORD_CHANGE_REQUIRED", "Set a new password before continuing.")
    return principal


CurrentUser = Annotated[Principal, Depends(active_user)]


def verify_csrf(request: Request, principal: Principal) -> None:
    if not secrets.compare_digest(request.headers.get("X-CSRF-Token", ""), principal.csrf_token):
        raise ApiError(403, "CSRF_REQUIRED", "Refresh the page and retry your change.")


def writer(request: Request, principal: CurrentUser) -> Principal:
    """Any role that may change something; each endpoint still checks its own area."""
    verify_csrf(request, principal)
    if not any(WRITE_ACCESS.get(role) for role in principal.roles):
        raise ApiError(403, "READ_ONLY", "Your role can view reference data but cannot change it.")
    return principal


Writer = Annotated[Principal, Depends(writer)]


def admin_reader(principal: CurrentUser) -> Principal:
    if not is_admin(principal.roles):
        raise ApiError(403, "ADMIN_REQUIRED", "Only administrators can manage users.")
    return principal


def admin_writer(request: Request, principal: CurrentUser) -> Principal:
    verify_csrf(request, principal)
    return admin_reader(principal)


AdminReader = Annotated[Principal, Depends(admin_reader)]
AdminWriter = Annotated[Principal, Depends(admin_writer)]


def area_reader(area: str) -> Callable[[Principal], Principal]:
    """Router guard: freight, warehouse and money screens are not for HR or Safety (ADR 0022)."""

    def guard(principal: CurrentUser) -> Principal:
        if not can_read(principal.roles, area):
            raise ApiError(403, "AREA_FORBIDDEN", "Your role does not work with this area.")
        return principal

    return guard


def identity(principal: Principal, session: Database) -> Identity:
    organization = session.get(Organization, principal.organization_id)
    if organization is None:
        raise ApiError(401, "AUTH_REQUIRED", "Organization access is unavailable.")
    user = session.get(User, principal.user_id)
    return Identity(
        username=principal.username,
        organization_id=organization.id,
        organization_name=organization.name,
        roles=list(principal.roles),
        csrf_token=principal.csrf_token,
        all_facilities=principal.all_facilities,
        facility_ids=list(principal.facility_ids),
        password_change_required=principal.password_change_required,
        ui_theme=getattr(user, "ui_theme", "SYSTEM"),
        full_name=getattr(user, "full_name", None),
        email=getattr(user, "email", None),
    )


@router.put("/preferences", response_model=Identity)
def save_preferences(
    payload: PreferencesInput, request: Request, principal: SignedIn, session: Database
) -> Identity:
    """Appearance is personal: any signed-in user may change their own, nobody else's."""
    verify_csrf(request, principal)
    user = session.get(User, principal.user_id)
    if user is None:
        raise ApiError(401, "AUTH_REQUIRED", "Sign in to continue.")
    user.ui_theme = payload.ui_theme
    session.commit()
    return identity(principal, session)


@router.put("/profile", response_model=Identity)
def save_profile(
    payload: ProfileInput, request: Request, principal: SignedIn, session: Database
) -> Identity:
    """Your own name and email. Nothing is sent to the address."""
    verify_csrf(request, principal)
    user = session.get(User, principal.user_id)
    if user is None:
        raise ApiError(401, "AUTH_REQUIRED", "Sign in to continue.")
    user.full_name = payload.full_name
    user.email = payload.email
    session.commit()
    return identity(principal, session)


@router.post("/login", response_model=Identity)
def login(payload: LoginInput, request: Request, response: Response, session: Database) -> Identity:
    username = payload.username.strip().lower()
    now = utcnow()
    keys = throttle_keys(username, client_address(request, request.app.state.settings.hosted))
    ensure_not_locked(session, keys, now)
    user = session.scalar(select(User).where(User.username == username))
    try:
        PASSWORDS.verify(
            user.password_hash if user else DUMMY_HASH, payload.password.get_secret_value()
        )
        valid = user is not None and user.active
    except VerificationError:
        valid = False
    if not valid or user is None:
        record_failure(session, keys, now)
        raise ApiError(401, "INVALID_CREDENTIALS", "Username or password is incorrect.")
    clear_user(session, keys)
    query = select(Membership).where(Membership.user_id == user.id)
    if payload.organization_id is not None:
        query = query.where(Membership.organization_id == payload.organization_id)
    memberships = list(session.scalars(query))
    if len(memberships) != 1:
        raise ApiError(403, "ORGANIZATION_REQUIRED", "Choose an organization you can access.")
    membership = memberships[0]
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    stored = AuthSession(
        token_hash=token_hash(token),
        user_id=user.id,
        organization_id=membership.organization_id,
        csrf_token=csrf,
        expires_at=datetime.now(UTC) + timedelta(hours=SESSION_HOURS),
    )
    session.add(stored)
    principal = Principal(
        user.id,
        membership.organization_id,
        user.username,
        tuple(membership.roles),
        stored.token_hash,
        csrf,
        membership.all_facilities,
        ()
        if membership.all_facilities
        else facility_ids_for(session, user.id, membership.organization_id),
        user.password_change_required,
    )
    result = identity(principal, session)
    session.commit()
    response.set_cookie(
        COOKIE,
        token,
        max_age=SESSION_HOURS * 3600,
        httponly=True,
        samesite="strict",
        secure=request.app.state.settings.hosted,
        path="/api/v1",
    )
    return result


@router.get("/session", response_model=Identity)
def current(principal: SignedIn, session: Database) -> Identity:
    return identity(principal, session)


@router.post("/password", response_model=Identity)
def change_password(
    payload: PasswordChangeInput, request: Request, principal: SignedIn, session: Database
) -> Identity:
    verify_csrf(request, principal)
    user = session.get(User, principal.user_id)
    if user is None:
        raise ApiError(401, "AUTH_REQUIRED", "Sign in to continue.")
    try:
        PASSWORDS.verify(user.password_hash, payload.current_password.get_secret_value())
    except VerificationError:
        raise ApiError(403, "INVALID_CREDENTIALS", "Current password is incorrect.") from None
    new = payload.new_password.get_secret_value()
    if new == payload.current_password.get_secret_value():
        raise ApiError(
            422, "PASSWORD_UNCHANGED", "Choose a password different from the current one."
        )
    user.password_hash = PASSWORDS.hash(new)
    user.password_change_required = False
    # Other sessions of this user end; the current one continues.
    session.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user.id,
            AuthSession.token_hash != principal.session_hash,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
    )
    result = identity(replace(principal, password_change_required=False), session)
    session.commit()
    return result


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, principal: SignedIn, session: Database) -> None:
    verify_csrf(request, principal)
    stored = session.get(AuthSession, principal.session_hash)
    if stored is not None:
        stored.revoked_at = datetime.now(UTC)
    session.commit()
    response.delete_cookie(
        COOKIE,
        path="/api/v1",
        httponly=True,
        samesite="strict",
        secure=request.app.state.settings.hosted,
    )
