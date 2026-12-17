"""Local and OTR assignment race on separate PostgreSQL connections."""

import threading
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_admin_concurrency import concurrent_app  # noqa: F401
from test_local_dispatch import post
from test_reference_access import login

from app.seed_scenarios import build, run, sid


def test_concurrent_local_and_trip_assignment_has_one_winner(concurrent_app):  # noqa: F811
    application, engine = concurrent_app
    plan, as_of = build(date(2030, 1, 7))
    with Session(engine) as session:
        run(session, plan, date(2030, 1, 7), as_of)
        session.commit()
    first = TestClient(application, base_url="http://127.0.0.1")
    second = TestClient(application, base_url="http://127.0.0.1")
    a_headers, b_headers = login(first), login(second, "demo.dispatcher")
    resources = {"driver_id": str(sid("D01")), "vehicle_id": str(sid("V01"))}
    barrier = threading.Barrier(2)
    results = []

    def assign(client, path, headers, payload):
        barrier.wait(timeout=10)
        results.append(post(client, path, headers, payload).status_code)

    local = {
        **resources,
        "title": "Race",
        "task_type": "MAINTENANCE",
        "planned_start": "2030-01-07T12:00:00Z",
        "planned_end": "2030-01-07T16:00:00Z",
    }
    threads = [
        threading.Thread(target=assign, args=(first, "/api/v1/local-tasks", a_headers, local)),
        threading.Thread(target=assign, args=(second, "/api/v1/trips", b_headers, resources)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(results) == [201, 409]
