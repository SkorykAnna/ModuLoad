# ADR 0004 — Nominal 52 ft and unknown capacities

Date: 2026-12-15. Status: **CONFIRMED nominal target; OPEN O01 / O02 / O07**.

The owner named 52 ft; do not replace it with 53 ft. `DEMO_52FT` has
`nominal_length_in = 624`. Usable dimensions, payload and floor spots are separate fields.
26 spots / 40,000 lb / 620×100 in from the spec are synthetic test values only, not real
characteristics or legal limits.

Never derive spots from nominal length, pallets from spots, stacking from a ratio or
consolidation permission from FTL. Unknown required measures will block publish / dispatch;
saving an incomplete draft stays possible.

Phase 1 update (ADR 0005): the explicit synthetic seed creates `DEMO_52FT` with
`nominal_length_in = 624`; usable dimensions, payload and floor spots stay null.
A capacity engine and publish / dispatch are not implemented.
