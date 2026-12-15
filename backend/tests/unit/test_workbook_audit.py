import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve().parents[3] / "scripts/audit_workbooks.py"
spec = importlib.util.spec_from_file_location("audit_workbooks", SCRIPT)
assert spec is not None and spec.loader is not None
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def write_workbook(path, worksheet):
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "xl/workbook.xml",
            """
        <workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
        xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
        <sheets><sheet name="NOW" r:id="r1"/>
        <sheet name="IMPORTANT DISPATCH INFO" r:id="r2"/>
        <sheet name="Sheet30" r:id="r3"/></sheets></workbook>""",
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            """<Relationships>
        <Relationship Id="r1" Target="worksheets/sheet1.xml"/>
        <Relationship Id="r2" Target="worksheets/sheet2.xml"/>
        <Relationship Id="r3" Target="worksheets/sheet3.xml"/></Relationships>""",
        )
        archive.writestr("xl/worksheets/sheet1.xml", worksheet)
        archive.writestr("xl/worksheets/sheet2.xml", "INVALID XML - MUST NEVER BE OPENED")
        archive.writestr(
            "xl/worksheets/sheet3.xml",
            """
        <worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
        <sheetData/></worksheet>""",
        )


def check_audit_skips_sensitive_sheet_and_emits_no_cell_values(tmp_path):
    path = tmp_path / "synthetic.xlsx"
    write_workbook(
        path,
        """
    <worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
    <sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>SYNTHETIC_PRIVATE_MARKER PU1</t>
    </is></c><c r="B1"><v>5</v></c></row><row r="2"><c r="B2"><f>SUM(B1:B1)</f>
    <v>5</v></c></row></sheetData></worksheet>""",
    )
    before = path.read_bytes()
    report = audit.audit_workbook(path)
    assert report["sheet_count"] == 3
    assert report["sheets"][0]["nonempty_rows"] == 2
    assert report["sheets"][0]["formula_cells"] == 1
    assert report["sheets"][1]["excluded"] is True
    assert report["sheets"][2]["nonempty_rows"] == 0
    assert "SYNTHETIC_PRIVATE_MARKER" not in json.dumps(report)
    assert "SUM(B1:B1)" not in json.dumps(report)
    assert before == path.read_bytes()


def check_audit_rejects_dtd(tmp_path):
    path = tmp_path / "unsafe.xlsx"
    write_workbook(path, '<!DOCTYPE worksheet [<!ENTITY example "value">]><worksheet/>')
    with unittest.TestCase().assertRaisesRegex(ValueError, "DTD"):
        audit.audit_workbook(path)


def check_audit_rejects_macro_content(tmp_path):
    path = tmp_path / "macro.xlsx"
    write_workbook(path, "<worksheet/>")
    with ZipFile(path, "a") as archive:
        archive.writestr("xl/vbaProject.bin", b"synthetic")
    with unittest.TestCase().assertRaisesRegex(ValueError, "Macro"):
        audit.audit_workbook(path)


class WorkbookAuditTests(unittest.TestCase):
    def test_exclusion_privacy_and_source_immutability(self):
        with tempfile.TemporaryDirectory() as directory:
            check_audit_skips_sensitive_sheet_and_emits_no_cell_values(Path(directory))

    def test_rejects_dtd(self):
        with tempfile.TemporaryDirectory() as directory:
            check_audit_rejects_dtd(Path(directory))

    def test_rejects_macros(self):
        with tempfile.TemporaryDirectory() as directory:
            check_audit_rejects_macro_content(Path(directory))


if __name__ == "__main__":
    unittest.main()
