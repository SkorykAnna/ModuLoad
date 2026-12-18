import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Organization
from app.db.reference_models import (
    AuditEvent,
    AuthSession,
    EquipmentProfile,
    Party,
    User,
    Vehicle,
)
from app.db.session import database
from app.db.shipment_models import CargoLine, Shipment
from app.main import create_app
from app.seed_demo_clean import demo_id, seed

pytestmark = pytest.mark.postgres
ORIGIN = {"Origin": "http://127.0.0.1:5173"}
PASSWORDS = {
    "demo.admin": "Synthetic-test-admin-123",
    "demo.viewer": "Synthetic-test-viewer-123",
    "demo.dispatcher": "Synthetic-test-dispatcher-123",
}


@pytest.fixture
def workspace():
    url = os.environ.get("TMS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("TMS_TEST_DATABASE_URL not configured; requires real PostgreSQL")
    Settings(_env_file=None, database_url=SecretStr(url))
    engine = create_engine(url)
    with engine.connect() as connection:
        transaction = connection.begin()
        schema = f"test_{uuid4().hex}"
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
        config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
        config.attributes["connection"] = connection
        command.upgrade(config, "head")

        def session_factory():
            return Session(connection, join_transaction_mode="create_savepoint")

        with session_factory() as session:
            seed(session, PASSWORDS)
            session.commit()
        application = create_app(Settings(_env_file=None, database_url=None))

        def test_database():
            with session_factory() as session:
                yield session

        application.dependency_overrides[database] = test_database
        try:
            with TestClient(application, base_url="http://127.0.0.1") as client:
                yield client, session_factory
        finally:
            transaction.rollback()
    engine.dispose()


def login(client, username="demo.admin"):
    response = client.post(
        "/api/v1/auth/login",
        json={
            "username": username,
            "password": PASSWORDS[username],
        },
        headers=ORIGIN,
    )
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "SameSite=strict" in response.headers["set-cookie"]
    return {
        **ORIGIN,
        "X-CSRF-Token": response.json()["csrf_token"],
        "Idempotency-Key": str(uuid4()),
    }


def test_login_logout_and_expired_sessions(workspace):
    client, sessions = workspace
    assert client.get("/api/v1/references/parties").status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login",
            headers=ORIGIN,
            json={
                "username": "demo.admin",
                "password": "wrong",
            },
        ).status_code
        == 401
    )
    headers = login(client)
    old_cookie = client.cookies.get("moduload_session")
    assert client.get("/api/v1/auth/session").json()["roles"] == ["OWNER"]
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    client.cookies.set("moduload_session", old_cookie)
    assert client.get("/api/v1/auth/session").status_code == 401
    client.cookies.clear()
    login(client)
    with sessions() as session:
        auth = session.scalar(select(AuthSession).where(AuthSession.revoked_at.is_(None)))
        auth.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        session.commit()
    assert client.get("/api/v1/auth/session").status_code == 401


def test_read_only_csrf_and_origin_enforced_on_server(workspace):
    client, _ = workspace
    headers = login(client, "demo.viewer")
    assert client.get("/api/v1/references/parties").json()["total"] == 6
    response = client.post(
        "/api/v1/references/parties", headers=headers, json={"name": "Denied", "roles": ["BROKER"]}
    )
    assert response.status_code == 403 and response.json()["code"] == "READ_ONLY"
    client.cookies.clear()
    headers = login(client)
    payload = {"name": "Denied", "roles": ["BROKER"]}
    assert (
        client.post("/api/v1/references/parties", headers=ORIGIN, json=payload).status_code == 403
    )
    bad_origin = headers | {"Origin": "https://untrusted.example.test"}
    assert (
        client.post("/api/v1/references/parties", headers=bad_origin, json=payload).status_code
        == 403
    )
    assert client.post("/api/v1/references/parties", json=payload).status_code == 403


def test_create_edit_replay_conflict_and_audit_are_atomic(workspace):
    client, sessions = workspace
    headers = login(client)
    payload = {"name": "Synthetic Added Broker", "roles": ["BROKER", "CUSTOMER"]}
    created = client.post("/api/v1/references/parties", headers=headers, json=payload)
    assert created.status_code == 201
    record = created.json()
    replay = client.post("/api/v1/references/parties", headers=headers, json=payload)
    assert replay.json() == record
    conflict = client.post(
        "/api/v1/references/parties", headers=headers, json=payload | {"name": "Different"}
    )
    assert conflict.status_code == 409
    headers["Idempotency-Key"] = str(uuid4())
    target = f"/api/v1/references/parties/{record['id']}"
    changed = client.patch(
        target, headers=headers, json=payload | {"version": 1, "name": "Updated Broker"}
    )
    assert changed.status_code == 200 and changed.json()["version"] == 2
    headers["Idempotency-Key"] = str(uuid4())
    stale = client.patch(target, headers=headers, json=payload | {"version": 1})
    assert stale.status_code == 409 and stale.json()["code"] == "STALE_VERSION"
    assert client.get(target).json()["name"] == "Updated Broker"
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == 2
        assert session.scalar(select(func.count()).select_from(Party)) == 7


def test_other_organization_ids_are_not_accessible(workspace):
    client, sessions = workspace
    foreign_id, other_org = uuid4(), uuid4()
    with sessions() as session:
        session.add(
            Organization(id=other_org, name="Other synthetic org", timezone="America/Chicago")
        )
        session.flush()
        session.add(
            Party(
                id=foreign_id,
                organization_id=other_org,
                name="Private other-org reference",
                roles=["BROKER"],
            )
        )
        session.commit()
    headers = login(client)
    assert client.get("/api/v1/references/parties").json()["total"] == 6
    target = f"/api/v1/references/parties/{foreign_id}"
    assert client.get(target).status_code == 404
    assert (
        client.patch(
            target, headers=headers, json={"name": "Forbidden", "roles": ["BROKER"], "version": 1}
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/references/parties",
            headers=headers,
            json={"name": "Forbidden", "roles": ["BROKER"], "organization_id": str(other_org)},
        ).status_code
        == 422
    )


