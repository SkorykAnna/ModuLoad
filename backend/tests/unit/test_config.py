import pytest
from pydantic import SecretStr, ValidationError

from app.config import Settings


@pytest.mark.parametrize(
    "url",
    [
        "sqlite:///local.db",
        "postgresql+psycopg://tms_demo:secret@remote.example.test/tms_demo",
        "postgresql+psycopg://tms_demo:secret@127.0.0.1/production",
        "postgresql+psycopg://postgres:secret@127.0.0.1/tms_demo",
        "postgresql+psycopg://tms_demo@127.0.0.1/tms_demo",
        "postgresql+psycopg://tms_demo:secret@127.0.0.1/tms_demo?host=remote.example.test",
        "postgresql+psycopg://tms_demo:secret@127.0.0.1:99999/tms_demo",
        "not a URL",
    ],
)
def test_refuses_nonlocal_or_unsafe_database(url, settings):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url=SecretStr(url))


def test_demo_mode_cannot_be_disabled(settings):
    with pytest.raises(ValidationError, match="Only local demo"):
        Settings(_env_file=None, demo_mode=False)


def test_missing_database_allows_liveness_only(settings):
    assert settings.database_url is None
    assert settings.demo_mode is True


def test_secret_not_in_settings_repr_or_error(settings):
    marker = "synthetic-secret-marker"
    config = Settings(
        _env_file=None,
        database_url=SecretStr(f"postgresql+psycopg://tms_demo:{marker}@127.0.0.1:55432/tms_demo"),
    )
    assert marker not in repr(config)
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, database_url=SecretStr(f"invalid://{marker}"))
    assert marker not in str(error.value)


HOSTED_URL = "postgresql+psycopg://app.ref:secret@pooler.example.test:5432/postgres?sslmode=require"


def test_hosted_mode_accepts_only_tls_managed_database(settings):
    config = Settings(_env_file=None, deployment="hosted", database_url=SecretStr(HOSTED_URL))
    assert config.hosted
    for url in (
        HOSTED_URL.replace("?sslmode=require", ""),
        HOSTED_URL.replace("require", "disable"),
        HOSTED_URL + "&host=other.example.test",
        "postgresql+psycopg://tms_demo:secret@127.0.0.1/tms_demo?sslmode=require",
        "postgresql://app.ref:secret@pooler.example.test/postgres?sslmode=require",
    ):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, deployment="hosted", database_url=SecretStr(url))
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url=SecretStr(HOSTED_URL))


def test_hosted_writes_require_same_https_origin(settings):
    hosted = Settings(_env_file=None, deployment="hosted")
    host = "moduload-abc-modu-load.vercel.app"
    assert hosted.origin_allowed(f"https://{host}", host)
    assert not hosted.origin_allowed(f"http://{host}", host)
    assert not hosted.origin_allowed("https://evil.vercel.app", host)
    assert not hosted.origin_allowed(None, host)
    assert "*.vercel.app" in hosted.allowed_hosts()
    local = Settings(_env_file=None)
    assert local.origin_allowed("http://127.0.0.1:5173", "127.0.0.1:8000")
    assert not local.origin_allowed(f"https://{host}", host)
    assert "*.vercel.app" not in local.allowed_hosts()
    with pytest.raises(ValidationError):
        Settings(_env_file=None, deployment="hosted", public_origins="http://insecure.test")


def test_role_permissions_and_facility_scope():
    from uuid import uuid4

    from app.permissions import can_write, facility_allowed

    assert can_write(("ADMIN",), "equipment-profiles")
    assert can_write(("DISPATCHER",), "vehicles")
    assert not can_write(("DISPATCHER",), "equipment-profiles")
    assert not can_write(("READ_ONLY",), "parties")
    allowed, other = uuid4(), uuid4()
    assert facility_allowed(True, (), other)
    assert facility_allowed(False, (allowed,), allowed)
    assert not facility_allowed(False, (allowed,), other)
