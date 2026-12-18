from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app import commands
from app.approvals import gate
from app.auth import CurrentUser, Principal, Writer
from app.crews import has_commitments
from app.db.directory_models import SiteProfile
from app.db.reference_models import (
    AuditEvent,
    Driver,
    EquipmentProfile,
    Location,
    Party,
    ReferenceRecord,
    Vehicle,
)
from app.db.session import Database
from app.errors import ApiError
from app.geocoding import ZIP_PATTERN, complete_address, geocode_values, is_mappable
from app.permissions import can_write, is_storage
from app.scheduling import lock_schedule
from app.timezones import resolve

router = APIRouter(prefix="/api/v1", tags=["Reference data"])
PartyRole = Literal["BROKER", "CUSTOMER", "SHIPPER", "RECEIVER", "CARRIER", "OPERATING_ENTITY"]
US_STATES = set(
    (
        "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT "
        "NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC"
    ).split()
)


class ReferenceInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)
    active: bool = True

    @field_validator("notes")
    @classmethod
    def empty_notes(cls, value: str | None) -> str | None:
        return value or None


class PartyInput(ReferenceInput):
    roles: list[PartyRole] = Field(min_length=1, max_length=6)

    @field_validator("roles")
    @classmethod
    def unique_roles(cls, value: list[PartyRole]) -> list[PartyRole]:
        return sorted(set(value))


class LocationFields(ReferenceInput):
    kind: Literal["CITY", "FACILITY", "UNRESOLVED"]
    city: str | None = Field(default=None, max_length=100)
    state: str | None = None
    timezone: str | None = None
    address_line: str | None = Field(default=None, max_length=200)
    address_line2: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=10)

    @field_validator("city")
    @classmethod
    def empty_city(cls, value: str | None) -> str | None:
        return value or None

    @field_validator("state")
    @classmethod
    def valid_state(cls, value: str | None) -> str | None:
        if not value:
            return None
        if value.upper() not in US_STATES:
            raise ValueError("Use a US state abbreviation or leave unknown")
        return value.upper()

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value: str | None) -> str | None:
        if not value:
            return None
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Use an IANA timezone or leave unknown") from None
        return value


class LocationInput(LocationFields):
    """Coordinates are never accepted from clients: they come from geocoding the address."""

    @model_validator(mode="after")
    def address(self) -> "LocationInput":
        self.address_line = self.address_line or None
        self.address_line2 = self.address_line2 or None
        self.postal_code = self.postal_code or None
        if self.postal_code and not ZIP_PATTERN.match(self.postal_code):
            raise ValueError("ZIP must be 5 digits or ZIP+4 (12345 or 12345-6789)")
        if self.kind == "FACILITY":
            missing = [
                label
                for label, value in (
                    ("street address", self.address_line),
                    ("city", self.city),
                    ("state", self.state),
                    ("ZIP", self.postal_code),
                )
                if not value
            ]
            if missing:
                raise ValueError("A facility needs " + ", ".join(missing))
        return self


Measure = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]


class EquipmentInput(ReferenceInput):
    category: Literal[
        "UNKNOWN", "TRAILER", "TRACTOR", "STRAIGHT_TRUCK", "SMALL_STRAIGHT", "SPRINTER", "CARGO_VAN"
    ] = "UNKNOWN"
    nominal_length_in: Measure | None = None
    internal_length_in: Measure | None = None
    internal_width_in: Measure | None = None
    internal_height_in: Measure | None = None
    door_width_in: Measure | None = None
    door_height_in: Measure | None = None
    wheel_well_width_in: Measure | None = None
    floor_spots: Measure | None = None
    payload_lb: Measure | None = None
    gvwr_lb: Measure | None = None
    gcwr_lb: Measure | None = None
    measurement_status: Literal["UNVERIFIED", "CATALOG", "UNIT_CONFIRMED"] = "UNVERIFIED"
    measurement_source: str | None = Field(default=None, max_length=1000)
    reviewed_on: date | None = None

    @field_validator("measurement_source")
    @classmethod
    def empty_source(cls, value: str | None) -> str | None:
        return value or None

    @model_validator(mode="after")
    def evidence_required(self) -> "EquipmentInput":
        if self.measurement_status != "UNVERIFIED" and (
            not self.measurement_source or not self.reviewed_on
        ):
            raise ValueError("Catalog or confirmed measurements require a source and review date")
        return self


