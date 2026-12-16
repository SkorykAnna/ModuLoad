import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from xlsx_fixture import write_workbook

from app.importer import normalize as n
from app.importer.dry_run import run
from app.importer.profiles import detect, workbook_kind
from app.importer.shapes import formula_shape, shape
from app.importer.xlsx import Workbook, WorkbookRejected, is_date_format

PRIVATE = [
    "ZEBRA FREIGHT PRIVATE",
    "Quokka Brokerage",
    "Wombat Receiving",
    "secret-pass-123",
    "771122",
    "2875.5",
]

# Fabricated Chicago-style sheet: header, PU1/PU2 group, trip summary with SUM formula.
CHICAGO_NOW = {
    1: {"A": "S", "B": "Broker", "C": "City", "D": "State", "E": "TYPE",
        "F": "expected pallets", "G": "spots", "N": "weight", "V": "PU CITY"},
    2: {"A": "PU1 771122", "B": "Quokka Brokerage", "C": "Detroit", "D": "MI", "E": "FTL",
        "F": 6, "G": "8", "L": 2000, "N": 9000, "V": "Elk Grove Village"},
    3: {"A": "PU2 771122", "B": "Quokka Brokerage", "C": "Detroit", "D": "MI", "E": "FTL",
        "F": "13/12", "G": "40ft", "L": 875.5, "N": 4000, "V": "lmbrd"},
    4: {"A": "RDY", "B": "trip 13319", "L": {"v": 2875.5, "f": "SUM(L2:L3)"}},
    5: {"A": "123456", "B": "Quokka Brokerage", "C": "Toledo", "D": "OH", "E": "LTL",
        "F": 45642.0, "G": "12?", "L": 500},
}  # fmt: skip
CHICAGO_FEB24 = {
    1: CHICAGO_NOW[1],
    2: {"A": "771122", "B": "Quokka Brokerage", "C": "Detroit", "D": "MI", "E": "FTL"},
}
LOCAL_NOW = {
    1: {"H": {"v": 45306, "date": True}},
    2: {"A": "PU1", "B": 771122.0, "C": 2875.5, "D": "ZEBRA FREIGHT PRIVATE",
        "E": "Wombat Receiving", "F": "lmbrd", "G": "Detroit, MI", "I": "by 1pm",
        "J": "1/16 7:00-15:00", "L": "FTL/ 24", "M": 42000},
    3: {"B": 771123.0, "D": "ZEBRA FREIGHT PRIVATE", "E": "cancelled by br", "F": "Lombard, IL",
        "G": "Gary, IN", "I": "6;30", "L": "10 spots +-"},
    4: {"E": "Wombat Receiving", "F": "lmbrd", "G": "egv", "N": "drop trailer"},
    5: {"A": "truck shop - tires"},
}  # fmt: skip


@pytest.fixture
def workbooks(tmp_path: Path) -> list[Path]:
    chicago = write_workbook(
        tmp_path / "Chicago Planning test.xlsx",
        {"NOW": CHICAGO_NOW, "February 2024": CHICAGO_FEB24, "Sheet30": {}},
        extra_strings=["secret-pass-123"],
        raw_sheets={"IMPORTANT DISPATCH INFO": "NOT XML - MUST NEVER BE OPENED"},
    )
    local = write_workbook(tmp_path / "Local Schedule test.xlsx", {"Now": LOCAL_NOW, "02.24": {}})
    return [local, chicago]


def test_reader_skips_excluded_sheet_and_unreferenced_strings(workbooks: list[Path]) -> None:
    workbook = Workbook.open(workbooks[1])
    excluded = [s for s in workbook.sheets if s.excluded]
    assert [s.name for s in excluded] == ["IMPORTANT DISPATCH INFO"]
    sheets = workbook.read_sheets([s.name for s in workbook.sheets])
    names = {s.info.name for s in sheets}
    assert "IMPORTANT DISPATCH INFO" not in names
    texts = {c.text for s in sheets for r in s.rows for c in r.cells}
    assert "secret-pass-123" not in texts
    formula = [c for s in sheets for r in s.rows for c in r.cells if c.formula]
    assert formula[0].formula == "SUM(L2:L3)" and formula[0].number == 2875.5


