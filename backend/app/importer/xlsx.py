"""Read-only, dependency-free XLSX reader for the import dry run.

Never executes formulas, never follows external links or hyperlinks, never opens the
excluded dispatch-info worksheet and only decodes shared strings referenced by the
worksheets that were actually selected.
"""

from __future__ import annotations

import hashlib
import io
import posixpath
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from zipfile import BadZipFile, ZipFile

MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

EXCLUDED_SHEETS = frozenset({"IMPORTANT DISPATCH INFO"})
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_ENTRIES = 10_000
MAX_UNCOMPRESSED = 256 * 1024 * 1024
MAX_MEMBER = 128 * 1024 * 1024
MAX_RATIO = 200

# Built-in number formats that render as dates or times.
BUILTIN_DATE_FORMATS = (
    frozenset({14, 15, 16, 17, 18, 19, 20, 21, 22, 45, 46, 47})
    | frozenset(range(27, 37))
    | frozenset(range(50, 59))
)


class WorkbookRejected(ValueError):
    """The file is not a workbook this importer is willing to read."""


def normalize_sheet_name(name: str) -> str:
    return " ".join(name.split()).upper()


def is_excluded(name: str) -> bool:
    return normalize_sheet_name(name) in EXCLUDED_SHEETS


def column_letter(index: int) -> str:
    letters = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def column_index(letters: str) -> int:
    index = 0
    for char in letters:
        index = index * 26 + ord(char) - 64
    return index


_REF = re.compile(r"^([A-Z]{1,3})(\d+)$")


def is_date_format(code: str) -> bool:
    cleaned = re.sub(r'"[^"]*"', "", code)
    cleaned = re.sub(r"\\.", "", cleaned)
    elapsed = re.search(r"\[(h+|m+|s+)\]", cleaned, re.IGNORECASE) is not None
    cleaned = re.sub(r"\[[^\]]*\]", "", cleaned).lower()
    if "general" in cleaned:
        return False
    return elapsed or re.search(r"[dmyhs]", cleaned) is not None


@dataclass(frozen=True)
class Cell:
    row: int
    col: int
    kind: str  # number | text | bool | error
    text: str
    number: float | None = None
    formula: str | None = None
    style: int = 0
    date_formatted: bool = False

    @property
    def ref(self) -> str:
        return f"{column_letter(self.col)}{self.row}"

    @property
    def letter(self) -> str:
        return column_letter(self.col)

    @property
    def empty(self) -> bool:
        return self.text.strip() == "" and self.formula is None


@dataclass(frozen=True)
class Row:
    number: int
    hidden: bool
    cells: tuple[Cell, ...]

    def by_letter(self) -> dict[str, Cell]:
        return {cell.letter: cell for cell in self.cells if not cell.empty}


@dataclass
class SheetInfo:
    name: str
    index: int
    target: str | None
    state: str
    excluded: bool


@dataclass
class SheetData:
    info: SheetInfo
    rows: list[Row]
    merged_ranges: int
    formula_cells: int
    nonempty_rows: int


@dataclass
class _PendingCell:
    row: int
    col: int
    kind: str
    raw: str
    string_index: int | None
    formula: str | None
    style: int


