"""Resource directory profiles, contacts, typed traits and driver credentials (ADR 0018, R1–R2).

Server-side rules: organization scope everywhere; Read-only users never receive contact
values; work authorization is Admin-only; approval / DO_NOT_USE are Admin decisions.
Audit rows carry actions and versions only, never contact values or document data.
"""

import re
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app import commands
from app.approvals import gate
from app.auth import CurrentUser, Principal, Writer
from app.db.directory_models import (
    CHANNELS,
    ContactLink,
    ContactMethod,
    ContactPerson,
    DriverAreaPreference,
    DriverCredential,
    EntityTrait,
    FeatureDefinition,
    PartyProfile,
    SiteProfile,
)
from app.db.reference_models import AuditEvent, Driver, Location, Party, Vehicle
from app.db.session import Database
from app.errors import ApiError
from app.permissions import STORAGE_SITES, can_write, is_admin, is_storage
from app.scheduling import lock_schedule
from app.timezones import site_zone

router = APIRouter(prefix="/api/v1", tags=["Resource directories"])
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]
Tri = Literal["YES", "NO", "UNKNOWN"]
Req = Literal["REQUIRED", "NOT_REQUIRED", "UNKNOWN"]
OwnerKind = Literal["party", "location", "driver", "vehicle"]
OWNER_MODELS: dict[str, Any] = {
    "party": Party,
    "location": Location,
    "driver": Driver,
    "vehicle": Vehicle,
}
OWNER_WRITE = {
    "party": "parties",
    "location": "locations",
    "driver": "drivers",
    "vehicle": "vehicles",
}
SCOPE_OF = {"vehicle": "VEHICLE", "driver": "DRIVER", "party": "PARTY", "location": "LOCATION"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def audit(session: Session, principal: Principal, kind: str, entity: UUID, action: str,
          version: int = 1) -> None:  # fmt: skip
    session.add(
        AuditEvent(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            entity_type=kind,
            entity_id=entity,
            action=action[:30],
            entity_version=version,
        )
    )


def owned(session: Session, principal: Principal, kind: str, record_id: UUID) -> Any:
    model = OWNER_MODELS[kind]
    record = session.scalar(
        select(model).where(
            model.id == record_id, model.organization_id == principal.organization_id
        )
    )
    if record is None:
        raise ApiError(404, "NOT_FOUND", "This record is not available in your organization.")
    return record


def require_write(principal: Principal, kind: str) -> None:
    if not can_write(principal.roles, OWNER_WRITE[kind]):
        raise ApiError(403, "ROLE_FORBIDDEN", "Your role cannot change this directory.")


def check_version(current: int, given: int | None) -> None:
    if given is not None and given != current:
        raise ApiError(409, "STALE_VERSION", "This record changed. Reload it before saving again.")


# ------------------------------------------------------------------ catalog


@router.get("/feature-definitions")
def feature_definitions(
    principal: CurrentUser,
    session: Database,
    scope: Literal["VEHICLE", "DRIVER", "PARTY", "LOCATION"] | None = None,
) -> list[dict[str, Any]]:
    query = select(FeatureDefinition).where(FeatureDefinition.active.is_(True))
    if scope:
        query = query.where(FeatureDefinition.scope == scope)
    return [
        {
            "code": item.code,
            "scope": item.scope,
            "label": item.label,
            "value_type": item.value_type,
            "allowed_values": item.allowed_values,
            "number_label": item.number_label,
            "supports_strength": item.supports_strength,
            "requires_note": item.requires_note,
            "help_text": item.help_text,
        }
        for item in session.scalars(
            query.order_by(FeatureDefinition.scope, FeatureDefinition.sort_order)
        )
    ]


# ------------------------------------------------------------- site profiles

SITE_FIELDS = (
    "capabilities", "operator_party_id", "shipping_hours", "receiving_hours",
    "appointment_instructions", "access_instructions", "long_loading", "long_unloading",
    "typical_load_minutes", "typical_unload_minutes", "dock_high_only", "liftgate_required",
    "strict_appointment", "poc_only", "airport", "escort_required", "ownership", "fee_mode",
    "fee_rate", "fee_unit", "cost_assessment", "handling_speed",
)  # fmt: skip


class SiteProfileInput(Strict):
    capabilities: list[Literal["SHIPPER", "RECEIVER", "WAREHOUSE", "CROSS_DOCK"]] = Field(
        min_length=1, max_length=4
    )
    operator_party_id: UUID | None = None
    shipping_hours: str | None = Field(default=None, max_length=200)
    receiving_hours: str | None = Field(default=None, max_length=200)
    appointment_instructions: str | None = Field(default=None, max_length=2000)
    access_instructions: str | None = Field(default=None, max_length=2000)
    long_loading: Tri = "UNKNOWN"
    long_unloading: Tri = "UNKNOWN"
    typical_load_minutes: int | None = Field(default=None, ge=0, le=24 * 60)
    typical_unload_minutes: int | None = Field(default=None, ge=0, le=24 * 60)
    dock_high_only: Req = "UNKNOWN"
    liftgate_required: Req = "UNKNOWN"
    strict_appointment: Req = "UNKNOWN"
    poc_only: Req = "UNKNOWN"
    airport: Tri = "UNKNOWN"
    escort_required: Req = "UNKNOWN"
    ownership: Literal["COMPANY", "EXTERNAL", "UNKNOWN"] | None = None
    fee_mode: Literal["FREE", "PAID", "MIXED", "UNKNOWN"] | None = None
    fee_rate: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    fee_unit: str | None = Field(default=None, max_length=40)
    cost_assessment: Literal["LOW", "HIGH", "UNKNOWN"] | None = None
    handling_speed: Literal["FAST", "SLOW", "UNKNOWN"] | None = None
    version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def coherent(self) -> "SiteProfileInput":
        self.capabilities = sorted(set(self.capabilities))
        storage = {"WAREHOUSE", "CROSS_DOCK"} & set(self.capabilities)
        if not storage:
            # Warehouse fields belong to warehouse / cross-dock sites only.
            for name in ("ownership", "fee_mode", "fee_rate", "fee_unit", "cost_assessment",
                         "handling_speed"):  # fmt: skip
                setattr(self, name, None)
        else:
            self.ownership = self.ownership or "UNKNOWN"
            self.fee_mode = self.fee_mode or "UNKNOWN"
            self.cost_assessment = self.cost_assessment or "UNKNOWN"
            self.handling_speed = self.handling_speed or "UNKNOWN"
        if self.fee_rate is not None and self.fee_mode not in ("PAID", "MIXED"):
            raise ValueError("A fee rate needs fee mode Paid or Mixed")
        return self


def site_out(location: Location, profile: SiteProfile | None) -> dict[str, Any]:
    values = {name: getattr(profile, name) for name in SITE_FIELDS} if profile else {}
    for name in ("operator_party_id",):
        if values.get(name) is not None:
            values[name] = str(values[name])
    if values.get("fee_rate") is not None:
        values["fee_rate"] = str(values["fee_rate"])
    return {
        "location_id": str(location.id),
        "exists": profile is not None,
        "version": profile.version if profile else None,
        **values,
    }


@router.get("/locations/{location_id}/site-profile")
def get_site_profile(
    location_id: UUID, principal: CurrentUser, session: Database
) -> dict[str, Any]:
    location = owned(session, principal, "location", location_id)
    profile = session.scalar(select(SiteProfile).where(SiteProfile.location_id == location.id))
    return site_out(location, profile)


@router.put("/locations/{location_id}/site-profile")
def put_site_profile(
    location_id: UUID,
    payload: SiteProfileInput,
    request: Request,
    principal: Writer,
    session: Database,
) -> dict[str, Any]:
    require_write(principal, "location")
    location = owned(session, principal, "location", location_id)
    current = session.scalar(select(SiteProfile).where(SiteProfile.location_id == location.id))
    if is_storage(current) or set(payload.capabilities or []) & set(STORAGE_SITES):
        gate(
            session,
            principal,
            request,
            payload,
            area="warehouse-sites",
            entity_type="location",
            entity_id=location.id,
            summary=f"Change warehouse site {location.name}",
        )
    if location.kind != "FACILITY":
        raise ApiError(
            422, "FACILITY_REQUIRED", "Only a facility location with a full address can be a site."
        )
    if payload.operator_party_id is not None:
        owned(session, principal, "party", payload.operator_party_id)
    profile = session.scalar(
        select(SiteProfile).where(SiteProfile.location_id == location.id).with_for_update()
    )
    if profile is None:
        profile = SiteProfile(organization_id=principal.organization_id, location_id=location.id)
        session.add(profile)
    else:
        check_version(profile.version, payload.version)
        profile.version += 1
    for name in SITE_FIELDS:
        setattr(profile, name, getattr(payload, name))
    profile.updated_at = datetime.now(UTC)
    session.flush()
    audit(session, principal, "site_profile", location.id, "UPDATE", profile.version)
    session.commit()
    return site_out(location, profile)


# ------------------------------------------------------------- party profiles


class PartyProfileInput(Strict):
    approval_status: Literal["APPROVED", "PENDING", "NOT_APPROVED", "UNKNOWN"] = "UNKNOWN"
    do_not_use: bool = False
    do_not_use_reason: str | None = Field(default=None, max_length=2000)
    allowed_channels: list[Literal["EMAIL", "PHONE", "TELEGRAM", "WHATSAPP", "OTHER"]] | None = None
    channel_policy: Literal["ANY", "PREFERRED", "ONLY"] = "ANY"
    service_areas: str | None = Field(default=None, max_length=2000)
    service_notes: str | None = Field(default=None, max_length=4000)
    account_reference: str | None = Field(default=None, max_length=100)
    version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def coherent(self) -> "PartyProfileInput":
        if self.allowed_channels is not None:
            self.allowed_channels = sorted(set(self.allowed_channels), key=CHANNELS.index)
            if not self.allowed_channels:
                self.allowed_channels = None
        if self.channel_policy != "ANY" and not self.allowed_channels:
            raise ValueError("Choose the channels for Preferred / Only")
        if self.do_not_use and not (self.do_not_use_reason or "").strip():
            raise ValueError("Do not use needs a reason")
        if not self.do_not_use:
            self.do_not_use_reason = None
        return self


PARTY_FIELDS = (
    "approval_status", "do_not_use", "do_not_use_reason", "allowed_channels", "channel_policy",
    "service_areas", "service_notes", "account_reference",
)  # fmt: skip


def channel_label(profile: PartyProfile | None) -> str | None:
    """Email only / Calls only / Telegram–WhatsApp only, from one channel set."""
    if profile is None or profile.channel_policy != "ONLY" or not profile.allowed_channels:
        return None
    channels = set(profile.allowed_channels)
    if channels == {"EMAIL"}:
        return "Email only"
    if channels == {"PHONE"}:
        return "Calls only"
    if channels <= {"TELEGRAM", "WHATSAPP"}:
        return "Telegram / WhatsApp only"
    return "Only: " + ", ".join(sorted(channels))


def party_out(party: Party, profile: PartyProfile | None, principal: Principal) -> dict[str, Any]:
    values = {name: getattr(profile, name) for name in PARTY_FIELDS} if profile else {
        "approval_status": "UNKNOWN", "do_not_use": False, "do_not_use_reason": None,
        "allowed_channels": None, "channel_policy": "ANY", "service_areas": None,
        "service_notes": None, "account_reference": None,
    }  # fmt: skip
    if not can_write(principal.roles, "parties"):
        # Read-only sees the disposition, not the internal reason (plan §9.2).
        values["do_not_use_reason"] = None
    return {
        "party_id": str(party.id),
        "exists": profile is not None,
        "version": profile.version if profile else None,
        "channel_label": channel_label(profile),
        **values,
    }


@router.get("/parties/{party_id}/profile")
def get_party_profile(party_id: UUID, principal: CurrentUser, session: Database) -> dict[str, Any]:
    party = owned(session, principal, "party", party_id)
    profile = session.scalar(select(PartyProfile).where(PartyProfile.party_id == party.id))
    return party_out(party, profile, principal)


@router.put("/parties/{party_id}/profile")
def put_party_profile(
    party_id: UUID, payload: PartyProfileInput, principal: Writer, session: Database
) -> dict[str, Any]:
    require_write(principal, "party")
    party = owned(session, principal, "party", party_id)
    profile = session.scalar(
        select(PartyProfile).where(PartyProfile.party_id == party.id).with_for_update()
    )
    current_approval = profile.approval_status if profile else "UNKNOWN"
    current_dnu = profile.do_not_use if profile else False
    current_reason = profile.do_not_use_reason if profile else None
    if not is_admin(principal.roles) and (
        payload.approval_status != current_approval
        or payload.do_not_use != current_dnu
        or (payload.do_not_use and payload.do_not_use_reason != current_reason)
    ):
        raise ApiError(
            403,
            "ADMIN_DECISION",
            "Only an administrator changes approval or Do not use. Add a review tag instead.",
        )
    if profile is None:
        profile = PartyProfile(organization_id=principal.organization_id, party_id=party.id)
        session.add(profile)
    else:
        check_version(profile.version, payload.version)
        profile.version += 1
    for name in PARTY_FIELDS:
        setattr(profile, name, getattr(payload, name))
    profile.updated_at = datetime.now(UTC)
    session.flush()
    audit(session, principal, "party_profile", party.id, "UPDATE", profile.version)
    session.commit()
    return party_out(party, profile, principal)


# ------------------------------------------------------------------- contacts

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_method(kind: str, value: str) -> str:
    if kind == "EMAIL":
        return value.strip().lower()
    if kind in ("PHONE", "WHATSAPP"):
        digits = re.sub(r"\D", "", value)
        return ("+" if value.strip().startswith("+") else "") + digits
    return value.strip().lower()


class MethodInput(Strict):
    id: UUID | None = None
    kind: Literal["PHONE", "EMAIL", "TELEGRAM", "WHATSAPP", "OTHER"]
    value: str = Field(min_length=1, max_length=200)
    extension: str | None = Field(default=None, max_length=20)
    label: Literal["PRIMARY", "BACKUP", "OTHER"] = "OTHER"
    priority: int = Field(default=100, ge=0, le=1000)
    hours: str | None = Field(default=None, max_length=200)
    timezone: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=1000)
    active: bool = True

    @model_validator(mode="after")
    def valid(self) -> "MethodInput":
        if self.kind == "EMAIL" and not EMAIL.match(self.value):
            raise ValueError("Enter a valid email address")
        if self.kind in ("PHONE", "WHATSAPP") and len(re.sub(r"\D", "", self.value)) < 7:
            raise ValueError("A phone number needs at least 7 digits")
        if self.extension and self.kind != "PHONE":
            raise ValueError("Only a phone has an extension")
        return self


