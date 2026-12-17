"""Trip execution (master spec FR-05 / FR-07, plan R6 step 5) on real PostgreSQL."""
# ruff: noqa: F811

from datetime import UTC, datetime

from test_documents import papers_at
from test_local_dispatch import post
from test_reference_access import login, workspace  # noqa: F401
from test_trip_plans import direct, put_plan, trip
from test_warehouse import picked_leg, receipt

from app.seed_scenarios import sid


def now() -> str:
    return datetime.now(UTC).isoformat()


def event(client, headers, trip_id, allocation, kind, quantity, **extra):
    body = {"allocation_id": allocation, "kind": kind, "quantity": quantity,
            "occurred_at": now(), **extra}  # fmt: skip
    return post(client, f"/api/v1/trips/{trip_id}/execution/events", headers, body)


def patch(client, headers, trip_id, version, status):
    return client.patch(f"/api/v1/trips/{trip_id}", headers=headers,
                        json={"version": version, "status": status})  # fmt: skip


def test_load_dispatch_deliver_refuse_return_complete_and_pod(workspace):
    client, sessions = workspace
    headers, shipment, line, leg_id = picked_leg(client, sessions)
    unit = post(client, "/api/v1/warehouse/receipts", headers,
                receipt(shipment, line, leg_id, "6")).json()  # fmt: skip
    t = trip(client, headers)
    stock = {"shipment_id": shipment["id"], "cargo_line_id": line["id"], "unit_id": unit["id"],
             "pickup_stop": 0, "delivery_stop": 2, "quantity": "6"}  # fmt: skip
    plan = put_plan(client, headers, t["id"], t["version"], ["W01", "F03", "F11", "F04"],
                    [stock, direct(client, "S03", 1, 3, "2")]).json()  # fmt: skip
    plan = client.post(f"/api/v1/trips/{t['id']}/plan/publish", headers=headers,
                       json={"version": plan["version"]}).json()  # fmt: skip
    a = next(row["id"] for row in plan["allocations"] if row["source"] == "WAREHOUSE")
    b = next(row["id"] for row in plan["allocations"] if row["source"] == "EN_ROUTE")
    # Nothing leaves before the first stop's freight is confirmed on board.
    early = patch(client, headers, t["id"], plan["version"], "DISPATCHED")
    assert early.status_code == 409 and early.json()["code"] == "LOAD_NOT_CONFIRMED"
    loaded = event(client, headers, t["id"], a, "LOAD", "4")
    assert loaded.status_code == 201, loaded.text
    hu = client.get(f"/api/v1/warehouse/units/{unit['id']}").json()
    assert (hu["on_hand"], hu["reserved"], hu["available"]) == ("2.00", "2.00", "0.00")
    assert event(client, headers, t["id"], a, "LOAD", "3").json()["code"] == "QUANTITY_EXCEEDED"
    assert event(client, headers, t["id"], a, "PICKUP", "1").json()["code"] == "KIND_INVALID"
    assert event(client, headers, t["id"], a, "DELIVER", "1").json()["code"] == "NOT_DISPATCHED"
    replan = put_plan(client, headers, t["id"], loaded.json()["version"], ["W01", "F11"], [])
    assert replan.json()["code"] == "PLAN_IN_EXECUTION"
    full = event(client, headers, t["id"], a, "LOAD", "2").json()
    hu = client.get(f"/api/v1/warehouse/units/{unit['id']}").json()
    assert hu["on_hand"] == "0.00" and hu["reservations"][0]["state"] == "CONSUMED"
    dispatched = patch(client, headers, t["id"], full["version"], "DISPATCHED")
    assert dispatched.status_code == 200, dispatched.text
    view = client.get(f"/api/v1/trips/{t['id']}/execution").json()
    manifest = view["manifest"]
    assert manifest["plan_revision"] == 1
    on_board = {x["id"]: x["progress"]["loaded"] for x in manifest["allocations"]}
    assert on_board == {a: "6.00", b: "0.00"}
    # En route and at the consignee: 5 delivered, 1 refused stays on board.
    unpapered = event(client, headers, t["id"], b, "PICKUP", "2")
    assert unpapered.status_code == 409 and unpapered.json()["code"] == "DOCUMENTS_REQUIRED"
    papers_at(client, headers, "S03", "F03")
    assert event(client, headers, t["id"], b, "PICKUP", "2").status_code == 201
    delivered = event(client, headers, t["id"], a, "DELIVER", "5")
    assert delivered.json()["status"] == "IN_PROGRESS"
    assert event(client, headers, t["id"], a, "REFUSE", "1").json()["code"] == "NOTES_REQUIRED"
    refused = event(client, headers, t["id"], a, "REFUSE", "1", notes="Wrong label")
    assert refused.status_code == 201
    row = next(x for x in refused.json()["allocations"] if x["id"] == a)
    assert (row["progress"]["on_board"], row["progress"]["refused"]) == ("1.00", "1.00")
    blocked = patch(client, headers, t["id"], refused.json()["version"], "COMPLETED")
    assert blocked.status_code == 409 and blocked.json()["code"] == "FREIGHT_ON_BOARD"
    back = event(client, headers, t["id"], a, "RETURN", "1", notes="Refused at Maple Retail",
                 return_to=str(sid("W01")))  # fmt: skip
    assert back.status_code == 201, back.text
    stock_now = client.get(f"/api/v1/warehouse/inventory?facility_id={sid('W01')}").json()
    assert stock_now["totals"]["hold"] == "1.00" and stock_now["totals"]["available"] == "0.00"
    event(client, headers, t["id"], b, "DELIVER", "1")
    short = event(client, headers, t["id"], b, "SHORT", "1", notes="One pallet missing")
    done = patch(client, headers, t["id"], short.json()["version"], "COMPLETED")
    assert done.status_code == 200, done.text
    final = client.get(f"/api/v1/trips/{t['id']}/execution").json()
    assert final["on_board"] == "0.00"
    # The manifest is the picture at dispatch; later deliveries never rewrite it.
    assert final["manifest"] == manifest
    # Delivery and POD are separate facts; nothing marks the shipment delivered by itself.
    before = client.get(f"/api/v1/shipments/{shipment['id']}").json()["status"]
    pod = post(client, f"/api/v1/shipments/{shipment['id']}/pods", headers,
               {"received_at": now(), "document_reference": "POD-DEMO-1"})  # fmt: skip
    assert pod.status_code == 201
    pods = client.get(f"/api/v1/shipments/{shipment['id']}/pods").json()["items"]
    assert [p["document_reference"] for p in pods] == ["POD-DEMO-1"]
    assert client.get(f"/api/v1/shipments/{shipment['id']}").json()["status"] == before
    client.cookies.clear()
    viewer = login(client, "demo.viewer")
    assert client.get(f"/api/v1/trips/{t['id']}/execution").status_code == 200
    assert event(client, viewer, t["id"], b, "DELIVER", "1").status_code == 403
