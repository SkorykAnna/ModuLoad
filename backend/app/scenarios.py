# ruff: noqa: E501 — dense check table; one check per line reads better here.
"""Shipment requirements, carrier responsibility and resource fit (ADR 0018, R5).

`resource-check` is read-only: it explains whether a proposed truck/driver/carrier fits,
with SATISFIED / UNSATISFIED / UNKNOWN per check and the reason. It never dispatches,
never creates a trip and never turns unknown capacity into a confirmed one.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import CurrentUser, Principal, Writer
from app.crews import current_crews, status_at
from app.db.directory_models import (
    ContactLink,
    ContactPerson,
    DriverCredential,
    EntityTrait,
    PartyProfile,
    ResourceStatusEvent,
    SiteProfile,
    VehicleCoupling,
)
from app.db.reference_models import AuditEvent, Driver, Location, Party, Vehicle
from app.db.scenario_models import CarrierAssignment, ShipmentRequirement
from app.db.session import Database
from app.db.shipment_models import CargoLine, Shipment, ShipmentStop
from app.directories import area_conflicts
from app.errors import ApiError
from app.permissions import can_write

router = APIRouter(prefix="/api/v1/shipments", tags=["Resource fit"])
FEATURE_CODES = ("LIFTGATE", "TRUE_DOCK_HIGH", "PALLET_JACK", "RAMPS", "REEFER", "SIDE_DOOR",
                 "BULKHEAD", "ELD")  # fmt: skip
Req = Literal["REQUIRED", "NOT_REQUIRED", "UNKNOWN"]
LIVE = ("PROPOSED", "PENDING", "ACCEPTED")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def shipment_for(session: Session, principal: Principal, shipment_id: UUID) -> Shipment:
    shipment = session.scalar(
        select(Shipment).where(
            Shipment.id == shipment_id, Shipment.organization_id == principal.organization_id
        )
    )
    if shipment is None:
        raise ApiError(404, "NOT_FOUND", "This shipment is not available in your organization.")
    return shipment


def need_writer(principal: Principal) -> None:
    if not can_write(principal.roles, "shipments"):
        raise ApiError(403, "ROLE_FORBIDDEN", "Your role cannot change shipments.")


def audit(session: Session, principal: Principal, shipment: Shipment, action: str) -> None:
    session.add(
        AuditEvent(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            entity_type="shipment",
            entity_id=shipment.id,
            action=action[:30],
            entity_version=shipment.version,
        )
    )


# ---------------------------------------------------------------- requirements


class RequirementInput(Strict):
    required_features: list[Literal[FEATURE_CODES]] = Field(default=[], max_length=8)  # type: ignore[valid-type]
    min_straps: int | None = Field(default=None, ge=0, le=200)
    min_blankets: int | None = Field(default=None, ge=0, le=200)
    tracking: Req = "UNKNOWN"
    team: Req = "UNKNOWN"
    hazmat: Req = "UNKNOWN"
    twic: Req = "UNKNOWN"
    ppe: Req = "UNKNOWN"
    notes: str | None = Field(default=None, max_length=2000)
    version: int | None = Field(default=None, ge=1)


def requirement_out(row: ShipmentRequirement | None) -> dict[str, Any]:
    if row is None:
        return {"exists": False, "version": None, "required_features": [], "min_straps": None,
                "min_blankets": None, "tracking": "UNKNOWN", "team": "UNKNOWN", "hazmat": "UNKNOWN",
                "twic": "UNKNOWN", "ppe": "UNKNOWN", "notes": None}  # fmt: skip
    return {
        "exists": True,
        "version": row.version,
        **{
            name: getattr(row, name)
            for name in (
                "required_features",
                "min_straps",
                "min_blankets",
                "tracking",
                "team",
                "hazmat",
                "twic",
                "ppe",
                "notes",
            )
        },  # fmt: skip
    }


@router.get("/{shipment_id}/requirements")
def get_requirements(
    shipment_id: UUID, principal: CurrentUser, session: Database
) -> dict[str, Any]:
    shipment = shipment_for(session, principal, shipment_id)
    return requirement_out(
        session.scalar(
            select(ShipmentRequirement).where(ShipmentRequirement.shipment_id == shipment.id)
        )
    )


@router.put("/{shipment_id}/requirements")
def put_requirements(
    shipment_id: UUID, payload: RequirementInput, principal: Writer, session: Database
) -> dict[str, Any]:
    need_writer(principal)
    shipment = shipment_for(session, principal, shipment_id)
    row = session.scalar(
        select(ShipmentRequirement)
        .where(ShipmentRequirement.shipment_id == shipment.id)
        .with_for_update()
    )
    if row is None:
        row = ShipmentRequirement(
            organization_id=principal.organization_id, shipment_id=shipment.id
        )
        session.add(row)
    else:
        if payload.version is not None and payload.version != row.version:
            raise ApiError(409, "STALE_VERSION", "These requirements changed. Reload them.")
        row.version += 1
    for name, value in payload.model_dump(exclude={"version"}).items():
        setattr(row, name, sorted(set(value)) if name == "required_features" else value)
    row.updated_at = datetime.now(UTC)
    session.flush()
    audit(session, principal, shipment, "REQUIREMENTS")
    result = requirement_out(row)
    session.commit()
    return result


# ------------------------------------------------------------ carrier assignment


class CarrierInput(Strict):
    mode: Literal["COMPANY_FLEET", "EXTERNAL_CARRIER"]
    carrier_party_id: UUID | None = None
    vehicle_id: UUID | None = None
    driver_id: UUID | None = None
    second_driver_id: UUID | None = None
    state: Literal["PROPOSED", "PENDING"] = "PROPOSED"
    notes: str | None = Field(default=None, max_length=2000)


def assignment_out(session: Session, row: CarrierAssignment) -> dict[str, Any]:
    def name(model: Any, value: UUID | None) -> str | None:
        if value is None:
            return None
        record = session.get(model, value)
        return record.name if record else None

    return {
        "id": str(row.id),
        "mode": row.mode,
        "carrier_party_id": str(row.carrier_party_id) if row.carrier_party_id else None,
        "carrier": name(Party, row.carrier_party_id),
        "vehicle_id": str(row.vehicle_id) if row.vehicle_id else None,
        "vehicle": name(Vehicle, row.vehicle_id),
        "driver_id": str(row.driver_id) if row.driver_id else None,
        "driver": name(Driver, row.driver_id),
        "second_driver_id": str(row.second_driver_id) if row.second_driver_id else None,
        "second_driver": name(Driver, row.second_driver_id),
        "state": row.state,
        "revision": row.revision,
        "notes": row.notes,
        "source": row.source,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "resources_pending": row.mode == "EXTERNAL_CARRIER"
        and row.vehicle_id is None
        and row.driver_id is None,
    }


@router.get("/{shipment_id}/carrier-assignments")
def list_assignments(
    shipment_id: UUID, principal: CurrentUser, session: Database
) -> list[dict[str, Any]]:
    shipment = shipment_for(session, principal, shipment_id)
    return [
        assignment_out(session, row)
        for row in session.scalars(
            select(CarrierAssignment)
            .where(CarrierAssignment.shipment_id == shipment.id)
            .order_by(CarrierAssignment.revision.desc())
        )
    ]


def check_resources(session: Session, principal: Principal, payload: CarrierInput) -> None:
    """Resources must belong to the responsible operator (plan R-T27)."""
    owner: str = "COMPANY"
    if payload.mode == "EXTERNAL_CARRIER":
        carrier = session.scalar(
            select(Party).where(
                Party.id == payload.carrier_party_id,
                Party.organization_id == principal.organization_id,
            )
        )
        if carrier is None or "CARRIER" not in carrier.roles or not carrier.active:
            raise ApiError(422, "INVALID_CARRIER", "Choose an active carrier of your organization.")
        owner = "CONTRACTED"
    elif payload.carrier_party_id is not None:
        raise ApiError(422, "INVALID_CARRIER", "Own fleet has no external carrier.")
    for model, value in ((Vehicle, payload.vehicle_id), (Driver, payload.driver_id),
                         (Driver, payload.second_driver_id)):  # fmt: skip
        if value is None:
            continue
        record: Any = session.scalar(
            select(model).where(
                model.id == value, model.organization_id == principal.organization_id
            )
        )
        if (
            record is None
            or record.ownership != owner
            or (owner == "CONTRACTED" and record.carrier_party_id != payload.carrier_party_id)
        ):
            raise ApiError(
                422,
                "RESOURCE_NOT_OF_CARRIER",
                "That truck or driver does not belong to the responsible operator.",
            )
    if payload.second_driver_id and not payload.driver_id:
        raise ApiError(422, "INVALID_CREW", "Choose the first driver before the second.")


@router.post("/{shipment_id}/carrier-assignments", status_code=201)
def assign_carrier(
    shipment_id: UUID, payload: CarrierInput, principal: Writer, session: Database
) -> list[dict[str, Any]]:
    """New responsibility revision; the previous one is kept as REPLACED (history)."""
    need_writer(principal)
    shipment = session.scalar(
        select(Shipment)
        .where(Shipment.id == shipment_id, Shipment.organization_id == principal.organization_id)
        .with_for_update()
    )
    if shipment is None:
        raise ApiError(404, "NOT_FOUND", "This shipment is not available in your organization.")
    if shipment.status in ("DELIVERED", "CLOSED", "CANCELLED"):
        raise ApiError(409, "SHIPMENT_FINISHED", "This shipment is no longer being planned.")
    check_resources(session, principal, payload)
    revision = (
        session.scalar(
            select(func.max(CarrierAssignment.revision)).where(
                CarrierAssignment.shipment_id == shipment.id
            )
        )
        or 0
    )
    for current in session.scalars(
        select(CarrierAssignment).where(
            CarrierAssignment.shipment_id == shipment.id, CarrierAssignment.state.in_(LIVE)
        )
    ):
        current.state = "REPLACED"
    session.flush()
    session.add(
        CarrierAssignment(
            organization_id=principal.organization_id,
            shipment_id=shipment.id,
            revision=revision + 1,
            created_by=principal.user_id,
            **payload.model_dump(),
        )
    )
    session.flush()
    audit(session, principal, shipment, "CARRIER_ASSIGN")
    result = list_assignments(shipment.id, principal, session)
    session.commit()
    return result


@router.post("/{shipment_id}/carrier-assignments/{assignment_id}/{action}")
def decide_assignment(
    shipment_id: UUID,
    assignment_id: UUID,
    action: Literal["accept", "cancel"],
    principal: Writer,
    session: Database,
) -> list[dict[str, Any]]:
    """Accepting is blocked while a required fit check is unsatisfied or unknown."""
    need_writer(principal)
    shipment = shipment_for(session, principal, shipment_id)
    row = session.scalar(
        select(CarrierAssignment)
        .where(
            CarrierAssignment.id == assignment_id,
            CarrierAssignment.shipment_id == shipment.id,
        )
        .with_for_update()
    )
    if row is None or row.state not in LIVE:
        raise ApiError(409, "INVALID_TRANSITION", "This assignment is no longer current.")
    if action == "accept":
        report = resource_check(session, principal, shipment, row, datetime.now(UTC))
        blocking = [c for c in report["checks"] if c["blocks_approval"]]
        if blocking:
            raise ApiError(
                409,
                "FIT_NOT_CONFIRMED",
                "Cannot accept yet: " + "; ".join(c["message"] for c in blocking[:4]),
            )
        row.state = "ACCEPTED"
    else:
        row.state = "CANCELLED"
    session.flush()
    audit(session, principal, shipment, f"CARRIER_{action.upper()}")
    result = list_assignments(shipment.id, principal, session)
    session.commit()
    return result


# ---------------------------------------------------------------- resource fit


def check(code: str, label: str, result: str, message: str, blocks: bool = False) -> dict[str, Any]:
    return {"code": code, "label": label, "result": result, "message": message,
            "blocks_approval": blocks and result != "SATISFIED"}  # fmt: skip


def traits_of(session: Session, vehicle_id: UUID) -> dict[str, EntityTrait]:
    return {
        t.code: t
        for t in session.scalars(select(EntityTrait).where(EntityTrait.vehicle_id == vehicle_id))
    }


def cargo_unit(session: Session, vehicle: Vehicle, at: datetime) -> tuple[Vehicle | None, str]:
    """Whose cargo space counts: the unit itself, or the trailer coupled to a tractor."""
    if vehicle.category != "TRACTOR":
        return vehicle, "self"
    coupling = session.scalar(
        select(VehicleCoupling).where(
            VehicleCoupling.tractor_id == vehicle.id,
            VehicleCoupling.actual_start <= at,
            (VehicleCoupling.actual_end.is_(None)) | (VehicleCoupling.actual_end > at),
        )
    )
    if coupling is None:
        return None, "no trailer coupled"
    return session.get(Vehicle, coupling.trailer_id), "coupled trailer"


def geometry(lines: list[CargoLine], unit: Vehicle) -> dict[str, Any]:
    dims = (unit.internal_length_in, unit.internal_width_in, unit.internal_height_in)
    if any(value is None for value in dims):
        return check(
            "CARGO_SPACE", "Cargo space", "UNKNOWN", "Cargo space unknown for this unit.", True
        )
    length, width, height = (Decimal(v) for v in dims)  # type: ignore[arg-type]
    sized = [
        line
        for line in lines
        if line.piece_length_in and line.piece_width_in and line.piece_height_in
    ]
    for line in sized:
        pl, w, h = line.piece_length_in, line.piece_width_in, line.piece_height_in
        assert pl is not None and w is not None and h is not None
        fits_floor = (pl <= length and w <= width) or (w <= length and pl <= width)
        if not fits_floor or h > height:
            return check(
                "CARGO_SPACE", "Cargo space", "UNSATISFIED",
                f"A piece {pl.normalize():f}×{w.normalize():f}×{h.normalize():f} in does not fit "
                f"{length.normalize():f}×{width.normalize():f}×{height.normalize():f} in.", True,
            )  # fmt: skip
        door_w, door_h = unit.door_width_in, unit.door_height_in
        if door_w is not None and min(pl, w) > door_w or door_h is not None and h > door_h:
            return check("CARGO_SPACE", "Cargo space", "UNSATISFIED",
                         "A piece is larger than the door opening.", True)  # fmt: skip
    if len(sized) < len(lines):
        return check("CARGO_SPACE", "Cargo space", "UNKNOWN",
                     "Some cargo sizes are unknown; fit not confirmed.", True)  # fmt: skip
    pieces = sum(int(line.quantity or 1) for line in lines)
    if pieces <= 1:
        return check("CARGO_SPACE", "Cargo space", "SATISFIED", "The piece fits the cargo space.")
    return check("CARGO_SPACE", "Cargo space", "UNKNOWN",
                 "Each piece fits; the layout of all pieces is not verified.", True)  # fmt: skip


def resource_check(
    session: Session,
    principal: Principal | None,
    shipment: Shipment,
    assignment: CarrierAssignment | None,
    at: datetime,
    vehicle_id: UUID | None = None,
    driver_ids: list[UUID] | None = None,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    requirement = session.scalar(
        select(ShipmentRequirement).where(ShipmentRequirement.shipment_id == shipment.id)
    )
    lines = list(session.scalars(select(CargoLine).where(CargoLine.shipment_id == shipment.id)))
    stops = session.execute(
        select(ShipmentStop, Location)
        .outerjoin(Location, Location.id == ShipmentStop.location_id)
        .where(ShipmentStop.shipment_id == shipment.id)
        .order_by(ShipmentStop.sequence)
    ).all()

    # Broker / booking party approval (plan §8.1: NOT_APPROVED / DO_NOT_USE block approval).
    profile = (
        session.scalar(
            select(PartyProfile).where(PartyProfile.party_id == shipment.booking_party_id)
        )
        if shipment.booking_party_id
        else None
    )
    tags = set(
        session.scalars(select(EntityTrait.code).where(EntityTrait.party_id == shipment.booking_party_id))
    ) if shipment.booking_party_id else set()  # fmt: skip
    if profile and profile.do_not_use:
        checks.append(
            check("BROKER", "Broker", "UNSATISFIED", "Broker is marked Do not use.", True)
        )
    elif profile and profile.approval_status == "NOT_APPROVED":
        checks.append(check("BROKER", "Broker", "UNSATISFIED", "Broker is not approved.", True))
    elif profile and profile.approval_status == "APPROVED":
        checks.append(check("BROKER", "Broker", "SATISFIED", "Broker approved."))
    else:
        checks.append(check("BROKER", "Broker", "UNKNOWN", "Broker approval not recorded.", True))
    if tags & {"CAUTION", "SUSPECTED_SCAM", "DOUBLE_BROKERING_CONCERN"}:
        checks.append(check("BROKER_REVIEW", "Broker review", "UNKNOWN",
                            "Broker has a review concern; read its notes.", True))  # fmt: skip

    # Sites: rules that become equipment needs, POC and appointments.
    needed = set(requirement.required_features if requirement else [])
    places: list[tuple[str | None, str | None]] = []
    for _stop, location in stops:
        if location is None:
            continue
        places.append((location.city, location.state))
        site = session.scalar(select(SiteProfile).where(SiteProfile.location_id == location.id))
        if site is None:
            continue
        if site.liftgate_required == "REQUIRED":
            needed.add("LIFTGATE")
        if site.dock_high_only == "REQUIRED":
            needed.add("TRUE_DOCK_HIGH")
        if site.poc_only == "REQUIRED":
            poc = session.scalar(
                select(func.count())
                .select_from(ContactLink)
                .join(ContactPerson, ContactPerson.id == ContactLink.contact_id)
                .where(
                    ContactLink.location_id == location.id,
                    ContactLink.is_designated_poc,
                    ContactLink.active,
                    ContactPerson.active,
                )  # fmt: skip
            )
            checks.append(check("POC", f"POC at {location.name}", "SATISFIED" if poc else "UNSATISFIED",
                                "Designated POC on file." if poc else "Point of contact only, but no POC.",
                                True))  # fmt: skip
        if site.strict_appointment == "REQUIRED":
            checks.append(check("APPOINTMENT", f"Appointment at {location.name}", "UNKNOWN",
                                "Strict appointment: confirm the ETA before accepting.", False))  # fmt: skip
        if site.escort_required == "REQUIRED":
            checks.append(check("ESCORT", f"Escort at {location.name}", "UNKNOWN",
                                "Escort required; booking an escort is not modeled yet.", True))  # fmt: skip

    # Who executes.
    mode = assignment.mode if assignment else ("COMPANY_FLEET" if vehicle_id else None)
    vehicle_id = vehicle_id or (assignment.vehicle_id if assignment else None)
    if driver_ids is None and assignment:
        driver_ids = [d for d in (assignment.driver_id, assignment.second_driver_id) if d]
    if assignment and assignment.mode == "EXTERNAL_CARRIER":
        carrier_profile = session.scalar(
            select(PartyProfile).where(PartyProfile.party_id == assignment.carrier_party_id)
        )
        approved = carrier_profile is not None and carrier_profile.approval_status == "APPROVED" \
            and not carrier_profile.do_not_use  # fmt: skip
        checks.append(check("CARRIER", "Carrier", "SATISFIED" if approved else "UNKNOWN",
                            "Carrier approved." if approved else "Carrier approval not confirmed.",
                            True))  # fmt: skip
        if vehicle_id is None:
            checks.append(check("CARRIER_RESOURCES", "Carrier resources", "UNKNOWN",
                                "Carrier assigned; truck and driver details pending.", True))  # fmt: skip
    if mode is None:
        checks.append(
            check("RESOURCE", "Resource", "UNKNOWN", "No truck or carrier proposed yet.", True)
        )

    vehicle = session.get(Vehicle, vehicle_id) if vehicle_id else None
    if vehicle is not None:
        unit, why = cargo_unit(session, vehicle, at)
        service = status_at(session, ResourceStatusEvent.vehicle_id, [vehicle.id], at)[vehicle.id]
        service_value = service.get("SERVICE", {}).get("value", "UNKNOWN")
        checks.append(check(
            "SERVICE", f"{vehicle.name} service",
            "UNSATISFIED" if service_value in ("MAINTENANCE", "OUT_OF_SERVICE")
            else "SATISFIED" if service_value == "AVAILABLE" else "UNKNOWN",
            f"Truck is {service_value.lower().replace('_', ' ')}.", True,
        ))  # fmt: skip
        weights = [line.weight_lb for line in lines]
        total = sum((w for w in weights if w is not None), Decimal(0))
        if unit is None:
            checks.append(check("PAYLOAD", "Payload", "UNKNOWN", f"No cargo space: {why}.", True))
            checks.append(
                check("CARGO_SPACE", "Cargo space", "UNKNOWN", f"No cargo space: {why}.", True)
            )
        else:
            if any(w is None for w in weights) or not lines:
                checks.append(check("PAYLOAD", "Payload", "UNKNOWN", "Cargo weight unknown.", True))
            elif unit.payload_lb is None:
                checks.append(
                    check("PAYLOAD", "Payload", "UNKNOWN", "Payload unknown for this unit.", True)
                )
            elif total > unit.payload_lb:
                checks.append(check("PAYLOAD", "Payload", "UNSATISFIED",
                                    f"{total.normalize():f} lb exceeds {unit.payload_lb.normalize():f} lb.",
                                    True))  # fmt: skip
            else:
                checks.append(check("PAYLOAD", "Payload", "SATISFIED",
                                    f"{total.normalize():f} of {unit.payload_lb.normalize():f} lb."))  # fmt: skip
            checks.append(geometry(lines, unit))
        traits = traits_of(session, unit.id if unit else vehicle.id)
        for code in sorted(needed):
            trait = traits.get(code)
            label = code.replace("_", " ").title()
            if trait is None or trait.presence in (None, "UNKNOWN"):
                checks.append(
                    check(code, label, "UNKNOWN", f"{label} not recorded on this unit.", True)
                )
            elif trait.presence == "NO":
                checks.append(
                    check(
                        code, label, "UNSATISFIED", f"{label} required; this unit has none.", True
                    )
                )
            else:
                checks.append(check(code, label, "SATISFIED", f"{label} on board."))
        for code, minimum in (("STRAPS", requirement.min_straps if requirement else None),
                              ("BLANKETS", requirement.min_blankets if requirement else None)):  # fmt: skip
            if minimum:
                trait = traits.get(code)
                have = (
                    trait.quantity
                    if trait and trait.presence == "YES"
                    else (0 if trait and trait.presence == "NO" else None)
                )
                result = (
                    "UNKNOWN" if have is None else "SATISFIED" if have >= minimum else "UNSATISFIED"
                )
                checks.append(check(code, code.title(), result,
                                    f"Need {minimum}, have {'unknown' if have is None else have}.", True))  # fmt: skip
        if not driver_ids and mode == "COMPANY_FLEET":
            crews = current_crews(session, [vehicle.id], None, at)
            if crews:
                driver_ids = [m.driver_id for m, _ in crews[0][1]]

    # Drivers.
    driver_ids = driver_ids or []
    if requirement and requirement.team == "REQUIRED" and len(driver_ids) < 2:
        checks.append(
            check("TEAM", "Team", "UNSATISFIED", "Crew member missing: a team is required.", True)
        )
    if mode == "COMPANY_FLEET" and vehicle is not None and not driver_ids:
        checks.append(check("CREW", "Crew", "UNKNOWN", "Crew member missing.", True))
    statuses = status_at(session, ResourceStatusEvent.driver_id, driver_ids, at)
    for driver_id in driver_ids:
        driver = session.get(Driver, driver_id)
        if driver is None:
            continue
        s = statuses.get(driver_id, {})
        availability = s.get("AVAILABILITY", {}).get("value", "UNKNOWN")
        duty = s.get("DUTY", {}).get("value", "UNKNOWN")
        checks.append(check(
            "DRIVER", driver.name,
            "UNSATISFIED" if availability == "UNAVAILABLE"
            else "SATISFIED" if availability == "AVAILABLE" else "UNKNOWN",
            f"{driver.name}: {availability.lower()}, {duty.lower().replace('_', ' ')}.", True,
        ))  # fmt: skip
        if duty == "RESTING":
            checks.append(check("REST", f"{driver.name} rest", "UNKNOWN",
                                f"{driver.name} is resting; rest does not prove an HOS reset.", False))  # fmt: skip
        for issue in area_conflicts(session, driver_id, places):
            checks.append(check("AREA", f"{driver.name} areas", "UNSATISFIED", issue, True))
        if places:
            checks.append(check("TRANSIT", f"{driver.name} transit", "UNKNOWN",
                                "Passing through avoided areas: unknown without a road route.", False))  # fmt: skip
        scope = session.scalar(
            select(EntityTrait).where(
                EntityTrait.driver_id == driver_id, EntityTrait.code == "OPERATING_SCOPE"
            )
        )
        miles = shipment.planned_distance_mi
        if scope and scope.choice in ("LOCAL", "LONG_HAUL") and scope.strength == "REQUIRED":
            limit = scope.number_value
            if miles is None or limit is None:
                checks.append(check("SCOPE", f"{driver.name} scope", "UNKNOWN",
                                    f"{driver.name} is {scope.choice.lower().replace('_', ' ')} only; "
                                    "distance threshold unknown.", True))  # fmt: skip
            elif (scope.choice == "LOCAL" and miles > limit) or (
                scope.choice == "LONG_HAUL" and miles < limit
            ):
                checks.append(check("SCOPE", f"{driver.name} scope", "UNSATISFIED",
                                    f"{driver.name} is {scope.choice.lower().replace('_', ' ')} only.", True))  # fmt: skip
        for code, label in (("twic", "TWIC"), ("hazmat", "HAZMAT")):
            if requirement and getattr(requirement, code) == "REQUIRED":
                credential = session.scalar(
                    select(DriverCredential).where(DriverCredential.driver_id == driver_id,
                                                   DriverCredential.credential_type == label)
                )  # fmt: skip
                ok = (
                    credential is not None
                    and credential.status == "VERIFIED"
                    and not (credential.expires_on and credential.expires_on < at.date())
                )
                checks.append(check(label, f"{driver.name} {label}", "SATISFIED" if ok else "UNKNOWN",
                                    f"{label} {'verified' if ok else 'not verified or expired'}.", True))  # fmt: skip

    # Tracking: only simulated tracking exists in this prototype.
    if (requirement and requirement.tracking == "REQUIRED") or "TRACKING_REQUIRED" in tags:
        checks.append(check("TRACKING", "Tracking", "UNSATISFIED",
                            "Tracking required; only simulated tracking exists (not real GPS).", True))  # fmt: skip

    results = {c["result"] for c in checks}
    overall = (
        "UNSATISFIED"
        if "UNSATISFIED" in results
        else "UNKNOWN"
        if "UNKNOWN" in results
        else "SATISFIED"
    )
    return {"as_of": at.isoformat(), "overall": overall, "checks": checks,
            "can_accept": not any(c["blocks_approval"] for c in checks)}  # fmt: skip


@router.get("/{shipment_id}/resource-check")
def get_resource_check(
    shipment_id: UUID,
    principal: CurrentUser,
    session: Database,
    vehicle_id: UUID | None = None,
    driver_id: Annotated[list[UUID] | None, Query()] = None,
    as_of: datetime | None = None,
) -> dict[str, Any]:
    """Proposed fit with reasons. Uses the current carrier assignment unless a truck is given."""
    shipment = shipment_for(session, principal, shipment_id)
    at = as_of.astimezone(UTC) if as_of and as_of.tzinfo else datetime.now(UTC)
    assignment = None
    if vehicle_id is None:
        assignment = session.scalar(
            select(CarrierAssignment).where(
                CarrierAssignment.shipment_id == shipment.id, CarrierAssignment.state.in_(LIVE)
            )
        )
    else:
        vehicle = session.scalar(
            select(Vehicle).where(
                Vehicle.id == vehicle_id, Vehicle.organization_id == principal.organization_id
            )
        )
        if vehicle is None:
            raise ApiError(404, "NOT_FOUND", "This vehicle is not available in your organization.")
    return resource_check(session, principal, shipment, assignment, at, vehicle_id, driver_id)
