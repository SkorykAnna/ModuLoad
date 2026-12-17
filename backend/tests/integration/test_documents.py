"""Shipment documents (ADR 0020): types, stops, privacy, removal and the pickup / close gates."""
# ruff: noqa: F811

from datetime import date
from uuid import uuid4

from test_reference_access import login, workspace  # noqa: F401

from app.seed_scenarios import build, run, sid

PDF = b"%PDF-1.4\n% ModuLoad test document\n"
PNG = b"\x89PNG\r\n\x1a\n" + bytes(24)
FAKE = b"MZ\x90\x00 not a picture"


def upload(client, headers, shipment_id, kind, data, stop_id=None, key=None, filename=None):
    params = {"kind": kind}
    if stop_id:
        params["stop_id"] = stop_id
    if filename:
        params["filename"] = filename
    return client.post(
        f"/api/v1/shipments/{shipment_id}/documents",
        params=params,
        content=data,
        headers={**headers, "Idempotency-Key": key or str(uuid4()),
                 "Content-Type": "application/octet-stream"},
    )  # fmt: skip


def pickup_papers(client, headers, shipment_id, stop_id):
    """The BOL and a cargo photo that a pickup needs before it is confirmed."""
    for kind, data in (("BOL", PDF), ("CARGO_PHOTO", PNG)):
        response = upload(client, headers, shipment_id, kind, data, stop_id)
        assert response.status_code == 201, response.text


def papers_at(client, headers, code, site):
    """Pickup papers for a seeded shipment's pickup stop at a seeded site."""
    shipment = client.get(f"/api/v1/shipments/{sid(code)}").json()
    for stop in shipment["stops"]:
        if stop["stop_type"] == "PICKUP" and stop["location_id"] == str(sid(site)):
            pickup_papers(client, headers, shipment["id"], stop["id"])


def seeded(client, sessions):
    plan, as_of = build(date(2030, 1, 7))
    with sessions() as session:
        run(session, plan, date(2030, 1, 7), as_of)
        session.commit()
    return login(client)


def test_types_stops_privacy_and_removal(workspace):
    client, sessions = workspace
    headers = seeded(client, sessions)
    shipment = client.get(f"/api/v1/shipments/{sid('S09')}").json()
    pickup = next(s for s in shipment["stops"] if s["stop_type"] == "PICKUP")
    delivery = next(s for s in shipment["stops"] if s["stop_type"] == "DELIVERY")
    path = f"/api/v1/shipments/{shipment['id']}/documents"
    # The type comes from the bytes: a renamed program is refused whatever its name says.
    fake = upload(client, headers, shipment["id"], "BOL", FAKE, filename="bol.pdf")
    assert fake.status_code == 415 and fake.json()["code"] == "FILE_TYPE"
    assert upload(client, headers, shipment["id"], "RATE_CON", PNG).json()["code"] == "FILE_TYPE"
    assert upload(client, headers, shipment["id"], "CARGO_PHOTO", PDF).status_code == 415
    too_big = upload(client, headers, shipment["id"], "OTHER", PDF + bytes(4 * 1024 * 1024))
    assert too_big.status_code == 413
    wrong_stop = upload(client, headers, shipment["id"], "BOL", PDF, delivery["id"])
    assert wrong_stop.json()["code"] == "STOP_INVALID"
    # With one pickup stop, a BOL finds its stop by itself; a retry stores nothing twice.
    key = str(uuid4())
    bol = upload(client, headers, shipment["id"], "BOL", PDF, key=key, filename="../BOL 77.pdf")
    assert bol.status_code == 201, bol.text
    assert (bol.json()["stop_id"], bol.json()["filename"]) == (pickup["id"], "BOL 77.pdf")
    assert upload(client, headers, shipment["id"], "BOL", PDF, key=key).json() == bol.json()
    assert len(client.get(path).json()["items"]) == 1
    opened = client.get(f"{path}/{bol.json()['id']}/file")
    assert opened.status_code == 200 and opened.content == PDF
    assert opened.headers["content-type"] == "application/pdf"
    assert opened.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in opened.headers["content-security-policy"]
    # Removal keeps the row and asks why.
    removed = client.post(f"{path}/{bol.json()['id']}/remove", headers=headers, json={"reason": ""})
    assert removed.status_code == 422
    removed = client.post(f"{path}/{bol.json()['id']}/remove", headers=headers,
                          json={"reason": "Wrong shipment"})  # fmt: skip
    assert removed.status_code == 200 and removed.json()["active"] is False
    assert client.get(path).json()["items"][0]["removal_reason"] == "Wrong shipment"
    # Read-only users see the list but never open a file or upload one.
    client.cookies.clear()
    viewer = login(client, "demo.viewer")
    assert client.get(path).status_code == 200
    assert client.get(f"{path}/{bol.json()['id']}/file").status_code == 403
    assert upload(client, viewer, shipment["id"], "OTHER", PDF).status_code == 403


def test_pickup_needs_bol_and_photo_and_closing_needs_pod(workspace):
    client, sessions = workspace
    headers = seeded(client, sessions)
    shipment = client.get(f"/api/v1/shipments/{sid('S03')}").json()
    pickup = next(s for s in shipment["stops"] if s["stop_type"] == "PICKUP")
    delivery = next(s for s in shipment["stops"] if s["stop_type"] == "DELIVERY")
    base = f"/api/v1/shipments/{shipment['id']}"

    def confirm(item, stop, event):
        return client.post(
            f"{base}/stops/{stop['id']}/confirmations",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={"event": event, "local_time": "2026-12-01T09:15", "timezone": "America/Chicago",
                  "version": item["version"]},
        )  # fmt: skip

    def status(item, target):
        return client.post(f"{base}/status", headers={**headers, "Idempotency-Key": str(uuid4())},
                           json={"status": target, "version": item["version"]})  # fmt: skip

    upload(client, headers, shipment["id"], "BOL", PDF)
    blocked = confirm(shipment, pickup, "PICKED_UP")
    assert blocked.status_code == 409 and blocked.json()["code"] == "DOCUMENTS_REQUIRED"
    assert "cargo photo" in blocked.json()["message"]
    upload(client, headers, shipment["id"], "CARGO_PHOTO", PNG)
    picked = confirm(client.get(base).json(), pickup, "PICKED_UP")
    assert picked.status_code == 200, picked.text
    # Evidence behind a confirmed pickup stays unless another copy replaces it.
    papers = client.get(f"{base}/documents").json()["items"]
    bol = next(d for d in papers if d["kind"] == "BOL")
    kept = client.post(f"{base}/documents/{bol['id']}/remove", headers=headers,
                       json={"reason": "Oops"})  # fmt: skip
    assert kept.status_code == 409 and kept.json()["code"] == "DOCUMENT_IN_USE"
    active = status(picked.json(), "ACTIVE").json()
    delivered = status(confirm(active, delivery, "DELIVERED").json(), "DELIVERED").json()
    no_pod = status(delivered, "CLOSED")
    assert no_pod.status_code == 409 and "POD" in no_pod.json()["message"]
    pod = upload(client, headers, shipment["id"], "POD", PDF)
    assert pod.status_code == 201 and pod.json()["stop_id"] == delivery["id"]
    closed = status(client.get(base).json(), "CLOSED")
    assert closed.status_code == 200 and closed.json()["status"] == "CLOSED"
    locked = client.post(f"{base}/documents/{pod.json()['id']}/remove", headers=headers,
                         json={"reason": "x"})  # fmt: skip
    assert locked.json()["code"] == "DOCUMENT_IN_USE"
