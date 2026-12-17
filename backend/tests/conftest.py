import pytest

from app.config import Settings


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.delenv("TMS_DATABASE_URL", raising=False)
    monkeypatch.delenv("TMS_DEMO_MODE", raising=False)
    monkeypatch.delenv("TMS_DEPLOYMENT", raising=False)
    monkeypatch.delenv("TMS_PUBLIC_ORIGINS", raising=False)
    return Settings(_env_file=None)


STATE_POINTS = {
    "MI": ("42.331400", "-83.045800"),  # Detroit
    "TX": ("31.761900", "-106.485000"),  # El Paso: Mountain time in a Central-time state
    "IN": ("39.768400", "-86.158100"),  # Indianapolis
    "OH": ("39.961200", "-82.998800"),  # Columbus
    "WI": ("43.038900", "-87.906500"),  # Milwaukee
    "GA": ("33.749000", "-84.388000"),  # Atlanta
    "TN": ("35.149500", "-90.049000"),  # Memphis
    "CA": ("34.052200", "-118.243700"),  # Los Angeles
}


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
        # A point in the address's state, so time zones follow the map like the real lookup.
        latitude, longitude = STATE_POINTS.get(address.state.upper(), ("41.500000", "-87.900000"))
        return geocoding.Match(Decimal(latitude), Decimal(longitude), address.street.upper())

    monkeypatch.setattr(geocoding, "census_lookup", fake)