def test_reader_rejects_unsafe_archives(tmp_path: Path) -> None:
    macro = tmp_path / "macro.xlsx"
    with ZipFile(macro, "w") as archive:
        archive.writestr("xl/vbaProject.bin", b"x")
    with pytest.raises(WorkbookRejected):
        Workbook.open(macro)
    traversal = tmp_path / "path.xlsx"
    with ZipFile(traversal, "w") as archive:
        archive.writestr("../evil.xml", b"x")
    with pytest.raises(WorkbookRejected):
        Workbook.open(traversal)
    dtd = tmp_path / "dtd.xlsx"
    with ZipFile(dtd, "w") as archive:
        archive.writestr("xl/workbook.xml", '<!DOCTYPE x [<!ENTITY a "b">]><workbook/>')
        archive.writestr("xl/_rels/workbook.xml.rels", "<Relationships/>")
    with pytest.raises(WorkbookRejected):
        Workbook.open(dtd)
    with pytest.raises(WorkbookRejected):
        Workbook.open(tmp_path / "notes.csv")


@pytest.mark.parametrize(
    ("code", "expected"),
    [("m/d/yyyy", True), ("h:mm AM/PM", True), ("[h]:mm", True), ("0.00", False),
     ('"Due "0', False), ("General", False), ("[Red]#,##0", False)],
)  # fmt: skip
def test_date_format_detection(code: str, expected: bool) -> None:
    assert is_date_format(code) is expected


@pytest.mark.parametrize(
    ("raw", "kind", "start", "end", "time"),
    [
        ("by 1pm", "BY", None, None, "13:00"),
        ("till 18:00", "BY", None, None, "18:00"),
        ("7:00-15:00", "RANGE", "07:00", "15:00", None),
        ("12-15", "RANGE", "12:00", "15:00", None),
        ("6;30", "EXACT", None, None, "06:30"),
        ("1/2 7AM", "EXACT", None, None, "07:00"),
        ("FCFS", "FCFS", None, None, None),
        ("24/7", "OPEN_24_7", None, None, None),
    ],
)
def test_time_windows(raw: str, kind: str, start: str | None, end: str | None,
                      time: str | None) -> None:  # fmt: skip
    parsed = n.parse_window(raw)
    assert parsed["kind"] == kind
    assert parsed.get("start") == start and parsed.get("end") == end
    assert parsed.get("time") == time


def test_ambiguous_windows_are_marked() -> None:
    assert "RANGE_MAY_NOT_BE_TIME" in n.parse_window("12-15")["issues"]
    assert "SEMICOLON_TIME_SEPARATOR" in n.parse_window("6;30")["issues"]
    assert n.parse_window("1/2 7AM")["date_hint"] == {"year": None, "month": 1, "day": 2}


def test_excel_serials_and_date_systems() -> None:
    assert n.parse_excel_date(45306.375) | {} == {
        "raw": 45306.375, "kind": "DATETIME", "date": "2024-01-15", "time": "09:00", "issues": []
    }  # fmt: skip
    assert n.parse_excel_date(0.375)["time"] == "09:00"
    assert n.excel_serial(43844, date1904=True) is not None
    assert n.excel_serial(43844, date1904=True).date().isoformat() == "2024-01-15"  # type: ignore[union-attr]
    assert n.excel_serial(60) is None
    assert "DATE_OUT_OF_EXPECTED_RANGE" in n.parse_excel_date(20000)["issues"]


def test_year_inference_records_provenance() -> None:
    december = n.complete_date(n.parse_date_text("12/30") or {}, (2024, 1))
    assert december["date"] == "2023-12-30"
    assert "YEAR_INFERRED_ACROSS_BOUNDARY" in december["issues"]
    same = n.complete_date(n.parse_date_text("1/16") or {}, (2024, 1))
    assert same["date"] == "2024-01-16" and "YEAR_INFERRED_FROM_SHEET" in same["issues"]


