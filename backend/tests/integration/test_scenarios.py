# ruff: noqa: E501
"""resource-demo-v1 seed and resource fit (plan §12, §16: R-T14, R-T21–R-T23, R-T26–R-T29, R-T33, R-T41, R-T42)."""

from datetime import date
from uuid import uuid4

from sqlalchemy import text
from test_reference_access import csrf_headers, login, workspace  # noqa: F401

from app.seed_scenarios import build, run, sid, verify

BASE = date(2030, 1, 7)  # far ahead: "now" never reaches the demo clock


def seed(session_factory):
    plan, as_of = build(BASE)
    with session_factory() as session:
        counts = run(session, plan, BASE, as_of)
        session.commit()
    return counts, as_of


def checks(client, code, **params):
    report = client.get(f"/api/v1/shipments/{sid(code)}/resource-check", params=params).json()
    return (
        report,
        {(c["code"], c["result"]) for c in report["checks"]},
        [c["message"] for c in report["checks"]],
    )


def test_rt33_seed_is_repeatable_preserves_edits_and_reports_divergence(workspace):  # noqa: F811
    client, session_factory = workspace
    counts, _ = seed(session_factory)
    assert counts["vehicles"]["created"] == 14 and counts["drivers"]["created"] == 12
    assert counts["locations"]["created"] == 16 and counts["shipments"]["created"] == 12
    assert counts["crew_assignments"]["created"] == 9

    admin = login(client)
    v01 = client.get(f"/api/v1/references/vehicles/{sid('V01')}").json()
    renamed = client.patch(
        f"/api/v1/references/vehicles/{sid('V01')}",
        headers={**admin, "Idempotency-Key": str(uuid4())},
        json={
            **{k: v for k, v in v01.items() if k not in ("id", "origin", "updated_at")},
            "name": "V01 renamed by dispatcher",
        },
    )
    assert renamed.status_code == 200, renamed.text

    with session_factory() as session:  # a database seeded before the agreements were added
        session.execute(
            text("update shipments set consolidation_permission = null where id = :i"),
            {"i": sid("S04")},
        )
        session.execute(
            text("update shipments set consolidation_permission = false where id = :i"),
            {"i": sid("S09")},
        )
        session.commit()

    again, _ = seed(session_factory)  # second run: nothing duplicated, nothing overwritten
    assert again["shipments"]["filled"] == 1  # only the unknown value is filled
    with session_factory() as session:
        permissions = dict(
            session.execute(
                text("select id, consolidation_permission from shipments where id in (:a, :b)"),
                {"a": sid("S04"), "b": sid("S09")},
            ).all()
        )
    assert permissions == {sid("S04"): True, sid("S09"): False}
    assert all(bucket["created"] == 0 for table, bucket in again.items() if table != "parties"), (
        again
    )
    assert (
        client.get(f"/api/v1/references/vehicles/{sid('V01')}").json()["name"]
        == "V01 renamed by dispatcher"
    )
    with session_factory() as session:
        report = verify(session)
        count = session.execute(
            text("select count(*) from vehicles where name like 'V0%' or name like 'V1%'")
        ).scalar()
    assert report["applied"] and report["edited"] == ["V01"] and report["missing"] == []
    assert count == 12  # no duplicates


