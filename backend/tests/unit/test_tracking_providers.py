from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from app.tracking_providers import PROVIDERS, STEPS_PER_LEG, Point, simulate_step

ROUTE = [
    Point(uuid4(), Decimal("41.878100"), Decimal("-87.629800")),
    Point(uuid4(), Decimal("42.331400"), Decimal("-83.045800")),
]
START = datetime(2027, 1, 12, 14, tzinfo=UTC)


def test_every_simulated_provider_normalizes_to_the_same_events():
    results = {}
    for code, provider in PROVIDERS.items():
        events = [
            event
            for step in range(STEPS_PER_LEG + 1)
            for event in simulate_step(provider, "CB-1", START, step, ROUTE)
        ]
        results[code] = [
            (e.event_type, e.occurred_at, e.latitude, e.longitude, e.stop_id) for e in events
        ]
        assert len({event.external_id for event in events}) == len(events)
    shapes = list(results.values())
    assert all(shape == shapes[0] for shape in shapes)
    kinds = [row[0] for row in shapes[0]]
    assert kinds == ["ARRIVED", "DEPARTED", "PING", "PING", "PING", "ARRIVED"]
    assert shapes[0][-1][4] == ROUTE[1].stop_id
    midpoint = shapes[0][3]
    assert midpoint[2] == Decimal("42.104750") and midpoint[3] == Decimal("-85.337800")
    assert simulate_step(PROVIDERS["ELD_SIM"], "CB-1", START, STEPS_PER_LEG + 1, ROUTE) == []


def test_provider_payloads_keep_their_own_shape():
    sample = {
        code: simulate_step(p, "CB-1", START, 1, ROUTE)[0].raw for code, p in PROVIDERS.items()
    }
    assert "Coordinates" in sample["MACROPOINT_SIM"]
    assert "lng" in sample["TRUCKER_TOOLS_SIM"]
    assert "gps" in sample["ELD_SIM"]
