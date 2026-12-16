import pytest

from app.road_routing import (
    VEHICLE_CLASSES,
    RoutingUnavailable,
    compliance,
    decode_polyline,
    here_params,
    summarize,
    thin,
)

SAMPLE = "BFoz5xJ67i1B1B7PzIhaxL7Y"  # HERE flexible-polyline reference sample


def fake_here(miles: float = 100, tolls: float | None = 12.5) -> dict:
    section = {
        "summary": {"length": miles * 1609.344, "duration": 7200},
        "polyline": SAMPLE,
        "tolls": (
            [{"fares": [{"price": {"type": "value", "currency": "USD", "value": tolls}}]}]
            if tolls is not None
            else []
        ),
        "notices": [
            {"code": "violatedVehicleRestriction", "title": "Height", "severity": "critical"}
        ],
    }
    return {"routes": [{"sections": [section, {**section, "notices": []}]}]}


def test_flexible_polyline_reference_sample() -> None:
    assert decode_polyline(SAMPLE) == [
        (50.10228, 8.69821), (50.10201, 8.69567), (50.10063, 8.6915), (50.09878, 8.68752)
    ]  # fmt: skip
    with pytest.raises(ValueError):
        decode_polyline("AAAA")


def test_truck_parameters_use_metric_units_and_hazmat_mapping() -> None:
    tractor = VEHICLE_CLASSES["TRACTOR"]
    params = dict(
        here_params((41.8, -87.6), (42.3, -83.0), [(41.9, -88.0)], tractor, 80_000, "short", "2.3")
    )
    assert params["transportMode"] == "truck" and params["routingMode"] == "short"
    assert params["vehicle[height]"] == "411"  # 13'6"
    assert params["vehicle[grossWeight]"] == "36287"
    assert params["vehicle[type]"] == "Tractor" and params["vehicle[trailerCount]"] == "1"
    assert params["vehicle[shippedHazardousGoods]"] == "poisonousInhalation"
    assert params["via"].startswith("41.900000,-88.000000")
    sprinter = dict(
        here_params((1, 1), (2, 2), [], VEHICLE_CLASSES["SPRINTER"], 11_030, "fast", None)
    )
    assert "vehicle[trailerCount]" not in sprinter
    assert "vehicle[shippedHazardousGoods]" not in sprinter
    assert int(sprinter["vehicle[height]"]) < int(params["vehicle[height]"])


def test_summary_miles_tolls_notices_and_lon_lat_geometry() -> None:
    summary = summarize(fake_here())
    assert summary["miles"] == 200.0 and summary["drive_minutes"] == 240
    assert summary["tolls"] == {"count": 2, "total": 25.0, "currency": "USD"}
    assert summary["notices"] == [
        {"code": "violatedVehicleRestriction", "title": "Height", "severity": "critical"}
    ]
    assert summary["coordinates"][0] == [8.69821, 50.10228]
    assert summarize(fake_here(tolls=None))["tolls"]["total"] is None
    with pytest.raises(RoutingUnavailable):
        summarize({"routes": [], "notices": [{"title": "No route"}]})


def test_thin_keeps_endpoints() -> None:
    points = [(float(i), 0.0) for i in range(5000)]
    kept = thin(points, 100)
    assert len(kept) <= 101 and kept[0] == points[0] and kept[-1] == points[-1]


def codes(findings: list[dict[str, str]]) -> dict[str, str]:
    return {f["code"]: f["level"] for f in findings}


def test_cannabis_interstate_is_blocked_and_intrastate_warned() -> None:
    van = VEHICLE_CLASSES["SPRINTER"]
    interstate = codes(compliance(["IL", "MI"], van, None, {"CANNABIS_MEDICAL"}))
    assert interstate["CANNABIS_MEDICAL_INTERSTATE"] == "BLOCK"
    adult = codes(compliance(["IL", "IN"], van, None, {"CANNABIS_ADULT_USE"}))
    assert adult["CANNABIS_INTERSTATE"] == "BLOCK"
    local = codes(compliance(["IL", "IL"], van, None, {"CANNABIS_ADULT_USE"}))
    assert local == {"CANNABIS_STATE_LICENSE": "WARN", "ADVISORY": "INFO"}


def test_hazmat_alcohol_hemp_and_unknown_states() -> None:
    found = codes(compliance(["IL", ""], VEHICLE_CLASSES["CARGO_VAN"], "1", {"ALCOHOL", "HEMP"}))
    assert found["HAZMAT_DRIVER"] == "WARN" and found["HAZMAT_ROUTE_PERMIT"] == "WARN"
    assert found["HAZMAT_SMALL_VEHICLE"] == "INFO"
    assert found["ALCOHOL_LICENSING"] == "WARN" and found["HEMP_DOCUMENTS"] == "WARN"
    assert found["STATE_UNKNOWN"] == "WARN"
    tractor = codes(compliance(["IL", "MI"], VEHICLE_CLASSES["TRACTOR"], "3", set()))
    assert "HAZMAT_SMALL_VEHICLE" not in tractor and "HAZMAT_ROUTE_PERMIT" not in tractor
