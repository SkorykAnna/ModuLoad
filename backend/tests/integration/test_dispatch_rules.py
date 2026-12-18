"""One set of freight rules for publish and dispatch (ADR 0025) on real PostgreSQL."""
# ruff: noqa: F811

import threading
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_admin_concurrency import concurrent_app  # noqa: F401
from test_custody import put_shipment, shipment_input
from test_documents import papers_at
from test_execution import event, patch
from test_local_dispatch import post
from test_reference_access import login, workspace  # noqa: F401
from test_trip_plans import direct, put_plan, seeded, trip

from app.db.execution_models import TripManifest
from app.db.reference_models import Vehicle
from app.seed_scenarios import build, run, sid


def publish(client, headers, trip_id, version):
    return client.post(f"/api/v1/trips/{trip_id}/plan/publish", headers=headers,
                       json={"version": version})  # fmt: skip


def edit(client, headers, code, **changes):
    full = client.get(f"/api/v1/shipments/{sid(code)}").json()
    response = put_shipment(client, headers, full, **changes)
    assert response.status_code == 200, response.text
    return response.json()


def test_ftl_without_consolidation_permission_cannot_share_a_segment(workspace):
    """Reproduction A: two FTL shipments with consolidation_permission=false were published."""
    client, sessions = workspace
    headers = seeded(client, sessions)
    for code in ("S03", "S09"):
        edit(client, headers, code, consolidation_permission=False, booking_label="FTL")
    t = trip(client, headers)
    both = [direct(client, "S03", 0, 1, "2"), direct(client, "S09", 0, 2, "6")]
    saved = put_plan(client, headers, t["id"], t["version"], ["F03", "F04", "F11"], both)
    assert saved.status_code == 200, saved.text  # a draft may be incomplete
    assert any("consolidation permission is refused" in b for b in saved.json()["blockers"])
    refused = publish(client, headers, t["id"], saved.json()["version"])
    assert refused.status_code == 409 and refused.json()["code"] == "PLAN_BLOCKED"
    # Unknown is not a permission either.
    edit(client, headers, "S03", consolidation_permission=None)
    view = client.get(f"/api/v1/trips/{t['id']}/plan").json()
    assert any("S03" not in b and "unknown" in b for b in view["blockers"]) or any(
        "consolidation permission is unknown" in b for b in view["blockers"]
    )
    # Each shipment alone on its truck is fine.
    alone = put_plan(client, headers, t["id"], view["version"], ["F03", "F04"],
                     [direct(client, "S03", 0, 1, "2")])  # fmt: skip
    assert not [b for b in alone.json()["blockers"] if "consolidation" in b]


def test_a_shipment_without_split_permission_travels_whole(workspace):
    client, sessions = workspace
    headers = seeded(client, sessions)
    t = trip(client, headers)
    part = put_plan(client, headers, t["id"], t["version"], ["F03", "F11"],
                    [direct(client, "S09", 0, 1, "4")])  # fmt: skip
    assert any("no split permission" in b for b in part.json()["blockers"])
    assert publish(client, headers, t["id"], part.json()["version"]).json()["code"] == (
        "PLAN_BLOCKED"
    )
    edit(client, headers, "S09", split_permission=True)
    view = client.get(f"/api/v1/trips/{t['id']}/plan").json()
    assert not [b for b in view["blockers"] if "split" in b]


def test_changes_after_publish_reopen_the_plan_and_dispatch_rechecks(workspace):
    """Reproduction B: weight raised to 200 000 lb after publish; dispatch still passed."""
    client, sessions = workspace
    headers = seeded(client, sessions)
    papers_at(client, headers, "S03", "F03")
    t = trip(client, headers)
    saved = put_plan(client, headers, t["id"], t["version"], ["F03", "F04"],
                     [direct(client, "S03", 0, 1, "2")])  # fmt: skip
    published = publish(client, headers, t["id"], saved.json()["version"])
    assert published.status_code == 200, published.text
    revision = client.get(f"/api/v1/trips/{t['id']}/plan/revisions/1").json()
    full = client.get(f"/api/v1/shipments/{sid('S03')}").json()
    lines = shipment_input(full)["cargo_lines"]
    heavy = put_shipment(client, headers, full, cargo_lines=[{**lines[0], "weight_lb": "200000"}])
    assert heavy.status_code == 200, heavy.text
    plan = client.get(f"/api/v1/trips/{t['id']}/plan").json()
    assert plan["plan_state"] == "DRAFT"  # published plans of this shipment were reopened
    assert any("exceeds" in b for b in plan["blockers"])
    # The published revision is history and did not change.
    assert client.get(f"/api/v1/trips/{t['id']}/plan/revisions/1").json() == revision
    blocked = patch(client, headers, t["id"], plan["version"], "DISPATCHED")
    assert blocked.status_code == 409 and blocked.json()["code"] == "PLAN_NOT_PUBLISHED"
    again = publish(client, headers, t["id"], plan["version"])
    assert again.status_code == 409 and again.json()["code"] == "PLAN_BLOCKED"
    # A truck change after publish also reopens the plan.
    lines[0]["weight_lb"] = full["cargo_lines"][0]["weight_lb"]
    full = client.get(f"/api/v1/shipments/{sid('S03')}").json()
    assert put_shipment(client, headers, full, cargo_lines=lines).status_code == 200
    plan = client.get(f"/api/v1/trips/{t['id']}/plan").json()
    plan = publish(client, headers, t["id"], plan["version"]).json()
    assert plan["plan_state"] == "PUBLISHED"
    truck = {"version": plan["version"], "vehicle_id": str(sid("V09"))}
    swapped = client.patch(f"/api/v1/trips/{t['id']}", headers=headers, json=truck)
    assert swapped.status_code == 200 and swapped.json()["status"] == "PLANNED"
    assert client.get(f"/api/v1/trips/{t['id']}/plan").json()["plan_state"] == "DRAFT"