class ContactInput(Strict):
    display_name: str = Field(min_length=1, max_length=200)
    title: str | None = Field(default=None, max_length=100)
    preferred_channel: Literal["PHONE", "EMAIL", "TELEGRAM", "WHATSAPP", "OTHER"] | None = None
    notes: str | None = Field(default=None, max_length=2000)
    active: bool = True
    verification: Literal["UNKNOWN", "REVIEWED"] = "UNKNOWN"
    methods: list[MethodInput] = Field(default=[], max_length=10)

    @model_validator(mode="after")
    def one_primary_per_channel(self) -> "ContactInput":
        seen: set[str] = set()
        for method in self.methods:
            if method.label == "PRIMARY" and method.active:
                if method.kind in seen:
                    raise ValueError(f"Only one primary {method.kind.lower()} per contact")
                seen.add(method.kind)
        return self


class LinkInput(Strict):
    purpose: Literal[
        "GENERAL", "DISPATCH", "AFTER_HOURS", "SHIPPING", "RECEIVING", "APPOINTMENTS",
        "SECURITY", "ACCOUNTING", "SELF",
    ] = "GENERAL"  # fmt: skip
    primary_for_purpose: bool = False
    is_designated_poc: bool = False
    active: bool = True


class NewContact(ContactInput):
    owner: str = Field(description="party:<id>, location:<id> or driver:<id>")
    link: LinkInput = LinkInput()


