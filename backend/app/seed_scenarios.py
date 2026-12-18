# ruff: noqa: E501 — fixture tables read better one record per line.
"""Explicit synthetic scenario seed `resource-demo-v1` (plan §12–13, ADR 0018).

    python -m app.seed_scenarios --dataset resource-demo-v1 --base-date 2027-01-11 --dry-run
    python -m app.seed_scenarios --dataset resource-demo-v1 --base-date 2027-01-11 --apply
    python -m app.seed_scenarios --dataset resource-demo-v1 --verify
    python -m app.seed_scenarios --dataset resource-demo-v1 --base-date 2027-01-11 --emit-sql out.sql

The seed is one ordered list of `INSERT … ON CONFLICT DO NOTHING` statements with stable
IDs, so a rerun creates only what is missing and never overwrites edits. The same SQL
runs locally (--apply), inside a rolled-back transaction (--dry-run, the default) or is
written out for the hosted test database (--emit-sql). Crew intervals use the exclusion
constraints: a clash with real data aborts the whole run instead of applying part of it.
Every name, address, phone, number and coordinate here is invented (DEMO_SYNTHETIC).
"""

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.seed_demo_clean import demo_id

DATASET = "resource-demo-v1"
ORGANIZATION = demo_id("organization")
ACTOR = demo_id("demo.admin")
CHICAGO = ZoneInfo("America/Chicago")


def sid(code: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"moduload:{DATASET}:{code}")


class Raw(str):
    """SQL expression inserted as is (e.g. nextval)."""


@dataclass
class Span:
    start: datetime
    end: datetime | None = None


def literal(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, Raw):
        return str(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, UUID):
        return f"'{value}'::uuid"
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return f"'{value.isoformat(sep=' ')}'::timestamp"
        return f"'{value.astimezone(UTC).isoformat(sep=' ')}'::timestamptz"
    if isinstance(value, date):
        return f"'{value.isoformat()}'::date"
    if isinstance(value, Span):
        end = literal(value.end) if value.end else "NULL"
        return f"tstzrange({literal(value.start)}, {end}, '[)')"
    if isinstance(value, (list, dict)):
        return "'" + json.dumps(value).replace("'", "''") + "'::jsonb"
    return "'" + str(value).replace("'", "''") + "'"


def norm(value: Any) -> Any:
    """Comparable form of a stored value: 120 == 120.00, None stays None."""
    if value is None or isinstance(value, (list, dict, bool)):
        return value
    if isinstance(value, (int, Decimal)):
        return format(Decimal(value).normalize(), "f")
    return str(value)


def fingerprint(values: dict[str, Any]) -> str:
    normalized = {key: norm(value) for key, value in values.items()}
    return hashlib.sha256(json.dumps(normalized, sort_keys=True).encode()).hexdigest()


VERIFY_TABLES = {"parties", "locations", "vehicles", "drivers", "shipments"}


@dataclass
class Plan:
    statements: list[tuple[str, str, str]] = field(default_factory=list)  # (table, code, sql)
    fingerprints: dict[str, dict[str, str]] = field(default_factory=dict)
    # Values added to the pack after a database was seeded. Each fills a field that is still
    # unknown (NULL) on a synthetic record; anything a user recorded stays as it is.
    fills: list[tuple[str, str, str]] = field(default_factory=list)

    def add(self, table: str, label: str, /, conflict: str = "(id)", **columns: Any) -> None:
        names = ", ".join(columns)
        values = ", ".join(literal(v) for v in columns.values())
        # "(id)" → conflict on the stable ID; "" → any unique conflict (natural keys) is skipped.
        target = f" ON CONFLICT {conflict} DO NOTHING" if conflict else " ON CONFLICT DO NOTHING"
        self.statements.append(
            (table, label, f"INSERT INTO {table} ({names}) VALUES ({values}){target}")
        )

    def remember(self, code: str, table: str, record_id: UUID, values: dict[str, Any]) -> None:
        digest = fingerprint(values)
        self.fingerprints[code] = {"table": table, "id": str(record_id), "fingerprint": digest,
                                   "fields": ",".join(sorted(values))}  # fmt: skip


# ------------------------------------------------------------------ fixtures (§12)

PHONES = iter(range(100, 200))


def phone() -> str:
    return f"+1 202 555 0{next(PHONES):03d}"


def email(name: str, box: str = "dispatch") -> str:
    slug = "".join(ch for ch in name.lower() if ch.isalnum())
    return f"{box}@{slug}.example.test"


