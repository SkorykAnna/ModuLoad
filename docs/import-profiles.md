# Source overview and future import profiles

## Local audit, 2026-12-15

The originals were opened read-only as OOXML; external links and hyperlinks were not
opened and formulas were not evaluated. SHA-256 before and after are identical; the hash
values and the detailed sheet inventory are kept only in the ignored
`data/staging/workbook-audit.json`.

| Workbook | Sheets | Excluded | Empty allowed sheets | Formula cells in allowed sheets |
|---|---:|---:|---:|---:|
| Local Schedule | 51 | 0 | 0 | 78 |
| Chicago Planning | 18 | 1 | 3 | 2,286 |

`IMPORTANT DISPATCH INFO` is excluded before its worksheet XML is opened; its contents were
not checked. Shared strings are one common XML pool; the audit keeps only values referenced
by allowed sheets and does not print them. Most sheets have no OOXML `dimension`; that does
not mean the sheet is empty. Rows are counted by cells, not by dimension metadata.

Structural non-empty rows: Local 37,425; Chicago 10,581 without the excluded sheet. This
includes formula cells and shared-string references. Value-only counts are kept separately
in the report (whitespace-only values are not counted); compare only identical definitions
and sheet coverage. Without whitespace-only values: **Local 37,420**, matching spec §2;
**Chicago 10,572** for allowed sheets. The 10,618 in the spec covers a different scope; the
sensitive sheet was not opened to reconcile the total. These numbers **are not shipment or
trip counts**. The original numbers in master spec §2 are unchanged; differences are no
permission to turn rows into entities.

## Representative checks

Checked without publishing cell values:

- Local `Now!30:31`: a shared non-empty internal ref, different origins, repeated rate and
  weight. This does not establish scope or a confirmed identity.
- Local `Now!70:71`: different weights. Do not apply blanket de-duplication.
- Chicago `NOW!14:15`: different pickup cities, the rate only in one row.
- Chicago `February 2024!L5`: SUM of the two previous rate cells. A summary is not a load.
- Current and archive sheets contain PU hints, slash notations, spots / length hints, styles
  and status-like strings. A pattern does not define the business meaning.

## Mapping — PROPOSED, no profile approved

| Profile candidate | Sheets for the first review | Difference / uncertainty |
|---|---|---|
| local_now | Now | C rate candidate, B internal ref candidate; shipments and tasks mixed |
| local_2024_archive | 01.24, 02.24 | C may be an assignee; dates / times and quantity scope ambiguous |
| local_2023_shifted | 6.23 | equipment / FTL / weight in shifted columns |
| local_2022_legacy | 01.22 | different internal ref and location columns |
| local_2020_legacy | Copy of 01.20 | its own date / weight / quantity layout |
| chicago_2023_24_wide | NOW, January / February 2024 | pallets ≠ spots; original / revised appointment separate |
| chicago_feb2023_compact | February 2023 | compact layout, different amount / weight / location columns |

Schema mappings are candidates from §2, not confirmed for every sheet. Re-run the audit with
`python scripts/audit_workbooks.py` from the project root. The local dry run
(`python -m app.importer`, ADR 0010) classifies rows and writes a value-free report; there
is still no staging of raw cells into the database, matching, entity creation or commit.
