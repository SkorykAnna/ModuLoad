"""Typed candidate parsers. Raw input is always kept; nothing is silently coerced.

Each parser returns a JSON-ready dict with ``raw``, a candidate value, a certainty
(HIGH / MEDIUM / LOW / NONE) and a list of issue codes for the dry-run report.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

Parsed = dict[str, Any]

STATES: dict[str, str] = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii",
    "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
}  # fmt: skip
STATE_BY_NAME = {name.upper(): code for code, name in STATES.items()}

# Candidate aliases only: every use is reported for review, never auto-confirmed.
LOCATION_ALIASES: dict[str, tuple[str, str]] = {
    "LMBRD": ("Lombard", "IL"),
    "LOMBARD": ("Lombard", "IL"),
    "EGV": ("Elk Grove Village", "IL"),
}

PLAUSIBLE_YEARS = range(2019, 2028)
MAX_PALLETS_OR_SPOTS = 60
MAX_WEIGHT_LB = 50_000


def _result(raw: object, **values: Any) -> Parsed:
    issues: list[str] = values.pop("issues", [])
    return {"raw": raw, **values, "issues": issues}


def clean(value: object) -> str:
    return " ".join(str(value).split()) if value is not None else ""


# --- identifiers -----------------------------------------------------------------

_STOP_PREFIX = re.compile(r"\b(PU|DEL)\s*-?\s*#?\s*(\d{1,2})\b", re.IGNORECASE)
_TRIP = re.compile(r"\btrip\s*#?\s*(\d{3,8})\b", re.IGNORECASE)
_SIX = re.compile(r"(?<![\d.])(\d{6})(?:\.0+)?(?![\d])")
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-]{3,}")


def integral_text(value: float | str) -> tuple[str | None, list[str]]:
    """Exact integer text for an Excel number, or None when it is not integral."""
    issues: list[str] = []
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation:
        return None, issues
    if number != number.to_integral_value():
        return None, issues
    digits = str(abs(int(number)))
    if len(digits) > 15:
        issues.append("ID_PRECISION_MAY_BE_LOST")
    if "E" in str(value).upper():
        issues.append("ID_SCIENTIFIC_NOTATION")
    return str(int(number)), issues


def parse_identifiers(value: object, *, numeric: bool = False) -> Parsed:
    text = clean(value)
    issues: list[str] = []
    if numeric or re.fullmatch(r"-?\d+(\.\d+)?([eE][+-]?\d+)?", text):
        integral, integral_issues = integral_text(text)
        issues += integral_issues
        if integral is None:
            return _result(value, tokens=[], issues=["ID_NOT_INTEGRAL"])
        kind = "SIX_DIGIT_CANDIDATE" if len(integral) == 6 else "NUMERIC_REF"
        return _result(value, tokens=[{"kind": kind, "value": integral}], issues=issues)
    tokens: list[dict[str, str]] = []
    stops = [f"{m.group(1).upper()}{int(m.group(2))}" for m in _STOP_PREFIX.finditer(text)]
    for stop in stops:
        tokens.append({"kind": "STOP_PREFIX", "value": stop})
    for match in _TRIP.finditer(text):
        tokens.append({"kind": "TRIP_REF", "value": match.group(1)})
    without = _TRIP.sub(" ", _STOP_PREFIX.sub(" ", text))
    for match in _SIX.finditer(without):
        tokens.append({"kind": "SIX_DIGIT_CANDIDATE", "value": match.group(1)})
    remainder = _SIX.sub(" ", without)
    for match in _TOKEN.finditer(remainder):
        token = match.group(0)
        if any(char.isdigit() for char in token):
            tokens.append({"kind": "OTHER_REF", "value": token})
    if len(stops) > 1:
        issues.append("MULTIPLE_STOP_PREFIXES")
    if "/" in text:
        issues.append("SLASH_IN_REFERENCE_KEPT_RAW")
    return _result(value, tokens=tokens, issues=issues)


# --- dates and times -------------------------------------------------------------


def excel_serial(value: float, date1904: bool = False) -> datetime | None:
    if value < 0 or value >= 2_958_466:
        return None
    if date1904:
        base = datetime(1904, 1, 1)
    elif value < 60:
        base = datetime(1899, 12, 31)
    elif int(value) == 60:
        return None  # Excel's fictitious 1900-02-29.
    else:
        base = datetime(1899, 12, 30)
    seconds = round(value * 86_400)
    return base + timedelta(seconds=seconds)


def parse_excel_date(value: float, date1904: bool = False) -> Parsed:
    issues: list[str] = []
    if 0 <= value < 1:
        moment = excel_serial(value, date1904)
        assert moment is not None
        return _result(value, kind="TIME", time=moment.strftime("%H:%M"), issues=issues)
    moment = excel_serial(value, date1904)
    if moment is None:
        return _result(value, kind="INVALID", issues=["EXCEL_SERIAL_INVALID"])
    if moment.year not in PLAUSIBLE_YEARS:
        issues.append("DATE_OUT_OF_EXPECTED_RANGE")
    has_time = moment.time() != datetime.min.time()
    return _result(
        value,
        kind="DATETIME" if has_time else "DATE",
        date=moment.date().isoformat(),
        time=moment.strftime("%H:%M") if has_time else None,
        issues=issues,
    )


_DATE_TEXT = re.compile(r"(?<![\d.])(\d{1,2})[/.](\d{1,2})(?:[/.](\d{2,4}))?(?![\d])")
_WEEKDAY = re.compile(r"\b(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*\b", re.IGNORECASE)


def parse_date_text(text: str) -> Parsed | None:
    """US month/day text. Returns None when no date-like token exists."""
    match = _DATE_TEXT.search(text)
    if not match:
        return None
    first, second = int(match.group(1)), int(match.group(2))
    year_text = match.group(3)
    issues: list[str] = []
    month, day = first, second
    if first > 12 and second <= 12:
        month, day = second, first
        issues.append("DAY_FIRST_SUSPECTED")
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return _result(text, kind="INVALID", issues=["DATE_TEXT_INVALID"])
    year: int | None = None
    if year_text:
        year = int(year_text) + (2000 if len(year_text) == 2 else 0)
        if year not in PLAUSIBLE_YEARS:
            issues.append("DATE_OUT_OF_EXPECTED_RANGE")
    else:
        issues.append("YEAR_MISSING")
    return _result(text, kind="DATE", year=year, month=month, day=day, issues=issues)


def infer_year(month: int, sheet_period: tuple[int, int] | None) -> tuple[int | None, str | None]:
    if sheet_period is None:
        return None, None
    year, sheet_month = sheet_period
    if sheet_month == 1 and month >= 11:
        return year - 1, "YEAR_INFERRED_ACROSS_BOUNDARY"
    if sheet_month == 12 and month <= 2:
        return year + 1, "YEAR_INFERRED_ACROSS_BOUNDARY"
    return year, "YEAR_INFERRED_FROM_SHEET"


def complete_date(parsed: Parsed, sheet_period: tuple[int, int] | None) -> Parsed:
    """Adds an ISO date when year is known or inferable; records inferred provenance."""
    if parsed.get("kind") != "DATE" or parsed.get("month") is None:
        return parsed
    year = parsed.get("year")
    if year is None:
        year, code = infer_year(int(parsed["month"]), sheet_period)
        if code:
            parsed["issues"].append(code)
    if year is not None:
        try:
            parsed["date"] = date(int(year), int(parsed["month"]), int(parsed["day"])).isoformat()
        except ValueError:
            parsed["issues"].append("DATE_TEXT_INVALID")
    return parsed


_TIME = r"(\d{1,2})(?:\s*[:;.]\s*(\d{2}))?\s*(am|pm|a|p)?\b"
_RANGE = re.compile(_TIME + r"\s*(?:-|–|to)\s*" + _TIME, re.IGNORECASE)
_SINGLE = re.compile(_TIME, re.IGNORECASE)
_MILITARY = re.compile(r"(?<!\d)([01]\d|2[0-3])([0-5]\d)(?!\d)")


def _to_hm(hour: int, minute: int, meridiem: str | None) -> str | None:
    if meridiem:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if meridiem.lower().startswith("p") else 0)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"


def parse_window(value: object, date1904: bool = False) -> Parsed:
    """Pickup/delivery time window from a cell. Day/time parts are kept separate."""
    if isinstance(value, float | int) and not isinstance(value, bool):
        return parse_excel_date(float(value), date1904)
    text = clean(value)
    lower = text.lower()
    issues: list[str] = []
    if not text:
        return _result(value, kind="EMPTY")
    if "fcfs" in lower:
        return _result(value, kind="FCFS", certainty="HIGH")
    if "24/7" in lower or "24 / 7" in lower:
        return _result(value, kind="OPEN_24_7", certainty="HIGH")
    date_part = parse_date_text(text)
    rest = _DATE_TEXT.sub(" ", text) if date_part else text
    if ";" in rest:
        issues.append("SEMICOLON_TIME_SEPARATOR")
    if date_part:
        issues += [i for i in date_part["issues"] if i != "YEAR_MISSING"]
    hint = (
        {
            "year": date_part.get("year"),
            "month": date_part.get("month"),
            "day": date_part.get("day"),
        }
        if date_part and date_part.get("kind") == "DATE"
        else None
    )
    range_match = _RANGE.search(rest)
    if range_match:
        h1, m1, ap1, h2, m2, ap2 = range_match.groups()
        start_meridiem, end_meridiem = ap1 or None, ap2 or None
        certainty = "HIGH" if (m1 or ap1) and (m2 or ap2) else "MEDIUM"
        if not (ap1 or ap2 or m1 or m2):
            issues.append("RANGE_MAY_NOT_BE_TIME")
            certainty = "LOW"
        if start_meridiem is None and end_meridiem and int(h1) <= int(h2):
            start_meridiem = end_meridiem
        start = _to_hm(int(h1), int(m1 or 0), start_meridiem)
        end = _to_hm(int(h2), int(m2 or 0), end_meridiem)
        if start and end and end < start and not (ap1 or ap2):
            end_pm = _to_hm(int(h2), int(m2 or 0), "pm") if int(h2) <= 12 else None
            if end_pm and end_pm > start:
                end = end_pm
                issues.append("MERIDIEM_INFERRED")
            else:
                issues.append("OVERNIGHT_OR_INVALID_RANGE")
        if start is None or end is None:
            return _result(value, kind="UNPARSED", date_hint=hint, issues=["TIME_INVALID"])
        return _result(
            value, kind="RANGE", start=start, end=end, date_hint=hint,
            certainty=certainty, issues=issues,
        )  # fmt: skip
    kind = "EXACT"
    if re.search(r"\b(by|before|till|til|until|no later than)\b", lower):
        kind = "BY"
    elif re.search(r"\b(after|from)\b", lower):
        kind = "AFTER"
    military = _MILITARY.search(rest) if not re.search(r"[:;.]", rest) else None
    single = _SINGLE.search(rest)
    if military and (single is None or len(single.group(1)) < 2 or not single.group(3)):
        time = f"{military.group(1)}:{military.group(2)}"
        issues.append("MILITARY_TIME_ASSUMED")
        return _result(
            value, kind=kind, time=time, date_hint=hint, certainty="MEDIUM", issues=issues
        )
    if single:
        hour, minute, meridiem = single.groups()
        single_time = _to_hm(int(hour), int(minute or 0), meridiem)
        if single_time is None:
            return _result(value, kind="UNPARSED", date_hint=hint, issues=["TIME_INVALID"])
        certainty = "HIGH" if (minute or meridiem) else "MEDIUM"
        if not (minute or meridiem):
            issues.append("BARE_HOUR")
        return _result(
            value,
            kind=kind,
            time=single_time,
            date_hint=hint,
            certainty=certainty,
            issues=issues,
        )
    if hint:
        return _result(value, kind="DATE_ONLY", date_hint=hint, certainty="MEDIUM", issues=issues)
    return _result(value, kind="UNPARSED", certainty="NONE", issues=issues + ["WINDOW_UNPARSED"])


# --- quantities, weight, money ---------------------------------------------------

_SERVICE = re.compile(r"\b(FTL|LTL|partial|ptl)\b\s*/?", re.IGNORECASE)


def parse_quantity(value: object, unit_hint: str = "UNKNOWN") -> Parsed:
    """Pallets/spots/length candidates. Never sums or converts between units."""
    issues: list[str] = []
    if isinstance(value, float | int) and not isinstance(value, bool):
        number = float(value)
        if number > MAX_PALLETS_OR_SPOTS:
            code = (
                "EXCEL_DATE_COERCION_SUSPECTED"
                if 30_000 <= number <= 60_000
                else "QUANTITY_OUTLIER"
            )
            return _result(value, kind="QUARANTINED", unit=unit_hint, issues=[code])
        if number != int(number) or number < 0:
            return _result(value, kind="QUARANTINED", unit=unit_hint, issues=["QUANTITY_INVALID"])
        return _result(value, kind="EXACT", value=int(number), unit=unit_hint, certainty="HIGH")
    text = clean(value)
    lower = text.lower()
    if not text:
        return _result(value, kind="EMPTY", unit=unit_hint)
    service = None
    service_match = _SERVICE.search(text)
    if service_match:
        service = service_match.group(1).upper().replace("PTL", "PARTIAL")
        text = _SERVICE.sub(" ", text, count=1).strip()
    unit = unit_hint
    if re.search(r"\bspots?\b|\bsp\b", lower):
        unit = "SPOTS"
    elif re.search(r"\b(pallets?|plts?|pll?s?|skids?)\b", lower):
        unit = "PALLETS"
    flags: list[str] = []
    if "stack" in lower:
        flags.append("STACKED")
    if "on the way" in lower:
        flags.append("ON_THE_WAY")
    certainty = "HIGH"
    if "?" in text:
        certainty = "LOW"
        issues.append("UNCERTAIN_MARK")
    approx = re.search(r"\+\s*/?\s*-|~|approx|about|around", lower) is not None
    feet = re.search(r"(\d+(?:\.\d+)?)\s*(?:ft|feet|')", text, re.IGNORECASE)
    if feet:
        return _result(
            value, kind="LENGTH", value=float(feet.group(1)), unit="FEET",
            service=service, flags=flags, certainty="MEDIUM",
            issues=issues + ["LENGTH_NOT_COUNT"],
        )  # fmt: skip
    slash = re.search(r"(\d+)\s*/\s*(\d+)", text)
    if slash:
        return _result(
            value, kind="AMBIGUOUS", unit=unit, service=service, flags=flags,
            certainty="NONE", issues=issues + ["SLASH_NOTATION_UNCONFIRMED"],
        )  # fmt: skip
    span = re.search(r"(\d+)\s*(?:-|–|to)\s*(\d+)", text)
    if span:
        low, high = int(span.group(1)), int(span.group(2))
        if low > high:
            issues.append("RANGE_REVERSED")
        return _result(
            value, kind="RANGE", low=min(low, high), high=max(low, high), unit=unit,
            service=service, flags=flags, certainty="MEDIUM", issues=issues,
        )  # fmt: skip
    numbers = re.findall(r"\d+", text)
    if len(numbers) == 1:
        count = int(numbers[0])
        if count > MAX_PALLETS_OR_SPOTS:
            issues.append("QUANTITY_OUTLIER")
            return _result(value, kind="QUARANTINED", unit=unit, service=service, issues=issues)
        if flags and "ON_THE_WAY" in flags:
            certainty = "LOW"
        return _result(
            value, kind="APPROX" if approx else "EXACT", value=count, unit=unit,
            service=service, flags=flags, certainty=certainty if not approx else "MEDIUM",
            issues=issues,
        )  # fmt: skip
    if len(numbers) > 1:
        issues.append("MULTIPLE_NUMBERS")
        return _result(
            value, kind="AMBIGUOUS", unit=unit, service=service, flags=flags,
            certainty="NONE", issues=issues,
        )  # fmt: skip
    return _result(
        value, kind="NONE" if service else "UNPARSED", unit=unit, service=service,
        flags=flags, certainty="NONE", issues=issues if service else issues + ["QUANTITY_UNPARSED"],
    )  # fmt: skip


def parse_weight(value: object) -> Parsed:
    issues = ["UNIT_LB_ASSUMED"]
    if isinstance(value, float | int) and not isinstance(value, bool):
        amount = Decimal(str(value))
    else:
        text = clean(value).lower().replace(",", "")
        if not text:
            return _result(value, kind="EMPTY", issues=[])
        match = re.search(r"(\d+(?:\.\d+)?)\s*(k)?\b", text)
        if not match:
            return _result(value, kind="UNPARSED", issues=["WEIGHT_UNPARSED"])
        amount = Decimal(match.group(1)) * (1000 if match.group(2) else 1)
        if "kg" in text:
            issues = ["UNIT_KG_STATED_NOT_CONVERTED"]
        elif "lb" in text:
            issues = []
    if amount <= 0:
        return _result(value, kind="QUARANTINED", issues=["WEIGHT_NOT_POSITIVE"])
    if amount > MAX_WEIGHT_LB:
        issues.append("WEIGHT_OUTLIER")
        return _result(value, kind="QUARANTINED", issues=issues)
    if amount < 10:
        issues.append("WEIGHT_SUSPICIOUSLY_SMALL")
    return _result(value, kind="EXACT", value=format(amount.normalize(), "f"), issues=issues)


def parse_money(value: object, role: str) -> Parsed:
    """Revenue/expense candidate. Currency and charge scope stay unconfirmed."""
    issues = ["CURRENCY_ASSUMED_USD", "SCOPE_UNCONFIRMED"]
    label = None
    if isinstance(value, float | int) and not isinstance(value, bool):
        amount = Decimal(str(value))
    else:
        text = clean(value)
        if not text:
            return _result(value, kind="EMPTY", issues=[])
        match = re.search(r"(-?)\s*\$?\s*(\d[\d,]*(?:\.\d{1,2})?)", text)
        if not match:
            return _result(value, kind="UNPARSED", issues=["MONEY_UNPARSED"])
        amount = Decimal(match.group(2).replace(",", "")) * (-1 if match.group(1) else 1)
        leftover = (text[: match.start()] + text[match.end() :]).strip(" $:-")
        if leftover:
            label = leftover
            issues.append("MONEY_HAS_LABEL")
    if amount < 0 and role == "revenue":
        issues.append("NEGATIVE_REVENUE")
    return _result(value, kind="AMOUNT", amount=str(amount), role=role, label=label, issues=issues)


# --- statuses --------------------------------------------------------------------

_STATUS_RULES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"\bcancel+ed\b.*\bby\s+(br|broker)\b|\bcancel+ed\s+by\s+br", re.I),
     "lifecycle", "CANCELLED_BY_BROKER"),
    (re.compile(r"\bcancel+(ed)?\b|\bcxl+d?\b", re.I), "lifecycle", "CANCELLED"),
    (re.compile(r"\bdelivered\b", re.I), "lifecycle", "DELIVERED"),
    (re.compile(r"\bno\s+pod\b", re.I), "documents", "POD_MISSING"),
    (re.compile(r"\bpod\s+(rcvd|received|ok)\b", re.I), "documents", "POD_RECEIVED"),
    (re.compile(r"^\s*rdy\b|\bready\b", re.I), "dispatch", "READY"),
    (re.compile(r"^\s*out\b", re.I), "dispatch", "OUT"),
    (re.compile(r"\bset\s+\w+", re.I), "dispatch", "SET_WITH"),
    (re.compile(r"\blate\b", re.I), "timeliness", "LATE"),
    (re.compile(r"\beta\b", re.I), "timeliness", "ETA_NOTE"),
]  # fmt: skip


def parse_status(value: object) -> list[dict[str, str]]:
    text = clean(value)
    found: list[dict[str, str]] = []
    dimensions: set[str] = set()
    for pattern, dimension, status in _STATUS_RULES:
        if dimension in dimensions and dimension == "lifecycle":
            continue
        if pattern.search(text):
            found.append({"dimension": dimension, "value": status})
            dimensions.add(dimension)
    return found


# --- locations -------------------------------------------------------------------

_CITY_STATE = re.compile(r"^(.*?)[,\s]+([A-Za-z]{2})\.?(?:\s+(\d{5})(?:-\d{4})?)?$")


def parse_location(value: object, state_value: object = None) -> Parsed:
    text = clean(value)
    state_text = clean(state_value).upper().strip(".")
    issues: list[str] = []
    if not text and not state_text:
        return _result(value, precision="EMPTY")
    alias = LOCATION_ALIASES.get(re.sub(r"[^A-Za-z]", "", text).upper())
    if alias and len(text) <= 12:
        return _result(
            value, city=alias[0], state=alias[1], precision="ALIAS",
            issues=["ALIAS_NEEDS_REVIEW"],
        )  # fmt: skip
    if state_text:
        state = state_text if state_text in STATES else STATE_BY_NAME.get(state_text)
        if state is None:
            return _result(value, city=text or None, precision="UNPARSED",
                           issues=["STATE_UNKNOWN"])  # fmt: skip
        return _result(
            value, city=text or None, state=state,
            precision="CITY_STATE" if text else "STATE_ONLY",
            issues=[] if text else ["CITY_MISSING"],
        )  # fmt: skip
    upper = text.upper().strip(" .")
    if upper in STATES or upper in STATE_BY_NAME:
        return _result(
            value, state=upper if upper in STATES else STATE_BY_NAME[upper],
            precision="STATE_ONLY", issues=["CITY_MISSING"],
        )  # fmt: skip
    match = _CITY_STATE.match(text)
    if match and match.group(2).upper() in STATES and match.group(1).strip(" ,"):
        city = match.group(1).strip(" ,")
        postal = match.group(3)
        return _result(
            value, city=city, state=match.group(2).upper(), postal_code=postal,
            precision="CITY_STATE", issues=issues,
        )  # fmt: skip
    for name, code in STATE_BY_NAME.items():
        if upper.endswith(" " + name) or upper.endswith("," + name):
            city = text[: len(text) - len(name)].strip(" ,")
            return _result(value, city=city, state=code, precision="CITY_STATE", issues=issues)
    return _result(value, city=text, precision="CITY_ONLY", issues=["STATE_MISSING"])
