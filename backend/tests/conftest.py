import pytest

from app.config import Settings


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.delenv("TMS_DATABASE_URL", raising=False)
    monkeypatch.delenv("TMS_DEMO_MODE", raising=False)
    monkeypatch.delenv("TMS_DEPLOYMENT", raising=False)
    monkeypatch.delenv("TMS_PUBLIC_ORIGINS", raising=False)
    return Settings(_env_file=None)
