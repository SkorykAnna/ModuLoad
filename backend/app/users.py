"""Organization user administration (ADR 0008). Administrators only."""

import hashlib
import re
import secrets
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body
from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from sqlalchemy import func, or_, select, update

from app.auth import PASSWORDS, AdminReader, AdminWriter, Principal, ProfileInput
from app.db.reference_models import (
    AuditEvent,
    AuthSession,
    Location,
    Membership,
    MembershipFacility,
    User,
)
from app.db.session import Database
from app.errors import ApiError
from app.permissions import Role, is_admin, is_owner

router = APIRouter(prefix="/api/v1/admin/users", tags=["User administration"])
USERNAME = re.compile(r"^[a-z0-9][a-z0-9._-]{2,99}$")
Roles = Annotated[list[Role], Field(min_length=1, max_length=8)]


class ScopeInput(BaseModel):
    roles: Roles
    all_facilities: bool = True
    facility_ids: list[UUID] = Field(default_factory=list, max_length=200)

    @field_validator("roles")
    @classmethod
    def unique_roles(cls, value: list[Role]) -> list[Role]:
        if len(set(value)) != len(value):
            raise ValueError("Roles must be unique")
        return value

    @model_validator(mode="after")
    def scope_consistent(self) -> "ScopeInput":
        if self.all_facilities and self.facility_ids:
            raise ValueError("Leave facilities empty when access covers all facilities")
        if not self.all_facilities and not self.facility_ids:
            raise ValueError("Choose at least one facility or allow all facilities")
        if len(set(self.facility_ids)) != len(self.facility_ids):
            raise ValueError("Facilities must be unique")
        return self


class UserCreate(ScopeInput):
    full_name: str | None = Field(default=None, max_length=100)
    email: str | None = Field(default=None, max_length=254)
    username: str = Field(min_length=3, max_length=100)
    # Optional first password chosen by the admin; otherwise one is generated. Either way the
    # user sets their own at first sign-in. No email is sent: the admin hands it over privately.
    password: SecretStr | None = Field(default=None, min_length=12, max_length=1024)

    @field_validator("username")
    @classmethod
    def valid_username(cls, value: str) -> str:
        value = value.strip().lower()
        if not USERNAME.fullmatch(value):
            raise ValueError("Use 3–100 lowercase letters, digits, dots, dashes or underscores")
        return value

    @model_validator(mode="after")
    def tidy_profile(self) -> "UserCreate":
        profile = ProfileInput(full_name=self.full_name, email=self.email)
        self.full_name, self.email = profile.full_name, profile.email
        return self


class UserUpdate(ScopeInput):
    active: bool


class UserOutput(BaseModel):
    id: UUID
    username: str
    full_name: str | None
    email: str | None
    active: bool
    roles: list[str]
    all_facilities: bool
    facility_ids: list[UUID]
    password_change_required: bool
    created_at: datetime


class CreatedUser(BaseModel):
    user: UserOutput
    # Shown once; never stored in plain text, logs or receipts.
    temporary_password: str


class PasswordReset(BaseModel):
    temporary_password: str


class PasswordResetInput(BaseModel):
    password: SecretStr | None = Field(default=None, min_length=12, max_length=1024)


def need_owner(principal: Principal) -> None:
    if not is_owner(principal.roles):
        raise ApiError(
            403, "OWNER_REQUIRED", "Only the account owner adds users and changes roles."
        )


def guard_target(principal: Principal, user: User, membership: Membership) -> None:
    """Admins reset passwords and switch accounts on or off, but not for the owner or admins."""
    if user.id == principal.user_id:
        return
    if not is_owner(principal.roles) and is_admin(membership.roles):
        raise ApiError(
            403, "OWNER_REQUIRED", "Only the account owner manages the owner and admin accounts."
        )


def temporary_password() -> str:
    return secrets.token_urlsafe(12)


def output(session: Database, user: User, membership: Membership) -> UserOutput:
    facilities = session.scalars(
        select(MembershipFacility.location_id)
        .where(
            MembershipFacility.user_id == user.id,
            MembershipFacility.organization_id == membership.organization_id,
        )
        .order_by(MembershipFacility.location_id)
    ).all()
    return UserOutput(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        email=user.email,
        active=user.active,
        roles=list(membership.roles),
        all_facilities=membership.all_facilities,
        facility_ids=list(facilities),
        password_change_required=user.password_change_required,
        created_at=user.created_at,
    )