def test_unknown_measures_timezone_and_search(workspace):
    client, _ = workspace
    headers = login(client)
    unknown_location = client.post(
        "/api/v1/references/locations",
        headers=headers,
        json={
            "name": "Unresolved demo location",
            "kind": "UNRESOLVED",
            "city": " ",
            "state": " ",
            "timezone": " ",
        },
    )
    assert unknown_location.status_code == 201
    assert unknown_location.json()["city"] is None
    assert unknown_location.json()["state"] is None
    assert unknown_location.json()["timezone"] is None
    headers["Idempotency-Key"] = str(uuid4())
    profile = client.get("/api/v1/references/equipment-profiles").json()["items"][0]
    assert profile["nominal_length_in"] == "624.00"
    assert profile["payload_lb"] is None and profile["floor_spots"] is None
    created = client.post(
        "/api/v1/references/equipment-profiles",
        headers=headers,
        json={"name": "Unknown capacities", "payload_lb": None},
    )
    assert created.status_code == 201 and created.json()["payload_lb"] is None
    assert (
        client.post(
            "/api/v1/references/equipment-profiles",
            headers=headers,
            json={"name": "Invalid", "payload_lb": -1},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/references/locations",
            headers=headers,
            json={"name": "Invalid zone", "kind": "CITY", "timezone": "Made/Up"},
        ).status_code
        == 422
    )
    assert client.get("/api/v1/references/parties", params={"q": "%"}).json()["total"] == 0
    assert client.get("/api/v1/references/parties", params={"q": "aster"}).json()["total"] == 1
    assert len(client.get("/api/v1/references/parties", params={"limit": 2}).json()["items"]) == 2


def test_seed_is_repeatable_and_preserves_edits(workspace):
    _, sessions = workspace
    with sessions() as session:
        party = session.get(Party, demo_id("party:0"))
        party.name = "User edit retained"
        user = session.get(User, demo_id("demo.admin"))
        original_hash = user.password_hash
        first = seed(session, PASSWORDS)
        second = seed(session, {key: "changed-test-password" for key in PASSWORDS})
        assert (
            first
            == second
            == {
                "parties": 6,
                "locations": 9,
                "equipment_profiles": 3,
                "drivers": 2,
                "vehicles": 3,
                "shipments": 2,
            }
        )
        assert party.name == "User edit retained" and user.password_hash == original_hash
        assert session.get(EquipmentProfile, demo_id("equipment:52ft")).payload_lb is None


def test_mixed_fleet_drivers_vehicles_and_carrier_links(workspace):
    client, _ = workspace
    headers = login(client)
    carrier_id = str(demo_id("party:4"))
    broker_id = str(demo_id("party:0"))
    assert client.get("/api/v1/references/summary").json() == {
        "parties": 6,
        "locations": 9,
        "equipment-profiles": 3,
        "drivers": 2,
        "vehicles": 3,
    }
    options = client.get("/api/v1/resource-options/carriers").json()["items"]
    assert [option["id"] for option in options] == [carrier_id]

    def post(kind, payload):
        headers["Idempotency-Key"] = str(uuid4())
        return client.post(f"/api/v1/references/{kind}", headers=headers, json=payload)

    missing = post("drivers", {"name": "No carrier", "ownership": "CONTRACTED"})
    assert missing.status_code == 422
    not_carrier = post(
        "drivers", {"name": "Wrong", "ownership": "CONTRACTED", "carrier_party_id": broker_id}
    )
    assert not_carrier.status_code == 422
    assert not_carrier.json()["code"] == "INVALID_RESOURCE_LINK"
    driver = post(
        "drivers",
        {"name": "Contract driver", "ownership": "CONTRACTED", "carrier_party_id": carrier_id},
    )
    assert driver.status_code == 201 and "internal_length_in" not in driver.json()

    van = post(
        "vehicles",
        {
            "name": "Custom box",
            "ownership": "CONTRACTED",
            "carrier_party_id": carrier_id,
            "profile_id": str(demo_id("equipment:straight-26ft")),
            "category": "STRAIGHT_TRUCK",
            "nominal_length_in": "312",
            "internal_length_in": "287.5",
        },
    )
    assert van.status_code == 201
    body = van.json()
    assert Decimal(body["nominal_length_in"]) == Decimal("312")
    assert Decimal(body["internal_length_in"]) == Decimal("287.5")
    assert body["payload_lb"] is None and body["measurement_status"] == "UNVERIFIED"
    unsupported = post(
        "vehicles", {"name": "No evidence", "ownership": "COMPANY", "measurement_status": "CATALOG"}
    )
    assert unsupported.status_code == 422

    # A carrier with linked drivers or vehicles cannot silently lose its carrier role.
    headers["Idempotency-Key"] = str(uuid4())
    removed = client.patch(
        f"/api/v1/references/parties/{carrier_id}",
        headers=headers,
        json={"name": "Prairie Transport Demo", "roles": ["BROKER"], "version": 1},
    )
    assert removed.status_code == 409 and removed.json()["code"] == "CARRIER_IN_USE"


def test_login_throttling_locks_username_after_repeated_failures(workspace):
    client, session_factory = workspace

    def attempt(password):
        return client.post(
            "/api/v1/auth/login",
            json={"username": "demo.viewer", "password": password},
            headers=ORIGIN,
        )

    for _ in range(9):
        assert attempt("wrong-password").status_code == 401
    # A success inside the limit resets the username counter.
    assert attempt(PASSWORDS["demo.viewer"]).status_code == 200
    for _ in range(10):
        assert attempt("wrong-password").status_code == 401
    locked = attempt(PASSWORDS["demo.viewer"])
    assert locked.status_code == 429
    assert locked.json()["code"] == "TOO_MANY_ATTEMPTS"
    # Other accounts are not locked by the username limit; stored keys are hashes only.
    login(client, "demo.admin")
    with session_factory() as session:
        keys = session.scalars(text("SELECT key_hash FROM login_throttle")).all()
    assert keys and all(len(key) == 64 and "demo" not in key for key in keys)


def csrf_headers(client, username):
    login(client, username)
    token = client.get("/api/v1/auth/session").json()["csrf_token"]
    return {**ORIGIN, "X-CSRF-Token": token}