@dataclass
class Workbook:
    path: Path
    sha256: str
    date1904: bool
    sheets: list[SheetInfo]
    _date_styles: frozenset[int] = field(default_factory=frozenset)

    @classmethod
    def open(cls, path: Path) -> Workbook:
        if path.suffix.lower() != ".xlsx":
            raise WorkbookRejected("Only .xlsx workbooks are supported")
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            raise WorkbookRejected("Workbook is larger than the import limit")
        data = path.read_bytes()
        try:
            with ZipFile(io.BytesIO(data)) as archive:
                _validate_archive(archive)
                workbook = _read_xml(archive, "xl/workbook.xml")
                relations = _read_xml(archive, "xl/_rels/workbook.xml.rels")
                styles = (
                    _read_xml(archive, "xl/styles.xml")
                    if "xl/styles.xml" in archive.namelist()
                    else None
                )
        except BadZipFile as error:
            raise WorkbookRejected("File is not a valid XLSX archive") from error
        targets = {
            item.attrib["Id"]: item.attrib["Target"]
            for item in relations
            if item.attrib.get("TargetMode") != "External" and "Id" in item.attrib
        }
        properties = workbook.find(f"{MAIN}workbookPr")
        date1904 = properties is not None and properties.attrib.get("date1904") in {"1", "true"}
        sheets: list[SheetInfo] = []
        for index, node in enumerate(workbook.findall(f"{MAIN}sheets/{MAIN}sheet")):
            name = node.attrib.get("name", f"Sheet {index + 1}")
            target = targets.get(node.attrib.get(f"{REL}id", ""))
            sheets.append(
                SheetInfo(
                    name=name,
                    index=index,
                    target=_sheet_path(target) if target else None,
                    state=node.attrib.get("state", "visible"),
                    excluded=is_excluded(name),
                )
            )
        workbook_object = cls(
            path=path,
            sha256=hashlib.sha256(data).hexdigest(),
            date1904=date1904,
            sheets=sheets,
            _date_styles=_date_styles(styles),
        )
        return workbook_object

    def read_sheets(self, names: Iterable[str]) -> list[SheetData]:
        wanted = {name for name in names}
        selected = [s for s in self.sheets if s.name in wanted and not s.excluded and s.target]
        data = self.path.read_bytes()
        if hashlib.sha256(data).hexdigest() != self.sha256:
            raise WorkbookRejected("Workbook changed while it was being read")
        pending_by_sheet: list[tuple[SheetInfo, list[_PendingCell], dict[int, bool], int]] = []
        used_strings: set[int] = set()
        with ZipFile(io.BytesIO(data)) as archive:
            for info in selected:
                assert info.target is not None
                if info.target not in archive.namelist():
                    pending_by_sheet.append((info, [], {}, 0))
                    continue
                root = _read_xml(archive, info.target)
                cells, hidden = _parse_sheet(root)
                used_strings.update(c.string_index for c in cells if c.string_index is not None)
                merged = len(root.findall(f"{MAIN}mergeCells/{MAIN}mergeCell"))
                pending_by_sheet.append((info, cells, hidden, merged))
            strings = _shared_strings(archive, used_strings)
        result: list[SheetData] = []
        for info, cells, hidden, merged in pending_by_sheet:
            rows: dict[int, list[Cell]] = {}
            for item in cells:
                cell = self._finish(item, strings)
                rows.setdefault(cell.row, []).append(cell)
            ordered = [
                Row(number, hidden.get(number, False), tuple(sorted(rows[number], key=_col)))
                for number in sorted(rows)
            ]
            result.append(
                SheetData(
                    info=info,
                    rows=ordered,
                    merged_ranges=merged,
                    formula_cells=sum(c.formula is not None for r in ordered for c in r.cells),
                    nonempty_rows=sum(any(not c.empty for c in r.cells) for r in ordered),
                )
            )
        return result

    def _finish(self, item: _PendingCell, strings: dict[int, str]) -> Cell:
        date_formatted = item.style in self._date_styles
        if item.kind == "s":
            text = strings.get(item.string_index if item.string_index is not None else -1, "")
            return Cell(item.row, item.col, "text", text, None, item.formula, item.style)
        if item.kind in {"inlineStr", "str"}:
            return Cell(item.row, item.col, "text", item.raw, None, item.formula, item.style)
        if item.kind == "b":
            return Cell(item.row, item.col, "bool", item.raw, None, item.formula, item.style)
        if item.kind == "e":
            return Cell(item.row, item.col, "error", item.raw, None, item.formula, item.style)
        if item.kind == "d":
            return Cell(item.row, item.col, "text", item.raw, None, item.formula, item.style)
        number: float | None
        try:
            number = float(item.raw) if item.raw != "" else None
        except ValueError:
            number = None
        return Cell(
            item.row,
            item.col,
            "number" if number is not None else "text",
            item.raw,
            number,
            item.formula,
            item.style,
            date_formatted and number is not None,
        )


def _col(cell: Cell) -> int:
    return cell.col


