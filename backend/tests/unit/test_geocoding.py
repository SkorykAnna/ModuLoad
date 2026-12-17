from dataclasses import dataclass
from decimal import Decimal

from app import geocoding
from app.geocoding import Address, complete_address, geocode_values, is_mappable


@dataclass
class Place:
    address_line: str | None = "100 Main St"
    city: str | None = "Lombard"
    state: str | None = "IL"
    postal_code: str | None = "60148"
    latitude: Decimal | None = Decimal("41.5")
    longitude: Decimal | None = Decimal("-87.9")
    geocode_status: str = "GEOCODED"


def test_only_complete_geocoded_addresses_are_mappable() -> None:
    assert is_mappable(Place())
    assert not is_mappable(Place(address_line=None))
    assert not is_mappable(Place(postal_code="6014"))
    assert not is_mappable(Place(geocode_status="MANUAL"))  # legacy typed coordinates
    assert not is_mappable(None)
    assert complete_address(Place(postal_code="60148-1234")) is not None


def test_address_key_ignores_case_spacing_and_zip4() -> None:
    a = Address("100  Main St", "lombard", "il", "60148-1234")
    b = Address("100 MAIN ST", "Lombard", "IL", "60148")
    assert a.key() == b.key()


def test_geocode_values_statuses() -> None:
    address = Address("100 Main St", "Lombard", "IL", "60148")
    assert geocode_values(None)["geocode_status"] == "NONE"
    found = geocode_values(address)  # autouse fake in conftest
    assert found["geocode_status"] == "GEOCODED" and found["latitude"] == Decimal("41.500000")
    assert geocode_values(Address("1 Nowhere Rd", "X", "IL", "60148"))["geocode_status"] == (
        "NOT_FOUND"
    )
    failed = geocode_values(Address("9 Offline Ave", "X", "IL", "60148"))
    assert failed == {
        "latitude": None, "longitude": None, "geocode_source": None,
        "coordinate_precision": None, "geocode_status": "FAILED",
    }  # fmt: skip
    assert is_mappable(Place(geocode_status="DEMO_POINT"))  # authored demo point (ADR 0018)
    assert geocoding.CENSUS_URL.startswith("https://geocoding.geo.census.gov/")