class ResourceInput(ReferenceInput):
    ownership: Literal["COMPANY", "CONTRACTED"]
    carrier_party_id: UUID | None = None

    @model_validator(mode="after")
    def carrier_required(self) -> "ResourceInput":
        if self.ownership == "CONTRACTED" and self.carrier_party_id is None:
            raise ValueError("Select a carrier for a contracted resource")
        return self


class DriverInput(ResourceInput):
    # How the driver is paid (ADR 0016): per loaded mile ($), percent of revenue, or flat
    # per load. Unknown stays null; dashboards then show earnings as unknown, not 0.
    pay_type: Literal["PER_MILE", "PERCENT", "FLAT_PER_LOAD"] | None = None
    pay_rate: Decimal | None = Field(default=None, ge=0, le=100000, decimal_places=4)

    @model_validator(mode="after")
    def pay_pair(self) -> "DriverInput":
        if (self.pay_type is None) != (self.pay_rate is None):
            raise ValueError("Give both the pay type and the rate, or neither")
        if self.pay_type == "PERCENT" and self.pay_rate is not None and self.pay_rate > 100:
            raise ValueError("A percent rate cannot exceed 100")
        return self


class VehicleInput(EquipmentInput, ResourceInput):
    profile_id: UUID | None = None


class ReferenceOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    notes: str | None
    active: bool
    origin: str
    version: int
    updated_at: datetime


class PartyOutput(ReferenceOutput, PartyInput):
    pass


class LocationOutput(ReferenceOutput, LocationFields):
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    geocode_status: str = "NONE"
    geocode_source: str | None = None
    coordinate_precision: str | None = None
    mappable: bool = False
    timezone_source: str | None = None

    @model_validator(mode="after")
    def map_state(self) -> "LocationOutput":
        self.mappable = is_mappable(self)
        # Sites saved before ADR 0021 may lack a stored zone; the map point still decides it.
        self.timezone, self.timezone_source = resolve(
            self.latitude, self.longitude, self.state, self.timezone
        )
        return self


class EquipmentOutput(ReferenceOutput, EquipmentInput):
    pass


class DriverOutput(ReferenceOutput, DriverInput):
    pass


class VehicleOutput(ReferenceOutput, VehicleInput):
    pass


class PartyUpdate(PartyInput):
    version: int = Field(ge=1)


class LocationUpdate(LocationInput):
    version: int = Field(ge=1)


class EquipmentUpdate(EquipmentInput):
    version: int = Field(ge=1)


class DriverUpdate(DriverInput):
    version: int = Field(ge=1)


class VehicleUpdate(VehicleInput):
    version: int = Field(ge=1)


MODELS: dict[str, type[ReferenceRecord]] = {
    "parties": Party,
    "locations": Location,
    "equipment-profiles": EquipmentProfile,
    "drivers": Driver,
    "vehicles": Vehicle,
}
OUTPUTS: dict[str, type[ReferenceOutput]] = {
    "parties": PartyOutput,
    "locations": LocationOutput,
    "equipment-profiles": EquipmentOutput,
    "drivers": DriverOutput,
    "vehicles": VehicleOutput,
}
Kind = Literal["parties", "locations", "equipment-profiles", "drivers", "vehicles"]
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]


