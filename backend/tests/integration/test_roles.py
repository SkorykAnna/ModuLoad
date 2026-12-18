"""Roles and approvals (ADR 0022): owner, admins, dispatcher requests, HR / accounting areas."""
# ruff: noqa: F811

from uuid import uuid4

from test_reference_access import ORIGIN, csrf_headers, workspace  # noqa: F401

from app.references import DriverInput
from app.seed_demo_clean import demo_id

DRIVER = str(demo_id("driver:company"))


def send(client, method, path, headers, payload=None, **extra):
    return client.request(
        method,
        path,
        headers={**headers, "Idempotency-Key": str(uuid4()), **extra},
        json=payload,
    )


def sign_in_new(client, username, password):
    """First sign-in of a created user: they set their own password first."""
    client.cookies.clear()
    signed = client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}, headers=ORIGIN
    )
    assert signed.status_code == 200, signed.text
    headers = {**ORIGIN, "X-CSRF-Token": signed.json()["csrf_token"]}
    changed = client.post(
        "/api/v1/auth/password",
        headers=headers,
        json={"current_password": password, "new_password": password + "-own"},
    )
    assert changed.status_code == 200, changed.text
    return {**ORIGIN, "X-CSRF-Token": client.get("/api/v1/auth/session").json()["csrf_token"]}


def driver(client):
    return client.get(f"/api/v1/references/drivers/{DRIVER}").json()


def form(record, **changes):
    """The whole record as the edit form sends it, with some fields changed."""
    fields = {k: record[k] for k in DriverInput.model_fields if k in record}
    return {**fields, "version": record["version"], **changes}


def test_dispatcher_asks_admin_approves_or_rejects(workspace):
    client, _ = workspace
    dispatcher = csrf_headers(client, "demo.dispatcher")
    before = driver(client)
    # Notes are free: they save at once.
    notes = send(client, "PATCH", f"/api/v1/references/drivers/{DRIVER}", dispatcher,
                 form(before, notes="Has PPE"))  # fmt: skip
    assert notes.status_code == 200, notes.text
    current = notes.json()
    rename = form(current, name="Renamed Driver")
    queued = send(client, "PATCH", f"/api/v1/references/drivers/{DRIVER}", dispatcher, rename)
    assert queued.status_code == 202 and queued.json()["code"] == "APPROVAL_REQUESTED"
    request_id = queued.json()["change_request_id"]
    again = send(client, "PATCH", f"/api/v1/references/drivers/{DRIVER}", dispatcher, rename)
    assert again.json()["change_request_id"] == request_id  # no duplicate request
    assert driver(client)["name"] == before["name"]  # nothing changed yet
    created = send(client, "POST", "/api/v1/references/drivers", dispatcher,
                   {"name": "New Hire", "ownership": "COMPANY"})  # fmt: skip
    assert created.status_code == 202
    mine = client.get("/api/v1/approvals").json()
    assert mine["pending"] == 2 and {i["summary"] for i in mine["items"]} >= {"New driver New Hire"}
    # A dispatcher cannot approve.
    forged = send(client, "PATCH", f"/api/v1/references/drivers/{DRIVER}", dispatcher, rename,
                  **{"X-Change-Request": request_id})  # fmt: skip
    assert forged.status_code == 403

    admin = csrf_headers(client, "demo.admin")
    queue = client.get("/api/v1/approvals").json()["items"]
    item = next(i for i in queue if i["id"] == request_id)
    assert item["requested_by"] == "demo.dispatcher" and item["body"]["name"] == "Renamed Driver"
    approved = send(client, item["method"], item["path"], admin, item["body"],
                    **{"X-Change-Request": request_id})  # fmt: skip
    assert approved.status_code == 200, approved.text
    assert driver(client)["name"] == "Renamed Driver"
    replay = send(client, item["method"], item["path"], admin, item["body"],
                  **{"X-Change-Request": request_id})  # fmt: skip
    assert replay.status_code == 409
    other = next(i for i in queue if i["id"] != request_id)
    tampered = send(client, other["method"], other["path"], admin, {**other["body"], "name": "X"},
                    **{"X-Change-Request": other["id"]})  # fmt: skip
    assert tampered.status_code == 409 and tampered.json()["code"] == "CHANGE_REQUEST_MISMATCH"
    rejected = client.post(f"/api/v1/approvals/{other['id']}/reject", headers=admin,
                           json={"note": "Hire not confirmed"})  # fmt: skip
    assert rejected.status_code == 200 and rejected.json()["state"] == "REJECTED"
    history = client.get("/api/v1/approvals?state=ALL").json()["items"]
    states = {i["id"]: i["state"] for i in history}
    assert states == {request_id: "APPROVED", other["id"]: "REJECTED"}


