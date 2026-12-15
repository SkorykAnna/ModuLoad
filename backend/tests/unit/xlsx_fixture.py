"""Builds small fabricated XLSX files for importer tests. No real data."""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZipFile

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

# A cell is a value (str/float/int) or a dict with keys v, f (formula), date (bool).
CellSpec = object


def _cell(ref: str, spec: CellSpec, strings: list[str]) -> str:
    if isinstance(spec, dict):
        value = spec.get("v")
        formula = spec.get("f")
        style = ' s="1"' if spec.get("date") else ""
    else:
        value, formula, style = spec, None, ""
    f_xml = f"<f>{escape(str(formula))}</f>" if formula else ""
    if isinstance(value, str):
        if value not in strings:
            strings.append(value)
        return f'<c r="{ref}" t="s"{style}>{f_xml}<v>{strings.index(value)}</v></c>'
    v_xml = f"<v>{value}</v>" if value is not None else ""
    return f'<c r="{ref}"{style}>{f_xml}{v_xml}</c>'


def write_workbook(
    path: Path,
    sheets: dict[str, dict[int, dict[str, CellSpec]]],
    *,
    extra_strings: list[str] | None = None,
    raw_sheets: dict[str, str] | None = None,
) -> Path:
    """sheets: name -> {row_number: {column_letter: cell}}; raw_sheets: name -> raw XML."""
    strings: list[str] = []
    raw_sheets = raw_sheets or {}
    names = list(sheets) + [n for n in raw_sheets if n not in sheets]
    sheet_xml: dict[str, str] = {}
    for name in names:
        if name in raw_sheets:
            sheet_xml[name] = raw_sheets[name]
            continue
        rows = []
        for number in sorted(sheets[name]):
            cells = "".join(
                _cell(f"{letter}{number}", spec, strings)
                for letter, spec in sorted(
                    sheets[name][number].items(), key=lambda x: (len(x[0]), x[0])
                )
            )
            rows.append(f'<row r="{number}">{cells}</row>')
        sheet_xml[name] = (
            f'<worksheet xmlns="{MAIN_NS}"><sheetData>{"".join(rows)}</sheetData></worksheet>'
        )
    strings += extra_strings or []
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{MAIN_NS}" xmlns:r="{REL_NS}"><sheets>'
            + "".join(
                f'<sheet name="{escape(n)}" sheetId="{i}" r:id="rId{i}"/>'
                for i, n in enumerate(names, start=1)
            )
            + "</sheets></workbook>",
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            "<Relationships>"
            + "".join(
                f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>'
                for i in range(1, len(names) + 1)
            )
            + "</Relationships>",
        )
        archive.writestr(
            "xl/styles.xml",
            f'<styleSheet xmlns="{MAIN_NS}"><numFmts count="1">'
            '<numFmt numFmtId="164" formatCode="m/d/yyyy"/></numFmts>'
            '<cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="164"/></cellXfs></styleSheet>',
        )
        archive.writestr(
            "xl/sharedStrings.xml",
            f'<sst xmlns="{MAIN_NS}">'
            + "".join(f"<si><t>{escape(s)}</t></si>" for s in strings)
            + "</sst>",
        )
        for i, name in enumerate(names, start=1):
            archive.writestr(f"xl/worksheets/sheet{i}.xml", sheet_xml[name])
    return path