class ContactUpdate(ContactInput):
    version: int = Field(ge=1)


def parse_owner(value: str) -> tuple[str, UUID]:
    kind, _, raw = value.partition(":")
    if kind not in ("party", "location", "driver"):
        raise ApiError(422, "INVALID_OWNER", "Contacts belong to a party, site or driver.")
    try:
        return kind, UUID(raw)
    except ValueError:
        raise ApiError(
            422, "INVALID_OWNER", "Contacts belong to a party, site or driver."
        ) from None


def link_owner_filter(kind: str, owner_id: UUID) -> Any:
    return {"party": ContactLink.party_id, "location": ContactLink.location_id,
            "driver": ContactLink.driver_id}[kind] == owner_id  # fmt: skip


def contacts_for(
    session: Session, principal: Principal, kind: str, owner_id: UUID
) -> dict[str, Any]:
    links = session.execute(
        select(ContactLink, ContactPerson)
        .join(ContactPerson, ContactPerson.id == ContactLink.contact_id)
        .where(
            ContactLink.organization_id == principal.organization_id,
            link_owner_filter(kind, owner_id),
        )
        .order_by(ContactLink.active.desc(), ContactLink.purpose, ContactPerson.display_name)
    ).all()
    visible = can_write(principal.roles, OWNER_WRITE[kind])
    ids = [person.id for _, person in links]
    methods: dict[UUID, list[ContactMethod]] = {}
    if ids and visible:
        for method in session.scalars(
            select(ContactMethod)
            .where(ContactMethod.contact_id.in_(ids))
            .order_by(ContactMethod.active.desc(), ContactMethod.priority, ContactMethod.label)
        ):
            methods.setdefault(method.contact_id, []).append(method)
    items = []
    for link, person in links:
        item = {
            "link_id": str(link.id),
            "contact_id": str(person.id),
            "display_name": person.display_name,
            "title": person.title,
            "purpose": link.purpose,
            "primary_for_purpose": link.primary_for_purpose,
            "is_designated_poc": link.is_designated_poc,
            "link_active": link.active,
            "active": person.active,
            "version": person.version,
            "origin": person.origin,
        }
        if visible:
            item.update(
                preferred_channel=person.preferred_channel,
                notes=person.notes,
                verification=person.verification,
                methods=[
                    {
                        "id": str(m.id),
                        "kind": m.kind,
                        "value": m.value,
                        "extension": m.extension,
                        "label": m.label,
                        "priority": m.priority,
                        "hours": m.hours,
                        "timezone": m.timezone,
                        "notes": m.notes,
                        "active": m.active,
                    }
                    for m in methods.get(person.id, [])
                ],
            )
        items.append(item)
    return {"hidden": not visible, "items": items}


