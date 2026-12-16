"""Truck-aware road routing through HERE Routing API v8 (ADR 0011).

Advisory only: a computed route is not a dispatch instruction, permit or legal clearance.
Vehicle dimensions are catalog defaults per class, not measured units.
"""

from __future__ import annotations

import json
import math
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

HERE_URL = "https://router.hereapi.com/v8/routes"
TIMEOUT_SECONDS = 8
METERS_PER_MILE = 1609.344
CM_PER_IN = 2.54
KG_PER_LB = 0.45359237
MAX_POINTS = 1500


@dataclass(frozen=True)
class VehicleClass:
    code: str
    label: str
    height_in: int
    width_in: int
    length_in: int
    gross_weight_lb: int
    axles: int
    here_type: str  # StraightTruck | Tractor
    trailers: int = 0
    cdl_required: bool = False


# Typical US catalog figures (outer dimensions, legal maximum weight). PROPOSED defaults;
# a vehicle's own GVWR/GCWR overrides the weight when it is recorded.
VEHICLE_CLASSES: dict[str, VehicleClass] = {
    v.code: v
    for v in (
        VehicleClass("CARGO_VAN", "Cargo van", 108, 84, 240, 9_500, 2, "StraightTruck"),
        VehicleClass("SPRINTER", "Sprinter (high roof)", 114, 80, 290, 11_030, 2, "StraightTruck"),
        VehicleClass(
            "SMALL_STRAIGHT", "Small straight (16')", 132, 96, 288, 14_500, 2, "StraightTruck"
        ),  # fmt: skip
        VehicleClass(
            "STRAIGHT_TRUCK",
            "Box truck 26'",
            156,
            102,
            420,
            26_000,
            2,
            "StraightTruck",
            cdl_required=False,
        ),  # fmt: skip
        VehicleClass(
            "TRACTOR",
            "Tractor + 53' trailer",
            162,
            102,
            864,
            80_000,
            5,
            "Tractor",
            trailers=1,
            cdl_required=True,
        ),  # fmt: skip
    )
}

# US DOT hazard class -> HERE shippedHazardousGoods value.
HAZMAT_CLASSES: dict[str, str] = {
    "1": "explosive",
    "2.1": "gas",
    "2.2": "gas",
    "2.3": "poisonousInhalation",
    "3": "flammable",
    "4": "flammable",
    "5": "organic",
    "6": "poison",
    "7": "radioactive",
    "8": "corrosive",
    "9": "other",
}


class RoutingUnavailable(RuntimeError):
    """The routing provider is not configured or did not answer."""


def here_params(
    origin: tuple[float, float],
    destination: tuple[float, float],
    vias: list[tuple[float, float]],
    vehicle: VehicleClass,
    gross_weight_lb: int,
    mode: str,
    hazmat_class: str | None,
) -> list[tuple[str, str]]:
    params: list[tuple[str, str]] = [
        ("transportMode", "truck"),
        ("routingMode", mode),
        ("origin", f"{origin[0]:.6f},{origin[1]:.6f}"),
        ("destination", f"{destination[0]:.6f},{destination[1]:.6f}"),
        ("return", "polyline,summary,tolls"),
        ("currency", "USD"),
        ("departureTime", "any"),
        ("vehicle[type]", vehicle.here_type),
        ("vehicle[height]", str(round(vehicle.height_in * CM_PER_IN))),
        ("vehicle[width]", str(round(vehicle.width_in * CM_PER_IN))),
        ("vehicle[length]", str(round(vehicle.length_in * CM_PER_IN))),
        ("vehicle[grossWeight]", str(round(gross_weight_lb * KG_PER_LB))),
        ("vehicle[axleCount]", str(vehicle.axles)),
    ]
    if vehicle.trailers:
        params.append(("vehicle[trailerCount]", str(vehicle.trailers)))
    if hazmat_class:
        params.append(("vehicle[shippedHazardousGoods]", HAZMAT_CLASSES[hazmat_class]))
    for point in vias:
        params.append(("via", f"{point[0]:.6f},{point[1]:.6f}!passThrough=false"))
    return params