def test_dispatcher_writes_operational_directories_but_not_catalog_or_users(workspace):
    client, _ = workspace
    headers = csrf_headers(client, "demo.dispatcher")
    identity = client.get("/api/v1/auth/session").json()
    assert identity["roles"] == ["DISPATCHER"]
    assert identity["all_facilities"] is False
    assert identity["facility_ids"] == [str(demo_id("facility:lombard"))]

    def post(kind, payload):
        return client.post(
            f"/api/v1/references/{kind}",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json=payload,
        )

    assert post("parties", {"name": "Dispatch broker", "roles": ["BROKER"]}).status_code == 201
    asked = post("drivers", {"name": "Dispatch driver", "ownership": "COMPANY"})
    assert asked.status_code == 202 and asked.json()["code"] == "APPROVAL_REQUESTED"
    catalog = post("equipment-profiles", {"name": "Dispatcher profile"})
    assert catalog.status_code == 403 and catalog.json()["code"] == "ROLE_FORBIDDEN"
    assert client.get("/api/v1/admin/users").json()["code"] == "ADMIN_REQUIRED"


def test_admin_creates_scoped_user_who_must_change_password(workspace):
    client, session_factory = workspace
    headers = csrf_headers(client, "demo.admin")
    detroit = str(demo_id("facility:detroit"))
    bad_scope = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "night.dispatch",
            "roles": ["DISPATCHER"],
            "all_facilities": False,
            "facility_ids": [str(demo_id("location:0"))],
        },
    )
    assert bad_scope.status_code == 422 and bad_scope.json()["code"] == "INVALID_FACILITY"
    created = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "Night.Dispatch",
            "roles": ["DISPATCHER"],
            "all_facilities": False,
            "facility_ids": [detroit],
        },
    )
    assert created.status_code == 201
    body = created.json()
    temporary = body["temporary_password"]
    assert body["user"]["username"] == "night.dispatch"
    assert body["user"]["facility_ids"] == [detroit]
    assert body["user"]["password_change_required"] is True
    with session_factory() as session:
        stored = session.scalar(select(User).where(User.username == "night.dispatch"))
        assert stored is not None and temporary not in stored.password_hash
    duplicate = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={"username": "night.dispatch", "roles": ["READ_ONLY"]},
    )
    assert duplicate.status_code == 409
    typed = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "day.dispatch",
            "roles": ["DISPATCHER"],
            "password": "First-password-2027",
        },
    )
    assert typed.status_code == 201 and typed.json()["temporary_password"] == "First-password-2027"
    assert typed.json()["user"]["password_change_required"] is True
    too_short = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={"username": "eve.dispatch", "roles": ["DISPATCHER"], "password": "short"},
    )
    assert too_short.status_code == 422

    client.cookies.clear()
    signed_in = client.post(
        "/api/v1/auth/login",
        json={"username": "night.dispatch", "password": temporary},
        headers=ORIGIN,
    )
    assert signed_in.status_code == 200 and signed_in.json()["password_change_required"] is True
    blocked = client.get("/api/v1/references/summary")
    assert blocked.status_code == 403 and blocked.json()["code"] == "PASSWORD_CHANGE_REQUIRED"
    token = signed_in.json()["csrf_token"]
    short = client.post(
        "/api/v1/auth/password",
        headers={**ORIGIN, "X-CSRF-Token": token},
        json={"current_password": temporary, "new_password": "short"},
    )
    assert short.status_code == 422
    changed = client.post(
        "/api/v1/auth/password",
        headers={**ORIGIN, "X-CSRF-Token": token},
        json={"current_password": temporary, "new_password": "Night-dispatch-secret-1"},
    )
    assert changed.status_code == 200 and changed.json()["password_change_required"] is False
    assert client.get("/api/v1/references/summary").status_code == 200


def test_admin_guards_against_lockout_and_revokes_deactivated_sessions(workspace):
    client, session_factory = workspace
    headers = csrf_headers(client, "demo.admin")
    admin_id = str(demo_id("demo.admin"))
    viewer_id = str(demo_id("demo.viewer"))
    self_demote = client.patch(
        f"/api/v1/admin/users/{admin_id}",
        headers=headers,
        json={"roles": ["READ_ONLY"], "active": True},
    )
    assert self_demote.status_code == 409 and self_demote.json()["code"] == "SELF_LOCKOUT"
    assert (
        client.post(f"/api/v1/admin/users/{admin_id}/reset-password", headers=headers).status_code
        == 409
    )
    listed = {user["username"]: user for user in client.get("/api/v1/admin/users").json()}
    assert set(listed) == set(PASSWORDS)

    viewer = TestClient(client.app, base_url="http://127.0.0.1")
    viewer.cookies.update({})
    login(viewer, "demo.viewer")
    assert viewer.get("/api/v1/references/summary").status_code == 200
    deactivated = client.patch(
        f"/api/v1/admin/users/{viewer_id}",
        headers=headers,
        json={"roles": ["READ_ONLY"], "active": False},
    )
    assert deactivated.status_code == 200 and deactivated.json()["active"] is False
    assert viewer.get("/api/v1/references/summary").status_code == 401
    reset = client.post(f"/api/v1/admin/users/{viewer_id}/reset-password", headers=headers)
    assert reset.status_code == 200 and len(reset.json()["temporary_password"]) >= 16
    # The admin may choose the password instead; it still has to be changed at first sign-in.
    short = client.post(
        f"/api/v1/admin/users/{viewer_id}/reset-password",
        headers=headers,
        json={"password": "short"},
    )
    assert short.status_code == 422
    chosen = client.post(
        f"/api/v1/admin/users/{viewer_id}/reset-password",
        headers=headers,
        json={"password": "Chosen-by-admin-2027"},
    )
    assert chosen.status_code == 200
    assert chosen.json()["temporary_password"] == "Chosen-by-admin-2027"
    with session_factory() as session:
        actions = session.scalars(
            select(AuditEvent.action).where(
                AuditEvent.entity_type == "user", AuditEvent.entity_id == demo_id("demo.viewer")
            )
        ).all()
    assert sorted(actions) == ["RESET_PASSWORD", "RESET_PASSWORD", "UPDATE"]


