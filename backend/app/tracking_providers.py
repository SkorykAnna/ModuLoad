"""Provider adapters. Each simulator emits payloads shaped like its provider's feed and
normalizes them; a real adapter would replace `simulate` with an API/webhook client and
keep the same `normalize` contract. No network calls, no driver personal data."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Protocol
from uuid import UUID

STEP = timedelta(minutes=30)
STEPS_PER_LEG = 4


@dataclass(frozen=True)
class Point:
    stop_id: UUID
    latitude: Decimal
    longitude: Decimal


@dataclass(frozen=True)
class NormalizedEvent:
    external_id: str
    event_type: str
    occurred_at: datetime
    latitude: Decimal
    longitude: Decimal
    stop_id: UUID | None
    eta_utc: datetime | None
    raw: dict[str, Any]


class Provider(Protocol):
    code: str
    label: str

    def payload(
        self,
        session_ref: str,
        sequence: int,
        kind: str,
        lat: Decimal,
        lon: Decimal,
        at: datetime,
        eta: datetime | None,
        stop: int | None,
    ) -> dict[str, Any]: ...

    def normalize(
        self, payload: dict[str, Any]
    ) -> tuple[str, str, datetime, Decimal, Decimal, datetime | None, int | None]: ...


def q6(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


def iso(value: datetime | None) -> str | None:
    return value.isoformat().replace("+00:00", "Z") if value else None


def parse(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


class MacroPointSim:
    code, label = "MACROPOINT_SIM", "MacroPoint (simulated)"
    kinds = {"PING": "Location", "ARRIVED": "Arrival", "DEPARTED": "Departure"}

    def payload(self, session_ref, sequence, kind, lat, lon, at, eta, stop):  # type: ignore[no-untyped-def]
        return {
            "OrderID": session_ref,
            "LocationID": f"{session_ref}-{sequence}",
            "EventType": self.kinds[kind],
            "Coordinates": {"Latitude": str(lat), "Longitude": str(lon)},
            "LocationDateTimeUTC": iso(at),
            "StopNumber": stop,
            "ETA": iso(eta),
        }

    def normalize(self, payload):  # type: ignore[no-untyped-def]
        kind = {value: key for key, value in self.kinds.items()}[payload["EventType"]]
        return (
            payload["LocationID"],
            kind,
            parse(payload["LocationDateTimeUTC"]),
            Decimal(payload["Coordinates"]["Latitude"]),
            Decimal(payload["Coordinates"]["Longitude"]),
            parse(payload.get("ETA")),
            payload.get("StopNumber"),
        )


class TruckerToolsSim:
    code, label = "TRUCKER_TOOLS_SIM", "Trucker Tools (simulated)"

    def payload(self, session_ref, sequence, kind, lat, lon, at, eta, stop):  # type: ignore[no-untyped-def]
        return {
            "loadTrackId": session_ref,
            "pingId": f"tt-{session_ref}-{sequence}",
            "status": kind.lower(),
            "lat": float(lat),
            "lng": float(lon),
            "timestamp": int(at.timestamp()),
            "stopSequence": stop,
            "etaEpoch": int(eta.timestamp()) if eta else None,
        }

    def normalize(self, payload):  # type: ignore[no-untyped-def]
        from datetime import UTC

        eta = payload.get("etaEpoch")
        return (
            payload["pingId"],
            payload["status"].upper(),
            datetime.fromtimestamp(payload["timestamp"], UTC),
            q6(Decimal(str(payload["lat"]))),
            q6(Decimal(str(payload["lng"]))),
            datetime.fromtimestamp(eta, UTC) if eta else None,
            payload.get("stopSequence"),
        )


class EldSim:
    code, label = "ELD_SIM", "ELD telematics (simulated)"

    def payload(self, session_ref, sequence, kind, lat, lon, at, eta, stop):  # type: ignore[no-untyped-def]
        return {
            "vehicle": {"externalIds": {"tms": session_ref}},
            "gps": {"latitude": float(lat), "longitude": float(lon), "time": iso(at)},
            "eventId": f"eld-{session_ref}-{sequence}",
            "geofence": {"event": kind, "stop": stop} if kind != "PING" else None,
            "eta": iso(eta),
        }

    def normalize(self, payload):  # type: ignore[no-untyped-def]
        fence = payload.get("geofence") or {}
        return (
            payload["eventId"],
            fence.get("event", "PING"),
            parse(payload["gps"]["time"]),
            q6(Decimal(str(payload["gps"]["latitude"]))),
            q6(Decimal(str(payload["gps"]["longitude"]))),
            parse(payload.get("eta")),
            fence.get("stop"),
        )


PROVIDERS: dict[str, Provider] = {
    provider.code: provider for provider in (MacroPointSim(), TruckerToolsSim(), EldSim())
}


def simulate_step(
    provider: Provider, session_ref: str, started_at: datetime, step: int, route: list[Point]
) -> list[NormalizedEvent]:
    """Events for one simulator step along straight lines between stops (not road routing)."""
    legs = len(route) - 1
    if legs < 1 or step > legs * STEPS_PER_LEG:
        return []
    leg, offset = divmod(step, STEPS_PER_LEG)
    at = started_at + STEP * step
    planned: list[tuple[str, Decimal, Decimal, int | None]] = []
    if offset == 0:
        point = route[leg]
        planned.append(("ARRIVED", point.latitude, point.longitude, leg + 1))
        if leg < legs:
            planned.append(("DEPARTED", point.latitude, point.longitude, leg + 1))
    else:
        start, end = route[leg], route[leg + 1]
        share = Decimal(offset) / STEPS_PER_LEG
        planned.append(
            (
                "PING",
                q6(start.latitude + (end.latitude - start.latitude) * share),
                q6(start.longitude + (end.longitude - start.longitude) * share),
                None,
            )
        )
    next_stop = min(leg + 1, legs)
    eta = started_at + STEP * (next_stop * STEPS_PER_LEG) if step < legs * STEPS_PER_LEG else None
    events = []
    for index, (kind, lat, lon, stop) in enumerate(planned):
        raw = provider.payload(session_ref, step * 10 + index, kind, lat, lon, at, eta, stop)
        external, event_type, occurred, latitude, longitude, eta_utc, stop_number = (
            provider.normalize(raw)
        )
        events.append(
            NormalizedEvent(
                external_id=external,
                event_type=event_type,
                occurred_at=occurred,
                latitude=latitude,
                longitude=longitude,
                stop_id=route[stop_number - 1].stop_id if stop_number else None,
                eta_utc=eta_utc,
                raw=raw,
            )
        )
    return events
