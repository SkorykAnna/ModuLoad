"""Explicit idempotent synthetic reference seed. Never imports Excel or resets edits."""

import json
import secrets
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import PASSWORDS
from app.config import PROJECT_ROOT, Settings
from app.db.health import build_engine, check_database
from app.db.models import Organization
from app.db.reference_models import (
    Driver,
    EquipmentProfile,
    Location,
    Membership,
    MembershipFacility,
    Party,
    User,
    Vehicle,
)
from app.db.shipment_models import Shipment
from app.seed_shipments import seed_shipments


def demo_id(label: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"cubature:synthetic:{label}")


DEMO_COORDINATES = (
    ("location:0", "41.880000", "-88.007800"),
    ("location:1", "41.878100", "-87.629800"),
    ("location:2", "42.331400", "-83.045800"),
    ("location:3", "41.499300", "-81.694400"),
    ("location:4", "33.749000", "-84.388000"),
    ("location:5", "39.952600", "-75.165200"),
    ("facility:lombard", "41.871000", "-88.031000"),
    ("facility:detroit", "42.360000", "-83.070000"),
)
DEMO_USERS = {"demo.admin": "ADMIN", "demo.viewer": "READ_ONLY", "demo.dispatcher": "DISPATCHER"}


def seed(session: Session, passwords: dict[str, str]) -> dict[str, int]:
    organization_id = demo_id("organization")
    if session.get(Organization, organization_id) is None:
        session.add(
            Organization(id=organization_id, name="Cubature Demo", timezone="America/Chicago")
        )
        session.flush()
    for username, role in DEMO_USERS.items():
        user_id = demo_id(username)
        if session.get(User, user_id) is None:
            session.add(
                User(
                    id=user_id, username=username, password_hash=PASSWORDS.hash(passwords[username])
                )
            )
            session.flush()
        if session.get(Membership, (user_id, organization_id)) is None:
            session.add(
                Membership(
                    user_id=user_id,
                    organization_id=organization_id,
                    roles=[role],
                    # The demo dispatcher is limited to one warehouse to show facility scope.
                    all_facilities=role != "DISPATCHER",
                )
            )
    for index, (name, roles) in enumerate(
        [
            ("Aster Freight Demo", ["BROKER"]),
            ("Blue Meadow Demo", ["BROKER", "CUSTOMER"]),
            ("Cedar Supply Demo", ["SHIPPER"]),
            ("Northstar Stores Demo", ["RECEIVER"]),
            ("Prairie Transport Demo", ["CARRIER"]),
            ("Cubature Operations Demo", ["OPERATING_ENTITY"]),
        ]
    ):
        key = demo_id(f"party:{index}")
        if session.get(Party, key) is None:
            session.add(
                Party(
                    id=key,
                    organization_id=organization_id,
                    name=name,
                    roles=roles,
                    notes="Synthetic demo record. No real company or contact data.",
                    origin="DEMO_SYNTHETIC",
                )
            )
    for index, (city, state, timezone) in enumerate(
        [
            ("Lombard", "IL", "America/Chicago"),
            ("Chicago", "IL", "America/Chicago"),
            ("Detroit", "MI", "America/Detroit"),
            ("Cleveland", "OH", "America/New_York"),
            ("Atlanta", "GA", "America/New_York"),
            ("Philadelphia", "PA", "America/New_York"),
        ]
    ):
        key = demo_id(f"location:{index}")
        if session.get(Location, key) is None:
            session.add(
                Location(
                    id=key,
                    organization_id=organization_id,
                    name=f"{city} demo city",
                    kind="CITY",
                    city=city,
                    state=state,
                    timezone=timezone,
                    notes="City-level demo reference; not a verified facility address.",
                    origin="DEMO_SYNTHETIC",
                )
            )
    for label, name, city, state, timezone in (
        ("facility:lombard", "Lombard demo warehouse", "Lombard", "IL", "America/Chicago"),
        ("facility:detroit", "Detroit demo cross-dock", "Detroit", "MI", "America/Detroit"),
    ):
        key = demo_id(label)
        if session.get(Location, key) is None:
            session.add(
                Location(
                    id=key,
                    organization_id=organization_id,
                    name=name,
                    kind="FACILITY",
                    city=city,
                    state=state,
                    timezone=timezone,
                    notes="Synthetic demo facility; no real address.",
                    origin="DEMO_SYNTHETIC",
                )
            )
    session.flush()
    # Approximate public city centers so demo routes can be mapped. Fills only empty
    # coordinates of synthetic records; never overwrites a user's edit.
    for label, latitude, longitude in DEMO_COORDINATES:
        location = session.get(Location, demo_id(label))
        if (
            location is not None
            and location.origin == "DEMO_SYNTHETIC"
            and location.latitude is None
        ):
            location.latitude, location.longitude = Decimal(latitude), Decimal(longitude)
            location.geocode_status = "MANUAL"
            location.geocode_source = "Approximate city center (synthetic demo)"
    session.flush()
    dispatcher = demo_id("demo.dispatcher")
    if (
        session.get(MembershipFacility, (dispatcher, organization_id, demo_id("facility:lombard")))
        is None
    ):
        session.add(
            MembershipFacility(
                user_id=dispatcher,
                organization_id=organization_id,
                location_id=demo_id("facility:lombard"),
            )
        )
    unknown = "Synthetic demo. Actual dimensions and capacities are unknown."
    for label, name, category, nominal in (
        ("equipment:52ft", "DEMO_52FT", "TRAILER", 624),
        ("equipment:straight-26ft", "DEMO_STRAIGHT_26FT", "STRAIGHT_TRUCK", 312),
        ("equipment:sprinter", "DEMO_SPRINTER", "SPRINTER", None),
    ):
        key = demo_id(label)
        if session.get(EquipmentProfile, key) is None:
            session.add(
                EquipmentProfile(
                    id=key,
                    organization_id=organization_id,
                    name=name,
                    category=category,
                    nominal_length_in=nominal,
                    origin="DEMO_SYNTHETIC",
                    notes=f"Nominal size only. {unknown}" if nominal else unknown,
                )
            )
    session.flush()
    carrier_id = demo_id("party:4")
    for label, name, ownership in (
        ("driver:company", "Demo Company Driver", "COMPANY"),
        ("driver:carrier", "Demo Carrier Driver", "CONTRACTED"),
    ):
        key = demo_id(label)
        if session.get(Driver, key) is None:
            session.add(
                Driver(
                    id=key,
                    organization_id=organization_id,
                    name=name,
                    ownership=ownership,
                    carrier_party_id=carrier_id if ownership == "CONTRACTED" else None,
                    origin="DEMO_SYNTHETIC",
                    notes="Synthetic demo driver. No real person or contact data.",
                )
            )
    for label, name, ownership, profile, category, nominal in (
        ("vehicle:trailer", "DEMO-TRL-01", "COMPANY", "equipment:52ft", "TRAILER", 624),
        (
            "vehicle:straight",
            "DEMO-BOX-26",
            "CONTRACTED",
            "equipment:straight-26ft",
            "STRAIGHT_TRUCK",
            312,
        ),
        ("vehicle:sprinter", "DEMO-SPR-01", "COMPANY", "equipment:sprinter", "SPRINTER", None),
    ):
        key = demo_id(label)
        if session.get(Vehicle, key) is None:
            session.add(
                Vehicle(
                    id=key,
                    organization_id=organization_id,
                    name=name,
                    ownership=ownership,
                    carrier_party_id=carrier_id if ownership == "CONTRACTED" else None,
                    profile_id=demo_id(profile),
                    category=category,
                    nominal_length_in=nominal,
                    origin="DEMO_SYNTHETIC",
                    notes=unknown,
                )
            )
    session.flush()
    seed_shipments(session, organization_id, demo_id("demo.admin"))
    return {
        model.__tablename__: session.scalar(
            select(func.count()).select_from(model).where(model.organization_id == organization_id)
        )
        or 0
        for model in (Party, Location, EquipmentProfile, Driver, Vehicle, Shipment)
    }


def main() -> None:
    settings = Settings()
    engine = build_engine(settings)
    if engine is None or not check_database(engine):
        raise SystemExit("Apply local demo migrations before seeding")
    credentials: Path = PROJECT_ROOT / ".local/demo-accounts.json"
    try:
        with Session(engine) as session, session.begin():
            passwords: dict[str, str] = (
                json.loads(credentials.read_text(encoding="utf-8")) if credentials.exists() else {}
            )
            missing = [name for name in DEMO_USERS if name not in passwords]
            for name in missing:
                if session.get(User, demo_id(name)) is not None:
                    raise SystemExit(
                        f"Credentials missing for existing demo user {name}; passwords unchanged"
                    )
                passwords[name] = secrets.token_urlsafe(18)
            if missing:
                credentials.parent.mkdir(parents=True, exist_ok=True)
                credentials.write_text(json.dumps(passwords, indent=2), encoding="utf-8")
            counts = seed(session, passwords)
        print(json.dumps({"origin": "DEMO_SYNTHETIC", "counts": counts}))
        print("Local credentials: .local/demo-accounts.json (ignored). Existing edits preserved.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