def shipment_payload(**overrides):
    chicago, detroit = str(demo_id("location:1")), str(demo_id("facility:detroit"))
    lombard = str(demo_id("facility:lombard"))
    payload = {
        "service_type": "DIRECT_PARTIAL",
        "booking_party_id": str(demo_id("party:0")),
        "references": [
            {
                "ref_type": "BROKER_LOAD",
                "raw_value": "Load 77-410",
                "issuer_party_id": str(demo_id("party:0")),
            },
            {"ref_type": "PO", "raw_value": "po#9001"},
        ],
        "stops": [
            {
                "stop_type": "PICKUP",
                "location_id": chicago,
                "appointment": {
                    "kind": "WINDOW",
                    "local_start": "2027-02-01T08:00",
                    "local_end": "2027-02-01T12:00",
                    "timezone": "America/Chicago",
                },
            },
            {
                "stop_type": "PICKUP",
                "location_id": lombard,
                "appointment": {
                    "kind": "EXACT",
                    "local_start": "2027-02-01T14:00",
                    "timezone": "America/Chicago",
                },
            },
            {
                "stop_type": "DELIVERY",
                "location_id": detroit,
                "appointment": {
                    "kind": "BY",
                    "local_end": "2027-02-02T10:00",
                    "timezone": "America/Detroit",
                },
            },
        ],
        "cargo_lines": [
            {
                "pickup_stop": 0,
                "delivery_stop": 2,
                "commodity": "Food",
                "quantity": "4",
                "pallets": "4",
            },
            {
                "pickup_stop": 1,
                "delivery_stop": 2,
                "commodity": "Paper",
                "quantity": "6",
                "pallets": "6",
            },
        ],
    }
    payload.update(overrides)
    return payload


def send(client, method, path, headers, payload=None):
    return client.request(
        method, path, headers={**headers, "Idempotency-Key": str(uuid4())}, json=payload
    )


def test_multi_pickup_shipment_search_and_appointment_revisions(workspace):
    client, session_factory = workspace
    headers = csrf_headers(client, "demo.dispatcher")
    created = send(client, "POST", "/api/v1/shipments", headers, shipment_payload())
    assert created.status_code == 201, created.text
    body = created.json()
    # T01: two pickups are stops of one shipment, not two shipments.
    assert [stop["stop_type"] for stop in body["stops"]] == ["PICKUP", "PICKUP", "DELIVERY"]
    assert body["internal_ref"].startswith("ML-") and body["status"] == "DRAFT"
    assert body["readiness"] == []
    window = body["stops"][0]["appointment"]
    assert window["utc_start"].startswith("2027-02-01T14:00") and window["revision"] == 1
    for query in ("load77410", "PO-9001", body["internal_ref"]):
        found = client.get("/api/v1/shipments", params={"q": query}).json()
        assert [item["id"] for item in found["items"]] == [body["id"]], query
        assert found["items"][0]["pickups"] == 2

    changed = shipment_payload(version=body["version"])
    for index, stop in enumerate(changed["stops"]):
        stop["id"] = body["stops"][index]["id"]
    changed["stops"][0]["appointment"] = {
        "kind": "WINDOW",
        "local_start": "2027-02-01T09:00",
        "local_end": "2027-02-01T13:00",
        "timezone": "America/Chicago",
        "reason": "Shipper moved the window",
    }
    updated = send(client, "PUT", f"/api/v1/shipments/{body['id']}", headers, changed)
    assert updated.status_code == 200, updated.text
    stop_id = body["stops"][0]["id"]
    assert updated.json()["stops"][0]["id"] == stop_id
    history = client.get(f"/api/v1/shipments/{body['id']}/stops/{stop_id}/appointments").json()
    assert [(row["revision"], row["active"]) for row in history] == [(1, False), (2, True)]
    assert history[0]["local_start"] == "2027-02-01T08:00:00"
    stale = send(client, "PUT", f"/api/v1/shipments/{body['id']}", headers, changed)
    assert stale.status_code == 409 and stale.json()["code"] == "STALE_VERSION"

    duplicate = send(client, "POST", "/api/v1/shipments", headers, shipment_payload())
    assert duplicate.status_code == 201
    dupes = duplicate.json()["possible_duplicates"]
    assert {row["internal_ref"] for row in dupes} == {body["internal_ref"]}

    booked = send(
        client,
        "POST",
        f"/api/v1/shipments/{body['id']}/status",
        headers,
        {"status": "BOOKED", "version": updated.json()["version"]},
    )
    assert booked.status_code == 200 and booked.json()["status"] == "BOOKED"
    clone = send(client, "POST", f"/api/v1/shipments/{body['id']}/clone", headers)
    assert clone.status_code == 201
    assert clone.json()["references"] == [] and len(clone.json()["stops"]) == 3
    assert clone.json()["internal_ref"] != body["internal_ref"]


def test_shipment_validation_readiness_and_roles(workspace):
    client, _ = workspace
    headers = csrf_headers(client, "demo.admin")
    backwards = shipment_payload()
    backwards["cargo_lines"] = [{"pickup_stop": 2, "delivery_stop": 0}]
    assert send(client, "POST", "/api/v1/shipments", headers, backwards).status_code == 422
    ambiguous = shipment_payload()
    ambiguous["stops"][1]["appointment"] = {
        "kind": "EXACT",
        "local_start": "2027-11-07T01:30",
        "timezone": "America/Chicago",
    }
    rejected = send(client, "POST", "/api/v1/shipments", headers, ambiguous)
    assert rejected.status_code == 422 and rejected.json()["code"] == "AMBIGUOUS_LOCAL_TIME"
    missing_time = shipment_payload()
    missing_time["stops"][2]["appointment"] = {"kind": "BY", "timezone": "America/Detroit"}
    assert send(client, "POST", "/api/v1/shipments", headers, missing_time).status_code == 422

    draft = shipment_payload(references=[], booking_party_id=None)
    draft["stops"][2] = {"stop_type": "DELIVERY", "unresolved_location": "Somewhere near Toledo"}
    created = send(client, "POST", "/api/v1/shipments", headers, draft)
    assert created.status_code == 201
    issues = " ".join(created.json()["readiness"])
    assert "booking party" in issues and "reference" in issues and "resolve the location" in issues
    refused = send(
        client,
        "POST",
        f"/api/v1/shipments/{created.json()['id']}/status",
        headers,
        {"status": "BOOKED", "version": 1},
    )
    assert refused.status_code == 422 and refused.json()["code"] == "NOT_READY"

    client.cookies.clear()
    viewer = csrf_headers(client, "demo.viewer")
    assert client.get("/api/v1/shipments").json()["total"] >= 3
    forbidden = send(client, "POST", "/api/v1/shipments", viewer, shipment_payload())
    assert forbidden.status_code == 403