def member(session: Database, principal: Principal, user_id: UUID) -> tuple[User, Membership]:
    row = session.execute(
        select(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .where(User.id == user_id, Membership.organization_id == principal.organization_id)
    ).first()
    if row is None:
        raise ApiError(404, "NOT_FOUND", "This user is not available in your organization.")
    return row[0], row[1]


def current_facilities(session: Database, user_id: UUID, membership: Membership) -> list[UUID]:
    return list(
        session.scalars(
            select(MembershipFacility.location_id).where(
                MembershipFacility.user_id == user_id,
                MembershipFacility.organization_id == membership.organization_id,
            )
        )
    )


def check_facilities(session: Database, principal: Principal, facility_ids: list[UUID]) -> None:
    if not facility_ids:
        return
    found = session.scalar(
        select(func.count())
        .select_from(Location)
        .where(
            Location.id.in_(facility_ids),
            Location.organization_id == principal.organization_id,
            Location.kind == "FACILITY",
        )
    )
    if found != len(facility_ids):
        raise ApiError(422, "INVALID_FACILITY", "Choose facility locations from your organization.")


def set_facilities(
    session: Database, user_id: UUID, organization_id: UUID, facility_ids: list[UUID]
) -> None:
    session.query(MembershipFacility).filter(
        MembershipFacility.user_id == user_id,
        MembershipFacility.organization_id == organization_id,
    ).delete()
    session.add_all(
        MembershipFacility(user_id=user_id, organization_id=organization_id, location_id=location)
        for location in facility_ids
    )


def revoke_sessions(session: Database, user_id: UUID) -> None:
    session.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


def audit(session: Database, principal: Principal, user_id: UUID, action: str) -> None:
    session.add(
        AuditEvent(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            entity_type="user",
            entity_id=user_id,
            action=action,
            # Users carry no optimistic version yet; 1 marks a non-versioned entity.
            entity_version=1,
        )
    )


@router.get("", response_model=list[UserOutput])
def list_users(principal: AdminReader, session: Database) -> list[UserOutput]:
    rows = session.execute(
        select(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.organization_id == principal.organization_id)
        .order_by(User.username)
    ).all()
    return [output(session, user, membership) for user, membership in rows]


@router.post("", status_code=201, response_model=CreatedUser)
def create_user(payload: UserCreate, principal: AdminWriter, session: Database) -> CreatedUser:
    need_owner(principal)
    if "OWNER" in payload.roles:
        raise ApiError(422, "OWNER_TRANSFER", "Ownership moves only with Transfer ownership.")
    if session.scalar(select(User.id).where(User.username == payload.username)) is not None:
        raise ApiError(409, "USERNAME_TAKEN", "This username is already in use.")
    check_facilities(session, principal, payload.facility_ids)
    password = payload.password.get_secret_value() if payload.password else temporary_password()
    user = User(
        username=payload.username,
        password_hash=PASSWORDS.hash(password),
        password_change_required=True,
        full_name=payload.full_name,
        email=payload.email,
    )
    session.add(user)
    session.flush()
    membership = Membership(
        user_id=user.id,
        organization_id=principal.organization_id,
        roles=list(payload.roles),
        all_facilities=payload.all_facilities,
    )
    session.add(membership)
    session.flush()
    set_facilities(session, user.id, principal.organization_id, payload.facility_ids)
    audit(session, principal, user.id, "CREATE")
    session.flush()
    session.refresh(user)
    result = CreatedUser(user=output(session, user, membership), temporary_password=password)
    session.commit()
    return result


def lock_admin_changes(session: Database, principal: Principal) -> None:
    """Serialize role/active changes per organization, then confirm the caller is still an admin.

    Without this, two admins demoting each other at the same moment both see two admins
    and both succeed, leaving none (review finding, users.py).
    """
    key = int.from_bytes(
        hashlib.sha256(f"admin-roles:{principal.organization_id}".encode()).digest()[:8],
        signed=True,
    )
    session.execute(select(func.pg_advisory_xact_lock(key)))
    still_admin = session.scalar(
        select(func.count())
        .select_from(Membership)
        .join(User, User.id == Membership.user_id)
        .where(
            Membership.organization_id == principal.organization_id,
            Membership.user_id == principal.user_id,
            User.active.is_(True),
            or_(Membership.roles.contains(["ADMIN"]), Membership.roles.contains(["OWNER"])),
        )
    )
    if not still_admin:
        raise ApiError(
            403, "ROLE_FORBIDDEN", "Your admin role was removed. Reload and sign in again."
        )


def active_admins(session: Database, organization_id: UUID) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(Membership)
            .join(User, User.id == Membership.user_id)
            .where(
                Membership.organization_id == organization_id,
                User.active.is_(True),
                or_(Membership.roles.contains(["ADMIN"]), Membership.roles.contains(["OWNER"])),
            )
        )
        or 0
    )


