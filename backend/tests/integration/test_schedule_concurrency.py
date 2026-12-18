"""Local and OTR assignment race on separate PostgreSQL connections."""

import threading
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_admin_concurrency import concurrent_app  # noqa: F401
from test_documents import papers_at
from test_local_dispatch import post
from test_reference_access import login

from app.seed_scenarios import build, run, sid


def test_concurrent_local_and_trip_assignment_has_one_winner(concurrent_app):  # noqa: F811
    application, engine = concurrent_app
    plan, as_of = build(date(2030, 1, 7))
    with Session(engine) as session:
        run(session, plan, date(2030, 1, 7), as_of)
        session.commit()
    first = TestClient(application, base_url="http://127.0.0.1")
    second = TestClient(application, base_url="http://127.0.0.1")
    a_headers, b_headers = login(first), login(second, "demo.dispatcher")
    resources = {"driver_id": str(sid("D01")), "vehicle_id": str(sid("V01"))}
    barrier = threading.Barrier(2)
    results = []

    def assign(client, path, headers, payload):
        barrier.wait(timeout=10)
        results.append(post(client, path, headers, payload).status_code)

    local = {
        **resources,
        "title": "Race",
        "task_type": "MAINTENANCE",
        "planned_start": "2030-01-07T12:00:00Z",
        "planned_end": "2030-01-07T16:00:00Z",
    }
    threads = [
        threading.Thread(target=assign, args=(first, "/api/v1/local-tasks", a_headers, local)),
        threading.Thread(target=assign, args=(second, "/api/v1/trips", b_headers, resources)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(results) == [201, 409]


def test_two_concurrent_reservations_never_exceed_stock(concurrent_app):  # noqa: F811
    """FR-03: two requests for 5 of 8 available pallets; exactly one wins."""
    from datetime import UTC, datetime, timedelta

    application, engine = concurrent_app
    plan, as_of = build(date(2030, 1, 7))
    with Session(engine) as session:
        run(session, plan, date(2030, 1, 7), as_of)
        session.commit()
    first = TestClient(application, base_url="http://127.0.0.1")
    second = TestClient(application, base_url="http://127.0.0.1")
    headers = login(first)
    papers_at(first, headers, "S09", "F03")
    shipment = first.get(f"/api/v1/shipments/{sid('S09')}").json()
    cargo = shipment["cargo_lines"][0]
    start = datetime.now(UTC) - timedelta(hours=3)
    task = post(first, "/api/v1/local-tasks", headers, {
        "title": "Race pickup", "task_type": "PICKUP",
        "planned_start": start.isoformat(), "planned_end": (start + timedelta(hours=1)).isoformat(),
        "driver_id": str(sid("D01")), "vehicle_id": str(sid("V01")),
        "legs": [{"shipment_id": shipment["id"], "cargo_line_id": cargo["id"],
                  "origin_id": str(sid("F03")), "destination_id": str(sid("W01")),
                  "expected_quantity": "6"}],
    }).json()  # fmt: skip
    path = f"/api/v1/local-tasks/{task['id']}"
    post(first, path + "/actions", headers, {"action": "DISPATCH", "version": 1})
    pickup = {"version": 2, "kind": "PICKUP", "quantity": "6", "leg_id": task["legs"][0]["id"],
              "occurred_at": datetime.now(UTC).isoformat()}  # fmt: skip
    post(first, path + "/events", headers, pickup)
    unit = post(first, "/api/v1/warehouse/receipts", headers, {
        "facility_id": str(sid("W01")), "shipment_id": shipment["id"],
        "cargo_line_id": cargo["id"], "leg_id": task["legs"][0]["id"], "quantity": "6",
        "received_at": datetime.now(UTC).isoformat(),
    }).json()  # fmt: skip
    b_headers = login(second, "demo.admin")
    barrier = threading.Barrier(2)
    results = []

    def reserve(client, client_headers):
        barrier.wait(timeout=10)
        path = f"/api/v1/warehouse/units/{unit['id']}/reservations"
        results.append(post(client, path, client_headers, {"quantity": "4", "purpose": "Race"}))

    threads = [
        threading.Thread(target=reserve, args=(first, headers)),
        threading.Thread(target=reserve, args=(second, b_headers)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(r.status_code for r in results) == [201, 409]
    final = first.get(f"/api/v1/warehouse/units/{unit['id']}").json()
    assert (final["reserved"], final["available"]) == ("4.00", "2.00")