def test_dispatch_rechecks_current_data_even_for_a_published_plan(workspace):
    """A change outside shipment edits (here: the truck's recorded payload) is caught too."""
    client, sessions = workspace
    headers = seeded(client, sessions)
    papers_at(client, headers, "S03", "F03")
    t = trip(client, headers)
    saved = put_plan(client, headers, t["id"], t["version"], ["F03", "F04"],
                     [direct(client, "S03", 0, 1, "2")])  # fmt: skip
    plan = publish(client, headers, t["id"], saved.json()["version"])
    assert plan.status_code == 200, plan.text
    allocation = plan.json()["allocations"][0]["id"]
    loaded = event(client, headers, t["id"], allocation, "PICKUP", "2")
    assert loaded.status_code == 201, loaded.text
    with sessions() as session:
        session.execute(update(Vehicle).where(Vehicle.id == sid("V08")).values(payload_lb=100))
        session.commit()
    refused = patch(client, headers, t["id"], loaded.json()["version"], "DISPATCHED")
    assert refused.status_code == 409 and refused.json()["code"] == "PLAN_BLOCKED"
    assert "exceeds" in refused.json()["message"]


def test_legacy_trip_cannot_bypass_freight_rules(workspace):
    client, sessions = workspace
    headers = seeded(client, sessions)
    created = post(client, "/api/v1/trips", headers, {
        "driver_id": str(sid("D08")), "vehicle_id": str(sid("V08")),
        "shipments": [{"shipment_id": str(sid("S07"))}, {"shipment_id": str(sid("S11"))}],
    })  # fmt: skip
    assert created.status_code == 201, created.text
    t = created.json()
    refused = patch(client, headers, t["id"], t["version"], "DISPATCHED")
    assert refused.status_code == 409 and refused.json()["code"] == "DISPATCH_BLOCKED"
    assert "consolidation permission is unknown" in refused.json()["message"]
    for code in ("S07", "S11"):
        edit(client, headers, code, consolidation_permission=True)
    current = client.get(f"/api/v1/trips/{t['id']}").json()
    dispatched = patch(client, headers, t["id"], current["version"], "DISPATCHED")
    assert dispatched.status_code == 200, dispatched.text


def test_weight_change_racing_dispatch_never_leaves_an_invalid_dispatch(concurrent_app):  # noqa: F811
    application, engine = concurrent_app
    plan, as_of = build(date(2030, 1, 7))
    with Session(engine) as session:
        run(session, plan, date(2030, 1, 7), as_of)
        session.commit()
    first = TestClient(application, base_url="http://127.0.0.1")
    second = TestClient(application, base_url="http://127.0.0.1")
    a, b = login(first), login(second, "demo.dispatcher")
    papers_at(first, a, "S03", "F03")
    t = trip(first, a)
    saved = put_plan(first, a, t["id"], t["version"], ["F03", "F04"],
                     [direct(first, "S03", 0, 1, "2")])  # fmt: skip
    plan_view = publish(first, a, t["id"], saved.json()["version"]).json()
    loaded = event(first, a, t["id"], plan_view["allocations"][0]["id"], "PICKUP", "2").json()
    full = second.get(f"/api/v1/shipments/{sid('S03')}").json()
    lines = shipment_input(full)["cargo_lines"]
    barrier = threading.Barrier(2)
    results = {}

    def dispatch():
        barrier.wait(timeout=10)
        results["dispatch"] = patch(first, a, t["id"], loaded["version"], "DISPATCHED").status_code

    def heavier():
        barrier.wait(timeout=10)
        response = put_shipment(second, b, full, cargo_lines=[{**lines[0], "weight_lb": "200000"}])
        results["edit"] = response.status_code

    threads = [threading.Thread(target=dispatch), threading.Thread(target=heavier)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert results["edit"] == 200
    assert results["dispatch"] in (200, 409)
    if results["dispatch"] == 200:
        with Session(engine) as session:
            manifest = session.scalar(select(TripManifest).where(TripManifest.trip_id == t["id"]))
        assert manifest is not None  # dispatched first: the manifest has the weight it checked
        assert [row["weight_lb"] for row in manifest.snapshot["allocations"]] == ["1600.00"]