def _validate_archive(archive: ZipFile) -> None:
    entries = archive.infolist()
    if len(entries) > MAX_ENTRIES:
        raise WorkbookRejected("Workbook has too many archive members")
    if sum(entry.file_size for entry in entries) > MAX_UNCOMPRESSED:
        raise WorkbookRejected("Workbook expands beyond the import limit")
    for entry in entries:
        name = entry.filename
        if name.startswith("/") or ".." in name.split("/") or "\\" in name or ":" in name:
            raise WorkbookRejected("Unsafe archive member path")
        if name.lower().endswith("vbaproject.bin"):
            raise WorkbookRejected("Macro-enabled workbooks are not supported")
        if entry.file_size > MAX_MEMBER:
            raise WorkbookRejected("Archive member is too large")
        if entry.compress_size and entry.file_size > 1024 * 1024:
            if entry.file_size / entry.compress_size > MAX_RATIO:
                raise WorkbookRejected("Archive member has a suspicious compression ratio")


def _read_xml(archive: ZipFile, name: str) -> ET.Element:
    data = archive.read(name)
    upper = data.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise WorkbookRejected("DTD and entity declarations are not allowed")
    return ET.fromstring(data)


def _sheet_path(target: str) -> str:
    name = posixpath.normpath(
        target.lstrip("/") if target.startswith("/") else posixpath.join("xl", target)
    )
    if not name.startswith("xl/worksheets/"):
        raise WorkbookRejected("Worksheet target must stay inside the workbook")
    return name


def _date_styles(styles: ET.Element | None) -> frozenset[int]:
    if styles is None:
        return frozenset()
    custom = {
        int(node.attrib["numFmtId"]): node.attrib.get("formatCode", "")
        for node in styles.findall(f"{MAIN}numFmts/{MAIN}numFmt")
        if node.attrib.get("numFmtId", "").isdigit()
    }
    result: set[int] = set()
    for index, xf in enumerate(styles.findall(f"{MAIN}cellXfs/{MAIN}xf")):
        fmt_id = int(xf.attrib.get("numFmtId", "0") or 0)
        if fmt_id in BUILTIN_DATE_FORMATS or (fmt_id in custom and is_date_format(custom[fmt_id])):
            result.add(index)
    return frozenset(result)


def _parse_sheet(root: ET.Element) -> tuple[list[_PendingCell], dict[int, bool]]:
    cells: list[_PendingCell] = []
    hidden: dict[int, bool] = {}
    row_number = 0
    for row in root.findall(f"{MAIN}sheetData/{MAIN}row"):
        row_number = int(row.attrib.get("r", row_number + 1))
        hidden[row_number] = row.attrib.get("hidden") in {"1", "true"}
        col = 0
        for node in row.findall(f"{MAIN}c"):
            match = _REF.match(node.attrib.get("r", ""))
            col = column_index(match.group(1)) if match else col + 1
            kind = node.attrib.get("t", "n")
            formula_node = node.find(f"{MAIN}f")
            formula = None
            if formula_node is not None:
                formula = formula_node.text or ("(shared)" if formula_node.attrib else "")
            raw = node.findtext(f"{MAIN}v", "") or ""
            string_index: int | None = None
            if kind == "s":
                string_index = int(raw) if raw.isdigit() else None
            elif kind == "inlineStr":
                raw = "".join(t.text or "" for t in node.iter(f"{MAIN}t"))
            cells.append(
                _PendingCell(
                    row_number,
                    col,
                    kind,
                    raw,
                    string_index,
                    formula,
                    int(node.attrib.get("s", "0") or 0),
                )
            )
    return cells, hidden


def _shared_strings(archive: ZipFile, wanted: set[int]) -> dict[int, str]:
    if not wanted or "xl/sharedStrings.xml" not in archive.namelist():
        return {}
    root = _read_xml(archive, "xl/sharedStrings.xml")
    result: dict[int, str] = {}
    for index, item in enumerate(root.findall(f"{MAIN}si")):
        if index not in wanted:
            continue
        parts: list[str] = []
        direct = item.find(f"{MAIN}t")
        if direct is not None:
            parts.append(direct.text or "")
        for run in item.findall(f"{MAIN}r"):
            parts.append("".join(t.text or "" for t in run.findall(f"{MAIN}t")))
        result[index] = "".join(parts)
    return result
