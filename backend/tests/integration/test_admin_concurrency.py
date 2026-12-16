"""Two admins demoting each other at the same time must leave one admin (real PostgreSQL).

The usual `workspace` fixture shares one connection, so true concurrency needs its own
committed schema and a connection per request.
"""

import os
import threading
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from test_reference_access import PASSWORDS, csrf_headers  # type: ignore[import-not-found]

import app.users as users_module
from app.config import Settings
from app.db.session import database
from app.main import create_app
from app.seed_demo_clean import demo_id, seed


@pytest.fixture
def concurrent_app():
    url = os.environ.get("TMS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("TMS_TEST_DATABASE_URL not configured; requires real PostgreSQL")
    schema = f"test_{uuid4().hex}"
    admin_engine = create_engine(url)
    with admin_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
    try:
        with engine.begin() as connection:
            config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
        with Session(engine) as session:
            seed(session, PASSWORDS)
            session.commit()
        application = create_app(Settings(_env_file=None, database_url=None))

        def per_request():
            with Session(engine) as session:
                yield session

        application.dependency_overrides[database] = per_request
        yield application, engine
    finally:
        engine.dispose()
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin_engine.dispose()


def test_two_admins_cannot_demote_each_other_at_once(concurrent_app, monkeypatch):
    application, engine = concurrent_app
    first = TestClient(application, base_url="http://127.0.0.1")
    second = TestClient(application, base_url="http://127.0.0.1")
    a_headers = csrf_headers(first, "demo.admin")
    promoted = first.patch(
        f"/api/v1/admin/users/{demo_id('demo.dispatcher')}",
        headers=a_headers,
        json={"roles": ["ADMIN"], "active": True},
    )
    assert promoted.status_code == 200, promoted.text
    b_headers = csrf_headers(second, "demo.dispatcher")

    # Hold both requests right after they count admins: without the lock both would
    # count two and both demotions would commit. With the lock the second request
    # waits for the first, then finds its own admin role gone.
    barrier = threading.Barrier(2)
    counted = users_module.active_admins

    def slow_count(session, organization_id):
        result = counted(session, organization_id)
        try:
            barrier.wait(timeout=2)
        except threading.BrokenBarrierError:
            pass
        return result

    monkeypatch.setattr(users_module, "active_admins", slow_count)
    results: dict[str, int] = {}

    def demote(name, client, headers, target):
        response = client.patch(
            f"/api/v1/admin/users/{demo_id(target)}",
            headers=headers,
            json={"roles": ["READ_ONLY"], "active": True},
        )
        results[name] = response.status_code

    threads = [
        threading.Thread(target=demote, args=("a", first, a_headers, "demo.dispatcher")),
        threading.Thread(target=demote, args=("b", second, b_headers, "demo.admin")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert sorted(results.values()) == [200, 403], results
    with engine.connect() as connection:
        admins = connection.execute(
            text(
                "select count(*) from memberships m join users u on u.id = m.user_id "
                "where u.active and m.roles @> '[\"ADMIN\"]'::jsonb"
            )
        ).scalar()
    assert admins == 1