def test_owner_admin_and_area_roles(workspace):
    client, _ = workspace
    owner = csrf_headers(client, "demo.admin")
    assert client.get("/api/v1/auth/session").json()["roles"] == ["OWNER"]
    users = {}
    people = (("ops.admin", "ADMIN"), ("hr.person", "HR"), ("books.person", "ACCOUNTING"))
    for name, role in people:
        made = client.post("/api/v1/admin/users", headers=owner, json={
            "username": name, "roles": [role], "password": f"{name}-First-2027"})  # fmt: skip
        assert made.status_code == 201, made.text
        users[name] = made.json()["user"]["id"]
    owner_grant = client.post("/api/v1/admin/users", headers=owner,
                              json={"username": "second.owner", "roles": ["OWNER"]})  # fmt: skip
    assert owner_grant.status_code == 422

    hr = sign_in_new(client, "hr.person", "hr.person-First-2027")
    assert client.get("/api/v1/shipments").json()["code"] == "AREA_FORBIDDEN"
    assert client.get("/api/v1/trips").status_code == 403
    current = driver(client)
    direct = send(client, "PATCH", f"/api/v1/references/drivers/{DRIVER}", hr,
                  {"name": "HR Updated", "ownership": current["ownership"],
                   "version": current["version"]})  # fmt: skip
    assert direct.status_code == 200, direct.text  # HR changes drivers without approval

    books = sign_in_new(client, "books.person", "books.person-First-2027")
    assert client.get("/api/v1/shipments").status_code == 200
    blocked = send(client, "POST", "/api/v1/references/parties", books,
                   {"name": "Nope", "roles": ["BROKER"]})  # fmt: skip
    assert blocked.status_code == 403

    ops = sign_in_new(client, "ops.admin", "ops.admin-First-2027")
    nope = client.post("/api/v1/admin/users", headers=ops,
                       json={"username": "x.user", "roles": ["READ_ONLY"]})  # fmt: skip
    assert nope.status_code == 403 and nope.json()["code"] == "OWNER_REQUIRED"
    dispatcher_id = str(demo_id("demo.dispatcher"))
    reset = client.post(f"/api/v1/admin/users/{dispatcher_id}/reset-password", headers=ops)
    assert reset.status_code == 200
    owner_id = str(demo_id("demo.admin"))
    owner_reset = client.post(f"/api/v1/admin/users/{owner_id}/reset-password", headers=ops)
    assert owner_reset.status_code == 403
    listed = {u["username"]: u for u in client.get("/api/v1/admin/users").json()}
    viewer = listed["demo.viewer"]
    off = client.patch(f"/api/v1/admin/users/{viewer['id']}", headers=ops, json={
        "roles": viewer["roles"], "all_facilities": viewer["all_facilities"],
        "facility_ids": viewer["facility_ids"], "active": False})  # fmt: skip
    assert off.status_code == 200 and off.json()["active"] is False  # admins switch accounts off
    promote = client.patch(
        f"/api/v1/admin/users/{viewer['id']}",
        headers=ops,
        json={"roles": ["ADMIN"], "all_facilities": True, "facility_ids": [], "active": False},
    )
    assert promote.status_code == 403  # but only the owner gives roles

    owner = csrf_headers(client, "demo.admin")
    handed = client.post(f"/api/v1/admin/users/{users['ops.admin']}/transfer-ownership",
                         headers=owner)  # fmt: skip
    assert handed.status_code == 200 and "OWNER" in handed.json()["roles"]
    roles = {u["username"]: u["roles"] for u in client.get("/api/v1/admin/users").json()}
    assert roles["demo.admin"] == ["ADMIN"] and roles["ops.admin"] == ["OWNER"]


def test_profile_name_and_email(workspace):
    """Everyone edits their own name and email; admins edit others' except owner/admins."""
    client, _ = workspace
    dispatcher = csrf_headers(client, "demo.dispatcher")
    profile = {"full_name": "  Dana   Ruiz ", "email": "Dana@Example.com"}
    mine = client.put("/api/v1/auth/profile", headers=dispatcher, json=profile)
    assert mine.status_code == 200, mine.text
    assert (mine.json()["full_name"], mine.json()["email"]) == ("Dana Ruiz", "dana@example.com")
    bad = client.put("/api/v1/auth/profile", headers=dispatcher, json={"email": "not-an-email"})
    assert bad.status_code == 422
    cleared = client.put("/api/v1/auth/profile", headers=dispatcher, json={"full_name": ""})
    assert cleared.json()["full_name"] is None and cleared.json()["email"] is None
    assert client.put("/api/v1/auth/profile", json={"full_name": "x"}).status_code == 403

    owner = csrf_headers(client, "demo.admin")
    target = str(demo_id("demo.dispatcher"))
    profile = {"full_name": "Dana Ruiz", "email": "dana@example.com"}
    set_by_admin = client.put(f"/api/v1/admin/users/{target}/profile", headers=owner, json=profile)
    assert set_by_admin.status_code == 200, set_by_admin.text
    listed = {u["username"]: u for u in client.get("/api/v1/admin/users").json()}
    assert listed["demo.dispatcher"]["email"] == "dana@example.com"
    created = client.post("/api/v1/admin/users", headers=owner, json={
        "username": "new.hire", "full_name": "New Hire", "email": "new@example.com",
        "roles": ["HR"], "all_facilities": True})  # fmt: skip
    assert created.status_code == 201, created.text
    assert created.json()["user"]["full_name"] == "New Hire"