def write_methods(
    session: Session, principal: Principal, person: ContactPerson, given: list[MethodInput]
) -> None:
    existing = {
        m.id: m
        for m in session.scalars(select(ContactMethod).where(ContactMethod.contact_id == person.id))
    }
    if {m.id for m in given if m.id} - set(existing):
        raise ApiError(422, "INVALID_CHILD", "A contact method does not belong to this contact.")
    kept = {m.id for m in given if m.id}
    for method_id, old in existing.items():
        if method_id not in kept:
            old.active = False  # history: deactivate, never delete
            old.label = "OTHER" if old.label == "PRIMARY" else old.label
    session.flush()
    for item in given:
        method = existing.get(item.id) if item.id else None
        if method is None:
            method = ContactMethod(organization_id=principal.organization_id, contact_id=person.id)
            session.add(method)
        for name in ("kind", "value", "extension", "label", "priority", "hours", "timezone",
                     "notes", "active"):  # fmt: skip
            setattr(method, name, getattr(item, name))
        method.normalized_value = normalize_method(item.kind, item.value)
    session.flush()


def duplicates(
    session: Session, principal: Principal, person: ContactPerson
) -> list[dict[str, str]]:
    """Same phone / email on another contact: a hint for the dispatcher, never an auto-merge."""
    mine = select(ContactMethod.normalized_value).where(
        ContactMethod.contact_id == person.id, ContactMethod.active
    )
    rows = session.execute(
        select(ContactPerson.id, ContactPerson.display_name, ContactMethod.kind)
        .join(ContactMethod, ContactMethod.contact_id == ContactPerson.id)
        .where(
            ContactPerson.organization_id == principal.organization_id,
            ContactPerson.id != person.id,
            ContactMethod.active,
            ContactMethod.normalized_value.in_(mine),
        )
        .limit(10)
    ).all()
    return [{"contact_id": str(r[0]), "display_name": r[1], "kind": r[2]} for r in rows]


def set_primary(session: Session, link: ContactLink, kind: str, owner_id: UUID) -> None:
    if link.primary_for_purpose and link.active:
        for other in session.scalars(
            select(ContactLink).where(
                link_owner_filter(kind, owner_id),
                ContactLink.purpose == link.purpose,
                ContactLink.primary_for_purpose,
                ContactLink.id != link.id,
            )
        ):
            other.primary_for_purpose = False
        session.flush()


@router.get("/contacts")
def list_contacts(
    principal: CurrentUser, session: Database, owner: str = Query(max_length=80)
) -> dict[str, Any]:
    kind, owner_id = parse_owner(owner)
    owned(session, principal, kind, owner_id)
    return contacts_for(session, principal, kind, owner_id)


@router.post("/contacts", status_code=201)
def create_contact(
    payload: NewContact, request: Request, principal: Writer, session: Database, key: IdempotencyKey
) -> dict[str, Any]:
    kind, owner_id = parse_owner(payload.owner)
    require_write(principal, kind)
    record = owned(session, principal, kind, owner_id)
    if kind == "driver":  # a driver's phone and address are personal: admin approval (ADR 0022)
        gate(
            session,
            principal,
            request,
            payload,
            area="drivers",
            entity_type="driver",
            entity_id=owner_id,
            summary=f"Add contact {payload.display_name} for driver {record.name}",
        )
    request_hash = commands.fingerprint(
        request.method, request.url.path, payload.model_dump(mode="json")
    )
    stored = commands.begin(session, principal, key, request_hash)
    if stored is not None:
        # Contact values are shown as the caller may see them now, not as stored.
        return {
            **contacts_for(session, principal, kind, owner_id),
            "duplicates": dict(stored).get("duplicates", []),
        }
    person = ContactPerson(
        organization_id=principal.organization_id,
        **payload.model_dump(include={"display_name", "title", "preferred_channel", "notes",
                                      "active", "verification"}),
    )  # fmt: skip
    session.add(person)
    session.flush()
    write_methods(session, principal, person, payload.methods)
    link = ContactLink(
        organization_id=principal.organization_id,
        contact_id=person.id,
        **{f"{kind}_id": owner_id},
        **payload.link.model_dump(),
    )
    session.add(link)
    session.flush()
    set_primary(session, link, kind, owner_id)
    audit(session, principal, "contact", person.id, "CREATE")
    result = {
        **contacts_for(session, principal, kind, owner_id),
        "duplicates": duplicates(session, principal, person),
    }
    commands.remember(session, principal, key, request_hash, result)
    session.commit()
    return result


def contact_owner_of_link(link: ContactLink) -> tuple[str, UUID]:
    for kind in ("party", "location", "driver"):
        value = getattr(link, f"{kind}_id")
        if value is not None:
            return kind, value
    raise ApiError(500, "BROKEN_LINK", "Contact link without an owner.")


@router.patch("/contacts/{contact_id}")
def update_contact(
    contact_id: UUID,
    payload: ContactUpdate,
    request: Request,
    principal: Writer,
    session: Database,
    owner: str = Query(max_length=80),
) -> dict[str, Any]:
    kind, owner_id = parse_owner(owner)
    require_write(principal, kind)
    if kind == "driver":
        driver = owned(session, principal, kind, owner_id)
        gate(
            session,
            principal,
            request,
            payload,
            area="drivers",
            entity_type="driver",
            entity_id=owner_id,
            summary=f"Change contact {payload.display_name} of driver {driver.name}",
        )
    person = session.scalar(
        select(ContactPerson)
        .where(
            ContactPerson.id == contact_id,
            ContactPerson.organization_id == principal.organization_id,
        )
        .with_for_update()
    )
    if person is None:
        raise ApiError(404, "NOT_FOUND", "This contact is not available in your organization.")
    if not session.scalar(
        select(ContactLink.id).where(
            ContactLink.contact_id == person.id, link_owner_filter(kind, owner_id)
        )
    ):
        raise ApiError(404, "NOT_FOUND", "This contact is not linked to that record.")
    check_version(person.version, payload.version)
    for name in ("display_name", "title", "preferred_channel", "notes", "active", "verification"):
        setattr(person, name, getattr(payload, name))
    person.version += 1
    person.updated_at = datetime.now(UTC)
    write_methods(session, principal, person, payload.methods)
    audit(session, principal, "contact", person.id, "UPDATE", person.version)
    result = {
        **contacts_for(session, principal, kind, owner_id),
        "duplicates": duplicates(session, principal, person),
    }
    session.commit()
    return result


class LinkUpdate(LinkInput):
    pass


class ShareInput(LinkInput):
    owner: str = Field(max_length=80)