# code, name, category, L, W, H, payload, features, service, movement
TRUCKS: list[tuple[Any, ...]] = [
    ("V01", "V01 Cargo van", "CARGO_VAN", 120, 60, 60, 2500,
     {"BODY_SIDES": "HARD", "SIDE_DOOR": "YES", "STRAPS": 4, "BLANKETS": 4}, "AVAILABLE", "PARKED"),
    ("V02", "V02 Cargo van", "CARGO_VAN", 140, 65, 68, 3000,
     {"BODY_SIDES": "HARD", "STRAPS": 6}, "AVAILABLE", "IN_TRANSIT"),
    ("V03", "V03 Sprinter", "SPRINTER", 170, 70, 75, 3200,
     {"BODY_SIDES": "HARD", "SIDE_DOOR": "YES", "BLANKETS": 8}, "AVAILABLE", "PARKED"),
    ("V04", "V04 Sprinter", "SPRINTER", 180, 70, 76, None, {}, "OUT_OF_SERVICE", "PARKED"),
    ("V05", "V05 Small straight", "SMALL_STRAIGHT", 200, 90, 90, 6000,
     {"LIFTGATE": "YES", "TRUE_DOCK_HIGH": "YES", "PALLET_JACK": 1, "STRAPS": 8}, "AVAILABLE", "PARKED"),
    ("V06", "V06 Straight truck", "STRAIGHT_TRUCK", 240, 96, 96, 9000,
     {"TRUE_DOCK_HIGH": "YES", "ELD": "YES", "STRAPS": 12, "BLANKETS": 12}, "AVAILABLE", "IN_TRANSIT"),
    ("V07", "V07 Straight truck", "STRAIGHT_TRUCK", 288, 96, 100, 10000,
     {"TRUE_DOCK_HIGH": "YES", "RAMPS": 2}, "MAINTENANCE", "PARKED"),
    ("V08", "V08 Straight truck", "STRAIGHT_TRUCK", 312, 98, 102, 12000,
     {"BODY_SIDES": "SOFT", "SIDE_DOOR": "YES", "STRAPS": 16, "LIFTGATE": "YES", "TRUE_DOCK_HIGH": "YES"},
     "AVAILABLE", "PARKED"),
    ("V09", "V09 Straight truck", "STRAIGHT_TRUCK", 322, 98, 102, 12500,
     {"TRUE_DOCK_HIGH": "YES", "PALLET_JACK": 1, "STRAPS": 20}, "AVAILABLE", "PARKED"),
    ("V10", "V10 Reefer straight", "STRAIGHT_TRUCK", 260, 92, 92, 9000,
     {"REEFER": "YES", "BULKHEAD": "YES", "LIFTGATE": "YES"}, "AVAILABLE", "PARKED"),
    ("V11", "V11 Tractor", "TRACTOR", None, None, None, None, {"ELD": "YES"}, "AVAILABLE", "PARKED"),
    ("V12", "V12 Trailer 52 ft (demo)", "TRAILER", 620, 100, 108, 40000,
     {"BODY_SIDES": "HARD", "TRUE_DOCK_HIGH": "YES", "STRAPS": 24}, "AVAILABLE", "PARKED"),
]  # fmt: skip
CONTRACTED_TRUCKS = [("CV01", "CV01 Juniper van", "C01", "CARGO_VAN", 150, 68, 72, 2800),
                     ("CV02", "CV02 Amber straight", "C02", "STRAIGHT_TRUCK", 288, 96, 96, 10000)]  # fmt: skip

# code, name, duty, availability, traits, avoid cities
DRIVERS: list[tuple[Any, ...]] = [
    ("D01", "Alex Demo", "IDLE", "AVAILABLE", {"OPERATING_SCOPE": ("LOCAL", "PREFERRED"), "PPE": ["VEST", "SAFETY_SHOES"]}, []),
    ("D02", "Blair Demo", "DRIVING", "AVAILABLE", {"STRONG_SOLO": "YES", "TRACKING_RELIABILITY": "GOOD", "ENGLISH": "WORKING"}, []),
    ("D03", "Casey Demo", "RESTING", "AVAILABLE", {"OPERATING_SCOPE": ("LONG_HAUL", "PREFERRED"), "PPE": "UNKNOWN"}, []),
    ("D04", "Drew Demo", "IDLE", "AVAILABLE", {"OPERATING_SCOPE": ("LOCAL", "REQUIRED"), "EQUIPMENT_EXPERIENCE": ["LIFTGATE", "PALLET_JACK"], "PPE": "NO"}, []),
    ("D05", "Ellis Demo", "IDLE", "AVAILABLE", {"PPE": ["VEST", "SAFETY_SHOES", "HARD_HAT"]}, []),
    ("D06", "Finley Demo", "DRIVING", "AVAILABLE", {"TEAM_CAPABLE": "YES", "TRACKING_RELIABILITY": "GOOD"}, []),
    ("D07", "Gray Demo", "RESTING", "AVAILABLE", {"TEAM_CAPABLE": "YES"}, []),
    ("D08", "Harper Demo", "IDLE", "AVAILABLE", {"OPERATING_SCOPE": ("LONG_HAUL", "REQUIRED"), "TRACKING_RELIABILITY": "NEEDS_ATTENTION"}, [("El Paso", "TX"), ("Laredo", "TX")]),
    ("D09", "Indigo Demo", "RESTING", "AVAILABLE", {"ENGLISH": "NONE"}, []),
    ("D10", "Jordan Demo", "UNKNOWN", "UNAVAILABLE", {}, []),
]  # fmt: skip
CREDENTIALS: dict[str, list[tuple[str, str, int | None]]] = {
    "D01": [("WORK_AUTHORIZATION", "UNKNOWN", None)],
    "D02": [("WORK_AUTHORIZATION", "US_CITIZEN", None)],
    "D03": [("WORK_AUTHORIZATION", "PERMANENT_RESIDENT", None)],
    "D04": [("WORK_AUTHORIZATION", "WORK_AUTHORIZED", None)],
    "D05": [("TWIC", "VERIFIED", 400)],
    "D06": [("HAZMAT", "PENDING_REVIEW", None)],
    "D08": [("TWIC", "EXPIRED", -30)],
    "D10": [("WORK_AUTHORIZATION", "NOT_AUTHORIZED", None)],
}
CONTRACTED_DRIVERS = [("CD01", "Morgan Demo", "C01"), ("CD02", "Riley Demo", "C02")]

