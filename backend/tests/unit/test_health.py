from unittest.mock import MagicMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.db.health import SCHEMA_REVISION, check_database
from app.main import create_app


def test_liveness_never_needs_database(settings):
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        result = client.get("/api/v1/health/live")
        assert result.status_code == 200
        assert result.json()["status"] == "alive"
        assert result.json()["demo_mode"] is True
        assert UUID(result.headers["X-Correlation-ID"])
        assert result.headers["Cache-Control"] == "no-store"


def test_readiness_requires_configured_database(settings):
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        result = client.get("/api/v1/health/ready")
        assert result.status_code == 503
        assert result.json()["code"] == "DATABASE_NOT_READY"
        assert result.json()["correlation_id"] == result.headers["X-Correlation-ID"]


@pytest.mark.parametrize("healthy", [True, False])
def test_readiness_reflects_schema_check(settings, monkeypatch, healthy):
    monkeypatch.setattr("app.main.check_database", lambda _engine: healthy)
    application = create_app(settings)
    with TestClient(application, base_url="http://127.0.0.1") as client:
        application.state.engine = object()
        response = client.get("/api/v1/health/ready")
        assert response.status_code == (200 if healthy else 503)


def test_database_error_does_not_leak_connection_details(settings, monkeypatch):
    def fail(_engine):
        raise OperationalError("SELECT synthetic-private-value", {}, Exception("private password"))

    monkeypatch.setattr("app.main.check_database", fail)
    application = create_app(settings)
    with TestClient(application, base_url="http://127.0.0.1") as client:
        application.state.engine = object()
        response = client.get("/api/v1/health/ready")
        assert response.status_code == 503
        assert "private" not in response.text
        assert "password" not in response.text


@pytest.mark.parametrize(
    "revisions,expected",
    [
        ([SCHEMA_REVISION], True),
        ([], False),
        (["old_revision"], False),
    ],
)
def test_database_check_rejects_missing_or_stale_revision(revisions, expected):
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execute.return_value.scalars.return_value = iter(revisions)
    assert check_database(engine) is expected
    assert connection.execute.call_count == (2 if expected else 1)


def test_reference_endpoints_do_not_claim_future_workflows(settings):
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        paths = client.get("/api/openapi.json").json()["paths"]
        assert "/api/v1/auth/login" in paths
        assert "/api/v1/references/parties" in paths
        assert "/api/v1/health/live" in paths
        assert client.get("/api/v1/shipments").status_code == 404
        assert client.get("/api/docs").status_code == 404
        result = client.get("/api/v1/health/live", headers={"host": "evil.example.test"})
        assert result.status_code == 400