@router.post("/contacts/{contact_id}/links", status_code=201)
def share_contact(
    contact_id: UUID, payload: ShareInput, principal: Writer, session: Database
) -> dict[str, Any]:
    """Link an existing desk/person to another record without copying its identity."""
    kind, owner_id = parse_owner(payload.owner)
    require_write(principal, kind)
    owned(session, principal, kind, owner_id)
    person = session.scalar(
        select(ContactPerson).where(
            ContactPerson.id == contact_id,
            ContactPerson.organization_id == principal.organization_id,
        )
    )
    if person is None:
        raise ApiError(404, "NOT_FOUND", "This contact is not available in your organization.")
    link = ContactLink(
        organization_id=principal.organization_id,
        contact_id=person.id,
        **{f"{kind}_id": owner_id},
        **payload.model_dump(exclude={"owner"}),
    )
    session.add(link)
    try:
        session.flush()
    except Exception:
        raise ApiError(
            409, "ALREADY_LINKED", "This contact already has that purpose here."
        ) from None
    set_primary(session, link, kind, owner_id)
    audit(session, principal, "contact", person.id, "LINK")
    result = contacts_for(session, principal, kind, owner_id)
    session.commit()
    return result


@router.patch("/contact-links/{link_id}")
def update_link(
    link_id: UUID, payload: LinkUpdate, principal: Writer, session: Database
) -> dict[str, Any]:
    link = session.scalar(
        select(ContactLink)
        .where(ContactLink.id == link_id, ContactLink.organization_id == principal.organization_id)
        .with_for_update()
    )
    if link is None:
        raise ApiError(404, "NOT_FOUND", "This contact link is not available.")
    kind, owner_id = contact_owner_of_link(link)
    require_write(principal, kind)
    for name, value in payload.model_dump().items():
        setattr(link, name, value)
    session.flush()
    set_primary(session, link, kind, owner_id)
    audit(session, principal, "contact", link.contact_id, "LINK_UPDATE")
    result = contacts_for(session, principal, kind, owner_id)
    session.commit()
    return result


def poc_issues(session: Session, location_id: UUID) -> list[str]:
    """Completeness for a Point-of-contact-only site: a designated, active POC must exist."""
    profile = session.scalar(select(SiteProfile).where(SiteProfile.location_id == location_id))
    if profile is None or profile.poc_only != "REQUIRED":
        return []
    poc = session.scalar(
        select(func.count())
        .select_from(ContactLink)
        .join(ContactPerson, ContactPerson.id == ContactLink.contact_id)
        .where(
            ContactLink.location_id == location_id,
            ContactLink.is_designated_poc,
            ContactLink.active,
            ContactPerson.active,
        )
    )
    return [] if poc else ["Point of contact only: add an active designated POC."]


# --------------------------------------------------------------------- traits


class TraitValue(Strict):
    code: str = Field(max_length=40)
    presence: Tri | None = None
    quantity: int | None = Field(default=None, ge=0, le=10000)
    items: list[str] | None = Field(default=None, max_length=20)
    choice: str | None = Field(default=None, max_length=30)
    strength: Literal["PREFERRED", "REQUIRED"] | None = None
    number_value: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    note: str | None = Field(default=None, max_length=2000)
    reviewed_on: date | None = None
    clear: bool = False


class TraitsInput(Strict):
    target: str = Field(
        max_length=80, description="vehicle:<id>, driver:<id>, party:<id>, location:<id>"
    )
    values: list[TraitValue] = Field(max_length=60)


def validate_trait(definition: FeatureDefinition, item: TraitValue) -> dict[str, Any]:
    """Cross-field rules of plan §5.2: No → 0, Unknown → null, Yes → null or ≥ 1."""
    kind = definition.value_type
    values: dict[str, Any] = {
        "presence": None, "quantity": None, "items": None, "choice": None, "strength": None,
        "number_value": item.number_value, "note": item.note, "reviewed_on": item.reviewed_on,
    }  # fmt: skip
    label = definition.label
    if kind in ("PRESENCE", "PRESENCE_COUNT", "PRESENCE_ITEMS"):
        if item.presence is None:
            raise ApiError(422, "INVALID_TRAIT", f"{label}: choose Yes, No or Unknown.")
        values["presence"] = item.presence
        if kind == "PRESENCE_COUNT":
            if item.presence == "NO":
                if item.quantity not in (None, 0):
                    raise ApiError(422, "INVALID_TRAIT", f"{label}: No means a count of 0.")
                values["quantity"] = 0
            elif item.presence == "UNKNOWN":
                if item.quantity is not None:
                    raise ApiError(422, "INVALID_TRAIT", f"{label}: unknown has no count.")
            else:
                if item.quantity == 0:
                    raise ApiError(422, "INVALID_TRAIT", f"{label}: Yes needs 1 or more, or blank.")
                values["quantity"] = item.quantity
        elif item.quantity is not None:
            raise ApiError(422, "INVALID_TRAIT", f"{label} has no count.")
        if kind == "PRESENCE_ITEMS":
            allowed = set(definition.allowed_values or [])
            chosen = sorted(set(item.items or []))
            if set(chosen) - allowed:
                raise ApiError(422, "INVALID_TRAIT", f"{label}: unknown item.")
            if chosen and item.presence != "YES":
                raise ApiError(422, "INVALID_TRAIT", f"{label}: items need Yes.")
            values["items"] = chosen or None
    elif kind == "CHOICE":
        if item.choice not in (definition.allowed_values or []):
            raise ApiError(422, "INVALID_TRAIT", f"{label}: choose one of the listed values.")
        values["choice"] = item.choice
        if definition.supports_strength:
            values["strength"] = item.strength
        elif item.strength is not None:
            raise ApiError(422, "INVALID_TRAIT", f"{label} has no strength.")
    elif kind == "TAG":
        values["presence"] = "YES"
        if definition.requires_note and not (item.note or "").strip():
            raise ApiError(422, "INVALID_TRAIT", f"{label} needs a reason in the note.")
    if item.number_value is not None and not definition.number_label:
        raise ApiError(422, "INVALID_TRAIT", f"{label} has no number field.")
    return values


def traits_for(session: Session, kind: str, target_id: UUID) -> list[dict[str, Any]]:
    column = getattr(EntityTrait, f"{kind}_id")
    rows = session.execute(
        select(EntityTrait, FeatureDefinition)
        .join(FeatureDefinition, FeatureDefinition.code == EntityTrait.code)
        .where(column == target_id)
        .order_by(FeatureDefinition.sort_order)
    ).all()
    return [
        {
            "code": trait.code,
            "label": definition.label,
            "value_type": definition.value_type,
            "presence": trait.presence,
            "quantity": trait.quantity,
            "items": trait.items,
            "choice": trait.choice,
            "strength": trait.strength,
            "number_value": str(trait.number_value) if trait.number_value is not None else None,
            "note": trait.note,
            "source": trait.source,
            "reviewed_on": trait.reviewed_on.isoformat() if trait.reviewed_on else None,
            "updated_at": trait.updated_at.isoformat() if trait.updated_at else None,
        }
        for trait, definition in rows
    ]


