"""Row-type detection and per-role field candidates for one worksheet."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from . import normalize as n
from .profiles import CHICAGO_HEADERS, Profile, header_roles, normalize_header
from .xlsx import Cell, Row, SheetData

ROW_TYPES = (
    "HEADER", "DATE_SEPARATOR", "SHIPMENT", "MULTI_PICKUP", "MULTI_DELIVERY", "LOCAL_TASK",
    "TRIP_SUMMARY", "NOTE", "EQUIPMENT_AVAILABILITY", "UNKNOWN",
)  # fmt: skip
ID_ROLES = {"reference", "internal_ref", "po_refs", "delivery_ref"}
LOCATION_ROLES = {"origin", "destination", "location_hint", "pu_city"}
DATE_ROLES = {"pickup_date", "delivery_date", "pu_date"}
WINDOW_ROLES = {
    "pickup_window", "delivery_window", "pu_time", "appointment_current",
    "appointment_original", "equipment_or_time",
}  # fmt: skip
LABEL_ROLES = {
    "broker", "person_label", "company_label", "receiver", "booked_by", "tracking", "extra",
    "on_time", "warehouse_location_hint",
}  # fmt: skip
SUMMARY_ANCHOR = re.compile(r"^\s*(rdy|out|delivered|trip\s*#?\s*\d+)\b", re.IGNORECASE)
SUM_FORMULA = re.compile(r"SUM\(\$?([A-Z]{1,3})\$?(\d+):\$?([A-Z]{1,3})\$?(\d+)\)", re.I)
MAINTENANCE = re.compile(r"\b(maint\w*|service|repair|tires?|pm|inspection|wash|shop)\b", re.I)
TRAILER_MOVE = re.compile(r"\b(trailer|drop|hook|swap|shuttle|yard|move|bobtail|empty)\b", re.I)
AVAILABILITY = re.compile(r"\b(avail\w*|open truck|truck open|free truck)\b", re.I)
WEEKDAY = re.compile(r"^\s*(mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?\b", re.IGNORECASE)


@dataclass
class RowResult:
    row: int
    row_type: str
    confidence: str
    evidence: list[str]
    fields: dict[str, Any]
    ids: list[str]
    stop_hint: str | None
    statuses: list[dict[str, str]]
    group_date: str | None
    hidden: bool
    cells: dict[str, Cell] = field(repr=False)
    sum_range: tuple[str, int, int] | None = None


@dataclass
class SheetResult:
    rows: list[RowResult]
    roles: dict[str, str]
    header_row: int | None
    header_texts: dict[str, str]
    profile_issues: list[str]


def cell_value(cell: Cell) -> object:
    return cell.number if cell.kind == "number" and cell.number is not None else cell.text


def parse_field(role: str, cell: Cell, date1904: bool, period: tuple[int, int] | None) -> Any:
    value = cell_value(cell)
    if role in ID_ROLES:
        return n.parse_identifiers(value, numeric=cell.kind == "number")
    if role in {"amount", "revenue", "expense"}:
        return n.parse_money(value, "expense" if role == "expense" else "revenue")
    if role in LOCATION_ROLES or role == "destination":
        return n.parse_location(value)
    if role in DATE_ROLES:
        if isinstance(value, float):
            parsed = n.parse_excel_date(value, date1904)
            if not cell.date_formatted:
                parsed["issues"].append("SERIAL_WITHOUT_DATE_FORMAT")
            return parsed
        text_date = n.parse_date_text(str(value))
        if text_date:
            return n.complete_date(text_date, period)
        return n.parse_window(value, date1904)
    if role in WINDOW_ROLES:
        if role == "equipment_or_time" and cell.kind == "number" and not cell.date_formatted:
            if cell.number is not None and cell.number >= 1:
                return n.parse_identifiers(value, numeric=True) | {"read_as": "EQUIPMENT_REF"}
        parsed = n.parse_window(value, date1904)
        hint = parsed.get("date_hint")
        if isinstance(hint, dict) and hint.get("month"):
            completed = n.complete_date(
                {"kind": "DATE", **hint, "issues": parsed["issues"]}, period
            )
            parsed["date"] = completed.get("date")
        return parsed
    if role in {"service_or_spots", "type_and_pallets"}:
        return n.parse_quantity(value)
    if role == "expected_pallets":
        return n.parse_quantity(value, "PALLETS")
    if role == "spots":
        return n.parse_quantity(value, "SPOTS")
    if role == "service_type":
        text = n.clean(value).upper()
        known = text if text in {"FTL", "LTL", "PARTIAL"} else None
        return {"raw": value, "value": known, "issues": [] if known else ["SERVICE_TYPE_UNKNOWN"]}
    if role == "weight":
        return n.parse_weight(value)
    if role == "assignment":
        text = n.clean(value)
        result: dict[str, Any] = {"raw": value, "statuses": n.parse_status(text), "issues": []}
        if re.search(r"\d", text):
            result["cost"] = n.parse_money(text, "expense")
        return result
    return {"raw": value, "issues": []}


def find_header(rows: list[Row]) -> tuple[int | None, dict[str, str]]:
    for row in rows[:10]:
        texts = {c.letter: c.text for c in row.cells if c.kind == "text" and c.text.strip()}
        hits = sum(normalize_header(t) in CHICAGO_HEADERS for t in texts.values())
        if hits >= 3:
            return row.number, texts
    return None, {}


def classify_sheet(
    sheet: SheetData,
    profile: Profile | None,
    workbook_kind: str | None,
    period: tuple[int, int] | None,
    date1904: bool,
) -> SheetResult:
    header_row, header_texts = find_header(sheet.rows)
    roles: dict[str, str] = dict(profile.columns) if profile else {}
    profile_issues: list[str] = []
    if profile and profile.header_row:
        if header_row is None:
            profile_issues.append("HEADER_ROW_NOT_FOUND")
        else:
            roles, profile_issues = header_roles(profile, header_texts)
    results: list[RowResult] = []
    group_date: str | None = None
    for row in sheet.rows:
        cells = row.by_letter()
        if not cells:
            continue
        if row.number == header_row:
            results.append(_result(row, cells, "HEADER", "HIGH", ["header_vocabulary"]))
            continue
        result = classify_row(row, cells, roles, workbook_kind, period, date1904)
        if result.row_type == "DATE_SEPARATOR":
            group_date = result.fields.get("separator_date")
        else:
            result.group_date = group_date
        results.append(result)
    return SheetResult(results, roles, header_row, header_texts, profile_issues)


def _result(row: Row, cells: dict[str, Cell], kind: str, confidence: str, evidence: list[str]
            ) -> RowResult:  # fmt: skip
    return RowResult(row.number, kind, confidence, evidence, {}, [], None, [], None,
                     row.hidden, cells)  # fmt: skip


def classify_row(
    row: Row,
    cells: dict[str, Cell],
    roles: dict[str, str],
    workbook_kind: str | None,
    period: tuple[int, int] | None,
    date1904: bool,
) -> RowResult:
    fields: dict[str, Any] = {}
    for letter, cell in cells.items():
        role = roles.get(letter)
        if role:
            fields[role] = parse_field(role, cell, date1904, period)
    joined = " ".join(c.text for c in cells.values() if c.kind == "text")
    evidence: list[str] = []

    ids: list[str] = []
    stop_hint: str | None = None
    trip_ref: str | None = None
    for role in ("internal_ref", "reference"):
        parsed = fields.get(role)
        if not parsed:
            continue
        for token in parsed["tokens"]:
            if token["kind"] == "SIX_DIGIT_CANDIDATE" and token["value"] not in ids:
                ids.append(token["value"])
            elif token["kind"] == "STOP_PREFIX" and stop_hint is None:
                stop_hint = token["value"]
            elif token["kind"] == "TRIP_REF":
                trip_ref = token["value"]
    if not roles:
        for cell in cells.values():
            parsed = n.parse_identifiers(cell_value(cell), numeric=cell.kind == "number")
            ids += [t["value"] for t in parsed["tokens"] if t["kind"] == "SIX_DIGIT_CANDIDATE"]
    trip_match = n._TRIP.search(joined)
    if trip_ref is None and trip_match:
        trip_ref = trip_match.group(1)
    if stop_hint is None:
        stop_match = n._STOP_PREFIX.search(cells["A"].text if "A" in cells else "")
        if stop_match:
            stop_hint = f"{stop_match.group(1).upper()}{int(stop_match.group(2))}"

    statuses: list[dict[str, str]] = []
    for cell in cells.values():
        if cell.kind == "text" and len(cell.text) <= 60:
            for status in n.parse_status(cell.text):
                if status not in statuses:
                    statuses.append(status)

    sum_range: tuple[str, int, int] | None = None
    for cell in cells.values():
        if cell.formula:
            match = SUM_FORMULA.search(cell.formula)
            if match and match.group(1).upper() == match.group(3).upper():
                sum_range = (match.group(1).upper(), int(match.group(2)), int(match.group(4)))
                evidence.append("sum_formula")
                break

    has_route = any(
        role in fields
        for role in ("origin", "destination", "dest_city", "dest_state", "pu_city", "broker")
    )
    texts = [c for c in cells.values() if c.kind == "text"]
    anchored = any(SUMMARY_ANCHOR.match(c.text) for c in texts)

    def done(kind: str, confidence: str) -> RowResult:
        if trip_ref:
            fields["trip_ref"] = trip_ref
        return RowResult(row.number, kind, confidence, evidence, fields, ids, stop_hint,
                         statuses, None, row.hidden, cells, sum_range)  # fmt: skip

    # Date separators: a short row holding only a date-like value.
    if len(cells) <= 2 and not ids and trip_ref is None:
        for cell in cells.values():
            separator = _separator_date(cell, date1904, period)
            if separator:
                fields["separator_date"] = separator
                evidence.append("date_only_row")
                return done("DATE_SEPARATOR", "HIGH" if cell.date_formatted else "MEDIUM")

    if sum_range or (trip_ref and not ids) or (anchored and not ids):
        if trip_ref:
            evidence.append("trip_ref")
        if anchored:
            evidence.append("status_anchor")
        strong = sum(bool(x) for x in (sum_range, trip_ref, anchored))
        return done("TRIP_SUMMARY", "HIGH" if strong >= 2 else "MEDIUM")

    if stop_hint and (ids or has_route):
        evidence.append(f"stop_prefix:{stop_hint[:2]}")
        kind = "MULTI_PICKUP" if stop_hint.startswith("PU") else "MULTI_DELIVERY"
        return done(kind, "HIGH" if ids else "MEDIUM")

    if ids and has_route:
        evidence.append("six_digit_ref+route")
        return done("SHIPMENT", "HIGH")
    if ids:
        evidence.append("six_digit_ref_only")
        return done("SHIPMENT", "LOW")
    other_refs = any(
        t["kind"] == "OTHER_REF"
        for role in ("reference", "internal_ref")
        for t in (fields.get(role) or {"tokens": []})["tokens"]
    )
    if other_refs and has_route:
        evidence.append("other_ref+route")
        return done("SHIPMENT", "MEDIUM")

    if AVAILABILITY.search(joined):
        evidence.append("availability_keyword")
        return done("EQUIPMENT_AVAILABILITY", "LOW")
    if workbook_kind == "local":
        if MAINTENANCE.search(joined):
            fields["task_type"] = "MAINTENANCE"
            evidence.append("maintenance_keyword")
            return done("LOCAL_TASK", "MEDIUM")
        if TRAILER_MOVE.search(joined):
            fields["task_type"] = "TRAILER_MOVE"
            evidence.append("trailer_keyword")
            return done("LOCAL_TASK", "MEDIUM")
        if has_route or "assignment" in fields:
            fields["task_type"] = "OTHER"
            evidence.append("route_without_ref")
            return done("LOCAL_TASK", "LOW")
    if len(texts) == len(cells) and len(cells) <= 2:
        evidence.append("text_only_short_row")
        return done("NOTE", "MEDIUM")
    return done("UNKNOWN", "NONE")


def _separator_date(cell: Cell, date1904: bool, period: tuple[int, int] | None) -> str | None:
    if cell.kind == "number" and cell.number is not None:
        if cell.date_formatted or 40_000 <= cell.number <= 50_000:
            parsed = n.parse_excel_date(cell.number, date1904)
            date_value = parsed.get("date")
            return str(date_value) if date_value else None
        return None
    text = cell.text.strip()
    if len(text) > 30:
        return None
    parsed_text = n.parse_date_text(text)
    if parsed_text and parsed_text.get("kind") == "DATE":
        if not (WEEKDAY.match(text) or re.fullmatch(r"[\d/.\s-]+", text)):
            return None
        completed = n.complete_date(parsed_text, period)
        date_value = completed.get("date")
        return str(date_value) if date_value else None
    return None
