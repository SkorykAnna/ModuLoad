"""Physical quantity and custody across API paths (ADR 0025) on real PostgreSQL."""
# ruff: noqa: F811

import threading
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_admin_concurrency import concurrent_app  # noqa: F401
from test_local_dispatch import post
from test_reference_access import login, workspace  # noqa: F401
from test_trip_plans import direct, put_plan, trip
from test_warehouse import now, picked_leg, receipt

from app.db.inventory_models import HandlingUnit, InventoryMovement, WarehouseReceipt
from app.db.reference_models import AuditEvent
from app.seed_scenarios import build, run, sid

RECEIPTS = "/api/v1/warehouse/receipts"


def counts(sessions, cargo_id):
    with sessions() as session:
        units = session.scalar(
            select(func.count())
            .select_from(HandlingUnit)
            .where(HandlingUnit.cargo_line_id == cargo_id)
        )
        movements = session.scalar(
            select(func.count())
            .select_from(InventoryMovement)
            .join(HandlingUnit, HandlingUnit.id == InventoryMovement.unit_id)
            .where(HandlingUnit.cargo_line_id == cargo_id)
        )
        audits = session.scalar(select(func.count()).select_from(AuditEvent))
    return units, movements, audits


def leg_task(client, headers, shipment, cargo, origin, destination, quantity, unit_id=None,
             crew=False):  # fmt: skip
    start = datetime.now(UTC) - timedelta(hours=3)
    leg = {"shipment_id": shipment["id"], "cargo_line_id": cargo["id"], "origin_id": origin,
           "destination_id": destination, "expected_quantity": quantity}  # fmt: skip
    if unit_id:
        leg["unit_id"] = unit_id
    return post(client, "/api/v1/local-tasks", headers, {
        "title": f"Leg {uuid4().hex[:6]}", "task_type": "TRANSFER" if unit_id else "PICKUP",
        "planned_start": start.isoformat(), "planned_end": (start + timedelta(hours=2)).isoformat(),
        **({"driver_id": str(sid("D02")), "vehicle_id": str(sid("V02"))} if crew else {}),
        "legs": [leg],
    })  # fmt: skip


def direct_receipt(shipment, cargo, quantity, site="W01"):
    body = receipt(shipment, cargo, None, quantity)
    body["facility_id"] = str(sid(site))
    return body


def test_the_same_pallets_cannot_be_received_twice_through_different_paths(workspace):
    """Reproduction: 6 picked on a leg, 6 direct, 6 on the leg = 12 in stock. Now refused."""
    client, sessions = workspace
    headers, shipment, cargo, leg_id = picked_leg(client, sessions)
    before = counts(sessions, cargo["id"])
    refused = post(client, RECEIPTS, headers, direct_receipt(shipment, cargo, "6"))
    assert refused.status_code == 409 and refused.json()["code"] == "QUANTITY_EXCEEDED"
    one = post(client, RECEIPTS, headers, direct_receipt(shipment, cargo, "1"))
    assert one.json()["code"] == "QUANTITY_EXCEEDED"
    assert counts(sessions, cargo["id"]) == before  # no unit, ledger entry or audit event
    # The legitimate path still works, partially and then in full.
    assert post(client, RECEIPTS, headers, receipt(shipment, cargo, leg_id, "4")).status_code == 201
    assert post(client, RECEIPTS, headers, receipt(shipment, cargo, leg_id, "2")).status_code == 201
    extra = post(client, RECEIPTS, headers, receipt(shipment, cargo, leg_id, "1"))
    assert extra.json()["code"] == "NOT_PICKED_UP"
    stock = client.get(f"/api/v1/warehouse/inventory?shipment_id={shipment['id']}").json()
    assert stock["totals"]["on_hand"] == "6.00" and stock["total"] == 2
    # Nothing is left at the shipper for a second local task or an en-route trip pickup.
    origin = {s["id"]: s["location_id"] for s in shipment["stops"]}[cargo["pickup_stop_id"]]
    second = leg_task(client, headers, shipment, cargo, origin, str(sid("W02")), "1")
    assert second.status_code == 409 and second.json()["code"] == "QUANTITY_EXCEEDED"
    t = trip(client, headers)
    en_route = put_plan(client, headers, t["id"], t["version"], ["F03", "F11"],
                        [direct(client, "S09", 0, 1, "1")])  # fmt: skip
    assert en_route.status_code == 409 and en_route.json()["code"] == "QUANTITY_EXCEEDED"