def parse_target(value: str) -> tuple[str, UUID]:
    kind, _, raw = value.partition(":")
    if kind not in SCOPE_OF:
        raise ApiError(422, "INVALID_TARGET", "Traits belong to a vehicle, driver, party or site.")
    try:
        return kind, UUID(raw)
    except ValueError:
        raise ApiError(
            422, "INVALID_TARGET", "Traits belong to a vehicle, driver, party or site."
        ) from None


@router.get("/traits")
def get_traits(
    principal: CurrentUser, session: Database, target: str = Query(max_length=80)
) -> list[dict[str, Any]]:
    kind, target_id = parse_target(target)
    owned(session, principal, kind, target_id)
    return traits_for(session, kind, target_id)


@router.put("/traits")
def put_traits(payload: TraitsInput, principal: Writer, session: Database) -> list[dict[str, Any]]:
    """Validated aggregate update; codes not listed stay as they are."""
    lock_schedule(session, principal.organization_id)  # dispatch reads equipment (ADR 0025)
    kind, target_id = parse_target(payload.target)
    require_write(principal, kind)
    owned(session, principal, kind, target_id)
    definitions = {
        d.code: d
        for d in session.scalars(
            select(FeatureDefinition).where(FeatureDefinition.scope == SCOPE_OF[kind])
        )
    }
    column = getattr(EntityTrait, f"{kind}_id")
    existing = {
        t.code: t
        for t in session.scalars(select(EntityTrait).where(column == target_id).with_for_update())
    }
    if len({v.code for v in payload.values}) != len(payload.values):
        raise ApiError(422, "INVALID_TRAIT", "Each feature appears once.")
    for item in payload.values:
        definition = definitions.get(item.code)
        if definition is None:
            raise ApiError(422, "INVALID_TRAIT", f"{item.code} does not apply here.")
        current = existing.get(item.code)
        if item.clear:
            if current is not None:
                session.delete(current)
            continue
        values = validate_trait(definition, item)
        if current is None:
            current = EntityTrait(
                organization_id=principal.organization_id,
                code=item.code,
                recorded_by=principal.user_id,
                **{f"{kind}_id": target_id},
            )
            session.add(current)
        for name, value in values.items():
            setattr(current, name, value)
        current.source = "MANUAL"
        current.recorded_by = principal.user_id
        current.updated_at = datetime.now(UTC)
    session.flush()
    audit(session, principal, f"{kind}_traits", target_id, "UPDATE")
    result = traits_for(session, kind, target_id)
    session.commit()
    return result


# ----------------------------------------------------------- driver credentials


class CredentialInput(Strict):
    status: str = Field(max_length=20)
    evidence_status: Literal["UNVERIFIED", "REVIEWED"] = "UNVERIFIED"
    expires_on: date | None = None
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("notes")
    @classmethod
    def no_numbers(cls, value: str | None) -> str | None:
        if value and re.search(r"\d{6,}", value):
            raise ValueError("Do not record document numbers; describe the evidence instead")
        return value


CREDENTIAL_STATUSES = {
    "HAZMAT": ("NOT_RECORDED", "PENDING_REVIEW", "VERIFIED", "EXPIRED", "NOT_HELD"),
    "TWIC": ("NOT_RECORDED", "PENDING_REVIEW", "VERIFIED", "EXPIRED", "NOT_HELD"),
    "WORK_AUTHORIZATION": (
        "US_CITIZEN", "PERMANENT_RESIDENT", "WORK_AUTHORIZED", "NOT_AUTHORIZED", "UNKNOWN",
    ),
}  # fmt: skip


def visible_credentials(principal: Principal) -> tuple[str, ...]:
    if is_admin(principal.roles) or {"HR", "SAFETY"} & set(principal.roles):
        return ("HAZMAT", "TWIC", "WORK_AUTHORIZATION")
    if can_write(principal.roles, "drivers"):
        return ("HAZMAT", "TWIC")  # service capability; work authorization redacted
    return ()


def credentials_out(session: Session, principal: Principal, driver_id: UUID) -> dict[str, Any]:
    allowed = visible_credentials(principal)
    rows = session.scalars(
        select(DriverCredential).where(
            DriverCredential.driver_id == driver_id,
            DriverCredential.credential_type.in_(allowed or ("",)),
        )
    ).all()
    today = date.today()
    return {
        "visible_types": list(allowed),
        "restricted": "WORK_AUTHORIZATION" not in allowed,
        "items": [
            {
                "credential_type": row.credential_type,
                "status": row.status,
                "evidence_status": row.evidence_status,
                "expires_on": row.expires_on.isoformat() if row.expires_on else None,
                "expired_by_date": bool(row.expires_on and row.expires_on < today),
                "source": row.source,
                "notes": row.notes,
            }
            for row in rows
        ],
    }


@router.get("/drivers/{driver_id}/credentials")
def get_credentials(driver_id: UUID, principal: CurrentUser, session: Database) -> dict[str, Any]:
    owned(session, principal, "driver", driver_id)
    return credentials_out(session, principal, driver_id)


@router.put("/drivers/{driver_id}/credentials/{credential_type}")
def put_credential(
    driver_id: UUID,
    credential_type: Literal["HAZMAT", "TWIC", "WORK_AUTHORIZATION"],
    payload: CredentialInput,
    request: Request,
    principal: Writer,
    session: Database,
) -> dict[str, Any]:
    if credential_type not in visible_credentials(principal):
        raise ApiError(403, "ROLE_FORBIDDEN", "Your role cannot change this credential.")
    driver = owned(session, principal, "driver", driver_id)
    gate(
        session,
        principal,
        request,
        payload,
        area="drivers",
        entity_type="driver",
        entity_id=driver_id,
        summary=f"Set {credential_type.replace('_', ' ').lower()} for driver {driver.name}",
    )
    if payload.status not in CREDENTIAL_STATUSES[credential_type]:
        raise ApiError(422, "INVALID_STATUS", "Choose one of the listed statuses.")
    row = session.scalar(
        select(DriverCredential)
        .where(
            DriverCredential.driver_id == driver_id,
            DriverCredential.credential_type == credential_type,
        )
        .with_for_update()
    )
    if row is None:
        row = DriverCredential(
            organization_id=principal.organization_id,
            driver_id=driver_id,
            credential_type=credential_type,
            recorded_by=principal.user_id,
        )
        session.add(row)
    for name, value in payload.model_dump().items():
        setattr(row, name, value)
    row.source = "MANUAL"
    row.recorded_by = principal.user_id
    row.updated_at = datetime.now(UTC)
    session.flush()
    # Audit names the credential type only; the status value is not logged.
    audit(session, principal, "driver_credential", driver_id, f"SET_{credential_type}"[:30])
    result = credentials_out(session, principal, driver_id)
    session.commit()
    return result


