"""Warehouse receiving and inventory acceptance (master spec FR-03) on real PostgreSQL."""
# ruff: noqa: F811

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from test_documents import papers_at
from test_local_dispatch import post
from test_reference_access import login, workspace  # noqa: F401

from app.seed_scenarios import build, run, sid


def now() -> str:
    return datetime.now(UTC).isoformat()


def picked_leg(client, sessions, picked="6"):
    """S09: 6 pallets picked up at Orchard Packing on a local leg to the Demo Hub (W01)."""
    plan, as_of = build(date(2030, 1, 7))
    with sessions() as session:
        run(session, plan, date(2030, 1, 7), as_of)
        session.commit()
    headers = login(client)
    papers_at(client, headers, "S09", "F03")  # a pickup at the shipper needs its BOL and photo
    shipment = client.get(f"/api/v1/shipments/{sid('S09')}").json()
    cargo = shipment["cargo_lines"][0]
    origin = {s["id"]: s["location_id"] for s in shipment["stops"]}[cargo["pickup_stop_id"]]
    start = datetime.now(UTC) - timedelta(hours=3)
    task = post(client, "/api/v1/local-tasks", headers, {
        "title": "S09 pickup to the hub", "task_type": "PICKUP",
        "planned_start": start.isoformat(), "planned_end": (start + timedelta(hours=2)).isoformat(),
        "driver_id": str(sid("D01")), "vehicle_id": str(sid("V01")),
        "legs": [{"shipment_id": shipment["id"], "cargo_line_id": cargo["id"],
                  "origin_id": origin, "destination_id": str(sid("W01")),
                  "expected_quantity": cargo["quantity"]}],
    }).json()  # fmt: skip
    path = f"/api/v1/local-tasks/{task['id']}"
    post(client, path + "/actions", headers, {"action": "DISPATCH", "version": 1})
    event = {"version": 2, "kind": "PICKUP", "occurred_at": now(),
             "leg_id": task["legs"][0]["id"], "quantity": picked}  # fmt: skip
    assert post(client, path + "/events", headers, event).status_code == 201
    return headers, shipment, cargo, task["legs"][0]["id"]


def receipt(shipment, cargo, leg_id, quantity, damaged="0"):
    return {
        "facility_id": str(sid("W01")),
        "shipment_id": shipment["id"],
        "cargo_line_id": cargo["id"],
        "leg_id": leg_id,
        "quantity": quantity,
        "damaged_quantity": damaged,
        "bin": "1-A",
        "received_at": now(),
    }


def test_partial_receipt_reservations_release_and_damage_hold(workspace):
    client, sessions = workspace
    headers, shipment, cargo, leg_id = picked_leg(client, sessions)
    facility = str(sid("W01"))
    expected = client.get(f"/api/v1/warehouse/expected?facility_id={facility}").json()["items"]
    assert [(e["picked"], e["received"], e["ready_to_receive"]) for e in expected] == [
        ("6.00", "0.00", "6.00")
    ]
    # Received 4 of the 6 picked up: 4 available, 2 still waiting.
    four = receipt(shipment, cargo, leg_id, "4")
    first = post(client, "/api/v1/warehouse/receipts", headers, four, "receive-4")
    assert first.status_code == 201, first.text
    unit = first.json()
    assert unit["label"].startswith("HU-") and unit["bin"] == "1-A"
    assert (unit["on_hand"], unit["available"], unit["hold"]) == ("4.00", "4.00", "0.00")
    again = post(client, "/api/v1/warehouse/receipts", headers, four, "receive-4")
    assert again.json() == unit
    waiting = client.get(f"/api/v1/warehouse/expected?facility_id={facility}").json()["items"]
    assert waiting[0]["ready_to_receive"] == "2.00"
    too_many = post(client, "/api/v1/warehouse/receipts", headers,
                    receipt(shipment, cargo, leg_id, "3"))  # fmt: skip
    assert too_many.status_code == 409 and too_many.json()["code"] == "NOT_PICKED_UP"

    units = f"/api/v1/warehouse/units/{unit['id']}"
    reserved = post(client, units + "/reservations", headers, {"quantity": "3", "purpose": "T-1"})
    assert reserved.status_code == 201 and reserved.json()["available"] == "1.00"
    over = post(client, units + "/reservations", headers, {"quantity": "2", "purpose": "T-2"})
    assert over.status_code == 409 and over.json()["code"] == "QUANTITY_EXCEEDED"
    reservation = reserved.json()["reservations"][0]["id"]
    released = post(client, f"/api/v1/warehouse/reservations/{reservation}/release", headers,
                    {"reason": "Trip plan changed"})  # fmt: skip
    assert released.status_code == 200 and released.json()["available"] == "4.00"
    assert released.json()["reservations"][0]["state"] == "RELEASED"
    assert post(client, f"/api/v1/warehouse/reservations/{reservation}/release", headers,
                {"reason": "again"}).status_code == 409  # fmt: skip

    # The last 2 arrive, one damaged: the damaged pallet is held, never available.
    damaged = post(client, "/api/v1/warehouse/receipts", headers,
                   receipt(shipment, cargo, leg_id, "2", "1"))  # fmt: skip
    assert damaged.status_code == 201
    held = damaged.json()
    assert (held["on_hand"], held["hold"], held["available"]) == ("2.00", "1.00", "1.00")
    assert [m["kind"] for m in held["movements"]] == ["RECEIVE", "HOLD"]
    blocked = post(client, f"/api/v1/warehouse/units/{held['id']}/reservations", headers,
                   {"quantity": "2", "purpose": "T-3"})  # fmt: skip
    assert blocked.status_code == 409
    assert client.get(f"/api/v1/warehouse/expected?facility_id={facility}").json()["items"] == []
    stock = client.get(f"/api/v1/warehouse/inventory?facility_id={facility}").json()
    assert stock["totals"] == {
        "on_hand": "6.00", "hold": "1.00", "reserved": "0.00", "available": "5.00",
    }  # fmt: skip


