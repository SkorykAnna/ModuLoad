"""Rate confirmation PDF → reviewable shipment draft (ADR 0013).

Rule-based and local: no external service, nothing is stored. Text PDFs only (no OCR).
Every value carries the source line so the dispatcher can check it before saving.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from typing import Any

from app.importer.normalize import parse_date_text, parse_window

MAX_BYTES = 4 * 1024 * 1024  # Vercel request bodies are limited to 4.5 MB
MAX_PAGES = 15
MAX_CHARS = 200_000


class RateconRejected(ValueError):
    pass


def extract_text(data: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    if len(data) > MAX_BYTES:
        raise RateconRejected("The PDF is larger than 4 MB.")
    if not data.startswith(b"%PDF-"):
        raise RateconRejected("This file is not a PDF.")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise RateconRejected("The PDF is password-protected.")
        if len(reader.pages) > MAX_PAGES:
            raise RateconRejected(f"The PDF has more than {MAX_PAGES} pages.")
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    except (PdfReadError, ValueError, KeyError, TypeError) as error:
        if isinstance(error, RateconRejected):
            raise
        raise RateconRejected("The PDF could not be read.") from None
    text = text[:MAX_CHARS]
    if len(re.sub(r"\s", "", text)) < 40:
        raise RateconRejected(
            "No text found: this looks like a scanned PDF. Scans (OCR) are not supported yet."
        )
    return text


# --- field rules -------------------------------------------------------------------

STATE_CODES = (
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH "
    "NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY"
).split()
CITY_STATE_ZIP = re.compile(
    r"(?P<city>[A-Za-z][A-Za-z .'\-]{1,40}?)\s*,\s*(?P<state>" + "|".join(STATE_CODES) + r")"
    r"\.?\s+(?P<zip>\d{5}(?:-\d{4})?)\b"
)
STREET = re.compile(r"^\s*(?P<street>\d{1,6}[A-Za-z]?\s+[A-Za-z0-9 .#'\-]{2,60}?)\s*,?\s*$")
STREET_INLINE = re.compile(r"(?P<street>\d{1,6}[A-Za-z]?\s+[A-Za-z0-9 .#'\-]{2,60}?)\s*,\s*$")
SUITE = re.compile(r"\b(suite|ste|unit|dock|door|bldg|building)\b\.?\s*#?\s*\w+", re.I)

PICKUP_HEADER = re.compile(
    r"^\s*(?:stop\s*\d+\s*[-:–]?\s*)?(pick\s*-?\s*up|pickup|shipper|origin|pu\s*#?\s*\d*|"
    r"load(?:ing)?\s+(?:at|location))\b",
    re.I,
)
DELIVERY_HEADER = re.compile(
    r"^\s*(?:stop\s*\d+\s*[-:–]?\s*)?(deliver(?:y)?|consignee|receiver|destination|"
    r"drop(?:\s*off)?|del\s*#?\s*\d*|unload(?:ing)?\s+(?:at|location))\b",
    re.I,
)
END_OF_STOPS = re.compile(
    r"^\s*(rate|carrier pay|total|payment|charges|terms|special instructions|"
    r"commodity|equipment)\b",
    re.I,
)

LABELLED: dict[str, re.Pattern[str]] = {
    "load_number": re.compile(
        r"\b(?:load|order|shipment|confirmation|conf|trip|pro|tender)\s*(?:#|no\.?|number|id)"
        r"\s*[:#]?\s*([A-Z0-9][A-Z0-9\-]{2,24})",
        re.I,
    ),
    "po": re.compile(
        r"\b(?:po|p\.o\.|purchase order)\s*(?:#|no\.?|number)?\s*[:#]?\s*"
        r"([A-Z0-9][A-Z0-9\-]{2,24})",
        re.I,
    ),  # fmt: skip
    "bol": re.compile(
        r"\b(?:bol|b/l|bill of lading)\s*(?:#|no\.?|number)?\s*[:#]?\s*"
        r"([A-Z0-9][A-Z0-9\-]{2,24})",
        re.I,
    ),  # fmt: skip
    "pickup_number": re.compile(
        r"\b(?:pu|pick\s*up|pickup)\s*(?:#|no\.?|number)\s*[:#]?\s*"
        r"([A-Z0-9][A-Z0-9\-]{2,24})",
        re.I,
    ),  # fmt: skip
    "delivery_number": re.compile(
        r"\b(?:del|delivery|appt|appointment)\s*(?:#|no\.?|number)"
        r"\s*[:#]?\s*([A-Z0-9][A-Z0-9\-]{2,24})",
        re.I,
    ),  # fmt: skip
}
MONEY = r"\$\s*(\d{1,3}(?:,\d{3})*(?:\.\d{2})?|\d+(?:\.\d{2})?)"
TOTAL = re.compile(
    r"\b(total\s+(?:carrier\s+)?(?:pay|rate|amount|charges?|cost)|total|carrier\s+pay|"
    r"agreed\s+rate|flat\s+rate|all[- ]in(?:\s+rate)?)\b[^$\n]{0,30}" + MONEY,
    re.I,
)
LINEHAUL = re.compile(r"\b(line\s*haul|linehaul|base\s+rate|freight\s+charge)\b[^$\n]{0,30}"
                      + MONEY, re.I)  # fmt: skip
ACCESSORIAL = re.compile(
    r"\b(fuel(?:\s+surcharge)?|fsc|detention|lumper|stop[- ]?off|extra\s+stop|layover|"
    r"tonu|driver\s+assist|liftgate|pallet\s+jack|tarp)\b[^$\n]{0,30}" + MONEY,
    re.I,
)
WEIGHT = re.compile(r"(\d{1,3}(?:,\d{3})+|\d{2,6})\s*(lbs?|pounds|#)(?![a-z])", re.I)
WEIGHT_LABEL = re.compile(r"\bweight\b\s*[:\-]?\s*(\d{1,3}(?:,\d{3})+|\d{2,6})", re.I)
HANDLING = re.compile(
    r"\b(\d{1,3})\s*(pallets?|plts?|skids?|pcs|pieces|cartons?|ctns?|crates?|totes?)\b", re.I
)
DIMS = re.compile(
    r"\b(\d{1,3}(?:\.\d+)?)\s*(?:\"|in)?\s*[xX×]\s*(\d{1,3}(?:\.\d+)?)\s*(?:\"|in)?\s*[xX×]\s*"
    r"(\d{1,3}(?:\.\d+)?)\s*(\"|in|inches|ft|')?"
)
EQUIPMENT: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\breefer|refrigerated\b", re.I), "REEFER"),
    (re.compile(r"\bflat\s*bed\b", re.I), "FLATBED"),
    (re.compile(r"\bsprinter\b", re.I), "SPRINTER"),
    (re.compile(r"\bcargo\s+van\b", re.I), "CARGO_VAN"),
    (re.compile(r"\b(box\s*truck|straight\s*truck|26\s*'|26\s*ft)\b", re.I), "STRAIGHT_TRUCK"),
    (re.compile(r"\b(53|52|48)\s*('|ft|foot)?\s*(dry\s*)?van\b|\bdry\s*van\b", re.I), "TRACTOR"),
]
COMMODITY = re.compile(r"\b(?:commodity|description|product)\s*[:\-]\s*(.{3,80})", re.I)
HAZMAT = re.compile(r"\bhazmat|hazardous|UN\s?\d{4}\b", re.I)
TIME_HINT = re.compile(
    r"\b(fcfs|appt|appointment|by\s+\d|before\s+\d|\d{1,2}[:;]\d{2}|\d{1,2}\s*(am|pm))", re.I
)


@dataclass
class Stop:
    stop_type: str
    header: str
    lines: list[str] = field(default_factory=list)

    def parse(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "stop_type": self.stop_type,
            "company": None,
            "address_line": None,
            "address_line2": None,
            "city": None,
            "state": None,
            "postal_code": None,
            "date": None,
            "appointment": None,
            "timezone": None,
            "source": [self.header, *self.lines][:12],
            "issues": [],
        }
        block = [self.header, *self.lines]
        for index, line in enumerate(block):
            match = CITY_STATE_ZIP.search(line)
            if not match:
                continue
            result["city"] = match.group("city").strip().title()
            result["state"] = match.group("state")
            result["postal_code"] = match.group("zip")
            before = line[: match.start()]
            inline = STREET_INLINE.search(before)
            previous = [b for b in block[max(0, index - 3) : index] if b.strip()]
            if inline:
                result["address_line"] = inline.group("street").strip()
                company = before[: inline.start()].strip(" ,:-")
                if (
                    company
                    and not PICKUP_HEADER.match(company)
                    and not DELIVERY_HEADER.match(company)
                ):
                    result["company"] = company
            else:
                for offset, candidate in enumerate(reversed(previous)):
                    if SUITE.fullmatch(candidate.strip()) and result["address_line2"] is None:
                        result["address_line2"] = candidate.strip()
                        continue
                    street = STREET.match(candidate)
                    if street:
                        result["address_line"] = street.group("street").strip()
                        rest = previous[: len(previous) - offset - 1]
                        if rest:
                            name = _strip_header(rest[-1])
                            if name:
                                result["company"] = name
                        break
            following = block[index + 1] if index + 1 < len(block) else ""
            if result["address_line2"] is None and SUITE.fullmatch(following.strip()):
                result["address_line2"] = following.strip()
            if result["company"] is None:
                header_name = _strip_header(self.header)
                if header_name and not CITY_STATE_ZIP.search(header_name):
                    result["company"] = header_name
            break
        if result["state"]:
            result["timezone"] = STATE_TIMEZONES.get(result["state"])
            if result["state"] in SPLIT_TIMEZONE_STATES:
                result["issues"].append("TIMEZONE_CHECK_SPLIT_STATE")
        if result["postal_code"] is None:
            result["issues"].append("ADDRESS_NOT_FOUND")
        elif result["address_line"] is None:
            result["issues"].append("STREET_NOT_FOUND")
        text = " ".join(block)
        date = parse_date_text(text)
        if date and date.get("kind") == "DATE":
            year = date.get("year")
            result["date"] = f"{year:04d}-{date['month']:02d}-{date['day']:02d}" if year else None
            if not year:
                result["issues"].append("YEAR_MISSING")
        else:
            result["issues"].append("DATE_NOT_FOUND")
        for line in block:
            stripped = _DATE_ONLY.sub(" ", line)
            if TIME_HINT.search(stripped):
                window = parse_window(stripped)
                if window.get("kind") not in {"UNPARSED", "EMPTY", "DATE_ONLY"}:
                    result["appointment"] = {
                        "kind": window["kind"],
                        "start": window.get("start")
                        or (window.get("time") if window["kind"] in {"EXACT", "AFTER"} else None),
                        "end": window.get("end")
                        or (window.get("time") if window["kind"] == "BY" else None),
                        "raw": line.strip()[:200],
                    }
                    break
        if result["appointment"] is None:
            result["issues"].append("TIME_NOT_FOUND")
        return result


# Main time zone per state; states split across zones are flagged for the dispatcher.
STATE_TIMEZONES = {
    **dict.fromkeys("CT DE DC FL GA IN KY ME MD MA MI NH NJ NY NC OH PA RI SC VT VA WV".split(),
                    "America/New_York"),
    **dict.fromkeys("AL AR IL IA KS LA MN MS MO NE ND OK SD TN TX WI".split(), "America/Chicago"),
    **dict.fromkeys("CO ID MT NM UT WY".split(), "America/Denver"),
    "AZ": "America/Phoenix",
    **dict.fromkeys("CA NV OR WA".split(), "America/Los_Angeles"),
    "AK": "America/Anchorage",
    "HI": "Pacific/Honolulu",
}  # fmt: skip
SPLIT_TIMEZONE_STATES = frozenset("FL ID IN KS KY MI ND NE OR SD TN TX".split())

_DATE_ONLY = re.compile(r"\b\d{1,2}[/.-]\d{1,2}(?:[/.-]\d{2,4})?\b")


def _strip_header(line: str) -> str | None:
    cleaned = re.sub(PICKUP_HEADER, "", line, count=1)
    cleaned = re.sub(DELIVERY_HEADER, "", cleaned, count=1)
    cleaned = re.sub(r"^\s*(?:#?\s*\d+)?\s*(?:information|info|details|location)?\s*[:\-–]*",
                     "", cleaned, flags=re.I)  # fmt: skip
    cleaned = cleaned.strip(" :-–")
    if not cleaned or len(cleaned) > 80 or CITY_STATE_ZIP.search(cleaned):
        return None
    if re.fullmatch(r"[\d/.:\- ]+", cleaned):
        return None
    return cleaned


def split_stops(lines: list[str]) -> list[Stop]:
    stops: list[Stop] = []
    current: Stop | None = None
    for line in lines:
        if not line.strip():
            continue
        kind = (
            "PICKUP"
            if PICKUP_HEADER.match(line)
            else "DELIVERY"
            if DELIVERY_HEADER.match(line)
            else None
        )
        # A labelled reference such as "Pickup #: 1234" is not a new stop.
        if kind and LABELLED["pickup_number"].match(line.strip()) and kind == "PICKUP":
            kind = None
        if kind and LABELLED["delivery_number"].match(line.strip()) and kind == "DELIVERY":
            kind = None
        if kind:
            current = Stop(kind, line.strip())
            stops.append(current)
        elif current is not None:
            if END_OF_STOPS.match(line) and current.lines:
                current = None
            elif len(current.lines) < 15:
                current.lines.append(line.strip())
    return [
        stop for stop in stops if any(CITY_STATE_ZIP.search(x) for x in [stop.header, *stop.lines])
    ]


def _money(value: str) -> str:
    return f"{float(value.replace(',', '')):.2f}"


MILES = re.compile(
    r"\b(?:total\s+|loaded\s+|trip\s+)?(?:miles|mileage|distance)\b\s*[:#-]?\s*"
    r"([0-9]{1,2},?[0-9]{3}|[0-9]{1,4})(?:\.\d+)?\s*(?:mi\b|miles\b)?|"
    r"\b([0-9]{1,2},?[0-9]{3}|[0-9]{2,4})\s*(?:loaded\s+)?(?:mi|miles)\b",
    re.IGNORECASE,
)


def parse_miles(text: str) -> str | None:
    """Loaded miles printed on the rate con ("Miles: 1,245" or "612 mi"), if any."""
    for match in MILES.finditer(text):
        value = int((match.group(1) or match.group(2)).replace(",", ""))
        if 1 <= value <= 15000:
            return str(value)
    return None


def parse_ratecon(text: str) -> dict[str, Any]:
    lines = [line.rstrip() for line in text.splitlines()]
    references: dict[str, dict[str, str]] = {}
    for key, pattern in LABELLED.items():
        for line in lines:
            match = pattern.search(line)
            if match and any(char.isdigit() for char in match.group(1)):
                references[key] = {"value": match.group(1), "source": line.strip()[:200]}
                break

    totals = [(m, line) for line in lines for m in [TOTAL.search(line)] if m]
    linehaul = next(((m, line) for line in lines for m in [LINEHAUL.search(line)] if m), None)
    accessorials = [
        {"label": m.group(1).strip().title(), "amount": _money(m.group(2)), "source": line.strip()}
        for line in lines
        for m in [ACCESSORIAL.search(line)]
        if m and not TOTAL.search(line)
    ]
    rate: dict[str, Any] = {
        "total": _money(totals[-1][0].group(2)) if totals else None,
        "linehaul": _money(linehaul[0].group(2)) if linehaul else None,
        "accessorials": accessorials[:10],
        "currency": "USD",
        "source": (totals[-1][1].strip() if totals else linehaul[1].strip() if linehaul else None),
    }

    joined = "\n".join(lines)
    weight_match = WEIGHT_LABEL.search(joined) or WEIGHT.search(joined)
    handling = HANDLING.search(joined)
    dims = [
        {
            "length": m.group(1), "width": m.group(2), "height": m.group(3),
            "unit": "FT" if m.group(4) in {"ft", "'"} else "IN",
            "source": m.group(0),
        }
        for m in DIMS.finditer(joined)
    ][:10]  # fmt: skip
    commodity = COMMODITY.search(joined)
    equipment = next((code for pattern, code in EQUIPMENT if pattern.search(joined)), None)

    stops = [stop.parse() for stop in split_stops(lines)]
    issues: list[str] = []
    if not any(s["stop_type"] == "PICKUP" for s in stops):
        issues.append("NO_PICKUP_FOUND")
    if not any(s["stop_type"] == "DELIVERY" for s in stops):
        issues.append("NO_DELIVERY_FOUND")
    if rate["total"] is None and rate["linehaul"] is None:
        issues.append("RATE_NOT_FOUND")
    if HAZMAT.search(joined):
        issues.append("HAZMAT_MENTIONED")
    return {
        "references": references,
        "rate": rate,
        "equipment": equipment,
        "commodity": commodity.group(1).strip()[:200] if commodity else None,
        "weight_lb": weight_match.group(1).replace(",", "") if weight_match else None,
        "handling_units": (
            {"count": int(handling.group(1)), "unit": _unit(handling.group(2))}
            if handling
            else None
        ),
        "dimensions": dims,
        "loaded_miles": parse_miles(joined),
        "stops": stops,
        "issues": issues,
    }


def _unit(word: str) -> str:
    word = word.lower()
    if word.startswith(("pallet", "plt", "skid")):
        return "PALLET"
    if word.startswith(("pc", "piece")):
        return "PIECE"
    if word.startswith(("carton", "ctn")):
        return "CARTON"
    if word.startswith("crate"):
        return "CRATE"
    return "OTHER"