@router.get("/resource-options/{kind}")
def resource_options(
    kind: Literal["carriers", "equipment-profiles"],
    principal: CurrentUser,
    session: Database,
    q: str = Query(default="", max_length=200),
    selected_id: UUID | None = None,
) -> dict[str, object]:
    model = Party if kind == "carriers" else EquipmentProfile
    conditions = [model.organization_id == principal.organization_id, model.active.is_(True)]
    if kind == "carriers":
        conditions.append(Party.roles.contains(["CARRIER"]))
    if q.strip():
        conditions.append(model.name.icontains(q.strip(), autoescape=True))
    rows = list(
        session.scalars(select(model).where(*conditions).order_by(model.name, model.id).limit(50))
    )
    # Keep an existing inactive selection visible, without offering it as a new link.
    if selected_id and all(row.id != selected_id for row in rows):
        selected = session.scalar(
            select(model).where(
                model.organization_id == principal.organization_id, model.id == selected_id
            )
        )
        if selected:
            rows.append(selected)
    return {"items": [{"id": row.id, "name": row.name, "active": row.active} for row in rows]}


@router.get("/references/summary")
def summary(principal: CurrentUser, session: Database) -> dict[str, int]:
    return {
        kind: session.scalar(
            select(func.count())
            .select_from(model)
            .where(model.organization_id == principal.organization_id, model.active.is_(True))
        )
        or 0
        for kind, model in MODELS.items()
    }


@router.get("/references/{kind}")
def listing(
    kind: Kind,
    principal: CurrentUser,
    session: Database,
    q: str = Query(default="", max_length=200),
    include_inactive: bool = False,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=100),
) -> dict[str, object]:
    model = MODELS[kind]
    conditions = [model.organization_id == principal.organization_id]
    if not include_inactive:
        conditions.append(model.active.is_(True))
    if q.strip():
        term = q.strip()
        if model is Location:
            conditions.append(
                or_(
                    Location.name.icontains(term, autoescape=True),
                    Location.address_line.icontains(term, autoescape=True),
                    Location.city.icontains(term, autoescape=True),
                    Location.postal_code.icontains(term, autoescape=True),
                )
            )
        else:
            conditions.append(model.name.icontains(term, autoescape=True))
    total = session.scalar(select(func.count()).select_from(model).where(*conditions)) or 0
    rows = session.scalars(
        select(model).where(*conditions).order_by(model.name, model.id).offset(offset).limit(limit)
    )
    return {
        "items": [OUTPUTS[kind].model_validate(row).model_dump(mode="json") for row in rows],
        "total": total,
        "offset": offset,
        "limit": limit,
    }


@router.get("/references/{kind}/{record_id}")
def detail(
    kind: Kind, record_id: UUID, principal: CurrentUser, session: Database
) -> dict[str, object]:
    model = MODELS[kind]
    record = session.scalar(
        select(model).where(
            model.id == record_id, model.organization_id == principal.organization_id
        )
    )
    if record is None:
        raise ApiError(404, "NOT_FOUND", "This record is not available in your organization.")
    return OUTPUTS[kind].model_validate(record).model_dump(mode="json")


def locate(
    session: Session, principal: Principal, payload: "LocationInput", record_id: UUID | None
) -> dict[str, object]:
    """Keeps existing coordinates while the address is unchanged; otherwise geocodes again."""
    address = complete_address(payload)
    if record_id is not None and address is not None:
        current = session.scalar(
            select(Location).where(
                Location.id == record_id, Location.organization_id == principal.organization_id
            )
        )
        if current is not None and current.geocode_status in ("GEOCODED", "DEMO_POINT"):
            known = complete_address(current)
            if known is not None and known.key() == address.key():
                zone = resolve(current.latitude, current.longitude, payload.state, payload.timezone)
                return {"timezone": zone[0]}
    values = geocode_values(address)
    point = (values["latitude"], values["longitude"])
    latitude, longitude = (p if isinstance(p, Decimal) else None for p in point)
    return {**values, "timezone": resolve(latitude, longitude, payload.state, payload.timezone)[0]}


# Fields anyone who edits drivers or trucks may change without approval (ADR 0022).
FREE_FIELDS = frozenset({"notes"})
LABELS = {"drivers": "driver", "vehicles": "truck", "locations": "warehouse site"}


