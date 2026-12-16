import pytest

from app.config import Settings


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.delenv("TMS_DATABASE_URL", raising=False)
    monkeypatch.delenv("TMS_DEMO_MODE", raising=False)
    monkeypatch.delenv("TMS_DEPLOYMENT", raising=False)
    monkeypatch.delenv("TMS_PUBLIC_ORIGINS", raising=False)
    return Settings(_env_file=None)


@pytest.fixture(autouse=True)
def offline_geocoder(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never call the Census geocoder; street names steer the fake result."""
    from decimal import Decimal

    from app import geocoding

    def fake(address: geocoding.Address) -> geocoding.Match | None:
        if "NOWHERE" in address.street.upper():
            return None
        if "OFFLINE" in address.street.upper():
            raise geocoding.GeocoderUnavailable("offline")
        return geocoding.Match(Decimal("41.500000"), Decimal("-87.900000"), address.street.upper())

    monkeypatch.setattr(geocoding, "census_lookup", fake)