def call_here(api_key: str, params: list[tuple[str, str]]) -> dict[str, Any]:
    query = urllib.parse.urlencode([*params, ("apiKey", api_key)], safe="[],!=")
    request = urllib.request.Request(f"{HERE_URL}?{query}", headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
            body: dict[str, Any] = json.loads(response.read().decode("utf-8"))
            return body
    except urllib.error.HTTPError as error:
        # Never echo the request URL: it contains the API key.
        detail = ""
        try:
            detail = str(json.loads(error.read().decode("utf-8")).get("title", ""))[:200]
        except (ValueError, OSError, AttributeError):
            pass
        raise RoutingUnavailable(f"HERE answered {error.code}. {detail}".strip()) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise RoutingUnavailable("HERE routing did not answer in time.") from None


# --- HERE flexible polyline --------------------------------------------------------

_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
_DECODE = {char: index for index, char in enumerate(_ALPHABET)}


def _unsigned(encoded: str) -> list[int]:
    values: list[int] = []
    result = shift = 0
    for char in encoded:
        value = _DECODE[char]
        result |= (value & 0x1F) << shift
        if value & 0x20:
            shift += 5
        else:
            values.append(result)
            result = shift = 0
    if shift:
        raise ValueError("Truncated polyline")
    return values


def _signed(value: int) -> int:
    return ~(value >> 1) if value & 1 else value >> 1


def decode_polyline(encoded: str) -> list[tuple[float, float]]:
    """Returns (lat, lng) pairs; a third dimension, if present, is ignored."""
    values = _unsigned(encoded)
    if len(values) < 2 or values[0] != 1:
        raise ValueError("Unsupported polyline version")
    header = values[1]
    factor = 10 ** (header & 15)
    third = (header >> 4) & 7
    step = 3 if third else 2
    points: list[tuple[float, float]] = []
    lat = lng = 0
    body = values[2:]
    for index in range(0, len(body) - step + 1, step):
        lat += _signed(body[index])
        lng += _signed(body[index + 1])
        points.append((lat / factor, lng / factor))
    return points


def thin(points: list[tuple[float, float]], limit: int = MAX_POINTS) -> list[tuple[float, float]]:
    if len(points) <= limit:
        return points
    stride = math.ceil(len(points) / limit)
    kept = points[::stride]
    if kept[-1] != points[-1]:
        kept.append(points[-1])
    return kept


def summarize(body: dict[str, Any]) -> dict[str, Any]:
    routes = body.get("routes") or []
    if not routes:
        top = body.get("notices") or []
        title = top[0].get("title") if top and isinstance(top[0], dict) else None
        raise RoutingUnavailable(str(title or "HERE found no route for this vehicle."))
    sections = routes[0].get("sections") or []
    meters = seconds = 0.0
    legs: list[dict[str, Any]] = []
    coordinates: list[tuple[float, float]] = []
    toll_total = 0.0
    toll_count = 0
    currencies: set[str] = set()
    notices: list[dict[str, str]] = []
    for section in sections:
        summary = section.get("summary") or {}
        length = float(summary.get("length", 0))
        duration = float(summary.get("duration", 0))
        meters += length
        seconds += duration
        legs.append({"miles": round(length / METERS_PER_MILE, 1), "minutes": round(duration / 60)})
        if section.get("polyline"):
            coordinates += decode_polyline(str(section["polyline"]))
        for toll in section.get("tolls") or []:
            fares = toll.get("fares") or []
            if not fares:
                continue
            price = fares[0].get("price") or {}
            try:
                toll_total += float(price.get("value", 0))
            except (TypeError, ValueError):
                continue
            toll_count += 1
            if price.get("currency"):
                currencies.add(str(price["currency"]))
        for notice in section.get("notices") or []:
            item = {
                "code": str(notice.get("code", "")),
                "title": str(notice.get("title", ""))[:300],
                "severity": str(notice.get("severity", "info")),
            }
            if item not in notices:
                notices.append(item)
    return {
        "miles": round(meters / METERS_PER_MILE, 1),
        "drive_minutes": round(seconds / 60),
        "legs": legs,
        "tolls": {
            "count": toll_count,
            "total": round(toll_total, 2) if toll_count else None,
            "currency": next(iter(currencies)) if len(currencies) == 1 else None,
        },
        "notices": notices,
        "coordinates": [[round(lng, 5), round(lat, 5)] for lat, lng in thin(coordinates)],
    }


# --- cargo compliance (rules, not routing) -----------------------------------------


def compliance(
    states: list[str],
    vehicle: VehicleClass,
    hazmat_class: str | None,
    cargo: set[str],
) -> list[dict[str, str]]:
    interstate = len({s for s in states if s}) > 1
    findings: list[dict[str, str]] = []

    def add(level: str, code: str, message: str) -> None:
        findings.append({"level": level, "code": code, "message": message})

    if not all(states):
        add("WARN", "STATE_UNKNOWN", "Some stops have no state; interstate checks are incomplete.")
    if "CANNABIS_ADULT_USE" in cargo:
        if interstate:
            add(
                "BLOCK",
                "CANNABIS_INTERSTATE",
                "Adult-use cannabis remains federally Schedule I; it cannot cross state lines.",
            )
        else:
            add(
                "WARN",
                "CANNABIS_STATE_LICENSE",
                "Intrastate only: state transporter licence and manifest required.",
            )
    if "CANNABIS_MEDICAL" in cargo:
        if interstate:
            add(
                "BLOCK",
                "CANNABIS_MEDICAL_INTERSTATE",
                "State-licensed medical cannabis (Schedule III since Apr 2026) still may not be "
                "moved interstate except between DEA-registered facilities.",
            )
        else:
            add(
                "WARN",
                "CANNABIS_STATE_LICENSE",
                "Intrastate only: state transporter licence and manifest required.",
            )
    if "HEMP" in cargo:
        add(
            "WARN",
            "HEMP_DOCUMENTS",
            "Carry the lab certificate (COA), grower licence copy and BOL; some states add rules.",
        )
    if "ALCOHOL" in cargo:
        add(
            "WARN",
            "ALCOHOL_LICENSING",
            "Check shipper/consignee licences (TTB and state); some states and counties restrict "
            "delivery.",
        )
    if hazmat_class:
        add(
            "WARN",
            "HAZMAT_DRIVER",
            "Placarded hazmat needs a CDL with H endorsement, placards and shipping papers.",
        )
        if hazmat_class in {"1", "7"}:
            add(
                "WARN",
                "HAZMAT_ROUTE_PERMIT",
                "Class 1 / 7 may need designated routes or state permits; verify before dispatch.",
            )
        if not vehicle.cdl_required:
            add(
                "INFO",
                "HAZMAT_SMALL_VEHICLE",
                "Hazmat in a non-CDL vehicle is limited to non-placarded quantities.",
            )
    add(
        "INFO", "ADVISORY", "Route and checks are advisory; confirm permits and local restrictions."
    )
    return findings
