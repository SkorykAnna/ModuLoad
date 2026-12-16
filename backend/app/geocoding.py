"""Server-side US address geocoding (ADR 0012).

Coordinates are derived only from a complete street address (street, city, state, ZIP)
through the U.S. Census Bureau Geocoder: free, no key, and its results may be stored.
A location is shown on maps and routed only when that lookup matched.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

CENSUS_URL = "https://geocoding.geo.census.gov/geocoder/locations/address"
TIMEOUT_SECONDS = 6
ZIP_PATTERN = re.compile(r"^\d{5}(-\d{4})?$")


@dataclass(frozen=True)
class Address:
    street: str
    city: str
    state: str
    postal_code: str

    def key(self) -> tuple[str, str, str, str]:
        return (
            " ".join(self.street.upper().split()),
            " ".join(self.city.upper().split()),
            self.state.upper(),
            self.postal_code[:5],
        )


@dataclass(frozen=True)
class Match:
    latitude: Decimal
    longitude: Decimal
    matched: str


class GeocoderUnavailable(RuntimeError):
    pass


class HasAddress(Protocol):
    address_line: str | None
    city: str | None
    state: str | None
    postal_code: str | None


class HasMapFields(HasAddress, Protocol):
    latitude: Decimal | None
    longitude: Decimal | None
    geocode_status: str


def complete_address(item: HasAddress) -> Address | None:
    if not (item.address_line and item.city and item.state and item.postal_code):
        return None
    if not ZIP_PATTERN.match(item.postal_code):
        return None
    return Address(item.address_line, item.city, item.state, item.postal_code)


def is_mappable(item: HasMapFields | None) -> bool:
    """A complete address with a geocoder match, or an authored demo point (ADR 0018)."""
    return (
        item is not None
        and complete_address(item) is not None
        and item.geocode_status in ("GEOCODED", "DEMO_POINT")
        and item.latitude is not None
        and item.longitude is not None
    )


def census_lookup(address: Address) -> Match | None:
    query = urllib.parse.urlencode(
        {
            "street": address.street,
            "city": address.city,
            "state": address.state,
            "zip": address.postal_code[:5],
            "benchmark": "Public_AR_Current",
            "format": "json",
        }
    )
    try:
        with urllib.request.urlopen(  # noqa: S310 - fixed https host
            f"{CENSUS_URL}?{query}", timeout=TIMEOUT_SECONDS
        ) as response:
            body = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise GeocoderUnavailable("The address geocoder did not answer.") from None
    matches = (body.get("result") or {}).get("addressMatches") or []
    if not matches:
        return None
    best = matches[0]
    coordinates = best.get("coordinates") or {}
    try:
        latitude = Decimal(str(coordinates["y"])).quantize(Decimal("0.000001"))
        longitude = Decimal(str(coordinates["x"])).quantize(Decimal("0.000001"))
    except (KeyError, ArithmeticError, ValueError):
        return None
    return Match(latitude, longitude, str(best.get("matchedAddress", ""))[:150])


def geocode_values(address: Address | None) -> dict[str, object]:
    """Column values for a location after (re)geocoding its address."""
    empty: dict[str, object] = {
        "latitude": None,
        "longitude": None,
        "geocode_source": None,
        "coordinate_precision": None,
    }
    if address is None:
        return {**empty, "geocode_status": "NONE"}
    try:
        match = census_lookup(address)
    except GeocoderUnavailable:
        return {**empty, "geocode_status": "FAILED"}
    if match is None:
        return {**empty, "geocode_status": "NOT_FOUND"}
    return {
        "latitude": match.latitude,
        "longitude": match.longitude,
        "geocode_status": "GEOCODED",
        "coordinate_precision": "ADDRESS_RANGE",
        "geocode_source": f"US Census Geocoder: {match.matched}",
    }