# code, name, approval, do_not_use reason, channels, policy, tags (code, note)
BROKERS: list[tuple[Any, ...]] = [
    ("B01", "Cedar Route Demo", "APPROVED", None, ["EMAIL"], "ONLY", [("GOOD_BROKER", None), ("GOOD_RATES", None)]),
    ("B02", "Blue Lantern Demo", "APPROVED", None, ["PHONE"], "ONLY", [("TRACKING_REQUIRED", None)]),
    ("B03", "Orchard Mile Demo", "UNKNOWN", None, ["TELEGRAM", "WHATSAPP"], "ONLY", [("SELECTUS", None)]),
    ("B04", "Copper Trail Demo", "UNKNOWN", None, None, "ANY", [("NO_REPLIES", "Synthetic: slow answers in demo"), ("CAUTION", "Synthetic caution note"), ("DAT", None)]),
    ("B05", "Meadow Signal Demo", "APPROVED", None, None, "ANY", [("NO_EXTRA_PAY", None), ("HIGHWAY_ONLY", None)]),
    ("B06", "Paper Kite Demo", "NOT_APPROVED", None, None, "ANY", []),
    ("B07", "Silver Harbor Demo", "NOT_APPROVED", "Synthetic negative test: suspected scam fixture", None, "ANY", [("SUSPECTED_SCAM", "Synthetic negative fixture, not a real company")]),
    ("B08", "Willow Compass Demo", "PENDING", None, None, "ANY", [("DOUBLE_BROKERING_CONCERN", "Synthetic review fixture")]),
]  # fmt: skip
CARRIERS: list[tuple[Any, ...]] = [
    ("C01", "Juniper Wheels Demo", "APPROVED", True, []),
    ("C02", "Amber Line Demo", "APPROVED", True, []),
    ("C03", "Maple Transit Demo", "APPROVED", True, []),
    ("C04", "Quartz Cargo Demo", "PENDING", True, []),
    ("C05", "Birch Relay Demo", "UNKNOWN", False, []),
    ("C06", "Cloud Road Demo", "APPROVED", True, [("CAUTION", "Synthetic: confirm equipment before tender")]),
]  # fmt: skip

R, N, U = "REQUIRED", "NOT_REQUIRED", "UNKNOWN"
# code, name, street, city, state, zip, tz, lat, lon, capabilities, rules, warehouse
SITES: list[tuple[Any, ...]] = [
    ("F01", "Cedar Parts", "101 Demo Dock Lane", "Lombard", "IL", "60148", "America/Chicago", "41.8800", "-88.0100", ["SHIPPER"], {"dock_high_only": R, "strict_appointment": R}, None),
    ("F02", "Lantern Supply", "102 Demo Freight Way", "Chicago", "IL", "60607", "America/Chicago", "41.8500", "-87.6500", ["SHIPPER", "RECEIVER"], {"liftgate_required": R}, None),
    ("F03", "Orchard Packing", "103 Demo Loading Court", "Milwaukee", "WI", "53204", "America/Chicago", "43.0400", "-87.9300", ["SHIPPER"], {"long_loading": "YES", "typical_load_minutes": 120}, None),
    ("F04", "Copper Components", "104 Demo Cargo Lane", "Indianapolis", "IN", "46225", "America/Indiana/Indianapolis", "39.7700", "-86.1600", ["RECEIVER"], {"long_unloading": "YES", "typical_unload_minutes": 150}, None),
    ("F05", "Meadow Assembly", "105 Demo Transit Way", "Detroit", "MI", "48226", "America/Detroit", "42.3300", "-83.0500", ["SHIPPER", "RECEIVER"], {"strict_appointment": R}, None),
    ("F06", "Paper Kite Goods", "106 Demo Dock Court", "Columbus", "OH", "43215", "America/New_York", "39.9600", "-82.9900", ["RECEIVER"], {"poc_only": R}, None),
    ("F07", "Silver Distribution", "107 Demo Freight Lane", "Dallas", "TX", "75207", "America/Chicago", "32.7800", "-96.8000", ["RECEIVER", "SHIPPER"], {"dock_high_only": R}, None),
    ("F08", "Willow Border Depot", "108 Demo Cargo Way", "Laredo", "TX", "78040", "America/Chicago", "27.5300", "-99.4900", ["RECEIVER"], {}, None),
    ("F09", "Juniper Border Depot", "109 Demo Transit Court", "El Paso", "TX", "79901", "America/Denver", "31.7700", "-106.4800", ["RECEIVER"], {}, None),
    ("F10", "Amber Air Cargo", "110 Demo Airfreight Lane", "Atlanta", "GA", "30320", "America/New_York", "33.6500", "-84.4300", ["RECEIVER"], {"airport": "YES", "escort_required": R, "poc_only": R}, None),
    ("F11", "Maple Retail", "111 Demo Receiving Way", "Nashville", "TN", "37210", "America/Chicago", "36.1600", "-86.7800", ["RECEIVER"], {"liftgate_required": R}, None),
    ("F12", "Quartz Goods", "112 Demo Shipping Court", "Memphis", "TN", "38118", "America/Chicago", "35.1500", "-90.0500", ["SHIPPER", "RECEIVER"], {"long_loading": "YES"}, None),
    ("W01", "ModuLoad Demo Hub", "201 Demo Hub Lane", "Lombard", "IL", "60148", "America/Chicago", "41.8700", "-88.0200", ["WAREHOUSE", "CROSS_DOCK"], {}, ("COMPANY", "FREE", None, "FAST")),
    ("W02", "ModuLoad Demo Storage", "202 Demo Storage Way", "Joliet", "IL", "60436", "America/Chicago", "41.5300", "-88.0800", ["WAREHOUSE"], {}, ("COMPANY", "PAID", None, None)),
    ("W03", "Birch Transfer Demo", "203 Demo Transfer Court", "Indianapolis", "IN", "46225", "America/Indiana/Indianapolis", "39.7600", "-86.1800", ["CROSS_DOCK"], {}, ("EXTERNAL", "PAID", "LOW", "FAST")),
    ("W04", "Cloud Storage Demo", "204 Demo Warehouse Lane", "Memphis", "TN", "38118", "America/Chicago", "35.1400", "-90.0400", ["WAREHOUSE", "CROSS_DOCK"], {}, ("EXTERNAL", "PAID", "HIGH", "SLOW")),
]  # fmt: skip

