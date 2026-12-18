# Contributing to ModuLoad

ModuLoad (formerly Cubature) is an educational TMS prototype for US partial freight.
The repository directory `partial-freight-tms` and the database `tms_demo` keep their
technical names.

## Before you change anything

Read in full:

- [`docs/TMS_MASTER_SPEC.md`](docs/TMS_MASTER_SPEC.md) — the target behaviour;
- [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md) — what is actually built;
- [`docs/decisions/`](docs/decisions/) — architecture decision records (ADRs);
- [`README.md`](README.md) — setup and checks.

The specification describes the goal; the status page describes reality. Current
instructions from the product owner take priority over both.

## Working rules

- Work in small, verifiable slices in the order of spec §12. Do not start a later
  phase while gates of the current one are open, unless they are explicitly reviewed.
- `CONFIRMED` / `OBSERVED` items are evidence. `PROPOSED` / `OPEN` items are not
  approved rules. Record prototype decisions in an ADR and do not attribute them to
  the product owner.
- Shipment, shipment stop, physical handling unit, local task, receipt, inventory,
  trip, trip stop and allocation are separate entities.
- A plan never creates an actual event: expected ≠ received ≠ loaded ≠ delivered.
  Unknown is stored as `null`, never `0`. FTL does not imply permission to consolidate.
- The nominal trailer is 52 ft; real dimensions and capacities are unknown unless measured.
- Do not add runtime modules of future phases presented as finished features.

## Data and privacy

- Excel workbooks in `data/raw/` are immutable and stay local. Derived reports go to
  `data/staging/` (ignored).
- The `IMPORTANT DISPATCH INFO` sheet is excluded before any of its cells are read.
- No raw values, contacts or credentials in Git, logs or external services.
- Public fixtures are synthetic only. There is no automatic historical import.
- Passwords live only in `.local/demo-accounts.json` and `.env` (both ignored);
  never print them.

## Allowed services

The owner approved the hosted test stand: GitHub `SkorykAnna/ModuLoad`, Vercel
(team ModuLoad) and Supabase (ADR 0007); Mapbox for maps (ADR 0009); HERE for truck
routing (ADR 0011); the US Census Geocoder for addresses (ADR 0012).
No other external integrations, destructive migrations, data resets or messages to
third parties. Python and npm dependency downloads are allowed for local installation
and checks; that is not permission for other integrations or deployments.

## Conventions

- Documentation, code, API and UI text are in English.
- Do not edit the master spec to match an incomplete implementation.
- Migrations are Alembic on PostgreSQL. SQLite is not evidence of PostgreSQL integrity.
  No startup `create_all`, no automatic seed or reset.
- Hosted stand: https://moduload.vercel.app (Supabase). Apply a migration to Supabase
  **before** merging to `main`, because the health check compares `SCHEMA_REVISION`.
- Locally: `scripts/local_postgres.py start`, or `scripts/update_local.py` after a pull; do not
  repeat bootstrap or reset. Downgrades are refused unless the database is disposable.
- `python -m app.seed_demo_clean` and `python -m app.seed_scenarios --apply` are explicit
  and keep existing edits.

## Definition of done

After each slice update `docs/IMPLEMENTATION_STATUS.md` with the changes, the commands
run, actual results, limitations and next steps. Skipped or not-run checks are not passed.

Checks: backend Ruff / mypy / pytest; frontend lint / typecheck / test / build; a separate
migration gate on a real PostgreSQL database, including the RLS / grants catalog test (see
README); and the browser scenarios on a freshly seeded synthetic database.
