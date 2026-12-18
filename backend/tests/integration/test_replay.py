"""Idempotent replay re-checks current access (ADR 0025) on real PostgreSQL."""
# ruff: noqa: F811

from sqlalchemy import func, select
from test_local_dispatch import post
from test_reference_access import login, workspace  # noqa: F401
from test_warehouse import picked_leg, receipt

from app.db.inventory_models import HandlingUnit
from app.db.reference_models import AuditEvent
from app.seed_scenarios import sid

RECEIPTS = "/api/v1/warehouse/receipts"


def scope(client, user_id, facilities):
    admin = login(client)
    body = {"roles": ["DISPATCHER"], "active": True}
    body |= {"all_facilities": False, "facility_ids": facilities} if facilities else {
        "all_facilities": True, "facility_ids": []}  # fmt: skip
    response = client.patch(f"/api/v1/admin/users/{user_id}", headers=admin, json=body)
    assert response.status_code == 200, response.text


def user_ids(client):
    login(client)
    listed = client.get("/api/v1/admin/users").json()
    rows = listed["items"] if isinstance(listed, dict) else listed
    return {row["username"]: row["id"] for row in rows}


def totals(sessions):
    with sessions() as session:
        return (
            session.scalar(select(func.count()).select_from(HandlingUnit)),
            session.scalar(select(func.count()).select_from(AuditEvent)),
        )


def test_replay_after_losing_facility_access_reveals_nothing(workspace):
    client, sessions = workspace
    _, shipment, cargo, leg_id = picked_leg(client, sessions)
    admin = login(client)
    users = {
        u["username"]: u["id"] for u in client.get("/api/v1/admin/users", headers=admin).json()
    }
    dispatcher = users["demo.dispatcher"]
    scope(client, dispatcher, None)
    headers = login(client, "demo.dispatcher")
    body = receipt(shipment, cargo, leg_id, "4")
    first = post(client, RECEIPTS, headers, body, "replay-key")
    assert first.status_code == 201, first.text
    unit_id = first.json()["id"]
    before = totals(sessions)
    # The owner limits the dispatcher to another warehouse.
    scope(client, dispatcher, [str(sid("W02"))])
    headers = login(client, "demo.dispatcher")
    assert client.get(f"/api/v1/warehouse/units/{unit_id}").status_code == 404
    hidden = post(client, RECEIPTS, headers, body, "replay-key")
    assert hidden.status_code == 404 and "id" not in hidden.json()
    assert totals(sessions)[0] == before[0]
    # Access restored: the same key replays the stored result without repeating the receipt.
    scope(client, dispatcher, None)
    headers = login(client, "demo.dispatcher")
    audits = totals(sessions)[1]
    again = post(client, RECEIPTS, headers, body, "replay-key")
    assert again.status_code == 201 and again.json() == first.json()
    assert totals(sessions) == (before[0], audits)
    # The same key with another request is a conflict, and creates nothing.
    other = post(client, RECEIPTS, headers, {**body, "quantity": "1"}, "replay-key")
    assert other.status_code == 409 and other.json()["code"] == "IDEMPOTENCY_CONFLICT"
    assert totals(sessions) == (before[0], audits)


def test_replay_after_losing_the_role_is_refused(workspace):
    client, sessions = workspace
    _, shipment, cargo, leg_id = picked_leg(client, sessions)
    admin = login(client)
    users = {
        u["username"]: u["id"] for u in client.get("/api/v1/admin/users", headers=admin).json()
    }
    scope(client, users["demo.dispatcher"], None)
    headers = login(client, "demo.dispatcher")
    body = receipt(shipment, cargo, leg_id, "2")
    assert post(client, RECEIPTS, headers, body, "role-key").status_code == 201
    admin = login(client)
    demoted = client.patch(f"/api/v1/admin/users/{users['demo.dispatcher']}", headers=admin,
                           json={"roles": ["HR"], "all_facilities": True, "facility_ids": [],
                                 "active": True})  # fmt: skip
    assert demoted.status_code == 200, demoted.text
    headers = login(client, "demo.dispatcher")
    refused = post(client, RECEIPTS, headers, body, "role-key")
    assert refused.status_code == 403 and "id" not in refused.json()