# Crews: code, vehicle, kind, members, started hours before demo_as_of, ended hours before.
CREWS: list[tuple[Any, ...]] = [
    ("K01", "V01", "SOLO", [("D01", "PRIMARY")], 72, None),
    ("K02", "V02", "SOLO", [("D02", "PRIMARY")], 30, None),
    ("K03", "V03", "SOLO", [("D03", "PRIMARY")], 96, None),
    ("K05", "V05", "SOLO", [("D05", "PRIMARY")], 48, None),
    ("K06", "V06", "TRUE_TEAM", [("D06", "PRIMARY"), ("D07", "SECONDARY")], 20, None),
    ("K07", "V07", "SOLO", [("D09", "PRIMARY")], 240, 120),
    ("K08", "V08", "SOLO", [("D08", "PRIMARY")], 60, None),
    ("KC1", "CV01", "SOLO", [("CD01", "PRIMARY")], 50, None),
    ("KC2", "CV02", "SOLO", [("CD02", "PRIMARY")], 50, None),
]  # fmt: skip

PALLET = (48, 40, 48)
# id, broker, service, label, miles, stops [(site, type, day offset, hour)], lines
# [(pickup idx, delivery idx, commodity, qty, weight, (L, W, H))], status, requirement, carrier
SHIPMENTS: list[dict[str, Any]] = [
    {"code": "S01", "broker": "B01", "service": "STANDARD", "label": "LTL", "miles": 25,
     "consolidation": True, "stops": [("F02", "PICKUP", 1, 9), ("F01", "DELIVERY", 1, 14)],
     "lines": [(0, 1, "Machine parts crate", 1, 600, (48, 40, 40))],
     "carrier": ("COMPANY_FLEET", None, "V05", "D05", None)},
    {"code": "S02", "broker": "B02", "service": "STANDARD", "label": "LTL", "miles": 950,
     "stops": [("F01", "PICKUP", 2, 8), ("F07", "DELIVERY", 4, 10)],
     "lines": [(0, 1, "Packaged goods", 2, 2000, PALLET)], "req": {"tracking": R},
     "carrier": ("COMPANY_FLEET", None, "V06", "D06", "D07")},
    {"code": "S03", "broker": "B03", "service": "DIRECT_PARTIAL", "label": "PARTIAL", "miles": 300,
     "consolidation": True, "stops": [("F03", "PICKUP", 2, 7), ("F04", "DELIVERY", 2, 16)],
     "lines": [(0, 1, "Packaged food", 2, 1600, PALLET)]},
    {"code": "S04", "broker": "B01", "service": "DIRECT_PARTIAL", "label": "PARTIAL", "miles": 330,
     "consolidation": True, "stops": [("F01", "PICKUP", 3, 8), ("F02", "PICKUP", 3, 11), ("F05", "DELIVERY", 4, 9)],
     "lines": [(0, 2, "Line A parts", 1, 700, PALLET), (1, 2, "Line B supplies", 2, 1300, PALLET)]},
    {"code": "S05", "broker": "B01", "service": "DIRECT_PARTIAL", "label": "PARTIAL", "miles": 650,
     "stops": [("F05", "PICKUP", 3, 7), ("F06", "DELIVERY", 4, 9), ("F11", "DELIVERY", 5, 10)],
     "lines": [(0, 1, "Line A to Columbus", 2, 1200, PALLET), (0, 2, "Line B to Nashville", 1, 800, PALLET)]},
    {"code": "S06", "broker": "B03", "service": "DIRECT_PARTIAL", "label": "PARTIAL", "miles": 1100,
     "stops": [("F01", "PICKUP", 4, 8), ("F03", "PICKUP", 4, 14), ("F06", "DELIVERY", 5, 10), ("F10", "DELIVERY", 6, 9)],
     "lines": [(0, 2, "A to Columbus", 2, 1400, PALLET), (1, 3, "B to Atlanta air cargo", 2, 1600, PALLET)]},
    {"code": "S07", "broker": "B01", "service": "STANDARD", "label": "LTL", "miles": 450,
     "stops": [("F12", "PICKUP", 2, 9), ("F07", "DELIVERY", 3, 12)],
     "lines": [(0, 1, "Retail fixtures", 3, 2500, PALLET)],
     "carrier": ("EXTERNAL_CARRIER", "C01", "CV01", "CD01", None)},
    {"code": "S08", "broker": "B05", "service": "STANDARD", "label": "LTL", "miles": 800,
     "stops": [("F07", "PICKUP", 3, 8), ("F10", "DELIVERY", 4, 15)],
     "lines": [(0, 1, "Electronics", 4, 3600, PALLET)],
     "carrier": ("EXTERNAL_CARRIER", "C03", None, None, None)},
    {"code": "S09", "broker": "B01", "service": "WAREHOUSE_CONSOLIDATION", "label": "PARTIAL", "miles": 650,
     "consolidation": True,
     "stops": [("F03", "PICKUP", 5, 8), ("F11", "DELIVERY", 7, 10)],
     "lines": [(0, 1, "Consolidated goods", 6, 5000, PALLET)],
     "notes": "Planned warehouse path: Orchard Packing → ModuLoad Demo Hub (W01) → Maple Retail. "
              "Warehouse legs are a plan only; receiving, stock and storage are not executable yet."},
    {"code": "S10", "broker": "B03", "service": "WAREHOUSE_CONSOLIDATION", "label": "PARTIAL", "miles": 550,
     "consolidation": True,
     "stops": [("F01", "PICKUP", 5, 9), ("F12", "DELIVERY", 7, 13)],
     "lines": [(0, 1, "Cross-dock freight", 4, 3200, PALLET)],
     "notes": "Planned cross-dock path via Birch Transfer Demo (W03). Fees unknown; "
              "no financial entry is created."},
    {"code": "S11", "broker": "B01", "service": "STANDARD", "label": "LTL", "miles": 430,
     "stops": [("F07", "PICKUP", 2, 8), ("F08", "DELIVERY", 3, 10)],
     "lines": [(0, 1, "Building materials", 2, 1800, PALLET)],
     "notes": "Variant: delivery to Juniper Border Depot, El Paso (about 650 mi).",
     "carrier": ("COMPANY_FLEET", None, "V08", "D08", None)},
    {"code": "S12", "broker": "B06", "service": "STANDARD", "label": "UNKNOWN", "miles": 190, "status": "DRAFT",
     "stops": [("F02", "PICKUP", 6, 9), ("F04", "DELIVERY", 6, 15)],
     "lines": [(0, 1, "Oversize crate", 1, None, (210, 95, 95))],
     "carrier": ("COMPANY_FLEET", None, "V01", "D01", None)},
]  # fmt: skip