def test_simulated_tracking_follows_the_route_and_respects_roles(workspace):
    client, _ = workspace
    headers = csrf_headers(client, "demo.dispatcher")
    booked = str(demo_id("shipment:multi-pickup"))
    draft = str(demo_id("shipment:consolidation"))
    overview = client.get(f"/api/v1/shipments/{booked}/tracking").json()
    assert overview["route_mappable"] is True and overview["events"] == []
    not_booked = client.post(
        f"/api/v1/shipments/{draft}/tracking", headers=headers, json={"provider": "ELD_SIM"}
    )
    assert not_booked.status_code == 409 and not_booked.json()["code"] == "NOT_TRACKABLE"
    started = client.post(
        f"/api/v1/shipments/{booked}/tracking",
        headers=headers,
        json={"provider": "MACROPOINT_SIM", "vehicle_id": str(demo_id("vehicle:straight"))},
    )
    assert started.status_code == 201, started.text
    session = started.json()["sessions"][0]
    assert session["simulated"] is True and session["steps_total"] == 8
    second = client.post(
        f"/api/v1/shipments/{booked}/tracking", headers=headers, json={"provider": "ELD_SIM"}
    )
    assert second.status_code == 409

    def advance(seen):
        return client.post(
            f"/api/v1/shipments/{booked}/tracking/{session['id']}/advance",
            headers=headers,
            json={"expected_progress": seen},
        )

    for step in range(session["steps_total"] + 1):
        result = advance(step)
        assert result.status_code == 200
        if step == 2:  # a retry after a lost response must not move the truck again
            retried = advance(step)
            assert retried.json()["sessions"][0]["progress"] == 3
            assert len(retried.json()["events"]) == len(result.json()["events"])
    events = result.json()["events"]
    arrivals = [event["stop_id"] for event in events if event["event_type"] == "ARRIVED"]
    assert arrivals == [stop["stop_id"] for stop in result.json()["route"]]
    assert len({event["external_id"] for event in events}) == len(events)
    done = advance(session["steps_total"] + 1)
    assert done.status_code == 409 and done.json()["code"] == "TRACKING_COMPLETE"
    stopped = client.post(
        f"/api/v1/shipments/{booked}/tracking/{session['id']}/stop", headers=headers
    )
    assert stopped.json()["sessions"][0]["status"] == "STOPPED"

    client.cookies.clear()
    viewer = csrf_headers(client, "demo.viewer")
    refused = client.post(
        f"/api/v1/shipments/{booked}/tracking", headers=viewer, json={"provider": "ELD_SIM"}
    )
    assert refused.status_code == 403


def test_facility_needs_full_address_and_coordinates_come_only_from_geocoding(workspace):
    client, _ = workspace
    headers = csrf_headers(client, "demo.admin")

    def send_location(payload, record_id=None):
        return client.request(
            "PATCH" if record_id else "POST",
            f"/api/v1/references/locations{'/' + record_id if record_id else ''}",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json=payload,
        )

    full = {
        "name": "Dock A",
        "kind": "FACILITY",
        "address_line": "100 Main St",
        "address_line2": "Dock 4",
        "city": "Lombard",
        "state": "IL",
        "postal_code": "60148",
    }
    missing = send_location({**full, "postal_code": None, "address_line": ""})
    assert missing.status_code == 422 and "street address, ZIP" in missing.text
    assert send_location({**full, "postal_code": "6014"}).status_code == 422
    typed = send_location({**full, "latitude": "41.5", "longitude": "-87.9"})
    assert typed.status_code == 422  # coordinates are never accepted from the client

    created = send_location(full)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["geocode_status"] == "GEOCODED" and body["mappable"] is True
    assert body["latitude"] == "41.500000" and body["address_line2"] == "Dock 4"
    assert body["geocode_source"] == "US Census Geocoder: 100 MAIN ST"
    found = client.get("/api/v1/references/locations", params={"q": "100 Main"}).json()
    assert [item["name"] for item in found["items"]] == ["Dock A"]

    unchanged = send_location({**full, "notes": "gate code at office", "version": 1}, body["id"])
    assert unchanged.json()["geocode_source"] == body["geocode_source"]
    moved = send_location({**full, "address_line": "1 Nowhere Rd", "version": 2}, body["id"])
    assert moved.json()["geocode_status"] == "NOT_FOUND" and moved.json()["latitude"] is None
    assert moved.json()["mappable"] is False
    offline = send_location({**full, "address_line": "9 Offline Ave"})
    assert offline.json()["geocode_status"] == "FAILED"
    city = send_location({"name": "Gary area", "kind": "CITY", "city": "Gary", "state": "IN"})
    assert city.json()["geocode_status"] == "NONE" and city.json()["mappable"] is False


def test_road_route_uses_truck_profile_and_never_leaks_the_key(workspace, monkeypatch):
    import app.road_routes as road_routes

    client, _ = workspace
    booked = str(demo_id("shipment:multi-pickup"))
    calls = []

    def fake_call(api_key, params):
        calls.append((api_key, dict(params)))
        section = {
            "summary": {"length": 160934.4, "duration": 5400},
            "polyline": "BFoz5xJ67i1B1B7PzIhaxL7Y",
            "tolls": [{"fares": [{"price": {"currency": "USD", "value": 7.25}}]}],
        }
        return {"routes": [{"sections": [section]}]}

    monkeypatch.setattr(road_routes, "call_here", fake_call)
    headers = csrf_headers(client, "demo.dispatcher")
    body = {"vehicle_class": "TRACTOR", "hazmat_class": "3", "cargo": ["ALCOHOL"]}
    unconfigured = client.post(f"/api/v1/shipments/{booked}/road-route", headers=headers, json=body)
    assert unconfigured.status_code == 503
    assert unconfigured.json()["code"] == "ROUTING_NOT_CONFIGURED"

    client.app.state.settings = Settings(
        _env_file=None, database_url=None, here_api_key=SecretStr("synthetic-here-key")
    )
    result = client.post(f"/api/v1/shipments/{booked}/road-route", headers=headers, json=body)
    assert result.status_code == 200, result.text
    data = result.json()
    assert [r["mode"] for r in data["routes"]] == ["short", "fast"]
    assert data["routes"][0]["miles"] == 100.0 and data["routes"][0]["tolls"]["total"] == 7.25
    assert data["vehicle"]["gross_weight_source"] == "CLASS_DEFAULT"
    assert {f["code"] for f in data["compliance"]} >= {"HAZMAT_DRIVER", "ALCOHOL_LICENSING"}
    assert "synthetic-here-key" not in result.text
    key, params = calls[0]
    assert key == "synthetic-here-key"
    assert params["vehicle[shippedHazardousGoods]"] == "flammable"
    assert "via" in params  # two pickups + delivery: the middle stop is a via point

    with_vehicle = client.post(
        f"/api/v1/shipments/{booked}/road-route",
        headers=headers,
        json={"vehicle_class": "STRAIGHT_TRUCK", "modes": ["short"],
              "vehicle_id": str(demo_id("vehicle:straight"))},
    )  # fmt: skip
    assert with_vehicle.status_code == 200 and len(with_vehicle.json()["routes"]) == 1

    bad = client.post(
        f"/api/v1/shipments/{booked}/road-route",
        headers=headers,
        json={"vehicle_class": "TRACTOR", "hazmat_class": "12"},
    )
    assert bad.status_code == 422
    draft = str(demo_id("shipment:consolidation"))  # city-level stops: no street address
    unmapped = client.post(f"/api/v1/shipments/{draft}/road-route", headers=headers, json=body)
    assert unmapped.status_code == 422 and unmapped.json()["code"] == "ROUTE_NOT_MAPPABLE"
    assert client.get(f"/api/v1/shipments/{draft}/tracking").json()["route_mappable"] is False
    viewer = csrf_headers(client, "demo.viewer")
    denied = client.post(f"/api/v1/shipments/{booked}/road-route", headers=viewer, json=body)
    assert denied.status_code == 403


