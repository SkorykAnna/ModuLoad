"""Facility time zones (ADR 0021).

A site's time zone follows its map point: tzfpy answers offline from the timezone-boundary-builder
polygons, so split states (TX, TN, IN, FL, ...) resolve correctly. Without a point, a state that
lies in one zone gives that zone; a split state, or no state, stays unknown until the address is
geocoded or someone enters the zone.
"""

from decimal import Decimal
from typing import Protocol

from app.ratecon import SPLIT_TIMEZONE_STATES, STATE_TIMEZONES


class Placed(Protocol):
    latitude: Decimal | None
    longitude: Decimal | None
    state: str | None
    timezone: str | None


def zone_at(latitude: Decimal | float | None, longitude: Decimal | float | None) -> str | None:
    """IANA zone at a map point, or None without a point or outside every zone polygon."""
    if latitude is None or longitude is None:
        return None
    try:
        from tzfpy import get_tz
    except ImportError:  # the library is a runtime dependency; stay usable without it
        return None
    zone = get_tz(float(longitude), float(latitude))
    return zone or None


def state_zone(state: str | None) -> str | None:
    """The zone of a state that lies in one zone; None for split or unknown states."""
    if not state or state in SPLIT_TIMEZONE_STATES:
        return None
    return STATE_TIMEZONES.get(state)


def resolve(latitude: Decimal | None, longitude: Decimal | None, state: str | None,
            entered: str | None) -> tuple[str | None, str | None]:
    """(zone, source): the map point wins, then a zone someone entered, then a one-zone state."""
    mapped = zone_at(latitude, longitude)
    if mapped:
        return mapped, "MAP"
    if entered:
        return entered, "ENTERED"
    by_state = state_zone(state)
    return (by_state, "STATE") if by_state else (None, None)


def site_zone(location: Placed | None) -> str | None:
    """The zone a facility's local times are in."""
    if location is None:
        return None
    return resolve(location.latitude, location.longitude, location.state, location.timezone)[0]