def build(base_date: date) -> tuple[Plan, datetime]:
    """Every row of the dataset, in foreign-key order, anchored at base date 09:00 Chicago."""
    global PHONES
    PHONES = iter(range(100, 200))
    plan = Plan()
    as_of = datetime.combine(base_date, time(9, 0), CHICAGO)
    org = ORGANIZATION
    meta: dict[str, Any] = {"organization_id": org}

    def party(code: str, name: str, roles: list[str]) -> UUID:
        pid = sid(code)
        plan.add("parties", code, id=pid, name=name, roles=roles, origin="DEMO_SYNTHETIC",
                 notes="Synthetic demo record (resource-demo-v1).", **meta)  # fmt: skip
        plan.remember(code, "parties", pid, {"name": name, "roles": roles})
        return pid

    def contact(code: str, owner: dict[str, Any], name: str, purpose: str, methods: list[tuple[str, str, str]],
                primary: bool = True, poc: bool = False) -> None:  # fmt: skip
        cid = sid(f"{code}:contact")
        plan.add("contact_people", code, id=cid, display_name=name, origin="DEMO_SYNTHETIC",
                 notes="Demo contact", **meta)  # fmt: skip
        for index, (kind, value, label) in enumerate(methods):
            normalized = (
                value.lower() if kind == "EMAIL" else "+" + "".join(c for c in value if c.isdigit())
            )
            plan.add("contact_methods", code, id=sid(f"{code}:method:{index}"), contact_id=cid, kind=kind,
                     value=value, normalized_value=normalized, label=label, priority=10 * (index + 1), **meta)  # fmt: skip
        plan.add("contact_links", code, id=sid(f"{code}:link"), contact_id=cid, purpose=purpose,
                 primary_for_purpose=primary, is_designated_poc=poc, **owner, **meta)  # fmt: skip

    def trait(code: str, target: dict[str, Any], feature: str, value: Any) -> None:
        values: dict[str, Any] = {}
        if isinstance(value, tuple):
            values = {"choice": value[0], "strength": value[1]}
        elif isinstance(value, list):
            values = {"presence": "YES", "items": value}
        elif isinstance(value, int) and not isinstance(value, bool):
            values = {"presence": "YES" if value else "NO", "quantity": value}
        elif value in ("YES", "NO", "UNKNOWN"):
            values = {"presence": value}
        elif feature in ("BODY_SIDES", "TRACKING_RELIABILITY", "ENGLISH"):
            values = {"choice": value}
        plan.add("entity_traits", code, conflict="", id=sid(f"{code}:{feature}"), code=feature,
                 source="DEMO_SYNTHETIC", recorded_by=ACTOR, **target, **values, **meta)  # fmt: skip

    def status(code: str, target: dict[str, Any], axis: str, value: str, hours: int,
               available_from: datetime | None = None) -> None:  # fmt: skip
        plan.add("resource_status_events", code, id=sid(f"{code}:status:{axis}"), axis=axis, value=value,
                 effective_at=as_of - timedelta(hours=hours), available_from=available_from,
                 source="DEMO_SYNTHETIC", reason="Synthetic demo status", recorded_by=ACTOR, **target, **meta)  # fmt: skip

    # Brokers and carriers (one party identity per company; contacts and review tags).
    for code, name, approval, dnu_reason, channels, policy, tags in BROKERS:
        pid = party(code, name, ["BROKER"])
        plan.add("party_profiles", code, id=sid(f"{code}:profile"), party_id=pid, approval_status=approval,
                 do_not_use=dnu_reason is not None, do_not_use_reason=dnu_reason, allowed_channels=channels,
                 channel_policy=policy, account_reference=f"DEMO-{code}", **meta)  # fmt: skip
        for tag, note in tags:
            plan.add("entity_traits", code, conflict="", id=sid(f"{code}:{tag}"), code=tag, presence="YES",
                     note=note, source="DEMO_SYNTHETIC", recorded_by=ACTOR, party_id=pid, **meta)  # fmt: skip
        methods = [("EMAIL", email(name), "PRIMARY"), ("PHONE", phone(), "PRIMARY")]
        if code in ("B01", "B03"):
            methods.append(("PHONE", phone(), "BACKUP"))
        contact(f"{code}:desk", {"party_id": pid}, f"{name} dispatch desk", "DISPATCH", methods)
    for code, name, approval, active, tags in CARRIERS:
        pid = party(code, name, ["CARRIER"])
        if not active:
            plan.statements.append(
                (
                    "parties",
                    code,
                    f"UPDATE parties SET active = false WHERE id = {literal(pid)} AND version = 1 AND active",
                )
            )
        plan.add(
            "party_profiles",
            code,
            id=sid(f"{code}:profile"),
            party_id=pid,
            approval_status=approval,
            **meta,
        )
        for tag, note in tags:
            plan.add("entity_traits", code, conflict="", id=sid(f"{code}:{tag}"), code=tag, presence="YES",
                     note=note, source="DEMO_SYNTHETIC", recorded_by=ACTOR, party_id=pid, **meta)  # fmt: skip
        contact(f"{code}:desk", {"party_id": pid}, f"{name} dispatch", "DISPATCH",
                [("PHONE", phone(), "PRIMARY"), ("EMAIL", email(name), "PRIMARY")])  # fmt: skip
        if code == "C02":
            contact(f"{code}:night", {"party_id": pid}, f"{name} after-hours", "AFTER_HOURS",
                    [("PHONE", phone(), "PRIMARY")])  # fmt: skip

    # Sites: authored approximate synthetic points, never presented as verified addresses.
    for code, name, street, city, state, zip_code, tz, lat, lon, caps, rules, warehouse in SITES:
        lid = sid(code)
        plan.add("locations", code, id=lid, name=f"{code} {name}", kind="FACILITY", address_line=street,
                 city=city, state=state, postal_code=zip_code, timezone=tz, latitude=Decimal(lat),
                 longitude=Decimal(lon), geocode_status="DEMO_POINT", coordinate_precision="APPROXIMATE_CITY_POINT",
                 geocode_source="DEMO_SYNTHETIC authored approximate city point; street address is fictional",
                 origin="DEMO_SYNTHETIC", notes="Synthetic demo site; not a real business.", **meta)  # fmt: skip
        plan.remember(
            code, "locations", lid, {"name": f"{code} {name}", "address_line": street, "city": city}
        )
        profile: dict[str, Any] = {"capabilities": caps, **rules}
        if warehouse:
            ownership, fee_mode, cost, speed = warehouse
            profile.update(ownership=ownership, fee_mode=fee_mode, cost_assessment=cost or "UNKNOWN",
                           handling_speed=speed or "UNKNOWN")  # fmt: skip
        plan.add("site_profiles", code, id=sid(f"{code}:site"), location_id=lid, **profile, **meta)
        purpose = "RECEIVING" if "RECEIVER" in caps or warehouse else "SHIPPING"
        poc = rules.get("poc_only") == R
        contact(f"{code}:main", {"location_id": lid}, "Receiving POC" if poc else f"{name} {purpose.lower()}",
                purpose, [("PHONE", phone(), "PRIMARY"), ("EMAIL", email(name, purpose.lower()), "PRIMARY")],
                poc=poc)  # fmt: skip
        if warehouse:
            contact(f"{code}:night", {"location_id": lid}, f"{name} after-hours", "AFTER_HOURS",
                    [("PHONE", phone(), "PRIMARY")])  # fmt: skip
        if code == "F10":
            contact(f"{code}:security", {"location_id": lid}, "Security / escort desk", "SECURITY",
                    [("PHONE", phone(), "PRIMARY")], primary=True)  # fmt: skip
        if code == "W04":
            for concern in ("LOSS_CONCERN", "DAMAGE_CONCERN"):
                plan.add("entity_traits", code, conflict="", id=sid(f"{code}:{concern}"), code=concern,
                         presence="YES", note="Synthetic internal assessment, not a real reputation",
                         source="DEMO_SYNTHETIC", recorded_by=ACTOR, location_id=lid, **meta)  # fmt: skip

    # Vehicles: cargo space and payload; nominal / gross fields stay unknown.
    def vehicle(code: str, name: str, category: str, dims: tuple[Any, Any, Any], payload: Any,
                ownership: str, carrier: UUID | None) -> UUID:  # fmt: skip
        vid = sid(code)
        length, width, height = (Decimal(v) if v is not None else None for v in dims)
        plan.add("vehicles", code, id=vid, name=name, category=category, ownership=ownership,
                 carrier_party_id=carrier, internal_length_in=length, internal_width_in=width,
                 internal_height_in=height, payload_lb=Decimal(payload) if payload else None,
                 nominal_length_in=Decimal(624) if code == "V12" else None,
                 measurement_status="UNVERIFIED", origin="DEMO_SYNTHETIC",
                 notes="Synthetic cargo-space limits for tests, not manufacturer specs.", **meta)  # fmt: skip
        plan.remember(
            code,
            "vehicles",
            vid,
            {"name": name, "internal_length_in": length, "payload_lb": payload},
        )
        return vid

    for code, name, category, length, width, height, payload, features, service, movement in TRUCKS:
        vid = vehicle(code, name, category, (length, width, height), payload, "COMPANY", None)
        for feature, value in features.items():
            trait(code, {"vehicle_id": vid}, feature, value)
        status(code, {"vehicle_id": vid}, "SERVICE", service, 200)
        status(code, {"vehicle_id": vid}, "MOVEMENT", movement, 2)
    for code, name, carrier, category, length, width, height, payload in CONTRACTED_TRUCKS:
        vehicle(code, name, category, (length, width, height), payload, "CONTRACTED", sid(carrier))

    for code, name, duty, availability, traits, avoid in DRIVERS:
        did = sid(code)
        plan.add("drivers", code, id=did, name=name, ownership="COMPANY", origin="DEMO_SYNTHETIC",
                 notes="Synthetic demo driver.", **meta)  # fmt: skip
        plan.remember(code, "drivers", did, {"name": name})
        for feature, value in traits.items():
            trait(code, {"driver_id": did}, feature, value)
        until = as_of + timedelta(hours=6) if code == "D03" else None
        status(code, {"driver_id": did}, "DUTY", duty, 3, until)
        status(code, {"driver_id": did}, "AVAILABILITY", availability, 3, until)
        for credential, value, days in CREDENTIALS.get(code, []):
            plan.add("driver_credentials", code, conflict="", id=sid(f"{code}:{credential}"),
                     credential_type=credential, status=value, driver_id=did, source="DEMO_SYNTHETIC",
                     expires_on=base_date + timedelta(days=days) if days is not None else None,
                     notes="Synthetic label; no document data.", recorded_by=ACTOR, **meta)  # fmt: skip
        for city, state in avoid:
            plan.add("driver_area_preferences", code, conflict="", id=sid(f"{code}:avoid:{city}"),
                     driver_id=did, region_kind="CITY", city=city, state=state, mode="AVOID",
                     reason="BORDER_AREA", notes="No border areas", **meta)  # fmt: skip
        phones = [("PHONE", phone(), "PRIMARY")]
        if code != "D04":  # D04: a missing backup phone (test variant)
            phones.append(("PHONE", phone(), "BACKUP"))
        contact(f"{code}:self", {"driver_id": did}, name, "SELF", phones)
    for code, name, carrier in CONTRACTED_DRIVERS:
        did = sid(code)
        plan.add("drivers", code, id=did, name=name, ownership="CONTRACTED", carrier_party_id=sid(carrier),
                 origin="DEMO_SYNTHETIC", notes="Synthetic contracted driver.", **meta)  # fmt: skip
        status(code, {"driver_id": did}, "DUTY", "IDLE", 3)
        status(code, {"driver_id": did}, "AVAILABILITY", "AVAILABLE", 3)

    for code, vehicle_code, kind, members, start, end in CREWS:
        aid = sid(code)
        started = as_of - timedelta(hours=start)
        ended = as_of - timedelta(hours=end) if end else None
        span = Span(started, ended)
        state = "ENDED" if ended else "ACTIVE"
        plan.add("crew_assignments", code, id=aid, vehicle_id=sid(vehicle_code), kind=kind, state=state,
                 actual_start=started, actual_end=ended, period=span, source="DEMO_SYNTHETIC",
                 reason="Synthetic demo crew", end_reason="Synthetic: truck to the shop" if ended else None,
                 created_by=ACTOR, **meta)  # fmt: skip
        for driver_code, slot in members:
            plan.add("crew_assignment_members", code, id=sid(f"{code}:{driver_code}"), assignment_id=aid,
                     driver_id=sid(driver_code), slot=slot, state=state, period=span, **meta)  # fmt: skip
    coupled = as_of - timedelta(hours=10)
    plan.add("vehicle_couplings", "V11+V12", id=sid("V11+V12"), tractor_id=sid("V11"), trailer_id=sid("V12"),
             state="ACTIVE", actual_start=coupled, period=Span(coupled), source="DEMO_SYNTHETIC",
             reason="Optional 52-ft extension", created_by=ACTOR, **meta)  # fmt: skip

    # Shipments S01–S12: expected cargo only; no actual pickup / delivery events.
    for item in SHIPMENTS:
        code = item["code"]
        shid = sid(code)
        plan.add("shipments", code, id=shid, internal_ref=Raw("'ML-' || lpad(nextval('shipment_number_seq')::text, 6, '0')"),
                 status=item.get("status", "BOOKED"), service_type=item["service"], booking_party_id=sid(item["broker"]),
                 booking_label=item["label"], consolidation_permission=item.get("consolidation"),
                 planned_distance_mi=Decimal(item["miles"]), distance_source="DEMO_SYNTHETIC", distance_as_of=as_of,
                 notes=item.get("notes", f"Synthetic scenario {code} (resource-demo-v1)."), origin="DEMO_SYNTHETIC",
                 created_by=ACTOR, **meta)  # fmt: skip
        plan.remember(
            code,
            "shipments",
            shid,
            {"status": item.get("status", "BOOKED"), "service_type": item["service"]},
        )
        if item.get("consolidation") is not None:
            plan.fills.append(("shipments", code,
                f"UPDATE shipments SET consolidation_permission = {literal(item['consolidation'])}, "
                f"version = version + 1, updated_at = now() WHERE id = {literal(shid)} "
                f"AND organization_id = {literal(ORGANIZATION)} AND origin = 'DEMO_SYNTHETIC' "
                "AND consolidation_permission IS NULL"))  # fmt: skip
        plan.add("shipment_references", code, id=sid(f"{code}:ref"), shipment_id=shid, ref_type="BROKER_LOAD",
                 raw_value=f"{code}-DEMO-{base_date:%m%d}", normalized_value=f"{code}DEMO{base_date:%m%d}",
                 issuer_party_id=sid(item["broker"]), **meta)  # fmt: skip
        stop_ids = []
        for index, (site, stop_type, day, hour) in enumerate(item["stops"]):
            stop_id = sid(f"{code}:stop:{index}")
            stop_ids.append(stop_id)
            tz = next(s[6] for s in SITES if s[0] == site)
            local = datetime.combine(base_date + timedelta(days=day), time(hour, 0))
            plan.add("shipment_stops", code, id=stop_id, shipment_id=shid, sequence=index + 1, stop_type=stop_type,
                     location_id=sid(site), **meta)  # fmt: skip
            plan.add("appointments", code, id=sid(f"{code}:appt:{index}"), stop_id=stop_id, revision=1, kind="EXACT",
                     local_start=local, timezone=tz, utc_start=local.replace(tzinfo=ZoneInfo(tz)),
                     active=True, created_by=ACTOR)  # fmt: skip
        for index, (pickup, delivery, commodity, qty, weight, dims) in enumerate(item["lines"]):
            plan.add("cargo_lines", code, id=sid(f"{code}:line:{index}"), shipment_id=shid,
                     pickup_stop_id=stop_ids[pickup], delivery_stop_id=stop_ids[delivery], commodity=commodity,
                     quantity=Decimal(qty), quantity_unit="PALLET" if dims == PALLET else "CRATE",
                     pallets=Decimal(qty) if dims == PALLET else None,
                     weight_lb=Decimal(weight) if weight is not None else None,
                     piece_length_in=Decimal(dims[0]), piece_width_in=Decimal(dims[1]), piece_height_in=Decimal(dims[2]),
                     notes="Synthetic expected cargo; not measured.", **meta)  # fmt: skip
        requirement = {
            "tracking": U,
            "team": U,
            "hazmat": U,
            "twic": U,
            "ppe": U,
            **item.get("req", {}),
        }
        plan.add("shipment_requirements", code, id=sid(f"{code}:req"), shipment_id=shid, required_features=[],
                 **requirement, **meta)  # fmt: skip
        if "carrier" in item:
            mode, carrier, vehicle_code, driver, second = item["carrier"]
            plan.add("shipment_carrier_assignments", code, id=sid(f"{code}:carrier"), shipment_id=shid, mode=mode,
                     carrier_party_id=sid(carrier) if carrier else None,
                     vehicle_id=sid(vehicle_code) if vehicle_code else None, driver_id=sid(driver) if driver else None,
                     second_driver_id=sid(second) if second else None,
                     state="PENDING" if mode == "EXTERNAL_CARRIER" else "PROPOSED", revision=1,
                     notes="Synthetic proposal (not a dispatch)", source="DEMO_SYNTHETIC", created_by=ACTOR, **meta)  # fmt: skip
    return plan, as_of


