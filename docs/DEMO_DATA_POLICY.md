# Demo data policy

- Originals in `data/raw/` are read-only. Never rename or rewrite them.
- Raw Excel, staging reports, fingerprints, exports, uploads, database dumps, local
  credentials and logs never go into Git.
- Do not read the cells of `IMPORTANT DISPATCH INFO`; do not use contacts, operational
  restrictions or credentials from it, not even in a demo.
- Never send workbooks or derived values to external APIs or telemetry.
- Public fixtures: invented identifiers and parties, `example.test` e-mail domains,
  +1 202 555 01xx phone numbers, no real people, phones or private addresses.
- `python -m app.seed_demo_clean` adds only synthetic reference data with
  `origin = DEMO_SYNTHETIC`; it does not read Excel and creates no custody events, inventory
  or trips. Re-running it never rewrites edits.
- `python -m app.seed_scenarios` (dataset `resource-demo-v1`, plan §12–13) adds the synthetic
  resource / scenario pack: fictional contacts and addresses and authored approximate map
  points (`DEMO_POINT`, labelled "approximate demo point"). A display address is never
  presented as a verified real building. It is a dry run unless `--apply` is given, keeps
  edited fixtures and reports them with `--verify`. It never writes receipts, inventory,
  fees, trips or actual pickup / delivery events.
- Source-derived history is kept separate from `DEMO_SYNTHETIC` events. A historical
  `Delivered` is no basis for creating a timestamp, a POD or a stock movement.
- Reset / historical import / dispatch commands are added only in their own phase with a
  review, idempotency, a demo-environment check and tests.
