"""Trip load plans (master spec FR-04, plan R6 step 4) on real PostgreSQL."""
# ruff: noqa: F811

from datetime import date

from test_documents import papers_at
from test_local_dispatch import post
from test_reference_access import login, workspace  # noqa: F401
from test_warehouse import picked_leg, receipt

from app.seed_scenarios import build, run, sid


def seeded(client, sessions):
    plan, as_of = build(date(2030, 1, 7))
    with sessions() as session:
        run(session, plan, date(2030, 1, 7), as_of)
        session.commit()
    return login(client)


def trip(client, headers, driver="D08", vehicle="V08"):
    created = post(client, "/api/v1/trips", headers,
                   {"driver_id": str(sid(driver)), "vehicle_id": str(sid(vehicle))})  # fmt: skip
    assert created.status_code == 201, created.text
    return created.json()


def cargo(client, code, commodity=""):
    shipment = client.get(f"/api/v1/shipments/{sid(code)}").json()
    line = next(c for c in shipment["cargo_lines"] if commodity in (c["commodity"] or ""))
    return shipment["id"], line["id"]


def put_plan(client, headers, trip_id, version, stops, allocations):
    return client.put(
        f"/api/v1/trips/{trip_id}/plan",
        headers=headers,
        json={"version": version, "stops": [{"location_id": str(sid(code))} for code in stops],
              "allocations": allocations},
    )  # fmt: skip


def direct(client, code, pickup, delivery, quantity, commodity=""):
    shipment_id, line_id = cargo(client, code, commodity)
    return {"shipment_id": shipment_id, "cargo_line_id": line_id, "pickup_stop": pickup,
            "delivery_stop": delivery, "quantity": quantity}  # fmt: skip


def test_three_shipments_segments_publish_dispatch_and_conservation(workspace):
    client, sessions = workspace
    headers = seeded(client, sessions)
    t = trip(client, headers)
    # F02 pick S01 + S04-B · F01 drop S01, pick S04-A · F03 pick S03 · F05 drop S04 · F04 drop S03
    allocations = [
        direct(client, "S01", 0, 1, "1"),
        direct(client, "S04", 0, 3, "2", "Line B"),
        direct(client, "S04", 1, 3, "1", "Line A"),
        direct(client, "S03", 2, 4, "2"),
    ]
    saved = put_plan(client, headers, t["id"], t["version"],
                     ["F02", "F01", "F03", "F05", "F04"], allocations)  # fmt: skip
    assert saved.status_code == 200, saved.text
    plan = saved.json()
    assert plan["plan_state"] == "DRAFT" and plan["cargo_unit"] == "V08 Straight truck"
    # The delivery at F01 frees the crate's weight; the next pickups use that space.
    assert [s["weight_lb"] for s in plan["segments"]] == [
        "1900.00",
        "2000.00",
        "3600.00",
        "1600.00",
    ]
    assert {s["status"] for s in plan["segments"]} == {"OK"} and plan["blockers"] == []
    # The plan blocks dispatch until it is published.
    blocked = client.patch(f"/api/v1/trips/{t['id']}", headers=headers,
                           json={"version": plan["version"], "status": "DISPATCHED"})  # fmt: skip
    assert blocked.status_code == 409 and blocked.json()["code"] == "PLAN_NOT_PUBLISHED"
    # The same S03 freight cannot be promised to a second trip.
    other = trip(client, headers, "D09", "V09")
    twice = put_plan(client, headers, other["id"], other["version"], ["F03", "F04"],
                     [direct(client, "S03", 0, 1, "1")])  # fmt: skip
    assert twice.status_code == 409 and twice.json()["code"] == "QUANTITY_EXCEEDED"
    wrong_order = put_plan(client, headers, other["id"], other["version"], ["F03", "F04"],
                           [direct(client, "S03", 1, 0, "1")])  # fmt: skip
    assert wrong_order.json()["code"] == "STOP_ORDER"
    published = client.post(f"/api/v1/trips/{t['id']}/plan/publish", headers=headers,
                            json={"version": plan["version"]})  # fmt: skip
    assert published.status_code == 200, published.text
    assert (published.json()["plan_state"], published.json()["plan_revision"]) == ("PUBLISHED", 1)
    revision = client.get(f"/api/v1/trips/{t['id']}/plan/revisions/1").json()
    assert [a["quantity"] for a in revision["allocations"]] == [
        a["quantity"] for a in published.json()["allocations"]
    ]
    # Freight of the first stop (F02: S01 and S04-B) is confirmed on board before dispatch,
    # once the shippers' BOLs and cargo photos are on file.
    papers_at(client, headers, "S01", "F02")
    papers_at(client, headers, "S04", "F02")
    version = published.json()["version"]
    for row in published.json()["allocations"]:
        if row["pickup_stop"] == 0:
            body = {"allocation_id": row["id"], "kind": "PICKUP", "quantity": row["quantity"],
                    "occurred_at": "2026-01-05T15:00:00+00:00"}  # fmt: skip
            picked = post(client, f"/api/v1/trips/{t['id']}/execution/events", headers, body)
            assert picked.status_code == 201, picked.text
            version = picked.json()["version"]
    dispatched = client.patch(f"/api/v1/trips/{t['id']}", headers=headers,
                              json={"version": version, "status": "DISPATCHED"})  # fmt: skip

    assert dispatched.status_code == 200, dispatched.text
    final = put_plan(client, headers, t["id"], dispatched.json()["version"], ["F03", "F04"], [])
    assert final.status_code == 409 and final.json()["code"] == "PLAN_LOCKED"


