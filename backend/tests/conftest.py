import pytest

from app.config import Settings


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.delenv("TMS_DATABASE_URL", raising=False)
    monkeypatch.delenv("TMS_DEMO_MODE", raising=False)
    return Settings(_env_file=None)
