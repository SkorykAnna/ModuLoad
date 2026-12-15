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