def test_ratecon_pdf_becomes_a_review_draft_and_is_not_stored(workspace):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
    from pdf_fixture import text_pdf
    from test_ratecon import RATECON

    client, session_factory = workspace
    headers = csrf_headers(client, "demo.dispatcher")
    pdf = text_pdf(RATECON.splitlines())
    with session_factory() as session:
        before = session.scalar(text("select count(*) from shipments"))
    parsed = client.post(
        "/api/v1/ratecons/parse",
        headers={**headers, "Content-Type": "application/pdf"},
        content=pdf,
    )
    assert parsed.status_code == 200, parsed.text
    body = parsed.json()
    assert body["stored"] is False and len(body["draft"]["stops"]) == 3
    with session_factory() as session:
        assert session.scalar(text("select count(*) from shipments")) == before
    wrong = client.post(
        "/api/v1/ratecons/parse",
        headers={**headers, "Content-Type": "text/plain"},
        content=b"hello",
    )
    assert wrong.status_code == 415
    unreadable = client.post(
        "/api/v1/ratecons/parse",
        headers={**headers, "Content-Type": "application/pdf"},
        content=b"%PDF-1.4 broken",
    )
    assert unreadable.status_code == 422
    viewer = csrf_headers(client, "demo.viewer")
    denied = client.post(
        "/api/v1/ratecons/parse", headers={**viewer, "Content-Type": "application/pdf"}, content=pdf
    )
    assert denied.status_code == 403


def test_each_user_keeps_their_own_theme(workspace):
    client, _ = workspace
    viewer = csrf_headers(client, "demo.viewer")
    assert client.get("/api/v1/auth/session").json()["ui_theme"] == "SYSTEM"
    assert client.put("/api/v1/auth/preferences", json={"ui_theme": "DARK"}).status_code == 403
    saved = client.put("/api/v1/auth/preferences", headers=viewer, json={"ui_theme": "DARK"})
    assert saved.status_code == 200 and saved.json()["ui_theme"] == "DARK"
    assert client.get("/api/v1/auth/session").json()["ui_theme"] == "DARK"
    bad = client.put("/api/v1/auth/preferences", headers=viewer, json={"ui_theme": "PINK"})
    assert bad.status_code == 422
    csrf_headers(client, "demo.admin")  # another user signs in on the same browser
    assert client.get("/api/v1/auth/session").json()["ui_theme"] == "SYSTEM"