def test_overweight_segment_blocks_publish(workspace):
    client, sessions = workspace
    headers = seeded(client, sessions)
    t = trip(client, headers, "D01", "V01")  # cargo van, 2,500 lb payload
    plan = put_plan(
        client,
        headers,
        t["id"],
        t["version"],
        ["F01", "F03", "F05", "F04"],
        [direct(client, "S04", 0, 2, "1", "Line A"), direct(client, "S03", 1, 3, "2")],
    ).json()
    assert [s["status"] for s in plan["segments"]] == ["OK", "OK", "OK"]
    plan = put_plan(client, headers, t["id"], plan["version"], ["F02", "F03", "F05", "F04"],
                    [direct(client, "S04", 0, 2, "2", "Line B"),
                     direct(client, "S03", 1, 3, "2")]).json()  # fmt: skip
    assert plan["segments"][1]["status"] == "OVER"
    refused = client.post(f"/api/v1/trips/{t['id']}/plan/publish", headers=headers,
                          json={"version": plan["version"]})  # fmt: skip
    assert refused.status_code == 409 and refused.json()["code"] == "PLAN_BLOCKED"


def test_warehouse_units_one_trip_at_a_time_and_cancel_restores_stock(workspace):
    client, sessions = workspace
    headers, shipment, line, leg_id = picked_leg(client, sessions)
    unit = post(client, "/api/v1/warehouse/receipts", headers,
                receipt(shipment, line, leg_id, "6")).json()  # fmt: skip
    allocation = {
        "shipment_id": shipment["id"],
        "cargo_line_id": line["id"],
        "unit_id": unit["id"],
        "pickup_stop": 0,
        "delivery_stop": 1,
        "quantity": "4",
    }
    first = trip(client, headers)
    plan = put_plan(client, headers, first["id"], first["version"], ["W01", "F11"], [allocation])
    assert plan.status_code == 200, plan.text
    assert plan.json()["allocations"][0]["unit_label"] == unit["label"]
    stock = client.get(f"/api/v1/warehouse/units/{unit['id']}").json()
    assert (stock["reserved"], stock["available"]) == ("4.00", "2.00")
    reservation = stock["reservations"][0]
    assert reservation["purpose"] == f"Trip {first['trip_number']}"
    assert post(client, f"/api/v1/warehouse/reservations/{reservation['id']}/release", headers,
                {"reason": "x"}).json()["code"] == "RESERVED_FOR_TRIP"  # fmt: skip
    second = trip(client, headers, "D09", "V09")
    taken = put_plan(client, headers, second["id"], second["version"], ["W01", "F11"],
                     [{**allocation, "quantity": "3"}])  # fmt: skip
    assert taken.status_code == 409 and taken.json()["code"] == "QUANTITY_EXCEEDED"
    elsewhere = put_plan(client, headers, second["id"], second["version"], ["F03", "F11"],
                         [{**allocation, "quantity": "1"}])  # fmt: skip
    assert elsewhere.json()["code"] == "PICKUP_MISMATCH"
    # Changing the quantity swaps the reservation; cancelling the trip returns all stock.
    smaller = put_plan(client, headers, first["id"], plan.json()["version"], ["W01", "F11"],
                       [{**allocation, "id": plan.json()["allocations"][0]["id"],
                         "quantity": "2"}])  # fmt: skip
    assert client.get(f"/api/v1/warehouse/units/{unit['id']}").json()["available"] == "4.00"
    cancelled = client.patch(
        f"/api/v1/trips/{first['id']}",
        headers=headers,
        json={"version": smaller.json()["version"], "status": "CANCELLED"},
    )
    assert cancelled.status_code == 200, cancelled.text
    after = client.get(f"/api/v1/warehouse/units/{unit['id']}").json()
    assert (after["on_hand"], after["reserved"], after["available"]) == ("6.00", "0.00", "6.00")
    client.cookies.clear()
    viewer = login(client, "demo.viewer")
    assert client.get(f"/api/v1/trips/{first['id']}/plan").status_code == 200
    assert put_plan(client, viewer, second["id"], second["version"], [], []).status_code == 403