def manifest_sql(plan: Plan, base_date: date, as_of: datetime) -> str:
    entries = {"fixtures": plan.fingerprints, "shipments": [s["code"] for s in SHIPMENTS]}
    return (
        "INSERT INTO demo_scenario_manifests (id, organization_id, dataset, base_date, demo_as_of, entries) "
        f"VALUES ({literal(sid('manifest'))}, {literal(ORGANIZATION)}, {literal(DATASET)}, {literal(base_date)}, "
        f"{literal(as_of)}, {literal(entries)}) ON CONFLICT (organization_id, dataset) DO NOTHING"
    )


def run(session: Session, plan: Plan, base_date: date, as_of: datetime) -> dict[str, Any]:
    """Execute in the caller's transaction; returns created / existing counts per table."""
    counts: dict[str, dict[str, int]] = {}
    for table, _code, sql in plan.statements:
        result = session.execute(text(sql))
        bucket = counts.setdefault(table, {"created": 0, "existing": 0})
        bucket["created" if result.rowcount else "existing"] += 1  # type: ignore[attr-defined]
    for table, _code, sql in plan.fills:
        result = session.execute(text(sql))
        bucket = counts.setdefault(table, {"created": 0, "existing": 0})
        bucket["filled"] = bucket.get("filled", 0) + result.rowcount  # type: ignore[attr-defined]
    session.execute(text(manifest_sql(plan, base_date, as_of)))
    return counts


