import pytest
from pdf_fixture import text_pdf

from app.ratecon import RateconRejected, extract_text, parse_ratecon

RATECON = """RATE CONFIRMATION
Load #: AF-55120            Date: 01/10/2027
Equipment: 53' Dry Van
Pick Up 1
Zebra Test Foods
121 N LaSalle St
Chicago, IL 60602
01/12/2027  08:00 - 12:00
PU #: 778812
Pick Up 2
Quokka Paper Co, 255 E Wilson Ave, Lombard, IL 60148
Dock 4
01/12/2027 Appt 14:00
Delivery
Wombat Receiving
2 Woodward Ave
Suite 100
Detroit, MI 48226
01/13/2027 by 10:00
Commodity: Packaged food
Weight: 18,500 lbs
12 pallets 48x40x60 in
PO # 5531-A
Line Haul $1,450.00
Fuel Surcharge $210.00
Lumper $75.00
Total Carrier Pay: $1,735.00
"""


def test_references_rate_and_cargo() -> None:
    draft = parse_ratecon(RATECON)
    refs = {key: value["value"] for key, value in draft["references"].items()}
    assert refs == {"load_number": "AF-55120", "po": "5531-A", "pickup_number": "778812"}
    assert draft["rate"]["total"] == "1735.00" and draft["rate"]["linehaul"] == "1450.00"
    assert [a["label"] for a in draft["rate"]["accessorials"]] == ["Fuel Surcharge", "Lumper"]
    assert draft["equipment"] == "TRACTOR" and draft["commodity"] == "Packaged food"
    assert draft["weight_lb"] == "18500"
    assert draft["handling_units"] == {"count": 12, "unit": "PALLET"}
    assert draft["dimensions"][0].items() >= {"length": "48", "width": "40", "height": "60"}.items()
    assert draft["issues"] == []


def test_stops_with_addresses_dates_windows() -> None:
    stops = parse_ratecon(RATECON)["stops"]
    assert [s["stop_type"] for s in stops] == ["PICKUP", "PICKUP", "DELIVERY"]
    first, second, last = stops
    assert (first["company"], first["address_line"], first["city"], first["postal_code"]) == (
        "Zebra Test Foods", "121 N LaSalle St", "Chicago", "60602"
    )  # fmt: skip
    assert (
        first["appointment"].items() >= {"kind": "RANGE", "start": "08:00", "end": "12:00"}.items()
    )
    assert first["date"] == "2027-01-12" and first["timezone"] == "America/Chicago"
    assert second["company"] == "Quokka Paper Co" and second["address_line2"] == "Dock 4"
    assert second["appointment"]["kind"] == "EXACT" and second["appointment"]["start"] == "14:00"
    assert last["address_line2"] == "Suite 100" and last["appointment"]["end"] == "10:00"
    assert "TIMEZONE_CHECK_SPLIT_STATE" in last["issues"]  # Michigan spans two zones


def test_missing_parts_are_reported_not_invented() -> None:
    draft = parse_ratecon("Load # 12345\nPick up\nSomewhere without an address\nRate TBD\n" * 2)
    assert draft["stops"] == []
    assert {"NO_PICKUP_FOUND", "NO_DELIVERY_FOUND", "RATE_NOT_FOUND"} <= set(draft["issues"])
    assert "HAZMAT_MENTIONED" in parse_ratecon("Hazmat class 3 UN1203")["issues"]


def test_pdf_text_extraction_and_rejections() -> None:
    text = extract_text(text_pdf(RATECON.splitlines()))
    assert "121 N LaSalle St" in text and "Total Carrier Pay" in text
    assert parse_ratecon(text)["stops"][2]["postal_code"] == "48226"
    with pytest.raises(RateconRejected, match="not a PDF"):
        extract_text(b"PK\x03\x04 not a pdf")
    with pytest.raises(RateconRejected, match="scanned"):
        extract_text(text_pdf(["x"]))
    with pytest.raises(RateconRejected, match="4 MB"):
        extract_text(b"%PDF-" + b"0" * (4 * 1024 * 1024 + 1))


def test_rate_con_miles():
    from app.ratecon import parse_miles

    assert parse_miles("Total Miles: 1,245\nRate $2,400") == "1245"
    assert parse_miles("Distance - 612 mi") == "612"
    assert parse_miles("Linehaul 850 miles loaded") == "850"
    assert parse_miles("Rate $2,400 Weight 40,000 lb") is None
