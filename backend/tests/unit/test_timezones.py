from decimal import Decimal

from app.timezones import resolve, site_zone, state_zone, zone_at


def test_zone_follows_the_map_in_split_states() -> None:
    assert zone_at(Decimal("41.878"), Decimal("-87.630")) == "America/Chicago"
    assert zone_at(31.7619, -106.4850) == "America/Denver"  # El Paso, TX
    assert zone_at(30.1588, -85.6602) == "America/Chicago"  # Panama City, FL
    assert zone_at(33.4484, -112.0740) == "America/Phoenix"
    assert zone_at(None, -87.6) is None


def test_map_wins_then_entered_then_one_zone_state() -> None:
    chicago = (Decimal("41.878"), Decimal("-87.630"))
    assert resolve(*chicago, "IL", "America/New_York") == ("America/Chicago", "MAP")
    assert resolve(None, None, "TX", "America/Denver") == ("America/Denver", "ENTERED")
    assert resolve(None, None, "IL", None) == ("America/Chicago", "STATE")
    assert resolve(None, None, "TX", None) == (None, None)  # split state: unknown until mapped
    assert state_zone("AZ") == "America/Phoenix" and state_zone("KY") is None


def test_site_zone_reads_a_location_like_object() -> None:
    class Site:
        latitude = Decimal("42.3314")
        longitude = Decimal("-83.0458")
        state = "MI"
        timezone = None

    assert site_zone(Site()) == "America/Detroit"
    assert site_zone(None) is None
