# ADR 0010 — Local Excel import dry run with a value-free report

Status: ACCEPTED for the prototype, 2026-12-15. Sheet profiles are PROPOSED.

## Context

Phase 3 (spec §7) needs to read `Local Schedule.xlsx` and `Chicago Planning New (1).xlsx`.
Owner decision, 2026-12-15:

- real data is imported **only locally**; the hosted database (Supabase) later receives
  only a de-identified sample (pseudonyms for parties / people, no addresses or contacts);
- the workbooks are not read during development; the parser is built from spec §2 and
  synthetic fixtures, and the owner runs the dry run locally and shares the value-free report.

## Decision

1. `backend/app/importer/` adds no dependencies. Its own read-only XLSX reader limits size,
   entry count and compression ratio, refuses DTD / ENTITY, macros and paths outside the
   archive; formulas are not evaluated but kept with their cached value; the 1900 / 1904
   date systems and number formats are honoured.
2. `IMPORTANT DISPATCH INFO` is excluded before its worksheet XML is opened. From the shared
   string pool only indexes referenced by allowed sheets are decoded.
3. Profiles `local_now`, `local_2024_archive`, `local_2023_shifted`, `local_2022_legacy`,
   `local_2020_legacy`, `chicago_2023_24_wide`, `chicago_feb2023_compact` are chosen by
   sheet name; a sheet outside those checked in §2 is marked `spec_verified=false` (guess).
   Chicago wide is mapped by headers when found; a shifted header is reported as an issue.
4. Row types of §7.2 are decided from evidence (6-digit ref + route, PU / DEL prefix, SUM
   formula / `trip N` / RDY-Out anchor, date-only row, local-task keywords). Colour is not
   used. Every row carries a confidence and its evidence.
5. Normalizers return raw + candidate + certainty + issue codes and never silently "fix"
   anything (`13/12`, `45642` in pallets, `12-15` as a time are ambiguous / quarantined).
   A year that is not explicit is taken from the sheet name and flagged.
6. Output:
   - `data/staging/dry-run/private/…jsonl` — raw + parsed per row, local only;
   - `data/staging/dry-run/shareable-report.{json,md}` — only counters, issue codes,
     coordinates and masks ("shapes"): words → `Xx` / `X` / `x`, digits → `9`; operational
     vocabulary (PU, FTL, spots, RDY…) and state codes are kept. A test checks that
     invented markers never reach the shareable report.
7. The dry run never writes to the database and checks that the source SHA-256 did not change.
   A trip SUM over a blank row no longer raises (ADR 0017).

## Consequences

- Staging tables, a review UI, matching and commit are the next slice (3b) after the report
  is reviewed and the profiles are confirmed by the owner.
- A de-identified export to Supabase is a separate step (3c) with deterministic pseudonyms;
  raw values never leave the local machine.
- The hosted deployment has no import endpoints.