def test_direct_receipt_first_blocks_legs_trips_and_quantity_edits(workspace):
    client, sessions = workspace
    plan, as_of = build(date(2030, 1, 7))
    with sessions() as session:
        run(session, plan, date(2030, 1, 7), as_of)
        session.commit()
    headers = login(client)
    shipment = client.get(f"/api/v1/shipments/{sid('S09')}").json()
    cargo = shipment["cargo_lines"][0]
    origin = {s["id"]: s["location_id"] for s in shipment["stops"]}[cargo["pickup_stop_id"]]
    assert post(client, RECEIPTS, headers, direct_receipt(shipment, cargo, "4")).status_code == 201
    # Two local tasks cannot promise the same 2 remaining pallets.
    assert (
        leg_task(client, headers, shipment, cargo, origin, str(sid("W01")), "2").status_code == 201
    )
    third = leg_task(client, headers, shipment, cargo, origin, str(sid("W01")), "1")
    assert third.json()["code"] == "QUANTITY_EXCEEDED"
    t = trip(client, headers)
    blocked = put_plan(client, headers, t["id"], t["version"], ["F03", "F11"],
                       [direct(client, "S09", 0, 1, "1")])  # fmt: skip
    assert blocked.json()["code"] == "QUANTITY_EXCEEDED"
    # The shipment quantity cannot drop below what already left the shipper.
    full = client.get(f"/api/v1/shipments/{sid('S09')}").json()
    lines = shipment_input(full)["cargo_lines"]
    edited = put_shipment(client, headers, full, cargo_lines=[{**lines[0], "quantity": "5"}])
    assert edited.status_code == 409 and edited.json()["code"] == "CARGO_IN_USE"


def test_quantity_cannot_drop_below_a_trip_promise(workspace):
    client, sessions = workspace
    plan, as_of = build(date(2030, 1, 7))
    with sessions() as session:
        run(session, plan, date(2030, 1, 7), as_of)
        session.commit()
    headers = login(client)
    t = trip(client, headers)
    saved = put_plan(client, headers, t["id"], t["version"], ["F03", "F04"],
                     [direct(client, "S03", 0, 1, "2")])  # fmt: skip
    assert saved.status_code == 200, saved.text
    full = client.get(f"/api/v1/shipments/{sid('S03')}").json()
    lines = shipment_input(full)["cargo_lines"]
    less = put_shipment(client, headers, full, cargo_lines=[{**lines[0], "quantity": "1"}])
    assert less.status_code == 409 and less.json()["code"] == "QUANTITY_COMMITTED"
    more = put_shipment(client, headers, full, cargo_lines=[{**lines[0], "quantity": "3"}])
    assert more.status_code == 200, more.text


def test_transfer_between_warehouses_moves_stock_instead_of_copying_it(workspace):
    client, sessions = workspace
    headers, shipment, cargo, leg_id = picked_leg(client, sessions)
    unit = post(client, RECEIPTS, headers, receipt(shipment, cargo, leg_id, "6")).json()
    w01, w02 = str(sid("W01")), str(sid("W02"))
    without_unit = leg_task(client, headers, shipment, cargo, w01, w02, "6")
    assert without_unit.status_code == 422 and without_unit.json()["code"] == "UNIT_REQUIRED"
    transfer = leg_task(client, headers, shipment, cargo, w01, w02, "6", unit["id"], crew=True)
    assert transfer.status_code == 201, transfer.text
    hu = client.get(f"/api/v1/warehouse/units/{unit['id']}").json()
    assert (hu["on_hand"], hu["reserved"], hu["available"]) == ("6.00", "6.00", "0.00")
    task = transfer.json()
    path = f"/api/v1/local-tasks/{task['id']}"
    post(client, path + "/actions", headers, {"action": "DISPATCH", "version": 1})
    pickup = {"version": 2, "kind": "PICKUP", "occurred_at": now(),
              "leg_id": task["legs"][0]["id"], "quantity": "6"}  # fmt: skip
    assert post(client, path + "/events", headers, pickup).status_code == 201
    hu = client.get(f"/api/v1/warehouse/units/{unit['id']}").json()
    assert hu["on_hand"] == "0.00"
    arrival = receipt(shipment, cargo, task["legs"][0]["id"], "6")
    arrival["facility_id"] = w02
    assert post(client, RECEIPTS, headers, arrival).status_code == 201
    stock = client.get(f"/api/v1/warehouse/inventory?shipment_id={shipment['id']}").json()
    assert stock["totals"]["on_hand"] == "6.00"  # moved, not duplicated
    # The stock at W02 still cannot be topped up by a direct receipt.
    again = post(client, RECEIPTS, headers, direct_receipt(shipment, cargo, "6", "W02"))
    assert again.json()["code"] == "QUANTITY_EXCEEDED"


