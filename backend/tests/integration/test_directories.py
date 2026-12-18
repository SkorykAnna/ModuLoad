# ruff: noqa: E501
"""Resource directories R1–R3 on real PostgreSQL (ADR 0018; plan §16 acceptance IDs in names)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from test_reference_access import csrf_headers, login, workspace  # noqa: F401

from app.directories import area_conflicts
from app.seed_demo_clean import demo_id

PARTY_BROKER = demo_id("party:0")
PARTY_CARRIER = demo_id("party:4")


def post(client, path, headers, body, key=True):
    extra = {"Idempotency-Key": str(uuid4())} if key else {}
    return client.post(path, headers={**headers, **extra}, json=body)


def make(client, headers, kind, body):
    response = post(client, f"/api/v1/references/{kind}", headers, body)
    assert response.status_code == 201, response.text
    return response.json()


def test_rt02_rt03_rt04_one_identity_many_roles_and_independent_site_fields(workspace):  # noqa: F811
    client, _ = workspace
    admin = login(client)
    both = make(client, admin, "parties", {"name": "Two Hats Demo", "roles": ["BROKER", "CARRIER"]})
    brokers = client.get("/api/v1/directory/parties", params={"role": "BROKER", "q": "Two Hats"})
    carriers = client.get("/api/v1/directory/parties", params={"role": "CARRIER", "q": "Two Hats"})
    assert [p["id"] for p in brokers.json()["items"]] == [both["id"]]
    assert [p["id"] for p in carriers.json()["items"]] == [both["id"]]  # R-T02 one identity

    site = make(
        client, admin, "locations",
        {"name": "Hub Demo", "kind": "FACILITY", "address_line": "100 Main St", "city": "Lombard",
         "state": "IL", "postal_code": "60148", "timezone": "America/Chicago"},
    )  # fmt: skip
    city = make(client, admin, "locations", {"name": "Just a city", "kind": "CITY", "city": "Joliet",
                                              "state": "IL", "timezone": "America/Chicago"})  # fmt: skip
    refused = client.put(f"/api/v1/locations/{city['id']}/site-profile", headers=admin,
                         json={"capabilities": ["SHIPPER"]})  # fmt: skip
    assert refused.status_code == 422 and refused.json()["code"] == "FACILITY_REQUIRED"
    profile = client.put(
        f"/api/v1/locations/{site['id']}/site-profile",
        headers=admin,
        json={"capabilities": ["SHIPPER", "WAREHOUSE", "CROSS_DOCK"], "ownership": "COMPANY",
              "fee_mode": "PAID", "dock_high_only": "REQUIRED"},
    )  # fmt: skip
    assert profile.status_code == 200, profile.text
    body = profile.json()
    assert body["fee_rate"] is None and body["ownership"] == "COMPANY"  # R-T04: paid, rate unknown
    facilities = client.get("/api/v1/directory/sites", params={"view": "facilities", "q": "Hub"})
    warehouses = client.get("/api/v1/directory/sites", params={"view": "warehouses", "q": "Hub"})
    assert facilities.json()["items"][0]["id"] == warehouses.json()["items"][0]["id"]  # R-T03
    assert "Dock high only" in warehouses.json()["items"][0]["rules"]
    stale = client.put(f"/api/v1/locations/{site['id']}/site-profile", headers=admin,
                       json={"capabilities": ["WAREHOUSE"], "ownership": "EXTERNAL",
                             "fee_mode": "FREE", "version": 7})  # fmt: skip
    assert stale.status_code == 409
    external_free = client.put(
        f"/api/v1/locations/{site['id']}/site-profile", headers=admin,
        json={"capabilities": ["WAREHOUSE"], "ownership": "EXTERNAL", "fee_mode": "FREE",
              "version": body["version"]},
    )  # fmt: skip
    assert (
        external_free.json()["ownership"] == "EXTERNAL"
        and external_free.json()["fee_mode"] == "FREE"
    )
    bad_rate = client.put(f"/api/v1/locations/{site['id']}/site-profile", headers=admin,
                          json={"capabilities": ["WAREHOUSE"], "fee_mode": "FREE", "fee_rate": "10"})  # fmt: skip
    assert bad_rate.status_code == 422


def test_rt01_approval_is_admin_and_contacts_are_scoped(workspace):  # noqa: F811
    client, _ = workspace
    dispatcher = csrf_headers(client, "demo.dispatcher")
    broker = str(PARTY_BROKER)
    flagged = client.put(f"/api/v1/parties/{broker}/profile", headers=dispatcher,
                         json={"approval_status": "APPROVED"})  # fmt: skip
    assert flagged.status_code == 403 and flagged.json()["code"] == "ADMIN_DECISION"
    channels = client.put(f"/api/v1/parties/{broker}/profile", headers=dispatcher,
                          json={"allowed_channels": ["EMAIL"], "channel_policy": "ONLY"})  # fmt: skip
    assert channels.status_code == 200 and channels.json()["channel_label"] == "Email only"
    contact = post(
        client, "/api/v1/contacts", dispatcher,
        {"owner": f"party:{broker}", "display_name": "Dispatch desk",
         "link": {"purpose": "DISPATCH", "primary_for_purpose": True},
         "methods": [{"kind": "PHONE", "value": "+1 202 555 0101", "label": "PRIMARY"},
                     {"kind": "PHONE", "value": "+1 202 555 0102", "label": "BACKUP"},
                     {"kind": "EMAIL", "value": "dispatch@cedar.example.test", "label": "PRIMARY"}]},
    )  # fmt: skip
    assert contact.status_code == 201, contact.text
    methods = contact.json()["items"][0]["methods"]
    assert {m["label"] for m in methods} == {"PRIMARY", "BACKUP"}
    two_primary = post(
        client, "/api/v1/contacts", dispatcher,
        {"owner": f"party:{broker}", "display_name": "Bad",
         "methods": [{"kind": "PHONE", "value": "+1 202 555 0103", "label": "PRIMARY"},
                     {"kind": "PHONE", "value": "+1 202 555 0104", "label": "PRIMARY"}]},
    )  # fmt: skip
    assert two_primary.status_code == 422
    twin = post(
        client, "/api/v1/contacts", dispatcher,
        {"owner": f"party:{PARTY_CARRIER}", "display_name": "Same number",
         "methods": [{"kind": "PHONE", "value": "(202) 555-0101", "label": "PRIMARY"}]},
    )  # fmt: skip
    assert twin.status_code == 201
    contact_id = contact.json()["items"][0]["contact_id"]
    assert (
        twin.json()["duplicates"] == []
    )  # "(202) 555-0101" ≠ "+1 202 555 0101" (no country guess)
    same = post(
        client, "/api/v1/contacts", dispatcher,
        {"owner": f"party:{PARTY_CARRIER}", "display_name": "Same desk",
         "methods": [{"kind": "PHONE", "value": "+1 (202) 555-0101", "label": "PRIMARY"}]},
    )  # fmt: skip
    assert [d["display_name"] for d in same.json()["duplicates"]] == ["Dispatch desk"]  # hint only

    client.cookies.clear()
    login(client, "demo.viewer")
    hidden = client.get("/api/v1/contacts", params={"owner": f"party:{broker}"}).json()
    assert hidden["hidden"] is True and "methods" not in hidden["items"][0]  # R-T01 redaction
    profile = client.get(f"/api/v1/parties/{broker}/profile").json()
    assert profile["channel_label"] == "Email only"

    client.cookies.clear()
    admin = login(client)
    approved = client.put(
        f"/api/v1/parties/{broker}/profile", headers=admin,
        json={"approval_status": "NOT_APPROVED", "do_not_use": True,
              "allowed_channels": ["EMAIL"], "channel_policy": "ONLY"},
    )  # fmt: skip
    assert approved.status_code == 422  # Do not use needs a reason
    approved = client.put(
        f"/api/v1/parties/{broker}/profile", headers=admin,
        json={"approval_status": "NOT_APPROVED", "do_not_use": True, "do_not_use_reason": "Test",
              "allowed_channels": ["EMAIL"], "channel_policy": "ONLY", "version": 1},
    )  # fmt: skip
    assert approved.status_code == 200 and approved.json()["do_not_use"] is True
    other = str(uuid4())
    assert client.get(f"/api/v1/parties/{other}/profile").status_code == 404

    # R-T18: deactivate the primary phone; identity and backup stay, explicit new primary.
    current = client.get("/api/v1/contacts", params={"owner": f"party:{broker}"}).json()["items"][0]
    kept = [m for m in current["methods"] if m["label"] == "BACKUP" or m["kind"] == "EMAIL"]
    kept = [{**{k: m[k] for k in ("id", "kind", "value", "label")},
             "label": "PRIMARY" if m["kind"] == "PHONE" else m["label"]} for m in kept]  # fmt: skip
    updated = client.patch(
        f"/api/v1/contacts/{contact_id}", headers=admin, params={"owner": f"party:{broker}"},
        json={"display_name": "Dispatch desk", "version": current["version"], "methods": kept},
    )  # fmt: skip
    assert updated.status_code == 200, updated.text
    phones = [m for m in updated.json()["items"][0]["methods"] if m["kind"] == "PHONE"]
    assert [(m["value"], m["label"], m["active"]) for m in phones if m["active"]] == [
        ("+1 202 555 0102", "PRIMARY", True)
    ]
    assert any(not m["active"] for m in phones)  # old primary kept as history


def test_rt16_rt17_typed_traits_and_rt20_poc(workspace):  # noqa: F811
    client, _ = workspace
    admin = login(client)
    truck = f"vehicle:{demo_id('vehicle:straight')}"

    def traits(values, target=truck):
        return client.put(
            "/api/v1/traits", headers=admin, json={"target": target, "values": values}
        )

    assert traits([{"code": "STRAPS", "presence": "NO", "quantity": 5}]).status_code == 422
    assert traits([{"code": "STRAPS", "presence": "YES", "quantity": 0}]).status_code == 422
    assert traits([{"code": "STRAPS", "presence": "UNKNOWN", "quantity": 2}]).status_code == 422
    assert traits([{"code": "BODY_SIDES", "choice": "HARD_AND_SOFT"}]).status_code == 422
    assert traits([{"code": "PPE", "presence": "YES"}]).status_code == 422  # wrong scope
    ok = traits(
        [{"code": "STRAPS", "presence": "YES", "quantity": 12},
         {"code": "BLANKETS", "presence": "UNKNOWN"},
         {"code": "PALLET_JACK", "presence": "NO"},
         {"code": "BODY_SIDES", "choice": "SOFT"},
         {"code": "LIFTGATE", "presence": "YES", "number_value": "2500"}]
    )  # fmt: skip
    assert ok.status_code == 200, ok.text
    by_code = {t["code"]: t for t in ok.json()}
    assert by_code["STRAPS"]["quantity"] == 12 and by_code["BLANKETS"]["quantity"] is None
    assert by_code["PALLET_JACK"]["quantity"] == 0  # No → 0, Unknown → null
    found = client.get(
        "/api/v1/directory/trucks", params={"feature": "LIFTGATE", "ownership": "CONTRACTED"}
    ).json()
    assert [t["name"] for t in found["items"]] == ["DEMO-BOX-26"]

    driver = f"driver:{demo_id('driver:company')}"
    scope = traits([{"code": "OPERATING_SCOPE", "choice": "LONG_HAUL", "strength": "REQUIRED"},
                    {"code": "PPE", "presence": "YES", "items": ["VEST", "GLOVES"]}], driver)  # fmt: skip
    assert scope.status_code == 200, scope.text
    assert traits([{"code": "SUSPECTED_SCAM"}], f"party:{PARTY_BROKER}").status_code == 422
    tagged = traits([{"code": "SUSPECTED_SCAM", "note": "Synthetic negative test"}],
                    f"party:{PARTY_BROKER}")  # fmt: skip
    assert tagged.status_code == 200
    brokers = client.get(
        "/api/v1/directory/parties", params={"role": "BROKER", "tag": "SUSPECTED_SCAM"}
    )
    assert [b["id"] for b in brokers.json()["items"]] == [str(PARTY_BROKER)]

    site = str(demo_id("facility:detroit"))
    client.put(f"/api/v1/locations/{site}/site-profile", headers=admin,
               json={"capabilities": ["RECEIVER"], "poc_only": "REQUIRED"})  # fmt: skip
    listed = client.get(
        "/api/v1/directory/sites", params={"view": "facilities", "q": "Detroit"}
    ).json()
    assert listed["items"][0]["issues"] == ["POC missing"]
    post(client, "/api/v1/contacts", admin,
         {"owner": f"location:{site}", "display_name": "Receiving POC",
          "link": {"purpose": "RECEIVING", "is_designated_poc": True},
          "methods": [{"kind": "PHONE", "value": "+1 202 555 0150", "label": "PRIMARY"}]})  # fmt: skip
    listed = client.get(
        "/api/v1/directory/sites", params={"view": "facilities", "q": "Detroit"}
    ).json()
    assert listed["items"][0]["issues"] == []


def test_rt19_credentials_and_rt21_area(workspace):  # noqa: F811
    client, session_factory = workspace
    driver = str(demo_id("driver:company"))
    dispatcher = csrf_headers(client, "demo.dispatcher")
    refused = client.put(f"/api/v1/drivers/{driver}/credentials/WORK_AUTHORIZATION",
                         headers=dispatcher, json={"status": "NOT_AUTHORIZED"})  # fmt: skip
    assert refused.status_code == 403
    asked = client.put(f"/api/v1/drivers/{driver}/credentials/TWIC", headers=dispatcher,
                       json={"status": "VERIFIED", "expires_on": "2020-01-01"})  # fmt: skip
    assert asked.status_code == 202  # a dispatcher asks; an admin approves (ADR 0022)
    numbers = client.put(f"/api/v1/drivers/{driver}/credentials/TWIC", headers=dispatcher,
                         json={"status": "VERIFIED", "notes": "card 12345678"})  # fmt: skip
    assert numbers.status_code == 422

    client.cookies.clear()
    admin = login(client)
    item = client.get("/api/v1/approvals").json()["items"][0]
    twic = client.request(item["method"], item["path"], json=item["body"],
                          headers={**admin, "X-Change-Request": item["id"]})  # fmt: skip
    assert twic.status_code == 200 and twic.json()["items"][0]["expired_by_date"] is True
    set_auth = client.put(f"/api/v1/drivers/{driver}/credentials/WORK_AUTHORIZATION",
                          headers=admin, json={"status": "NOT_AUTHORIZED"})  # fmt: skip
    assert set_auth.status_code == 200
    assert {i["credential_type"] for i in set_auth.json()["items"]} == {
        "TWIC",
        "WORK_AUTHORIZATION",
    }

    client.cookies.clear()
    csrf_headers(client, "demo.dispatcher")
    seen = client.get(f"/api/v1/drivers/{driver}/credentials").json()
    assert seen["restricted"] is True
    assert {i["credential_type"] for i in seen["items"]} == {"TWIC"}  # redacted server-side
    client.cookies.clear()
    login(client, "demo.viewer")
    assert client.get(f"/api/v1/drivers/{driver}/credentials").json()["items"] == []

    client.cookies.clear()
    admin = login(client)
    areas = client.put(f"/api/v1/drivers/{driver}/areas", headers=admin, json={"areas": [
        {"region_kind": "CITY", "city": "Laredo", "state": "TX", "mode": "AVOID", "reason": "BORDER_AREA"},
        {"region_kind": "CITY", "city": "El Paso", "state": "tx", "mode": "AVOID", "reason": "BORDER_AREA"},
    ]})  # fmt: skip
    assert areas.status_code == 200, areas.text
    with session_factory() as session:
        assert area_conflicts(session, demo_id("driver:company"), [("Dallas", "TX")]) == []
        assert area_conflicts(session, demo_id("driver:company"), [("laredo", "TX")]) == [
            "Driver avoids Laredo, TX"
        ]


def test_rt05_to_rt13_crews_statuses_and_archive(workspace):  # noqa: F811
    client, _ = workspace
    admin = login(client)
    truck = str(demo_id("vehicle:sprinter"))
    sprinter = make(client, admin, "vehicles", {"name": "BOX-2", "ownership": "COMPANY",
                                                "category": "STRAIGHT_TRUCK"})["id"]  # fmt: skip
    d1 = str(demo_id("driver:company"))
    d2 = make(client, admin, "drivers", {"name": "Second Company Driver", "ownership": "COMPANY"})[
        "id"
    ]
    d3 = make(client, admin, "drivers", {"name": "Third Company Driver", "ownership": "COMPANY"})[
        "id"
    ]
    contracted = str(demo_id("driver:carrier"))
    start = (datetime.now(UTC) - timedelta(hours=6)).isoformat()

    def crew(body):
        return post(client, "/api/v1/resources/crew-assignments", admin, body)

    alone = client.get(f"/api/v1/resources/drivers/{d1}/state").json()
    assert alone["current"] is None  # R-T05 driver without vehicle
    team_of_one = crew({"vehicle_id": truck, "kind": "TRUE_TEAM", "state": "ACTIVE",
                        "members": [{"driver_id": d1}], "effective_at": start})  # fmt: skip
    assert team_of_one.status_code == 422  # R-T07
    solo_of_two = crew({"vehicle_id": truck, "kind": "SOLO", "state": "ACTIVE", "effective_at": start,
                        "members": [{"driver_id": d1}, {"driver_id": d2, "slot": "SECONDARY"}]})  # fmt: skip
    assert solo_of_two.status_code == 422  # R-T06
    draft = crew({"vehicle_id": truck, "kind": "TRUE_TEAM", "state": "DRAFT",
                  "members": [{"driver_id": d1}]})  # fmt: skip
    assert draft.status_code == 201 and draft.json()["blockers"]  # incomplete draft is visible
    cross = crew({"vehicle_id": truck, "kind": "SOLO", "state": "ACTIVE", "effective_at": start,
                  "members": [{"driver_id": contracted}]})  # fmt: skip
    assert cross.status_code == 409 and cross.json()["code"] == "CROSS_OWNER_CREW"

    team = crew({"vehicle_id": truck, "kind": "TRUE_TEAM", "state": "ACTIVE", "effective_at": start,
                 "members": [{"driver_id": d1}, {"driver_id": d2, "slot": "SECONDARY"}]})  # fmt: skip
    assert team.status_code == 201, team.text
    team = team.json()
    vehicle_state = client.get(f"/api/v1/resources/vehicles/{truck}/state").json()
    assert vehicle_state["assignment"] == "TRUE_TEAM" and len(vehicle_state["crew"]["members"]) == 2
    for driver in (d1, d2):  # both cards read the same projection
        assert (
            client.get(f"/api/v1/resources/drivers/{driver}/state").json()["current"]["id"]
            == team["id"]
        )

    overlap = crew({"vehicle_id": truck, "kind": "SOLO", "state": "ACTIVE", "effective_at": start,
                    "members": [{"driver_id": d3}]})  # fmt: skip
    assert overlap.status_code == 409 and overlap.json()["code"] == "CREW_CONFLICT"  # R-T09
    double = crew({"vehicle_id": sprinter, "kind": "SOLO", "state": "ACTIVE", "effective_at": start,
                   "members": [{"driver_id": d1}]})  # fmt: skip
    assert double.status_code == 409  # R-T08

    later = (datetime.now(UTC) + timedelta(days=3)).isoformat()
    future = crew({"vehicle_id": sprinter, "kind": "SOLO", "state": "PLANNED", "planned_start": later,
                   "members": [{"driver_id": d3}]})  # fmt: skip
    assert future.status_code == 201  # R-T10
    assert client.get(f"/api/v1/resources/drivers/{d3}/state").json()["current"] is None
    assert len(client.get(f"/api/v1/resources/drivers/{d3}/state").json()["future"]) == 1

    def status(target, axis, value):
        return post(client, "/api/v1/resources/status-events", admin,
                    {"target": target, "axis": axis, "value": value, "effective_at": start})  # fmt: skip

    assert status(f"vehicle:{truck}", "MOVEMENT", "IN_TRANSIT").status_code == 201
    assert status(f"driver:{d1}", "DUTY", "DRIVING").status_code == 201
    assert status(f"driver:{d2}", "DUTY", "RESTING").status_code == 201
    assert status(f"driver:{d1}", "MOVEMENT", "PARKED").status_code == 422
    drivers = client.get("/api/v1/directory/drivers", params={"assigned": "yes"}).json()["items"]
    assert {(d["name"], d["duty"], d["crew"]) for d in drivers} == {
        ("Demo Company Driver", "DRIVING", "TRUE_TEAM"),
        ("Second Company Driver", "RESTING", "TRUE_TEAM"),
    }  # R-T12

    key = str(uuid4())
    body = {"kind": "SOLO", "members": [{"driver_id": d2}], "reason": "D1 off for home time",
            "version": team["version"]}  # fmt: skip
    first = client.post(f"/api/v1/resources/crew-assignments/{team['id']}/reassign",
                        headers={**admin, "Idempotency-Key": key}, json=body)  # fmt: skip
    retry = client.post(f"/api/v1/resources/crew-assignments/{team['id']}/reassign",
                        headers={**admin, "Idempotency-Key": key}, json=body)  # fmt: skip
    assert first.status_code == 201 and retry.json()["id"] == first.json()["id"]  # R-T11
    history = client.get(f"/api/v1/resources/vehicles/{truck}/state").json()["history"]
    assert [h["state"] for h in history][:2] == ["ACTIVE", "ENDED"]
    assert client.get(f"/api/v1/resources/drivers/{d1}/state").json()["current"] is None

    assert status(f"vehicle:{truck}", "SERVICE", "MAINTENANCE").status_code == 201  # R-T13
    warnings = client.get(f"/api/v1/resources/vehicles/{truck}/state").json()["warnings"]
    assert any("maintenance" in w for w in warnings)
    archive = client.patch(
        f"/api/v1/references/vehicles/{truck}",
        headers={**admin, "Idempotency-Key": str(uuid4())},
        json={**{k: v for k, v in client.get(f"/api/v1/references/vehicles/{truck}").json().items()
                 if k not in ("id", "origin", "updated_at")}, "active": False},
    )  # fmt: skip
    assert archive.status_code == 409 and archive.json()["code"] == "RESOURCE_ASSIGNED"  # R-T38
    current = client.get(f"/api/v1/resources/vehicles/{truck}/state").json()["crew"]
    ended = post(client, f"/api/v1/resources/crew-assignments/{current['id']}/end", admin,
                 {"version": current["version"], "reason": "Shop"}, key=False)  # fmt: skip
    assert ended.status_code == 200
    again = crew(
        {"vehicle_id": truck, "kind": "SOLO", "state": "ACTIVE", "members": [{"driver_id": d1}]}
    )
    assert again.status_code == 409 and again.json()["code"] == "VEHICLE_NOT_IN_SERVICE"


def test_rt15_tractor_trailer_coupling(workspace):  # noqa: F811
    client, _ = workspace
    admin = login(client)
    tractor = make(client, admin, "vehicles", {"name": "TRC-1", "ownership": "COMPANY",
                                               "category": "TRACTOR"})["id"]  # fmt: skip
    trailer = str(demo_id("vehicle:trailer"))
    wrong = post(client, "/api/v1/resources/couplings", admin,
                 {"tractor_id": trailer, "trailer_id": tractor}, key=False)  # fmt: skip
    assert wrong.status_code == 422
    coupled = post(client, "/api/v1/resources/couplings", admin,
                   {"tractor_id": tractor, "trailer_id": trailer}, key=False)  # fmt: skip
    assert coupled.status_code == 201, coupled.text
    state = client.get(f"/api/v1/resources/vehicles/{tractor}/state").json()
    assert state["cargo_space_from"] == "TRAILER" and state["coupling"]["trailer"] == "DEMO-TRL-01"
    other = make(client, admin, "vehicles", {"name": "TRC-2", "ownership": "COMPANY",
                                             "category": "TRACTOR"})["id"]  # fmt: skip
    busy = post(client, "/api/v1/resources/couplings", admin,
                {"tractor_id": other, "trailer_id": trailer}, key=False)  # fmt: skip
    assert busy.status_code == 409
    on_trailer = post(client, "/api/v1/resources/crew-assignments", admin,
                      {"vehicle_id": trailer, "kind": "SOLO", "state": "ACTIVE",
                       "members": [{"driver_id": str(demo_id("driver:company"))}]})  # fmt: skip
    assert on_trailer.status_code == 422