def test_trip_with_confirmed_and_tentative_loads_driver_change_and_tonu(workspace):
    client, sessions = workspace
    headers = csrf_headers(client, "demo.dispatcher")
    booked = str(demo_id("shipment:multi-pickup"))
    draft = str(demo_id("shipment:consolidation"))
    truck = str(demo_id("vehicle:straight"))
    company, contracted = str(demo_id("driver:company")), str(demo_id("driver:carrier"))

    created = client.post(
        "/api/v1/trips",
        headers=headers,
        json={
            "vehicle_id": truck,
            "shipments": [
                {"shipment_id": booked, "commitment": "CONFIRMED"},
                {"shipment_id": draft, "commitment": "TENTATIVE"},
            ],
        },
    )
    assert created.status_code == 201, created.text
    trip = created.json()
    assert trip["trip_number"].startswith("TR-") and trip["status"] == "PLANNED"
    assert [s["commitment"] for s in trip["shipments"]] == ["CONFIRMED", "TENTATIVE"]
    load = trip["load"]
    assert Decimal(load["with_tentative"]["pallets"]) > Decimal(load["confirmed"]["pallets"])
    assert len(trip["stops"]) == 5

    again = client.post(
        "/api/v1/trips", headers=headers, json={"shipments": [{"shipment_id": booked}]}
    )
    assert again.status_code == 409 and again.json()["code"] == "ON_ANOTHER_TRIP"
    trip_id, version = trip["id"], trip["version"]
    not_ready = client.patch(
        f"/api/v1/trips/{trip_id}",
        headers=headers,
        json={"version": version, "status": "DISPATCHED"},
    )
    assert not_ready.status_code == 422
    assigned = client.patch(
        f"/api/v1/trips/{trip_id}", headers=headers, json={"version": version, "driver_id": company}
    ).json()
    # A trip without a load plan cannot bypass the freight rules (ADR 0025): unknown permissions,
    # payload and weights block dispatch.
    blocked = client.patch(
        f"/api/v1/trips/{trip_id}",
        headers=headers,
        json={"version": assigned["version"], "status": "DISPATCHED"},
    )
    assert blocked.status_code == 409 and blocked.json()["code"] == "DISPATCH_BLOCKED"
    for reason in ("consolidation permission is unknown", "Payload", "weight unknown"):
        assert reason in blocked.json()["message"]
    with sessions() as session:  # the dispatcher records the missing facts
        for shipment_id in (booked, draft):
            session.execute(
                update(Shipment)
                .where(Shipment.id == shipment_id)
                .values(consolidation_permission=True)
            )
            session.execute(
                update(CargoLine)
                .where(CargoLine.shipment_id == UUID(shipment_id), CargoLine.weight_lb.is_(None))
                .values(weight_lb=500)
            )
        session.execute(update(Vehicle).where(Vehicle.id == UUID(truck)).values(payload_lb=20000))
        session.commit()
    dispatch = client.patch(
        f"/api/v1/trips/{trip_id}",
        headers=headers,
        json={"version": assigned["version"], "status": "DISPATCHED"},
    )
    assert dispatch.status_code == 200, dispatch.text
    dispatched = dispatch.json()
    assert dispatched["status"] == "DISPATCHED"
    swap = client.patch(
        f"/api/v1/trips/{trip_id}",
        headers=headers,
        json={"version": dispatched["version"], "driver_id": contracted},
    )
    assert swap.status_code == 409 and swap.json()["code"] == "USE_DRIVER_CHANGE"
    recovery = client.post(
        f"/api/v1/trips/{trip_id}/driver-changes",
        headers=headers,
        json={"to_driver_id": contracted, "reason": "BREAKDOWN", "location_text": "I-94 MM 210"},
    )
    assert recovery.status_code == 201, recovery.text
    body = recovery.json()
    assert body["driver"]["id"] == contracted
    assert (
        body["driver_changes"][0].items()
        >= {
            "reason": "BREAKDOWN",
            "from_driver": "Demo Company Driver",
            "to_driver": "Demo Carrier Driver",
            "location_text": "I-94 MM 210",
        }.items()
    )

    confirmed = client.patch(
        f"/api/v1/trips/{trip_id}/shipments/{draft}", headers=headers,
        json={"commitment": "CONFIRMED"},
    ).json()  # fmt: skip
    assert all(s["commitment"] == "CONFIRMED" for s in confirmed["shipments"])

    charge = client.post(
        f"/api/v1/shipments/{booked}/charges",
        headers=headers,
        json={"kind": "LINEHAUL", "amount": "1450.00", "source": "RATECON"},
    )
    assert charge.status_code == 201 and charge.json()["charges_total"] == "1450.00"
    shipment = client.get(f"/api/v1/shipments/{booked}").json()
    tonu = client.post(
        f"/api/v1/shipments/{booked}/tonu",
        headers=headers,
        json={"version": shipment["version"], "amount": "250.00", "notes": "Broker cancelled"},
    )
    assert tonu.status_code == 200, tonu.text
    dispatch = tonu.json()
    assert [c["kind"] for c in dispatch["charges"]] == ["LINEHAUL", "TONU"]
    assert client.get(f"/api/v1/shipments/{booked}").json()["status"] == "CANCELLED"
    tonu_id = dispatch["charges"][1]["id"]
    assert (
        client.delete(f"/api/v1/shipments/{booked}/charges/{tonu_id}", headers=headers).status_code
        == 409
    )
    after = client.get(f"/api/v1/trips/{trip_id}").json()
    assert Decimal(after["load"]["confirmed"]["pallets"]) < Decimal(
        load["with_tentative"]["pallets"]
    )

    listed = client.get("/api/v1/trips").json()
    assert listed["total"] == 1 and listed["items"][0]["confirmed"] == 2
    viewer = csrf_headers(client, "demo.viewer")
    assert client.post("/api/v1/trips", headers=viewer, json={}).status_code == 403
    assert (
        client.get(f"/api/v1/shipments/{draft}/dispatch").json()["trip"]["trip_number"]
        == trip["trip_number"]
    )


def test_dashboard_week_revenue_miles_rpm_drivers_and_warehouse(workspace):
    client, session_factory = workspace
    headers = csrf_headers(client, "demo.dispatcher")
    booked = str(demo_id("shipment:multi-pickup"))  # first pickup 2027-01-12
    company = demo_id("driver:company")
    with session_factory() as session:
        session.execute(
            text("update drivers set pay_type = 'PER_MILE', pay_rate = 0.6 where id = :id"),
            {"id": company},
        )
        session.commit()

    miles = client.put(
        f"/api/v1/shipments/{booked}/miles",
        headers=headers,
        json={"miles": "300", "source": "RATECON"},
    )
    assert miles.status_code == 200 and miles.json()["loaded_miles"] == "300.0"
    for body in (
        {"kind": "LINEHAUL", "amount": "1450.00"},
        {"kind": "WAREHOUSE", "label": "Cross-dock handling", "amount": "120.00"},
    ):
        assert (
            client.post(
                f"/api/v1/shipments/{booked}/charges", headers=headers, json=body
            ).status_code
            == 201
        )
    dispatch = client.get(f"/api/v1/shipments/{booked}/dispatch").json()
    assert dispatch["charges_total"] == "1450.00" and dispatch["costs_total"] == "120.00"
    assert dispatch["rpm"] == "4.83"
    trip = client.post(
        "/api/v1/trips",
        headers=headers,
        json={"driver_id": str(company), "shipments": [{"shipment_id": booked}]},
    ).json()

    week = client.get("/api/v1/dashboard", params={"period": "week", "today": "2027-01-14"}).json()
    current = week["current"]
    assert current["loads"] == 1 and current["revenue"] == "1450.00"
    assert current["loaded_miles"] == "300.0" and current["rpm"] == "4.83"
    assert current["warehouse_cost"] == "120.00" and current["warehouse_cost_per_load"] == "120.00"
    assert current["driver_pay"] == "180.00"
    assert len(week["series"]) == 7
    day = next(d for d in week["series"] if d["date"] == "2027-01-12")
    assert day["revenue"] == "1450.00" and day["rpm"] == "4.83"
    assert week["dispatchers"][0]["revenue"] == "1450.00"
    driver = week["drivers"][0]
    assert driver["driver"] == "Demo Company Driver" and driver["miles_estimated"] is True
    assert week["warehouse"][0]["warehouse_cost"] == "120.00"
    assert week["previous"]["loads"] == 0

    client.patch(
        f"/api/v1/trips/{trip['id']}",
        headers=headers,
        json={"version": trip["version"], "miles": "320"},
    )
    month = client.get(
        "/api/v1/dashboard", params={"period": "month", "today": "2027-01-20"}
    ).json()
    assert len(month["series"]) == 30 and month["current"]["driver_pay"] == "192.00"
    assert month["drivers"][0]["miles_estimated"] is False
    outside = client.get(
        "/api/v1/dashboard", params={"period": "week", "today": "2027-03-01"}
    ).json()
    assert outside["current"]["loads"] == 0 and outside["current"]["rpm"] is None


