"""Local import dry run: reads workbooks, writes a private detail file and a shareable,
value-free report. Never writes to any database and never modifies the source files.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from .classify import ROW_TYPES, RowResult, SheetResult, classify_sheet
from .profiles import CHICAGO_HEADERS, FIRST_REVIEW, PROFILES, detect, normalize_header
from .profiles import workbook_kind as detect_kind
from .shapes import formula_shape, shape
from .xlsx import Cell, Workbook

TOOL_VERSION = "import-dry-run/1"
MAX_SHAPES_PER_COLUMN = 6
MAX_EXAMPLES_PER_TYPE = 3
MAX_UNKNOWN_EXAMPLES = 8
MAX_ISSUE_EXAMPLES = 3
NOTICE = (
    "Shareable dry-run report: counts, issue codes, cell coordinates and masked shapes only. "
    "No cell values, names, amounts or identifiers. Nothing was imported."
)


@dataclass
class AnalyzedSheet:
    name: str
    kind: str | None
    profile_key: str | None
    period: tuple[int, int] | None
    result: SheetResult


def cell_shape(cell: Cell) -> str:
    base = shape(cell.text)
    if cell.kind == "number":
        base = ("date:" if cell.date_formatted else "num:") + base
    if cell.formula:
        base = formula_shape(cell.formula) + " → " + base
    return base


def _issues(value: Any) -> list[str]:
    if isinstance(value, dict):
        found = [str(code) for code in value.get("issues", [])]
        for key in ("cost",):
            if key in value:
                found += _issues(value[key])
        return found
    return []


def _amount(row: RowResult) -> Decimal | None:
    parsed = row.fields.get("revenue") or row.fields.get("amount")
    if not isinstance(parsed, dict) or parsed.get("kind") != "AMOUNT":
        return None
    try:
        return Decimal(str(parsed["amount"]))
    except (InvalidOperation, KeyError):
        return None


def trip_groups(rows: list[RowResult]) -> dict[str, int]:
    by_number = {r.row: r for r in rows}
    stats: Counter[str] = Counter()
    for row in rows:
        if row.row_type != "TRIP_SUMMARY":
            continue
        stats["summary_rows"] += 1
        if row.sum_range is None:
            stats["without_formula"] += 1
            continue
        letter, start, end = row.sum_range
        members = [by_number[i] for i in range(start, end + 1) if i in by_number]
        stats["formula_backed"] += 1
        if len(members) < end - start + 1:
            # Blank rows are skipped by the reader; SUM over them adds nothing.
            stats["range_includes_blank_rows"] += 1
        if any(m.row_type not in {"SHIPMENT", "MULTI_PICKUP", "MULTI_DELIVERY"} for m in members):
            stats["range_contains_non_shipment_rows"] += 1
        if end >= row.row or start > end:
            stats["range_not_above_summary"] += 1
        cached = next(
            (c.number for c in row.cells.values() if c.formula and c.letter == letter), None
        )
        member_cells = [m.cells.get(letter) for m in members]
        values = [c.number for c in member_cells if c is not None and c.number is not None]
        if cached is None:
            stats["cached_total_missing"] += 1
        elif abs(sum(values) - cached) > 0.005:
            stats["cached_total_mismatch"] += 1
        else:
            stats["cached_total_matches_members"] += 1
    return dict(stats)


def id_stats(rows: list[RowResult]) -> tuple[set[str], dict[str, int]]:
    rows_by_id: dict[str, list[RowResult]] = defaultdict(list)
    for row in rows:
        if row.row_type in {"SHIPMENT", "MULTI_PICKUP", "MULTI_DELIVERY"}:
            for value in row.ids:
                rows_by_id[value].append(row)
    repeated = {k: v for k, v in rows_by_id.items() if len(v) > 1}
    stats = {
        "distinct_six_digit_candidates": len(rows_by_id),
        "candidates_on_multiple_rows": len(repeated),
        "repeated_with_stop_prefix": sum(
            any(r.stop_hint for r in group) for group in repeated.values()
        ),
        "repeated_without_stop_prefix": sum(
            not any(r.stop_hint for r in group) for group in repeated.values()
        ),
    }
    return set(rows_by_id), stats


def shareable_sheet(sheet: AnalyzedSheet, detailed: bool) -> dict[str, Any]:
    rows = sheet.result.rows
    types = Counter(r.row_type for r in rows)
    report: dict[str, Any] = {
        "row_types": {k: types[k] for k in ROW_TYPES if types[k]},
        "confidence": dict(Counter(r.confidence for r in rows)),
        "hidden_rows_with_values": sum(r.hidden for r in rows),
        "profile_issues": sheet.result.profile_issues,
    }
    if not detailed:
        return report
    report["header_row"] = sheet.result.header_row
    report["trip_groups"] = trip_groups(rows)
    report["ids"] = id_stats(rows)[1]
    report["statuses"] = dict(
        Counter(f"{s['dimension']}:{s['value']}" for r in rows for s in r.statuses)
    )
    report["task_types"] = dict(
        Counter(str(r.fields.get("task_type")) for r in rows if r.row_type == "LOCAL_TASK")
    )
    report["group_date_rows"] = sum(r.group_date is not None for r in rows)

    columns: dict[str, dict[str, Any]] = {}
    shapes: dict[str, Counter[str]] = defaultdict(Counter)
    kinds: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        if row.row_type == "HEADER":
            continue
        for letter, cell in row.cells.items():
            shapes[letter][cell_shape(cell)] += 1
            kinds[letter]["formula" if cell.formula else cell.kind] += 1
            if cell.date_formatted:
                kinds[letter]["date_formatted"] += 1
    for letter in sorted(shapes, key=lambda x: (len(x), x)):
        header = sheet.result.header_texts.get(letter)
        label = None
        if header is not None:
            label = header if normalize_header(header) in CHICAGO_HEADERS else shape(header)
        columns[letter] = {
            "role": sheet.result.roles.get(letter),
            "header": label,
            "filled": sum(shapes[letter].values()),
            "kinds": dict(kinds[letter]),
            "top_shapes": shapes[letter].most_common(MAX_SHAPES_PER_COLUMN),
        }
    report["columns"] = columns

    issue_counts: Counter[str] = Counter()
    issue_examples: dict[str, list[list[str]]] = defaultdict(list)
    for row in rows:
        for role, parsed in row.fields.items():
            for code in _issues(parsed):
                key = f"{role}:{code}"
                issue_counts[key] += 1
                role_letter = next((k for k, v in sheet.result.roles.items() if v == role), None)
                role_cell = row.cells.get(role_letter) if role_letter else None
                if role_cell is not None and len(issue_examples[key]) < MAX_ISSUE_EXAMPLES:
                    issue_examples[key].append([role_cell.ref, cell_shape(role_cell)])
    report["issues"] = {
        key: {"count": count, "examples": issue_examples.get(key, [])}
        for key, count in issue_counts.most_common()
    }

    examples: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        limit = MAX_UNKNOWN_EXAMPLES if row.row_type == "UNKNOWN" else MAX_EXAMPLES_PER_TYPE
        if len(examples[row.row_type]) >= limit:
            continue
        examples[row.row_type].append(
            {
                "row": row.row,
                "confidence": row.confidence,
                "evidence": row.evidence,
                "cells": {k: cell_shape(c) for k, c in sorted(row.cells.items())},
            }
        )
    report["examples"] = dict(examples)
    return report


def overlap_pairs(local: list[AnalyzedSheet], chicago: list[AnalyzedSheet]) -> list[dict[str, Any]]:
    pairs: list[dict[str, Any]] = []
    for left in local:
        for right in chicago:
            same = (left.period is not None and left.period == right.period) or (
                left.period is None and right.period is None
            )
            if not same:
                continue
            left_ids = id_stats(left.result.rows)[0]
            right_ids = id_stats(right.result.rows)[0]
            pairs.append(
                {
                    "local_sheet": left.name,
                    "chicago_sheet": right.name,
                    "local_candidates": len(left_ids),
                    "chicago_candidates": len(right_ids),
                    "shared_candidates": len(left_ids & right_ids),
                }
            )
    return pairs


def private_row(row: RowResult) -> dict[str, Any]:
    return {
        "row": row.row,
        "type": row.row_type,
        "confidence": row.confidence,
        "evidence": row.evidence,
        "ids": row.ids,
        "stop_hint": row.stop_hint,
        "group_date": row.group_date,
        "statuses": row.statuses,
        "raw": {k: c.text for k, c in sorted(row.cells.items())},
        "formulas": {k: c.formula for k, c in row.cells.items() if c.formula},
        "fields": row.fields,
    }


def safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_") or "sheet"


def run(
    paths: list[Path], out_dir: Path, sheets: set[str] | None, all_sheets: bool
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    shareable: dict[str, Any] = {"tool": TOOL_VERSION, "notice": NOTICE, "workbooks": []}
    analyzed_by_kind: dict[str, list[AnalyzedSheet]] = defaultdict(list)
    for index, path in enumerate(paths, start=1):
        workbook = Workbook.open(path)
        names = [s.name for s in workbook.sheets]
        kind = detect_kind(path.name, names)
        detail_names = (
            set(names) if all_sheets else (sheets or set(FIRST_REVIEW.get(kind or "", ())))
        )
        workbook_report: dict[str, Any] = {
            "label": f"workbook_{index}",
            "kind": kind,
            "date_system": "1904" if workbook.date1904 else "1900",
            "sheet_count": len(names),
            "sheets": [],
        }
        readable = [s.name for s in workbook.sheets if not s.excluded]
        data_by_name = {d.info.name: d for d in workbook.read_sheets(readable)}
        private_dir = out_dir / "private" / safe_name(path.stem)
        private_dir.mkdir(parents=True, exist_ok=True)
        for info in workbook.sheets:
            entry: dict[str, Any] = {"sheet": info.name, "state": info.state}
            if info.excluded:
                entry.update(excluded=True, reason="sensitive_sheet_never_opened")
                workbook_report["sheets"].append(entry)
                continue
            data = data_by_name.get(info.name)
            detection = detect(kind, info.name)
            entry.update(
                excluded=False,
                profile=detection.profile.key if detection.profile else None,
                profile_version=detection.profile.version if detection.profile else None,
                spec_verified=detection.spec_verified,
                detected_by=detection.reason,
                nonempty_rows=data.nonempty_rows if data else 0,
                formula_cells=data.formula_cells if data else 0,
                merged_ranges=data.merged_ranges if data else 0,
            )
            if data is None or data.nonempty_rows == 0:
                entry["skipped"] = "blank"
                workbook_report["sheets"].append(entry)
                continue
            result = classify_sheet(
                data, detection.profile, kind, detection.period, workbook.date1904
            )
            analyzed = AnalyzedSheet(info.name, kind, entry["profile"], detection.period, result)
            detailed = info.name in detail_names
            entry["detailed"] = detailed
            entry.update(shareable_sheet(analyzed, detailed))
            workbook_report["sheets"].append(entry)
            if detailed:
                analyzed_by_kind[kind or "unknown"].append(analyzed)
                with (private_dir / f"{safe_name(info.name)}.jsonl").open(
                    "w", encoding="utf-8"
                ) as handle:
                    for row in result.rows:
                        handle.write(json.dumps(private_row(row), ensure_ascii=False, default=str))
                        handle.write("\n")
        private_meta = {"file": path.name, "sha256": workbook.sha256}
        (private_dir / "_source.json").write_text(json.dumps(private_meta), encoding="utf-8")
        if Workbook.open(path).sha256 != workbook.sha256:
            raise RuntimeError("Source workbook changed during the dry run")
        shareable["workbooks"].append(workbook_report)
    shareable["cross_workbook_id_overlap"] = overlap_pairs(
        analyzed_by_kind.get("local", []), analyzed_by_kind.get("chicago", [])
    )
    shareable["profiles"] = {
        key: {"version": p.version, "notes": p.notes} for key, p in PROFILES.items()
    }
    (out_dir / "shareable-report.json").write_text(
        json.dumps(shareable, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    (out_dir / "shareable-report.md").write_text(markdown(shareable), encoding="utf-8")
    return shareable


def markdown(report: dict[str, Any]) -> str:
    lines = [f"# Import dry run ({report['tool']})", "", report["notice"], ""]
    for workbook in report["workbooks"]:
        lines += [
            f"## {workbook['label']} — {workbook['kind']} ({workbook['sheet_count']} sheets)",
            "",
            "| Sheet | Profile | Rows | Types | Detail |",
            "|---|---|---:|---|---|",
        ]
        for sheet in workbook["sheets"]:
            if sheet.get("excluded"):
                lines.append(f"| {sheet['sheet']} | excluded | – | – | – |")
                continue
            types = ", ".join(f"{k} {v}" for k, v in sheet.get("row_types", {}).items())
            profile = sheet.get("profile") or "—"
            if sheet.get("profile") and not sheet.get("spec_verified"):
                profile += " (guess)"
            lines.append(
                f"| {sheet['sheet']} | {profile} | {sheet.get('nonempty_rows', 0)} | "
                f"{types or sheet.get('skipped', '')} | {'yes' if sheet.get('detailed') else ''} |"
            )
        lines.append("")
    if report.get("cross_workbook_id_overlap"):
        lines += ["## Cross-workbook ID candidates (counts only)", ""]
        for pair in report["cross_workbook_id_overlap"]:
            lines.append(
                f"- {pair['local_sheet']} ↔ {pair['chicago_sheet']}: "
                f"{pair['local_candidates']} / {pair['chicago_candidates']}, "
                f"shared {pair['shared_candidates']}"
            )
        lines.append("")
    lines.append("Detailed column shapes and issues: shareable-report.json")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.importer", description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="XLSX files (default data/raw/*.xlsx)")
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--out", type=Path, default=Path("data/staging/dry-run"))
    parser.add_argument("--sheets", help="Comma-separated sheet names for detailed analysis")
    parser.add_argument("--all", action="store_true", help="Detailed analysis of every sheet")
    args = parser.parse_args(argv)
    paths = list(args.files) or sorted(args.raw_dir.glob("*.xlsx"))
    if not paths:
        parser.error("No .xlsx files given and none found in --raw-dir")
    sheets = {s.strip() for s in args.sheets.split(",")} if args.sheets else None
    report = run(paths, args.out, sheets, args.all)
    for workbook in report["workbooks"]:
        totals: Counter[str] = Counter()
        for sheet in workbook["sheets"]:
            totals.update(sheet.get("row_types", {}))
        print(f"{workbook['label']} ({workbook['kind']}): " + json.dumps(dict(totals)))
    print(f"Shareable report: {args.out / 'shareable-report.md'} and .json")
    print(f"Private detail (do not share): {args.out / 'private'}")