# ------------------------------------------------------------ driver area rules


class AreaInput(Strict):
    region_kind: Literal["CITY", "STATE"]
    city: str | None = Field(default=None, max_length=100)
    state: str = Field(min_length=2, max_length=2)
    mode: Literal["ALLOW", "PREFER", "AVOID"]
    reason: Literal["BORDER_AREA", "OTHER"] = "OTHER"
    notes: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def shape(self) -> "AreaInput":
        self.state = self.state.upper()
        if (self.region_kind == "CITY") != bool(self.city):
            raise ValueError("A city rule needs a city; a state rule has none")
        if self.region_kind == "STATE":
            self.city = None
        return self


class AreasInput(Strict):
    areas: list[AreaInput] = Field(max_length=50)


def areas_out(session: Session, driver_id: UUID) -> list[dict[str, Any]]:
    return [
        {
            "region_kind": a.region_kind,
            "city": a.city,
            "state": a.state,
            "mode": a.mode,
            "reason": a.reason,
            "notes": a.notes,
        }
        for a in session.scalars(
            select(DriverAreaPreference)
            .where(DriverAreaPreference.driver_id == driver_id)
            .order_by(
                DriverAreaPreference.mode, DriverAreaPreference.state, DriverAreaPreference.city
            )
        )
    ]


@router.get("/drivers/{driver_id}/areas")
def get_areas(driver_id: UUID, principal: CurrentUser, session: Database) -> list[dict[str, Any]]:
    owned(session, principal, "driver", driver_id)
    return areas_out(session, driver_id)


@router.put("/drivers/{driver_id}/areas")
def put_areas(
    driver_id: UUID, payload: AreasInput, principal: Writer, session: Database
) -> list[dict[str, Any]]:
    require_write(principal, "driver")
    owned(session, principal, "driver", driver_id)
    keys = [(a.region_kind, (a.city or "").lower(), a.state) for a in payload.areas]
    if len(set(keys)) != len(keys):
        raise ApiError(422, "DUPLICATE_AREA", "Each city or state appears once.")
    for row in session.scalars(
        select(DriverAreaPreference).where(DriverAreaPreference.driver_id == driver_id)
    ):
        session.delete(row)
    session.flush()
    for area in payload.areas:
        session.add(
            DriverAreaPreference(
                organization_id=principal.organization_id, driver_id=driver_id, **area.model_dump()
            )
        )
    session.flush()
    audit(session, principal, "driver_areas", driver_id, "UPDATE")
    result = areas_out(session, driver_id)
    session.commit()
    return result


def area_conflicts(session: Session, driver_id: UUID, places: list[tuple[str | None, str | None]]
                   ) -> list[str]:  # fmt: skip
    """Stop cities the driver avoids. Exact city + state only: Dallas is fine when Laredo is
    avoided; whether the road passes through an avoided area stays UNKNOWN without routing."""
    issues = []
    rules = session.scalars(
        select(DriverAreaPreference).where(
            DriverAreaPreference.driver_id == driver_id, DriverAreaPreference.mode == "AVOID"
        )
    ).all()
    for city, state in places:
        for rule in rules:
            if (
                state
                and rule.state == state.upper()
                and (
                    rule.region_kind == "STATE"
                    or (city and rule.city and rule.city.strip().lower() == city.strip().lower())
                )
            ):
                where = f"{rule.city}, {rule.state}" if rule.city else rule.state
                issues.append(f"Driver avoids {where}")
    return sorted(set(issues))


# ------------------------------------------------------------------ directories


def page(query: Any, session: Session, offset: int, limit: int) -> tuple[int, list[Any]]:
    total = session.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    rows = list(session.execute(query.offset(offset).limit(limit)).all())
    return total, rows


def tags_by(session: Session, column: Any, ids: list[UUID]) -> dict[UUID, list[dict[str, Any]]]:
    out: dict[UUID, list[dict[str, Any]]] = {}
    if not ids:
        return out
    for trait, definition in session.execute(
        select(EntityTrait, FeatureDefinition)
        .join(FeatureDefinition, FeatureDefinition.code == EntityTrait.code)
        .where(column.in_(ids))
        .order_by(FeatureDefinition.sort_order)
    ).all():
        out.setdefault(getattr(trait, column.key), []).append(
            {
                "code": trait.code,
                "label": definition.label,
                "presence": trait.presence,
                "quantity": trait.quantity,
                "choice": trait.choice,
                "strength": trait.strength,
                "value_type": definition.value_type,
            }
        )
    return out


def contact_counts(session: Session, column: Any, ids: list[UUID]) -> dict[UUID, int]:
    if not ids:
        return {}
    return {
        owner: count
        for owner, count in session.execute(
            select(column, func.count()).where(column.in_(ids), ContactLink.active).group_by(column)
        ).tuples()
    }