def test_saving_keeps_child_ids_and_status_needs_real_confirmations(workspace):
    client, _ = workspace
    headers = csrf_headers(client, "demo.dispatcher")
    created = send(client, "POST", "/api/v1/shipments", headers, shipment_payload()).json()
    ref_ids = sorted(r["id"] for r in created["references"])
    line_ids = sorted(c["id"] for c in created["cargo_lines"])

    def as_payload(item, **changes):
        index = {stop["id"]: i for i, stop in enumerate(item["stops"])}
        body = shipment_payload(
            references=[
                {k: r[k] for k in ("id", "ref_type", "raw_value", "issuer_party_id")}
                for r in item["references"]
            ],
            stops=[
                {**stop_in, "id": stop["id"]}
                for stop_in, stop in zip(shipment_payload()["stops"], item["stops"], strict=True)
            ],
            cargo_lines=[
                {
                    "id": c["id"],
                    "pickup_stop": index[c["pickup_stop_id"]],
                    "delivery_stop": index[c["delivery_stop_id"]],
                    "commodity": c["commodity"],
                    "quantity": c["quantity"],
                    "pallets": c["pallets"],
                }
                for c in item["cargo_lines"]
            ],
            version=item["version"],
        )
        body.update(changes)
        return body

    edited = send(
        client,
        "PUT",
        f"/api/v1/shipments/{created['id']}",
        headers,
        as_payload(created, notes="Gate code at dock 4"),
    )
    assert edited.status_code == 200, edited.text
    edited = edited.json()
    assert sorted(r["id"] for r in edited["references"]) == ref_ids
    assert sorted(c["id"] for c in edited["cargo_lines"]) == line_ids
    foreign = as_payload(edited)
    foreign["cargo_lines"][0]["id"] = str(uuid4())
    assert (
        send(client, "PUT", f"/api/v1/shipments/{created['id']}", headers, foreign).status_code
        == 422
    )

    def status(item, target):
        return send(
            client,
            "POST",
            f"/api/v1/shipments/{item['id']}/status",
            headers,
            {"status": target, "version": item["version"]},
        )

    booked = status(edited, "BOOKED").json()
    refused = status(booked, "ACTIVE")
    assert refused.status_code == 409 and refused.json()["code"] == "CONFIRMATION_REQUIRED"

    def confirm(item, position, event, **extra):
        stop = item["stops"][position]
        return send(
            client,
            "POST",
            f"/api/v1/shipments/{item['id']}/stops/{stop['id']}/confirmations",
            headers,
            {"event": event, "local_time": "2026-12-01T09:15", "version": item["version"], **extra},
        )

    assert confirm(booked, 0, "DELIVERED").status_code == 422  # a pickup stop
    from test_documents import PDF, pickup_papers, upload

    assert confirm(booked, 0, "PICKED_UP").json()["code"] == "DOCUMENTS_REQUIRED"
    pickup_papers(client, headers, created["id"], booked["stops"][0]["id"])
    pickup_papers(client, headers, created["id"], booked["stops"][1]["id"])
    booked = client.get(f"/api/v1/shipments/{created['id']}").json()
    picked = confirm(booked, 0, "PICKED_UP")
    assert picked.status_code == 200, picked.text
    active = status(picked.json(), "ACTIVE").json()
    assert active["status"] == "ACTIVE"
    early = confirm(active, 2, "DELIVERED")  # pickup 2 (Lombard) not confirmed yet
    assert early.status_code == 409
    both = confirm(active, 1, "PICKED_UP").json()
    future = confirm(both, 2, "DELIVERED", local_time="2030-01-01T10:00")
    assert future.status_code == 422 and future.json()["code"] == "FUTURE_TIME"
    delivered_stop = confirm(both, 2, "DELIVERED").json()
    assert delivered_stop["stops"][2]["confirmations"][0]["event"] == "DELIVERED"
    delivered = status(delivered_stop, "DELIVERED").json()
    no_pod = status(delivered, "CLOSED")
    assert no_pod.status_code == 409 and "POD" in no_pod.json()["message"]
    with_pod = confirm(delivered, 2, "DELIVERED", pod_reference="POD 8812").json()
    assert len(with_pod["stops"][2]["confirmations"]) == 1  # replaced, history kept
    assert status(with_pod, "CLOSED").json()["code"] == "CONFIRMATION_REQUIRED"  # no POD file
    pod = upload(client, headers, created["id"], "POD", PDF, with_pod["stops"][2]["id"])
    assert pod.status_code == 201, pod.text
    closed = status(with_pod, "CLOSED").json()
    assert closed["status"] == "CLOSED"
    listed = client.get("/api/v1/shipments", params={"q": created["internal_ref"]}).json()
    assert listed["items"][0]["pickups"] == 2 and listed["items"][0]["references"]


def test_site_time_zone_follows_the_map(workspace):
    """ADR 0021: a site's zone comes from its map point, and its local times use it."""
    client, _ = workspace
    headers = login(client)
    el_paso = send(
        client,
        "POST",
        "/api/v1/references/locations",
        headers,
        {
            "name": "El Paso dock",
            "kind": "FACILITY",
            "address_line": "1 Main St",
            "city": "El Paso",
            "state": "TX",
            "postal_code": "79901",
            "timezone": "America/Chicago",  # a state-based guess, wrong for El Paso
        },
    )
    assert el_paso.status_code == 201
    assert (el_paso.json()["timezone"], el_paso.json()["timezone_source"]) == (
        "America/Denver",
        "MAP",
    )
    unmapped = send(
        client,
        "POST",
        "/api/v1/references/locations",
        headers,
        {"name": "Somewhere in Texas", "kind": "CITY", "city": "Austin", "state": "TX"},
    )
    assert unmapped.json()["timezone"] is None  # split state, no point: unknown
    payload = shipment_payload()
    payload["stops"][2]["location_id"] = el_paso.json()["id"]
    payload["stops"][2]["appointment"]["timezone"] = "America/Chicago"
    created = send(client, "POST", "/api/v1/shipments", headers, payload)
    assert created.status_code == 201
    delivery = created.json()["stops"][2]
    assert delivery["timezone"] == "America/Denver"
    assert delivery["appointment"]["timezone"] == "America/Denver"
    assert delivery["appointment"]["utc_end"].startswith("2027-02-02T17:00")
    listed = client.get("/api/v1/shipments", params={"limit": 100}).json()["items"]
    row = next(item for item in listed if item["id"] == created.json()["id"])
    assert row["first_appointment_timezone"] == "America/Chicago"
