"""Read-only, local XLSX structural discovery. Not an operational importer."""

from __future__ import annotations

import argparse
import hashlib
import json
import posixpath
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
EXCLUDED = "IMPORTANT DISPATCH INFO"
MAX_UNCOMPRESSED = 256 * 1024 * 1024


def read_xml(archive: ZipFile, name: str) -> ET.Element:
    data = archive.read(name)
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("DTD/entity declarations are not allowed")
    return ET.fromstring(data)


def validate_archive(archive: ZipFile) -> None:
    entries = archive.infolist()
    if len(entries) > 10000 or sum(e.file_size for e in entries) > MAX_UNCOMPRESSED:
        raise ValueError("Workbook exceeds discovery size limits")
    for entry in entries:
        name = entry.filename
        if name.startswith("/") or ".." in name.split("/") or "\\" in name:
            raise ValueError("Unsafe archive member")
        if name.lower().endswith("vbaproject.bin"):
            raise ValueError("Macro-enabled workbook is not supported")


def sheet_path(target: str) -> str:
    name = posixpath.normpath(
        target.lstrip("/") if target.startswith("/") else posixpath.join("xl", target)
    )
    if not name.startswith("xl/worksheets/"):
        raise ValueError("Worksheet target must be internal")
    return name


def audit_workbook(path: Path) -> dict[str, object]:
    if path.suffix.lower() != ".xlsx":
        raise ValueError("Only .xlsx discovery is supported")
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    with ZipFile(path) as archive:
        validate_archive(archive)
        workbook = read_xml(archive, "xl/workbook.xml")
        relations = read_xml(archive, "xl/_rels/workbook.xml.rels")
        targets = {
            r.attrib["Id"]: r.attrib["Target"]
            for r in relations
            if r.attrib.get("TargetMode") != "External"
        }
        sheets = []
        # Shared-string values are not emitted; only approved-sheet references are decoded.
        used_strings: set[int] = set()
        cells_by_sheet: list[list[ET.Element]] = []
        for sheet in workbook.findall(f"{MAIN}sheets/{MAIN}sheet"):
            name = sheet.attrib["name"]
            if name.strip().upper() == EXCLUDED:
                sheets.append({"sheet": name, "excluded": True, "reason": "sensitive_sheet"})
                cells_by_sheet.append([])
                continue  # Do not open the excluded worksheet XML.
            root = read_xml(archive, sheet_path(targets[sheet.attrib[f"{REL}id"]]))
            rows = root.findall(f"{MAIN}sheetData/{MAIN}row")
            cells = [cell for row in rows for cell in row.findall(f"{MAIN}c")]

            def nonempty(cell: ET.Element) -> bool:
                return (
                    cell.find(f"{MAIN}f") is not None
                    or cell.findtext(f"{MAIN}v") not in (None, "")
                    or any(t.text for t in cell.findall(f"{MAIN}is//{MAIN}t"))
                )

            filled = [cell for cell in cells if nonempty(cell)]
            for cell in filled:
                if cell.attrib.get("t") == "s":
                    used_strings.add(int(cell.findtext(f"{MAIN}v", "-1")))
            dim = root.find(f"{MAIN}dimension")
            sheets.append(
                {
                    "sheet": name,
                    "excluded": False,
                    "dimension": dim.attrib.get("ref") if dim is not None else None,
                    "nonempty_rows": sum(
                        any(nonempty(c) for c in row.findall(f"{MAIN}c")) for row in rows
                    ),
                    "nonempty_cells": len(filled),
                    "formula_cells": sum(c.find(f"{MAIN}f") is not None for c in filled),
                    "merged_ranges": len(root.findall(f"{MAIN}mergeCells/{MAIN}mergeCell")),
                    "hidden_rows": sum(r.attrib.get("hidden") == "1" for r in rows),
                    "styles_used": len({c.attrib.get("s", "0") for c in filled}),
                    "cell_types": dict(Counter(c.attrib.get("t", "n") for c in filled)),
                }
            )
            cells_by_sheet.append(filled)

        strings: dict[int, str] = {}
        if "xl/sharedStrings.xml" in archive.namelist():
            # XML contains a shared pool, including unrelated sheets; retain only needed IDs.
            root = read_xml(archive, "xl/sharedStrings.xml")
            for index, item in enumerate(root.findall(f"{MAIN}si")):
                if index in used_strings:
                    strings[index] = "".join(t.text or "" for t in item.iter(f"{MAIN}t"))
        for sheet_report, cells in zip(sheets, cells_by_sheet, strict=True):
            if sheet_report["excluded"]:
                continue
            patterns: Counter[str] = Counter()
            value_rows: set[str] = set()
            formula_only_rows: set[str] = set()
            for cell in cells:
                value = cell.findtext(f"{MAIN}v", "")
                if cell.attrib.get("t") == "s":
                    value = strings.get(int(value), "")
                elif cell.attrib.get("t") == "inlineStr":
                    value = "".join(t.text or "" for t in cell.findall(f"{MAIN}is//{MAIN}t"))
                row_number = re.sub(r"\D", "", cell.attrib.get("r", ""))
                if value.strip() != "":
                    value_rows.add(row_number)
                elif cell.find(f"{MAIN}f") is not None:
                    formula_only_rows.add(row_number)
                for label, pattern in {
                    "multi_pickup_hint": r"\bPU\s*[123]\b",
                    "slash_number_hint": r"\b\d+\s*/\s*\d+\b",
                    "spots_hint": r"\bspots?\b",
                    "length_hint": r"\b\d+\s*ft\b",
                    "summary_status_hint": r"^(RDY|Out|Set)$",
                    "lombard_alias_hint": r"\b(lombard|lmbrd)\b",
                }.items():
                    if re.search(pattern, value, re.IGNORECASE):
                        patterns[label] += 1
            sheet_report["pattern_counts_not_business_facts"] = dict(patterns)
            sheet_report["rows_with_values"] = len(value_rows)
            sheet_report["rows_with_only_uncached_formulas"] = len(formula_only_rows - value_rows)
        properties = workbook.find(f"{MAIN}workbookPr")
        report = {
            "file": path.name,
            "sha256_local_only": before,
            "sheet_count": len(sheets),
            "date_system": "1904"
            if properties is not None and properties.attrib.get("date1904") == "1"
            else "1900",
            "sheets": sheets,
            "notice": "Structural discovery only. Counts are not shipments. No values exported.",
        }
    if hashlib.sha256(path.read_bytes()).hexdigest() != before:
        raise RuntimeError("Workbook changed during read-only audit")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    paths = sorted(args.raw_dir.glob("*.xlsx"))
    if not paths:
        parser.error("No local XLSX files found")
    reports = [audit_workbook(path) for path in paths]
    destination = root / "data/staging/workbook-audit.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(reports, indent=2, ensure_ascii=False), encoding="utf-8")
    for report in reports:
        sheets = report["sheets"]
        assert isinstance(sheets, list)
        print(
            json.dumps(
                {
                    "file": report["file"],
                    "sheet_count": report["sheet_count"],
                    "excluded_sheets": sum(s["excluded"] for s in sheets),
                    "nonempty_rows_in_included_sheets": sum(
                        s.get("nonempty_rows", 0) for s in sheets
                    ),
                    "rows_with_values_in_included_sheets": sum(
                        s.get("rows_with_values", 0) for s in sheets
                    ),
                    "blank_included_sheets": sum(s.get("nonempty_rows") == 0 for s in sheets),
                    "formula_cells": sum(s.get("formula_cells", 0) for s in sheets),
                }
            )
        )
    print("Local report: data/staging/workbook-audit.json. Source hashes unchanged.")


if __name__ == "__main__":
    main()