@router.patch("/{user_id}", response_model=UserOutput)
def update_user(
    user_id: UUID, payload: UserUpdate, principal: AdminWriter, session: Database
) -> UserOutput:
    lock_admin_changes(session, principal)
    user, membership = member(session, principal, user_id)
    guard_target(principal, user, membership)
    access_changed = (
        sorted(payload.roles) != sorted(membership.roles)
        or payload.all_facilities != membership.all_facilities
        or sorted(payload.facility_ids) != sorted(current_facilities(session, user.id, membership))
    )
    if access_changed:
        need_owner(principal)
    if user.id == principal.user_id and (not is_admin(payload.roles) or not payload.active):
        raise ApiError(
            409, "SELF_LOCKOUT", "You cannot remove your own admin role or deactivate yourself."
        )
    if ("OWNER" in payload.roles) != ("OWNER" in membership.roles):
        raise ApiError(422, "OWNER_TRANSFER", "Ownership moves only with Transfer ownership.")
    if "OWNER" in membership.roles and not payload.active:
        raise ApiError(409, "OWNER_ACTIVE", "The account owner stays active.")
    check_facilities(session, principal, payload.facility_ids)
    was_active_admin = user.active and is_admin(membership.roles)
    stays_active_admin = payload.active and is_admin(payload.roles)
    if was_active_admin and not stays_active_admin:
        if active_admins(session, principal.organization_id) <= 1:
            raise ApiError(409, "LAST_ADMIN", "The organization needs at least one active admin.")
    membership.roles = list(payload.roles)
    membership.all_facilities = payload.all_facilities
    set_facilities(session, user.id, principal.organization_id, payload.facility_ids)
    if user.active and not payload.active:
        revoke_sessions(session, user.id)
    user.active = payload.active
    audit(session, principal, user.id, "UPDATE")
    session.flush()
    result = output(session, user, membership)
    session.commit()
    return result


@router.put("/{user_id}/profile", response_model=UserOutput)
def update_profile(
    user_id: UUID, payload: ProfileInput, principal: AdminWriter, session: Database
) -> UserOutput:
    """Admins fill in a user's name and email; the owner and admins only by the owner."""
    user, membership = member(session, principal, user_id)
    guard_target(principal, user, membership)
    user.full_name = payload.full_name
    user.email = payload.email
    audit(session, principal, user.id, "UPDATE_PROFILE")
    session.flush()
    result = output(session, user, membership)
    session.commit()
    return result


@router.post("/{user_id}/reset-password", response_model=PasswordReset)
def reset_password(
    user_id: UUID,
    principal: AdminWriter,
    session: Database,
    payload: Annotated[PasswordResetInput | None, Body()] = None,
) -> PasswordReset:
    user, target = member(session, principal, user_id)
    if user.id == principal.user_id:
        raise ApiError(409, "SELF_RESET", "Change your own password from your account instead.")
    guard_target(principal, user, target)
    chosen = payload.password if payload else None
    password = chosen.get_secret_value() if chosen else temporary_password()
    user.password_hash = PASSWORDS.hash(password)
    user.password_change_required = True
    revoke_sessions(session, user.id)
    audit(session, principal, user.id, "RESET_PASSWORD")
    session.commit()
    return PasswordReset(temporary_password=password)


@router.post("/{user_id}/transfer-ownership", response_model=UserOutput)
def transfer_ownership(user_id: UUID, principal: AdminWriter, session: Database) -> UserOutput:
    """The owner hands the account to another active user and stays on as an admin."""
    need_owner(principal)
    lock_admin_changes(session, principal)
    user, membership = member(session, principal, user_id)
    if user.id == principal.user_id:
        raise ApiError(409, "ALREADY_OWNER", "You already own this account.")
    if not user.active:
        raise ApiError(409, "USER_INACTIVE", "Activate the account before handing it over.")
    _, mine = member(session, principal, principal.user_id)
    mine.roles = [*(role for role in mine.roles if role not in ("OWNER", "ADMIN")), "ADMIN"]
    session.flush()  # one owner at a time: the old owner's role goes first
    membership.roles = [*(role for role in membership.roles if role != "ADMIN"), "OWNER"]
    audit(session, principal, user.id, "TRANSFER_OWNERSHIP")
    session.flush()
    result = output(session, user, membership)
    session.commit()
    return result