@router.get("/directory/parties")
def directory_parties(
    principal: CurrentUser,
    session: Database,
    role: Literal["BROKER", "CARRIER"],
    q: str = Query(default="", max_length=200),
    approval: Literal["APPROVED", "PENDING", "NOT_APPROVED", "UNKNOWN"] | None = None,
    tag: str | None = Query(default=None, max_length=40),
    include_inactive: bool = False,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=100),
) -> dict[str, Any]:
    """Brokers or carriers: one party identity, shown in each role view it has."""
    query = (
        select(Party, PartyProfile)
        .outerjoin(PartyProfile, PartyProfile.party_id == Party.id)
        .where(Party.organization_id == principal.organization_id, Party.roles.contains([role]))
    )
    if not include_inactive:
        query = query.where(Party.active.is_(True))
    if q.strip():
        query = query.where(Party.name.icontains(q.strip(), autoescape=True))
    if approval:
        query = query.where(func.coalesce(PartyProfile.approval_status, "UNKNOWN") == approval)
    if tag:
        query = query.where(
            select(EntityTrait.id)
            .where(EntityTrait.party_id == Party.id, EntityTrait.code == tag)
            .exists()
        )
    total, rows = page(query.order_by(Party.name, Party.id), session, offset, limit)
    ids = [party.id for party, _ in rows]
    tags = tags_by(session, EntityTrait.party_id, ids)
    contacts = contact_counts(session, ContactLink.party_id, ids)
    resources: dict[UUID, tuple[int, int]] = {}
    if role == "CARRIER" and ids:
        drivers = dict(
            session.execute(
                select(Driver.carrier_party_id, func.count())
                .where(Driver.carrier_party_id.in_(ids), Driver.active)
                .group_by(Driver.carrier_party_id)
            )
            .tuples()
            .all()
        )
        vehicles = dict(
            session.execute(
                select(Vehicle.carrier_party_id, func.count())
                .where(Vehicle.carrier_party_id.in_(ids), Vehicle.active)
                .group_by(Vehicle.carrier_party_id)
            )
            .tuples()
            .all()
        )
        resources = {i: (drivers.get(i, 0), vehicles.get(i, 0)) for i in ids}
    items = []
    for party, profile in rows:
        items.append(
            {
                "id": str(party.id),
                "name": party.name,
                "roles": party.roles,
                "active": party.active,
                "approval_status": profile.approval_status if profile else "UNKNOWN",
                "do_not_use": bool(profile and profile.do_not_use),
                "channel_label": channel_label(profile),
                "tags": tags.get(party.id, []),
                "contacts": contacts.get(party.id, 0),
                "drivers": resources.get(party.id, (0, 0))[0] if role == "CARRIER" else None,
                "vehicles": resources.get(party.id, (0, 0))[1] if role == "CARRIER" else None,
            }
        )
    return {"items": items, "total": total, "offset": offset, "limit": limit}


@router.get("/directory/sites")
def directory_sites(
    principal: CurrentUser,
    session: Database,
    view: Literal["facilities", "warehouses"],
    q: str = Query(default="", max_length=200),
    capability: Literal["SHIPPER", "RECEIVER", "WAREHOUSE", "CROSS_DOCK"] | None = None,
    ownership: Literal["COMPANY", "EXTERNAL", "UNKNOWN"] | None = None,
    fee_mode: Literal["FREE", "PAID", "MIXED", "UNKNOWN"] | None = None,
    include_inactive: bool = False,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=100),
) -> dict[str, Any]:
    """Facilities (shipper/receiver) or Warehouses & Cross-docks over one location identity."""
    query = (
        select(Location, SiteProfile)
        .outerjoin(SiteProfile, SiteProfile.location_id == Location.id)
        .where(Location.organization_id == principal.organization_id, Location.kind == "FACILITY")
    )
    if view == "warehouses":
        query = query.where(
            or_(
                SiteProfile.capabilities.contains(["WAREHOUSE"]),
                SiteProfile.capabilities.contains(["CROSS_DOCK"]),
            )
        )
    else:
        # Facilities: shipper/receiver sites, plus facilities with no profile yet.
        query = query.where(
            or_(
                SiteProfile.id.is_(None),
                SiteProfile.capabilities.contains(["SHIPPER"]),
                SiteProfile.capabilities.contains(["RECEIVER"]),
            )
        )
    if capability:
        query = query.where(SiteProfile.capabilities.contains([capability]))
    if ownership:
        query = query.where(SiteProfile.ownership == ownership)
    if fee_mode:
        query = query.where(SiteProfile.fee_mode == fee_mode)
    if not include_inactive:
        query = query.where(Location.active.is_(True))
    if q.strip():
        term = q.strip()
        query = query.where(
            or_(
                Location.name.icontains(term, autoescape=True),
                Location.city.icontains(term, autoescape=True),
                Location.address_line.icontains(term, autoescape=True),
                Location.postal_code.icontains(term, autoescape=True),
            )
        )
    total, rows = page(query.order_by(Location.name, Location.id), session, offset, limit)
    ids = [location.id for location, _ in rows]
    tags = tags_by(session, EntityTrait.location_id, ids)
    contacts = contact_counts(session, ContactLink.location_id, ids)
    pocs: set[UUID] = set()
    if ids:
        pocs = set(
            session.scalars(
                select(ContactLink.location_id)
                .join(ContactPerson, ContactPerson.id == ContactLink.contact_id)
                .where(
                    and_(
                        ContactLink.location_id.in_(ids),
                        ContactLink.is_designated_poc,
                        ContactLink.active,
                        ContactPerson.active,
                    )
                )
            )
        )
    items = []
    for location, profile in rows:
        rules = []
        if profile:
            for column, label in (
                ("dock_high_only", "Dock high only"),
                ("liftgate_required", "Liftgate required"),
                ("strict_appointment", "Strict appointment"),
                ("poc_only", "POC only"),
                ("escort_required", "Escort required"),
            ):
                if getattr(profile, column) == "REQUIRED":
                    rules.append(label)
            for column, label in (
                ("long_loading", "Long loading"),
                ("long_unloading", "Long unloading"),
                ("airport", "Airport"),
            ):
                if getattr(profile, column) == "YES":
                    rules.append(label)
        issues = []
        if profile and profile.poc_only == "REQUIRED" and location.id not in pocs:
            issues.append("POC missing")
        items.append(
            {
                "id": str(location.id),
                "name": location.name,
                "address_line": location.address_line,
                "city": location.city,
                "state": location.state,
                "postal_code": location.postal_code,
                "timezone": site_zone(location),
                "active": location.active,
                "mappable": location.geocode_status in ("GEOCODED", "DEMO_POINT")
                and location.latitude is not None,
                "latitude": str(location.latitude) if location.latitude is not None else None,
                "longitude": str(location.longitude) if location.longitude is not None else None,
                "geocode_status": location.geocode_status,
                "coordinate_precision": location.coordinate_precision,
                "capabilities": profile.capabilities if profile else [],
                "ownership": profile.ownership if profile else None,
                "fee_mode": profile.fee_mode if profile else None,
                "cost_assessment": profile.cost_assessment if profile else None,
                "handling_speed": profile.handling_speed if profile else None,
                "rules": rules,
                "tags": tags.get(location.id, []),
                "contacts": contacts.get(location.id, 0),
                "issues": issues,
            }
        )
    return {"items": items, "total": total, "offset": offset, "limit": limit}