def verify(session: Session) -> dict[str, Any]:
    """Which manifest fixtures are missing or edited since the seed (codes only, no values)."""
    row = session.execute(
        text("SELECT base_date, demo_as_of, entries FROM demo_scenario_manifests "
             "WHERE organization_id = :o AND dataset = :d"), {"o": ORGANIZATION, "d": DATASET}
    ).first()  # fmt: skip
    if row is None:
        return {"applied": False}
    plan, _ = build(row[0])
    missing, edited = [], []
    for code, entry in row[2]["fixtures"].items():
        columns = entry["fields"].split(",")
        if entry["table"] not in VERIFY_TABLES or not all(
            c.replace("_", "").isalnum() for c in columns
        ):
            continue
        current = session.execute(
            text(f"SELECT {', '.join(columns)} FROM {entry['table']} WHERE id = :id"), {"id": entry["id"]}
        ).mappings().first()  # fmt: skip
        if current is None:
            missing.append(code)
            continue
        if fingerprint(dict(current)) != plan.fingerprints.get(code, {}).get(
            "fingerprint", entry["fingerprint"]
        ):
            edited.append(code)
    return {"applied": True, "base_date": row[0].isoformat(), "demo_as_of": row[1].isoformat(),
            "fixtures": len(row[2]["fixtures"]), "missing": missing, "edited": edited}  # fmt: skip


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Synthetic resource / scenario seed (dry run by default)."
    )
    parser.add_argument("--dataset", default=DATASET, choices=[DATASET])
    parser.add_argument("--base-date", type=date.fromisoformat, default=date(2027, 1, 11))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run", action="store_true", help="Run inside a transaction and roll back (default)."
    )
    mode.add_argument(
        "--apply", action="store_true", help="Write missing rows; never overwrites edits."
    )
    mode.add_argument("--verify", action="store_true", help="Report missing / edited fixtures.")
    mode.add_argument(
        "--emit-sql", metavar="FILE", help="Write the statements for the hosted test DB."
    )
    parser.add_argument("--allow-hosted", action="store_true", help="Allow --apply in hosted mode.")
    args = parser.parse_args(argv)
    plan, as_of = build(args.base_date)
    if args.emit_sql:
        body = ["BEGIN;", *[sql + ";" for _t, _c, sql in plan.statements],
                *[sql + ";" for _t, _c, sql in plan.fills],
                manifest_sql(plan, args.base_date, as_of) + ";", "COMMIT;"]  # fmt: skip
        with open(args.emit_sql, "w", encoding="utf-8") as handle:
            handle.write("\n".join(body) + "\n")
        print(
            json.dumps(
                {"dataset": DATASET, "statements": len(plan.statements), "file": args.emit_sql}
            )
        )
        return

    from app.config import Settings
    from app.db.health import build_engine, check_database

    settings = Settings()
    if args.apply and settings.hosted and not args.allow_hosted:
        raise SystemExit("Refusing to apply in hosted mode without --allow-hosted")
    engine = build_engine(settings)
    if engine is None or not check_database(engine):
        raise SystemExit("Apply migrations before seeding")
    try:
        with Session(engine) as session:
            organization = session.execute(
                text("SELECT demo_mode FROM organizations WHERE id = :o"), {"o": ORGANIZATION}
            ).first()
            if organization is None or not organization[0]:
                raise SystemExit(
                    "Demo organization not found: run python -m app.seed_demo_clean first"
                )
            if args.verify:
                print(json.dumps({"dataset": DATASET, **verify(session)}))
                return
            # The organization check already opened the transaction (autobegin); the seed
            # runs inside it and is committed only with --apply.
            counts = run(session, plan, args.base_date, as_of)
            if args.apply:
                session.commit()
            else:
                session.rollback()
        print(json.dumps({"dataset": DATASET, "mode": "apply" if args.apply else "dry-run",
                          "base_date": args.base_date.isoformat(), "demo_as_of": as_of.isoformat(),
                          "counts": counts}))  # fmt: skip
    finally:
        engine.dispose()


if __name__ == "__main__":
    main(sys.argv[1:])
