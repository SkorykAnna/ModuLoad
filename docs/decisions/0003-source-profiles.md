# ADR 0003 — Source profiles and the local audit

Date: 2026-12-15. Status: **OBSERVED structure; PROPOSED mappings**.

Master spec §2 contains the initial audit. The current audit checks the local workbooks
separately: names, dimensions, non-empty rows, formula / style / merge counts and signs of
ambiguous values, without exporting cell contents. It is discovery, not an importer,
classifier, matcher or seed.

`IMPORTANT DISPATCH INFO` is excluded by name before its worksheet XML is read; shared
string values are read only for cells used by allowed sheets. Formulas are not evaluated,
hyperlinks and external links are not opened. Metadata and fingerprints stay in the
ignored `data/staging/`.

Future profiles: local_now, local_2024_archive, local_2023_shifted, local_2022_legacy,
local_2020_legacy, chicago_2023_24_wide, chicago_feb2023_compact. None is approved for
import yet. O03–O05 (slash quantities, colour codes, rate / weight scope, expense signs and
trip summary membership) remain OPEN. Status is never derived from colour. The first import
preview covers selected Jan / Feb 2024 sheets after Phase 2, not every sheet.

Public fixtures are generated from scratch. Summary / formula rows are not shipments;
historical status hints do not create actual timestamps or active stock.