def approval_gate(
    kind: Kind,
    payload: ReferenceInput,
    principal: Principal,
    session: Session,
    request: Request,
    record_id: UUID | None,
) -> None:
    """Driver and truck records, and warehouse sites, change only with an admin's approval."""
    if kind not in LABELS:
        return
    model = MODELS[kind]
    current = (
        session.scalar(
            select(model).where(
                model.id == record_id, model.organization_id == principal.organization_id
            )
        )
        if record_id
        else None
    )
    if kind == "locations":
        site = (
            session.scalar(select(SiteProfile).where(SiteProfile.location_id == current.id))
            if current is not None
            else None
        )
        if not is_storage(site):
            return
    values = payload.model_dump(exclude={"version"})
    changed = (
        sorted(name for name, value in values.items() if getattr(current, name, value) != value)
        if current is not None
        else sorted(values)
    )
    if current is not None and set(changed) <= FREE_FIELDS:
        return
    label = LABELS[kind]
    name = values.get("name") or (current.name if current is not None else "")
    summary = (
        f"Change {label} {current.name}: {', '.join(changed)}"
        if current is not None
        else f"New {label} {name}"
    )
    gate(
        session,
        principal,
        request,
        payload,
        area="warehouse-sites" if kind == "locations" else kind,
        entity_type=label.replace(" ", "_"),
        entity_id=record_id,
        summary=summary,
    )


def save(
    kind: Kind,
    payload: ReferenceInput,
    principal: Writer,
    session: Database,
    key: str,
    request: Request,
    record_id: UUID | None = None,
) -> dict[str, object]:
    if not can_write(principal.roles, kind):
        raise ApiError(403, "ROLE_FORBIDDEN", "Your role cannot change this directory.")
    if kind in ("vehicles", "drivers"):
        # A dispatch reads truck capacity and driver facts under the same lock (ADR 0025).
        lock_schedule(session, principal.organization_id)
    approval_gate(kind, payload, principal, session, request, record_id)
    fingerprint = commands.fingerprint(
        request.method, request.url.path, payload.model_dump(mode="json")
    )
    stored = commands.begin(session, principal, key, fingerprint)
    if stored is not None:
        return dict(stored)
    model = MODELS[kind]
    values = payload.model_dump(exclude={"version"})
    if (
        record_id is not None
        and kind in ("drivers", "vehicles")
        and values.get("active") is False
        and has_commitments(session, kind, record_id)
    ):
        raise ApiError(
            409,
            "RESOURCE_ASSIGNED",
            "End or reassign this resource's crew assignment before archiving it.",
        )
    if isinstance(payload, ResourceInput):
        current = (
            session.scalar(
                select(model).where(
                    model.organization_id == principal.organization_id, model.id == record_id
                )
            )
            if record_id
            else None
        )
        if record_id and current is None:
            raise ApiError(404, "NOT_FOUND", "This record is not available in your organization.")
        for field, target_model in (("carrier_party_id", Party), ("profile_id", EquipmentProfile)):
            target_id = values.get(field)
            if target_id is None:
                continue
            target = session.scalar(
                select(target_model)
                .where(
                    target_model.organization_id == principal.organization_id,
                    target_model.id == target_id,
                )
                .with_for_update()
            )
            unchanged = current is not None and getattr(current, field, None) == target_id
            if target is None or (
                not unchanged
                and (
                    not target.active
                    or (isinstance(target, Party) and "CARRIER" not in target.roles)
                )
            ):
                raise ApiError(
                    422,
                    "INVALID_RESOURCE_LINK",
                    "Select an active carrier or profile in your organization.",
                )
    if isinstance(payload, PartyInput) and "CARRIER" not in payload.roles and record_id:
        # Serialize role removal against links being created for this carrier.
        session.scalar(
            select(Party)
            .where(Party.organization_id == principal.organization_id, Party.id == record_id)
            .with_for_update()
        )
        for resource in (Driver, Vehicle):
            if session.scalar(
                select(resource.id)
                .where(
                    resource.organization_id == principal.organization_id,
                    resource.carrier_party_id == record_id,
                )
                .limit(1)
            ):
                raise ApiError(
                    409,
                    "CARRIER_IN_USE",
                    "This carrier has linked resources. Keep its carrier role; "
                    "you may deactivate it.",
                )
    if isinstance(payload, LocationInput):
        values.update(locate(session, principal, payload, record_id))
    record: ReferenceRecord | None
    if record_id is None:
        record = model(organization_id=principal.organization_id, origin="MANUAL", **values)
        session.add(record)
        session.flush()
        action = "CREATE"
    else:
        record = session.scalar(
            update(model)
            .where(
                model.id == record_id,
                model.organization_id == principal.organization_id,
                model.version == payload.model_dump().get("version"),
            )
            .values(**values, version=model.version + 1, updated_at=func.now())
            .returning(model)
        )
        if record is None:
            present = session.scalar(
                select(model.id).where(
                    model.id == record_id, model.organization_id == principal.organization_id
                )
            )
            if present is None:
                raise ApiError(
                    404, "NOT_FOUND", "This record is not available in your organization."
                )
            raise ApiError(
                409, "STALE_VERSION", "This record changed. Reload it before saving again."
            )
        action = "UPDATE"
    result = OUTPUTS[kind].model_validate(record).model_dump(mode="json")
    session.add(
        AuditEvent(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            entity_type=kind,
            entity_id=record.id,
            action=action,
            entity_version=record.version,
        )
    )
    commands.remember(session, principal, key, fingerprint, result)
    session.commit()
    return result


