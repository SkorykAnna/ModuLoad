"""Versioned sheet profiles. All are PROPOSED until the owner reviews a dry-run report.

Column roles come from master spec §2. A profile matched only by a sheet-name pattern
(not one of the sheets inspected in §2) is marked ``spec_verified=False``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MONTHS = {
    name: index
    for index, name in enumerate(
        (
            "january february march april may june july august september october november december"
        ).split(),
        start=1,
    )
}


@dataclass(frozen=True)
class Profile:
    key: str
    workbook: str  # local | chicago
    version: int
    columns: dict[str, str]
    header_row: bool = False
    notes: str = ""
    headers: dict[str, str] = field(default_factory=dict)


LOCAL_NOW = Profile(
    "local_now",
    "local",
    1,
    {
        "A": "reference",
        "B": "internal_ref",
        "C": "amount",
        "D": "broker",
        "E": "assignment",
        "F": "origin",
        "G": "destination",
        "H": "pickup_date",
        "I": "pickup_window",
        "J": "delivery_window",
        "K": "equipment_or_time",
        "L": "service_or_spots",
        "M": "weight",
    },  # fmt: skip
    notes="No stable header row; C is a rate candidate.",
)
LOCAL_2024 = Profile(
    "local_2024_archive",
    "local",
    1,
    {**LOCAL_NOW.columns, "C": "person_label"},
    notes="C may be an OTR assignee; H/I/J combine dates and times differently.",
)
LOCAL_2023 = Profile(
    "local_2023_shifted",
    "local",
    1,
    {
        "A": "reference",
        "B": "internal_ref",
        "C": "person_label",
        "D": "broker",
        "E": "assignment",
        "F": "origin",
        "G": "destination",
        "H": "pickup_date",
        "I": "pickup_window",
        "J": "equipment_or_time",
        "K": "service_or_spots",
        "L": "weight",
        "M": "company_label",
    },  # fmt: skip
    notes="Spec: equipment J, FTL K, weight L, company M (seen in 6.23). A-I assumed.",
)
LOCAL_2022 = Profile(
    "local_2022_legacy",
    "local",
    1,
    {"A": "internal_ref", "C": "broker", "E": "origin", "F": "destination"},
    notes="Spec: internal ref A, broker C, origin E, destination F; rest unmapped.",
)
LOCAL_2020 = Profile(
    "local_2020_legacy", "local", 1, {}, notes="Separate date/weight/quantity layout; unmapped."
)

CHICAGO_HEADERS = {
    "S": "reference", "BROKER": "broker", "CITY": "dest_city", "STATE": "dest_state",
    "TYPE": "service_type", "EXPECTED PALLETS": "expected_pallets", "SPOTS": "spots",
    "RECEIVER NAME": "receiver", "TRACKING": "tracking", "ON TIME?": "on_time",
    "EXP": "expense", "WEIGHT": "weight", "BOOKED BY": "booked_by", "DEL#": "delivery_ref",
    "DATE": "delivery_date", "NEW DEL TIME": "appointment_current",
    "ORIGINAL DEL TIME": "appointment_original", "PU CITY": "pu_city", "PU DATE": "pu_date",
    "PU TIME": "pu_time",
}  # fmt: skip
CHICAGO_WIDE = Profile(
    "chicago_2023_24_wide",
    "chicago",
    1,
    {
        "A": "reference",
        "B": "broker",
        "C": "dest_city",
        "D": "dest_state",
        "E": "service_type",
        "F": "expected_pallets",
        "G": "spots",
        "H": "receiver",
        "I": "tracking",
        "J": "on_time",
        "K": "extra",
        "L": "revenue",
        "M": "expense",
        "N": "weight",
        "O": "booked_by",
        "P": "delivery_ref",
        "Q": "delivery_date",
        "R": "appointment_current",
        "S": "appointment_original",
        "T": "warehouse_location_hint",
        "U": "po_refs",
        "V": "pu_city",
        "W": "pu_date",
        "X": "pu_time",
    },  # fmt: skip
    header_row=True,
    headers=CHICAGO_HEADERS,
    notes="Header row 1 in NOW; named headers override letter defaults when found.",
)
CHICAGO_COMPACT = Profile(
    "chicago_feb2023_compact",
    "chicago",
    1,
    {
        "A": "reference",
        "B": "broker",
        "C": "destination",
        "D": "type_and_pallets",
        "E": "spots",
        "F": "receiver",
        "H": "revenue",
        "I": "expense",
        "J": "weight",
        "K": "booked_by",
        "M": "delivery_window",
        "N": "location_hint",
        "O": "po_refs",
    },  # fmt: skip
    notes="Compact layout of February 2023.",
)

PROFILES = {
    p.key: p
    for p in (LOCAL_NOW, LOCAL_2024, LOCAL_2023, LOCAL_2022, LOCAL_2020, CHICAGO_WIDE,
              CHICAGO_COMPACT)
}  # fmt: skip
SPEC_SHEETS = {
    ("local", "Now"), ("local", "01.24"), ("local", "02.24"), ("local", "6.23"),
    ("local", "01.22"), ("local", "Copy of 01.20"), ("chicago", "NOW"),
    ("chicago", "January 2024"), ("chicago", "February 2024"), ("chicago", "February 2023"),
}  # fmt: skip
FIRST_REVIEW = {
    "local": ("Now", "01.24", "02.24"),
    "chicago": ("NOW", "January 2024", "February 2024"),
}


@dataclass(frozen=True)
class Detection:
    profile: Profile | None
    period: tuple[int, int] | None  # (year, month) the sheet name points at
    spec_verified: bool
    reason: str


def workbook_kind(file_name: str, sheet_names: list[str]) -> str | None:
    lower = file_name.lower()
    if "local" in lower:
        return "local"
    if "chicago" in lower:
        return "chicago"
    local = sum(bool(re.fullmatch(r"(Copy of )?\d{1,2}\.\d{2}", n.strip())) for n in sheet_names)
    chicago = sum(bool(_month_year(n)) for n in sheet_names)
    if local > chicago:
        return "local"
    if chicago > local:
        return "chicago"
    return None


def _month_year(name: str) -> tuple[int, int] | None:
    match = re.fullmatch(r"([A-Za-z]+)\s+(\d{4})", name.strip())
    if not match or match.group(1).lower() not in MONTHS:
        return None
    return int(match.group(2)), MONTHS[match.group(1).lower()]


def detect(kind: str | None, sheet_name: str) -> Detection:
    name = sheet_name.strip()
    verified = (kind or "", name) in SPEC_SHEETS
    if kind == "local":
        if name.lower() == "now":
            return Detection(LOCAL_NOW, None, verified, "name:now")
        match = re.fullmatch(r"(?:Copy of\s+)?(\d{1,2})\.(\d{2})", name, re.IGNORECASE)
        if match:
            month, year = int(match.group(1)), 2000 + int(match.group(2))
            if not 1 <= month <= 12:
                return Detection(None, None, False, "name:bad_month")
            period = (year, month)
            if year >= 2024:
                return Detection(LOCAL_2024, period, verified, "name:month_2024")
            if year == 2023:
                return Detection(LOCAL_2023, period, verified, "name:month_2023")
            if year in (2021, 2022):
                return Detection(LOCAL_2022, period, verified, "name:month_2021_22")
            return Detection(LOCAL_2020, period, verified, "name:month_2020")
    if kind == "chicago":
        if name.upper() == "NOW":
            return Detection(CHICAGO_WIDE, None, verified, "name:now")
        month_year = _month_year(name)
        if month_year:
            if month_year <= (2023, 2):
                return Detection(CHICAGO_COMPACT, month_year, verified, "name:month_until_feb_2023")
            return Detection(CHICAGO_WIDE, month_year, verified, "name:month_after_feb_2023")
    return Detection(None, None, False, "no_profile")


def header_roles(
    profile: Profile, header_texts: dict[str, str]
) -> tuple[dict[str, str], list[str]]:
    """Letter→role map using named headers where present; reports mismatches."""
    roles = dict(profile.columns)
    issues: list[str] = []
    if not profile.headers:
        return roles, issues
    seen_by_role = {role: letter for letter, role in roles.items()}
    for letter, text in header_texts.items():
        role = profile.headers.get(normalize_header(text))
        if role is None:
            continue
        default = seen_by_role.get(role)
        if default and default != letter:
            issues.append(f"HEADER_MOVED:{role}:{default}->{letter}")
            roles.pop(default, None)
        roles[letter] = role
    return roles, issues


def normalize_header(text: str) -> str:
    return " ".join(text.split()).upper()