@pytest.mark.parametrize(
    ("raw", "kind", "unit", "code"),
    [
        ("13/12", "AMBIGUOUS", "PALLETS", "SLASH_NOTATION_UNCONFIRMED"),
        ("40ft", "LENGTH", "FEET", "LENGTH_NOT_COUNT"),
        (45642.0, "QUARANTINED", "PALLETS", "EXCEL_DATE_COERCION_SUSPECTED"),
        ("12?", "EXACT", "PALLETS", "UNCERTAIN_MARK"),
        ("12-15 spots", "RANGE", "SPOTS", None),
        ("10 spots +-", "APPROX", "SPOTS", None),
        ("FTL/ 24", "EXACT", "PALLETS", None),
    ],
)
def test_quantities(raw: object, kind: str, unit: str, code: str | None) -> None:
    parsed = n.parse_quantity(raw, "PALLETS")
    assert parsed["kind"] == kind and parsed["unit"] == unit
    if code:
        assert code in parsed["issues"]


def test_quantity_details() -> None:
    assert n.parse_quantity("FTL/ 24")["service"] == "FTL"
    assert n.parse_quantity("4 on the way pu")["certainty"] == "LOW"
    assert n.parse_quantity("12?")["certainty"] == "LOW"
    assert n.parse_quantity("stacked 15")["flags"] == ["STACKED"]


def test_identifiers() -> None:
    assert n.parse_identifiers(148849.0, numeric=True)["tokens"] == [
        {"kind": "SIX_DIGIT_CANDIDATE", "value": "148849"}
    ]
    sci = n.parse_identifiers("1.48849E+5")
    assert sci["tokens"][0]["value"] == "148849" and "ID_SCIENTIFIC_NOTATION" in sci["issues"]
    combined = n.parse_identifiers("PU1/ 148069 // ABC-12345")
    assert [t["kind"] for t in combined["tokens"]] == [
        "STOP_PREFIX", "SIX_DIGIT_CANDIDATE", "OTHER_REF"
    ]  # fmt: skip
    trip = n.parse_identifiers("trip 13319")
    assert trip["tokens"] == [{"kind": "TRIP_REF", "value": "13319"}]
    assert n.parse_identifiers("00123456789012345678")["tokens"][0]["value"].startswith("1")


def test_money_status_weight_location() -> None:
    expense = n.parse_money("EVTS -450", "expense")
    assert expense["amount"] == "-450" and expense["label"] == "EVTS"
    assert n.parse_status("cancelled by br") == [
        {"dimension": "lifecycle", "value": "CANCELLED_BY_BROKER"}
    ]
    assert {s["value"] for s in n.parse_status("Delivered, no POD yet")} == {
        "DELIVERED", "POD_MISSING"
    }  # fmt: skip
    assert n.parse_weight("40,000 lbs")["value"] == "40000"
    assert n.parse_weight(450000)["kind"] == "QUARANTINED"
    assert n.parse_location("lmbrd")["precision"] == "ALIAS"
    assert n.parse_location("PA")["precision"] == "STATE_ONLY"
    springfield = [n.parse_location(f"Springfield, {s}")["state"] for s in ("IL", "MO")]
    assert springfield == ["IL", "MO"]
    assert n.parse_location("Detroit", "MI")["precision"] == "CITY_STATE"


def test_shapes_hide_values() -> None:
    assert shape("Zebra Logistics PRIVATE, IL 60148") == "Xx Xx X, IL 99999"
    assert shape("PU1/ 148069") == "PU9/ 999999"
    assert formula_shape('IF(A1="Secret Co",Total_Name,0)') == '=IF(A9="…",x,9)'


def test_profile_detection() -> None:
    assert workbook_kind("Local Schedule.xlsx", []) == "local"
    assert workbook_kind("book.xlsx", ["January 2024", "NOW"]) == "chicago"
    assert detect("local", "Copy of 01.20").profile.key == "local_2020_legacy"  # type: ignore[union-attr]
    assert detect("local", "6.23").spec_verified
    assert not detect("local", "7.23").spec_verified
    assert detect("chicago", "February 2023").profile.key == "chicago_feb2023_compact"  # type: ignore[union-attr]
    assert detect("chicago", "March 2023").profile.key == "chicago_2023_24_wide"  # type: ignore[union-attr]
    assert detect("chicago", "Sheet30").profile is None