@router.post("/references/parties", status_code=201, response_model=PartyOutput)
def create_party(
    payload: PartyInput, request: Request, principal: Writer, session: Database, key: IdempotencyKey
) -> dict[str, object]:
    return save("parties", payload, principal, session, key, request)


@router.patch("/references/parties/{record_id}", response_model=PartyOutput)
def update_party(
    record_id: UUID,
    payload: PartyUpdate,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    return save("parties", payload, principal, session, key, request, record_id)


@router.post("/references/locations", status_code=201, response_model=LocationOutput)
def create_location(
    payload: LocationInput,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    return save("locations", payload, principal, session, key, request)


@router.patch("/references/locations/{record_id}", response_model=LocationOutput)
def update_location(
    record_id: UUID,
    payload: LocationUpdate,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    return save("locations", payload, principal, session, key, request, record_id)


@router.post("/references/equipment-profiles", status_code=201, response_model=EquipmentOutput)
def create_equipment(
    payload: EquipmentInput,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    return save("equipment-profiles", payload, principal, session, key, request)


@router.patch("/references/equipment-profiles/{record_id}", response_model=EquipmentOutput)
def update_equipment(
    record_id: UUID,
    payload: EquipmentUpdate,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    return save("equipment-profiles", payload, principal, session, key, request, record_id)


@router.post("/references/drivers", status_code=201, response_model=DriverOutput)
def create_driver(
    payload: DriverInput,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    return save("drivers", payload, principal, session, key, request)


@router.patch("/references/drivers/{record_id}", response_model=DriverOutput)
def update_driver(
    record_id: UUID,
    payload: DriverUpdate,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    return save("drivers", payload, principal, session, key, request, record_id)


@router.post("/references/vehicles", status_code=201, response_model=VehicleOutput)
def create_vehicle(
    payload: VehicleInput,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    return save("vehicles", payload, principal, session, key, request)


@router.patch("/references/vehicles/{record_id}", response_model=VehicleOutput)
def update_vehicle(
    record_id: UUID,
    payload: VehicleUpdate,
    request: Request,
    principal: Writer,
    session: Database,
    key: IdempotencyKey,
) -> dict[str, object]:
    return save("vehicles", payload, principal, session, key, request, record_id)