def test_cancelled_transfer_returns_the_reservation(workspace):
    client, sessions = workspace
    headers, shipment, cargo, leg_id = picked_leg(client, sessions)
    unit = post(client, RECEIPTS, headers, receipt(shipment, cargo, leg_id, "6")).json()
    task = leg_task(client, headers, shipment, cargo, str(sid("W01")), str(sid("W02")), "4",
                    unit["id"]).json()  # fmt: skip
    path = f"/api/v1/local-tasks/{task['id']}"
    cancelled = post(client, path + "/actions", headers,
                     {"action": "CANCEL", "version": 1, "reason": "Plan changed"})  # fmt: skip
    assert cancelled.status_code == 200, cancelled.text
    hu = client.get(f"/api/v1/warehouse/units/{unit['id']}").json()
    assert hu["available"] == "6.00"


def test_concurrent_direct_receipts_have_one_winner(concurrent_app):  # noqa: F811
    application, engine = concurrent_app
    plan, as_of = build(date(2030, 1, 7))
    with Session(engine) as session:
        run(session, plan, date(2030, 1, 7), as_of)
        session.commit()
    first = TestClient(application, base_url="http://127.0.0.1")
    second = TestClient(application, base_url="http://127.0.0.1")
    a_headers, b_headers = login(first), login(second, "demo.dispatcher")
    shipment = first.get(f"/api/v1/shipments/{sid('S09')}").json()
    cargo = shipment["cargo_lines"][0]
    origin = {s["id"]: s["location_id"] for s in shipment["stops"]}[cargo["pickup_stop_id"]]
    barrier = threading.Barrier(2)
    results = []

    def receive(client, headers):
        barrier.wait(timeout=10)
        results.append(post(client, RECEIPTS, headers, direct_receipt(shipment, cargo, "6")))

    def plan_leg(client, headers):
        barrier.wait(timeout=10)
        results.append(leg_task(client, headers, shipment, cargo, origin, str(sid("W01")), "6"))

    threads = [
        threading.Thread(target=receive, args=(first, a_headers)),
        threading.Thread(target=plan_leg, args=(second, b_headers)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(r.status_code for r in results) == [201, 409]
    with Session(engine) as session:
        received = session.scalar(
            select(func.coalesce(func.sum(WarehouseReceipt.quantity), 0)).where(
                WarehouseReceipt.cargo_line_id == cargo["id"]
            )
        )
        units = session.scalar(
            select(func.count())
            .select_from(HandlingUnit)
            .where(HandlingUnit.cargo_line_id == cargo["id"])
        )
    assert (received, units) in {(0, 0), (6, 1)}


def shipment_input(full):
    """The PUT body from a GET: the same records, in the shape the input accepts."""
    from app.shipments import CargoInput, ReferenceInput, ShipmentInput, StopInput

    index = {stop["id"]: i for i, stop in enumerate(full["stops"])}
    stops = []
    for stop in full["stops"]:
        window = stop.get("appointment") or {}
        appointment = {k: window.get(k) for k in ("kind", "local_start", "local_end", "timezone",
                                                   "raw")} if window else {}  # fmt: skip
        fields = {k: stop.get(k) for k in StopInput.model_fields if k != "appointment"}
        stops.append({**fields, "appointment": appointment})
    lines = [
        {**{k: line.get(k) for k in CargoInput.model_fields
            if k not in ("pickup_stop", "delivery_stop")},
         "pickup_stop": index[line["pickup_stop_id"]],
         "delivery_stop": index[line["delivery_stop_id"]]}
        for line in full["cargo_lines"]
    ]  # fmt: skip
    references = [{k: r.get(k) for k in ReferenceInput.model_fields} for r in full["references"]]
    body = {k: full.get(k) for k in ShipmentInput.model_fields
            if k not in ("references", "stops", "cargo_lines")}  # fmt: skip
    return {**body, "references": references, "stops": stops, "cargo_lines": lines}


def put_shipment(client, headers, full, **changes):
    body = shipment_input(full)
    body.update(changes)
    return client.put(f"/api/v1/shipments/{full['id']}",
                      headers={**headers, "Idempotency-Key": str(uuid4())}, json=body)  # fmt: skip
