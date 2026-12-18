"""Local dispatch acceptance on a real, transaction-isolated PostgreSQL schema."""
# ruff: noqa: F811

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from test_documents import papers_at
from test_reference_access import login, workspace  # noqa: F401

from app.seed_scenarios import build, run, sid


def setup(client, sessions):
    plan, as_of = build(date(2030, 1, 7))
    with sessions() as session:
        run(session, plan, date(2030, 1, 7), as_of)
        session.commit()
    headers = login(client)
    start = datetime.now(UTC) - timedelta(hours=2)
    task = {
        "title": "Synthetic local pickup",
        "task_type": "MAINTENANCE",
        "planned_start": start.isoformat(),
        "planned_end": (start + timedelta(hours=4)).isoformat(),
        "driver_id": str(sid("D01")),
        "vehicle_id": str(sid("V01")),
    }
    return headers, task


def post(client, path, headers, payload, key=None):
    return client.post(
        path, headers={**headers, "Idempotency-Key": key or str(uuid4())}, json=payload
    )


def test_maintenance_overlap_trip_guard_versions_and_retry(workspace):
    client, sessions = workspace
    headers, payload = setup(client, sessions)
    created = post(client, "/api/v1/local-tasks", headers, payload, "create-task")
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["state"] == "ASSIGNED" and task["legs"] == [] and task["events"] == []
    assert post(client, "/api/v1/local-tasks", headers, payload, "create-task").json() == task
    assert post(client, "/api/v1/local-tasks", headers, payload).status_code == 409
    trip = post(
        client,
        "/api/v1/trips",
        headers,
        {"driver_id": payload["driver_id"], "vehicle_id": payload["vehicle_id"]},
    )
    assert trip.status_code == 409 and trip.json()["code"] == "RESOURCE_BOOKED"
    path = f"/api/v1/local-tasks/{task['id']}/actions"
    dispatched = post(client, path, headers, {"action": "DISPATCH", "version": 1})
    assert dispatched.status_code == 200 and dispatched.json()["events"] == []
    assert post(client, path, headers, {"action": "DISPATCH", "version": 1}).status_code == 409
    assert (
        post(
            client, path, headers, {"action": "CANCEL", "version": 2, "reason": "Too late"}
        ).status_code
        == 409
    )
    event = {"kind": "COMPLETE", "version": 2, "occurred_at": datetime.now(UTC).isoformat()}
    finished = post(client, f"/api/v1/local-tasks/{task['id']}/events", headers, event, "complete")
    assert finished.status_code == 201, finished.text
    assert finished.json()["state"] == "COMPLETED"
    assert (
        post(client, f"/api/v1/local-tasks/{task['id']}/events", headers, event, "complete").json()
        == finished.json()
    )
    assert post(client, "/api/v1/local-tasks", headers, payload).status_code == 201
    client.cookies.clear()
    viewer = login(client, "demo.viewer")
    assert client.get("/api/v1/local-tasks").status_code == 200
    assert post(client, "/api/v1/local-tasks", viewer, payload).status_code == 403


def test_partial_pickup_remains_pending_no_actuals_from_plan(workspace):
    client, sessions = workspace
    headers, payload = setup(client, sessions)
    shipment = client.get(f"/api/v1/shipments/{sid('S01')}").json()
    cargo = shipment["cargo_lines"][0]
    locations = {stop["id"]: stop["location_id"] for stop in shipment["stops"]}
    payload.update(
        task_type="PICKUP",
        legs=[
            {
                "shipment_id": shipment["id"],
                "cargo_line_id": cargo["id"],
                "origin_id": locations[cargo["pickup_stop_id"]],
                "destination_id": locations[cargo["delivery_stop_id"]],
                "expected_quantity": cargo["quantity"],
            }
        ],
    )
    created = post(client, "/api/v1/local-tasks", headers, payload)
    assert created.status_code == 201, created.text
    task = created.json()
    path = f"/api/v1/local-tasks/{task['id']}"
    assert task["legs"][0]["picked_quantity"] == "0"
    post(client, path + "/actions", headers, {"action": "DISPATCH", "version": 1})
    # A local pickup at the shipper needs the stop's BOL and cargo photo, like any pickup.
    early = {"version": 2, "kind": "PICKUP", "occurred_at": datetime.now(UTC).isoformat(),
             "leg_id": task["legs"][0]["id"], "quantity": "0.5"}  # fmt: skip
    refused = post(client, path + "/events", headers, early)
    assert refused.status_code == 409 and refused.json()["code"] == "DOCUMENTS_REQUIRED"
    papers_at(client, headers, "S01", "F02")
    actual = {
        "version": 2,
        "kind": "PICKUP",
        "occurred_at": datetime.now(UTC).isoformat(),
        "leg_id": task["legs"][0]["id"],
        "quantity": "0.5",
    }
    picked = post(client, path + "/events", headers, actual, "pickup")
    assert picked.status_code == 201, picked.text
    assert picked.json()["state"] == "IN_PROGRESS"
    assert post(client, path + "/events", headers, actual, "pickup").json() == picked.json()
    excessive = {**actual, "version": 3, "quantity": cargo["quantity"]}
    assert post(client, path + "/events", headers, excessive).status_code == 409
    complete = {"kind": "COMPLETE", "version": 3, "occurred_at": datetime.now(UTC).isoformat()}
    assert post(client, path + "/events", headers, complete).json()["code"] == "PARTIAL_PICKUP"
    failed = post(
        client,
        path + "/events",
        headers,
        {**complete, "kind": "FAIL", "notes": "Remainder unavailable; rebook required."},
    )
    assert failed.status_code == 201 and failed.json()["state"] == "FAILED"
    unchanged = client.get(f"/api/v1/shipments/{shipment['id']}").json()
    assert unchanged["status"] == shipment["status"]
    assert unchanged["version"] == shipment["version"]


def test_unscheduled_trip_blocks_local_assignment(workspace):
    client, sessions = workspace
    headers, payload = setup(client, sessions)
    trip = post(
        client,
        "/api/v1/trips",
        headers,
        {"driver_id": payload["driver_id"], "vehicle_id": payload["vehicle_id"]},
    )
    assert trip.status_code == 201
    assert post(client, "/api/v1/local-tasks", headers, payload).json()["code"] == "RESOURCE_BOOKED"
    payload["driver_id"] = str(uuid4())
    assert (
        post(client, "/api/v1/local-tasks", headers, payload).json()["code"] == "REFERENCE_INVALID"
    )