def test_dry_run_classifies_and_keeps_shareable_report_value_free(
    workbooks: list[Path], tmp_path: Path
) -> None:
    before = [p.read_bytes() for p in workbooks]
    out = tmp_path / "out"
    report = run(workbooks, out, None, all_sheets=False)
    assert [p.read_bytes() for p in workbooks] == before

    local, chicago = report["workbooks"]
    now = next(s for s in local["sheets"] if s["sheet"] == "Now")
    assert now["row_types"] == {
        "DATE_SEPARATOR": 1, "MULTI_PICKUP": 1, "SHIPMENT": 1, "LOCAL_TASK": 2
    }  # fmt: skip
    assert now["statuses"]["lifecycle:CANCELLED_BY_BROKER"] == 1
    assert now["task_types"] == {"TRAILER_MOVE": 1, "MAINTENANCE": 1}
    assert now["group_date_rows"] == 4

    chicago_now = next(s for s in chicago["sheets"] if s["sheet"] == "NOW")
    assert chicago_now["row_types"] == {
        "HEADER": 1, "MULTI_PICKUP": 2, "TRIP_SUMMARY": 1, "SHIPMENT": 1
    }  # fmt: skip
    assert chicago_now["trip_groups"] == {
        "summary_rows": 1, "formula_backed": 1, "cached_total_matches_members": 1
    }  # fmt: skip
    assert chicago_now["ids"]["repeated_with_stop_prefix"] == 1
    assert "expected_pallets:EXCEL_DATE_COERCION_SUSPECTED" in chicago_now["issues"]
    assert chicago_now["columns"]["B"]["header"] == "Broker"
    excluded = next(s for s in chicago["sheets"] if s["sheet"] == "IMPORTANT DISPATCH INFO")
    assert excluded["excluded"] is True
    blank = next(s for s in chicago["sheets"] if s["sheet"] == "Sheet30")
    assert blank["skipped"] == "blank"
    overlap = {
        (p["local_sheet"], p["chicago_sheet"]): p for p in report["cross_workbook_id_overlap"]
    }
    assert overlap[("Now", "NOW")]["shared_candidates"] == 1

    shareable = (out / "shareable-report.json").read_text(encoding="utf-8")
    shareable += (out / "shareable-report.md").read_text(encoding="utf-8")
    for marker in PRIVATE:
        assert marker not in shareable
    private = "".join(p.read_text(encoding="utf-8") for p in (out / "private").rglob("*.jsonl"))
    assert "ZEBRA FREIGHT PRIVATE" in private and "secret-pass-123" not in private
    assert json.loads((out / "shareable-report.json").read_text())["tool"]


def test_trip_sum_over_a_blank_row_does_not_crash():
    from app.importer.classify import RowResult
    from app.importer.dry_run import trip_groups
    from app.importer.xlsx import Cell

    def row(n, kind, amount=None, formula=None, sum_range=None):
        cells = (
            {}
            if amount is None
            else {
                "F": Cell(
                    row=n, col=6, kind="number", text=str(amount), number=amount, formula=formula
                )
            }
        )
        return RowResult(
            row=n,
            row_type=kind,
            confidence="HIGH",
            evidence=[],
            fields={},
            ids=[],
            stop_hint=None,
            statuses=[],
            group_date=None,
            hidden=False,
            cells=cells,
            sum_range=sum_range,
        )

    rows = [
        row(2, "SHIPMENT", 1000.0),
        row(4, "SHIPMENT", 500.0),  # row 3 is blank: not in the list
        row(5, "TRIP_SUMMARY", 1500.0, formula="SUM(F2:F4)", sum_range=("F", 2, 4)),
    ]
    stats = trip_groups(rows)
    assert stats["range_includes_blank_rows"] == 1
    assert stats["cached_total_matches_members"] == 1