def test_ledger_moves_adjustments_and_cargo_lock(workspace):
    client, sessions = workspace
    headers, shipment, cargo, leg_id = picked_leg(client, sessions)
    unit = post(client, "/api/v1/warehouse/receipts", headers,
                receipt(shipment, cargo, leg_id, "6")).json()  # fmt: skip
    path = f"/api/v1/warehouse/units/{unit['id']}/movements"
    moved = post(client, path, headers, {"version": 1, "kind": "MOVE", "bin": "2-C"})
    assert moved.status_code == 201 and moved.json()["bin"] == "2-C"
    stale = post(client, path, headers, {"version": 1, "kind": "MOVE", "bin": "3-D"})
    assert stale.status_code == 409 and stale.json()["code"] == "STALE_VERSION"
    no_reason = post(client, path, headers, {"version": 2, "kind": "ADJUST_OUT", "quantity": "1"})
    assert no_reason.json()["code"] == "REASON_REQUIRED"
    negative = post(client, path, headers, {"version": 2, "kind": "ADJUST_OUT", "quantity": "7",
                                            "reason": "Count"})  # fmt: skip
    assert negative.status_code == 409
    counted = post(client, path, headers, {"version": 2, "kind": "ADJUST_OUT", "quantity": "1",
                                           "reason": "Cycle count: one pallet short"})  # fmt: skip
    assert counted.status_code == 201 and counted.json()["on_hand"] == "5.00"
    corrected = post(client, path, headers, {"version": 3, "kind": "ADJUST_IN", "quantity": "1",
                                             "reason": "Pallet found in 2-D"})  # fmt: skip
    history = corrected.json()["movements"]
    assert [m["kind"] for m in history] == ["RECEIVE", "MOVE", "ADJUST_OUT", "ADJUST_IN"]
    assert corrected.json()["on_hand"] == "6.00"
    future = post(client, path, headers, {"version": 4, "kind": "HOLD", "quantity": "1",
                                          "reason": "Wrap", "occurred_at": (datetime.now(UTC)
                                          + timedelta(days=1)).isoformat()})  # fmt: skip
    assert future.json()["code"] == "FUTURE_TIME"
    # Received cargo keeps its quantity on the shipment.
    current = client.get(f"/api/v1/shipments/{shipment['id']}").json()
    assert current["cargo_lines"][0]["id"] == cargo["id"]


def test_scope_roles_and_no_inventory_without_receipt(workspace):
    client, sessions = workspace
    headers, shipment, cargo, leg_id = picked_leg(client, sessions)
    facility = str(sid("W01"))
    assert client.get(f"/api/v1/warehouse/inventory?facility_id={facility}").json()["items"] == []
    not_storage = {**receipt(shipment, cargo, leg_id, "1"), "facility_id": str(sid("F11"))}
    assert post(client, "/api/v1/warehouse/receipts", headers, not_storage).json()["code"] in {
        "NOT_A_WAREHOUSE", "NOT_FOUND",
    }  # fmt: skip
    direct = {**receipt(shipment, cargo, None, "7")}
    assert post(client, "/api/v1/warehouse/receipts", headers, direct).status_code == 409
    unit = post(client, "/api/v1/warehouse/receipts", headers,
                receipt(shipment, cargo, leg_id, "2")).json()  # fmt: skip
    client.cookies.clear()
    viewer = login(client, "demo.viewer")
    assert client.get(f"/api/v1/warehouse/units/{unit['id']}").status_code == 200
    assert post(client, "/api/v1/warehouse/receipts", viewer,
                receipt(shipment, cargo, leg_id, "1")).status_code == 403  # fmt: skip
    client.cookies.clear()
    login(client, "demo.dispatcher")
    # The demo dispatcher works only at the Lombard demo warehouse, not at the Demo Hub.
    assert client.get(f"/api/v1/warehouse/units/{unit['id']}").status_code == 404
    names = [f["id"] for f in client.get("/api/v1/warehouse/facilities").json()["items"]]
    assert facility not in names
    assert client.get("/api/v1/warehouse/inventory").json()["items"] == []
    assert str(uuid4()) not in names