def test_scenarios_r_t14_r_t21_to_r_t42(workspace):  # noqa: F811
    client, session_factory = workspace
    _, as_of = seed(session_factory)
    login(client)
    clock = client.get("/api/v1/resources/demo-clock").json()
    assert clock["dataset"] == "resource-demo-v1" and clock["demo_as_of"].startswith(
        "2030-01-07T15:00"
    )  # R-T41
    at = {"as_of": as_of.isoformat()}

    trucks = client.get("/api/v1/directory/trucks", params={"limit": 100, **at}).json()["items"]
    by_name = {t["name"]: t for t in trucks}
    assert (
        by_name["V06 Straight truck"]["crew"] == "TRUE_TEAM"
        and by_name["V06 Straight truck"]["movement"] == "IN_TRANSIT"
    )
    assert (
        by_name["V07 Straight truck"]["service"] == "MAINTENANCE"
        and by_name["V07 Straight truck"]["crew"] == "UNASSIGNED"
    )
    assert by_name["V04 Sprinter"]["payload_lb"] is None  # R-T14 unknown stays null
    now_view = client.get("/api/v1/directory/trucks", params={"limit": 100}).json()["items"]
    assert {t["name"]: t["crew"] for t in now_view}[
        "V06 Straight truck"
    ] == "UNASSIGNED"  # wall clock ≠ demo clock
    drivers = {
        d["name"]: d
        for d in client.get("/api/v1/directory/drivers", params={"limit": 100, **at}).json()[
            "items"
        ]
    }
    assert drivers["Finley Demo"]["duty"] == "DRIVING" and drivers["Gray Demo"]["duty"] == "RESTING"
    assert drivers["Drew Demo"]["vehicle"] is None and sorted(drivers["Harper Demo"]["avoids"]) == [
        "El Paso, TX",
        "Laredo, TX",
    ]
    tractor = client.get(f"/api/v1/resources/vehicles/{sid('V11')}/state", params=at).json()
    assert tractor["cargo_space_from"] == "TRAILER"  # R-T15

    sites = client.get(
        "/api/v1/directory/sites", params={"view": "warehouses", "limit": 100}
    ).json()["items"]
    assert len(sites) == 4 and all(
        s["mappable"] and s["coordinate_precision"] == "APPROXIMATE_CITY_POINT" for s in sites
    )  # R-T29
    facilities = client.get(
        "/api/v1/directory/sites", params={"view": "facilities", "q": "Paper Kite"}
    ).json()["items"]
    assert facilities[0]["issues"] == []  # F06 has its designated POC

    _, s02, messages = checks(client, "S02", **at)
    assert ("TRACKING", "UNSATISFIED") in s02  # R-T22: simulated tracking never satisfies it
    _, s11, messages = checks(client, "S11", **at)
    assert ("AREA", "UNSATISFIED") in s11 and "Driver avoids Laredo, TX" in messages  # R-T21
    report, s12, messages = checks(client, "S12", **at)
    assert {
        ("BROKER", "UNSATISFIED"),
        ("PAYLOAD", "UNKNOWN"),
        ("CARGO_SPACE", "UNSATISFIED"),
    } <= s12  # R-T42
    assert report["can_accept"] is False
    _, s12_v04, _ = checks(client, "S12", vehicle_id=str(sid("V04")), **at)
    assert ("PAYLOAD", "UNKNOWN") in s12_v04
    _, s07, messages = checks(client, "S07", **at)
    assert ("PAYLOAD", "SATISFIED") in s07 and (
        "CARGO_SPACE",
        "UNKNOWN",
    ) in s07  # layout not verified
    _, s08, messages = checks(client, "S08", **at)
    assert ("CARRIER_RESOURCES", "UNKNOWN") in s08  # R-T26: carrier without truck/driver
    _, s01, _ = checks(client, "S01", **at)
    assert ("LIFTGATE", "SATISFIED") in s01 and ("TRUE_DOCK_HIGH", "SATISFIED") in s01

    s04 = client.get(f"/api/v1/shipments/{sid('S04')}").json()  # R-T23: 2 PU → 1 DEL, one identity
    assert [s["stop_type"] for s in s04["stops"]] == ["PICKUP", "PICKUP", "DELIVERY"]
    assert sum(float(c["pallets"]) for c in s04["cargo_lines"]) == 3
    s09 = client.get(f"/api/v1/shipments/{sid('S09')}").json()  # R-T28: warehouse plan only
    assert [s["stop_type"] for s in s09["stops"]] == ["PICKUP", "DELIVERY"] and "plan only" in s09[
        "notes"
    ]

    dispatcher = csrf_headers(client, "demo.dispatcher")
    other_carrier = client.post(
        f"/api/v1/shipments/{sid('S08')}/carrier-assignments",
        headers=dispatcher,
        json={
            "mode": "EXTERNAL_CARRIER",
            "carrier_party_id": str(sid("C03")),
            "vehicle_id": str(sid("CV01")),
        },
    )
    assert (
        other_carrier.status_code == 422
        and other_carrier.json()["code"] == "RESOURCE_NOT_OF_CARRIER"
    )  # R-T27
    current = client.get(f"/api/v1/shipments/{sid('S12')}/carrier-assignments").json()[0]
    refused = client.post(
        f"/api/v1/shipments/{sid('S12')}/carrier-assignments/{current['id']}/accept",
        headers=dispatcher,
    )
    assert refused.status_code == 409 and refused.json()["code"] == "FIT_NOT_CONFIRMED"
    moved = client.post(
        f"/api/v1/shipments/{sid('S08')}/carrier-assignments",
        headers=dispatcher,
        json={
            "mode": "EXTERNAL_CARRIER",
            "carrier_party_id": str(sid("C02")),
            "vehicle_id": str(sid("CV02")),
            "driver_id": str(sid("CD02")),
        },
    )
    assert moved.status_code == 201
    history = moved.json()
    assert [h["state"] for h in history] == ["PROPOSED", "REPLACED"] and history[0]["revision"] == 2
