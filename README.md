# ModuLoad

An educational Partial Freight TMS prototype for the US market: partials, multi-pickup /
multi-delivery shipments, consolidation and a mixed fleet.

- Hosted test stand: **https://moduload.vercel.app** (Vercel + Supabase, synthetic data only)
- Requirements: [master spec](docs/TMS_MASTER_SPEC.md)
- Actual results and next gates: [implementation status](docs/IMPLEMENTATION_STATUS.md)
- Contribution rules: [CONTRIBUTING.md](CONTRIBUTING.md)

## Documentation

| Document | What it covers |
|---|---|
| [Master spec](docs/TMS_MASTER_SPEC.md) | Target product, roles, data rules, phases |
| [Implementation status](docs/IMPLEMENTATION_STATUS.md) | What is built and verified, acceptance evidence, resume point |
| [Resource directory plan](docs/RESOURCE_DIRECTORY_DEVELOPMENT_PLAN.md) | Current work package: directories, crews, scenarios (R0–R6), tests R-T01–R-T42 |
| [US equipment and regulations](docs/US_EQUIPMENT_AND_REGULATIONS.md) | Trailer types, dimensions, weights, driver rules used by the checks |
| [Demo data policy](docs/DEMO_DATA_POLICY.md) | Synthetic data only; what never leaves a local machine |
| [Data dictionary](docs/data-dictionary.md) | Tables and columns of the current schema |
| [Import profiles](docs/import-profiles.md) | Local Excel dry-run profiles |
| [Brand](docs/brand/README.md) | Logo, palette, Light / Dark / System themes |

Architecture decisions:

  - [ADR 0001](docs/decisions/0001-local-foundation-stack.md) — Local modular monolith
  - [ADR 0002](docs/decisions/0002-domain-identity-boundaries.md) — Entity and identity boundaries
  - [ADR 0003](docs/decisions/0003-source-profiles.md) — Source profiles and the local audit
  - [ADR 0004](docs/decisions/0004-demo-equipment.md) — Nominal 52 ft and unknown capacities
  - [ADR 0005](docs/decisions/0005-local-reference-demo.md) — Product name and local reference directories
  - [ADR 0006](docs/decisions/0006-mixed-fleet-and-operating-models.md) — Mixed fleet, carriers and independent operating models
  - [ADR 0007](docs/decisions/0007-hosted-test-deployment.md) — Hosted test deployment (Vercel + Supabase)
  - [ADR 0008](docs/decisions/0008-users-roles-facility-scope.md) — Users, roles and facility scope (Phase 1)
  - [ADR 0009](docs/decisions/0009-maps-and-simulated-tracking.md) — Maps and simulated tracking providers (Phase 2b)
  - [ADR 0010](docs/decisions/0010-import-dry-run.md) — Local Excel import dry run with a value-free report
  - [ADR 0011](docs/decisions/0011-truck-road-routing.md) — Truck routes through the HERE Routing API v8
  - [ADR 0012](docs/decisions/0012-addresses-and-geocoding.md) — Full addresses; coordinates only from address geocoding
  - [ADR 0013](docs/decisions/0013-ratecon-pdf-import.md) — Rate confirmation PDF → draft shipment
  - [ADR 0014](docs/decisions/0014-brand-theme.md) — ModuLoad brand: Light / Dark / System
  - [ADR 0015](docs/decisions/0015-trips-dispatch.md) — Trips, confirmed and planned partials, driver change, TONU, charges
  - [ADR 0016](docs/decisions/0016-dashboard-metrics.md) — Overview page: week / month, miles, RPM, dispatchers, drivers, warehouse
  - [ADR 0017](docs/decisions/0017-review-fixes-confirmations.md) — Review fixes: stop confirmations and save integrity
  - [ADR 0018](docs/decisions/0018-resource-directories-and-demo-scenarios.md) — Resource directories, crews and the synthetic scenario pack
  - [ADR 0019](docs/decisions/0019-operational-custody.md) — Local execution, warehouse custody, trip plans and delivery
  - [ADR 0020](docs/decisions/0020-shipment-documents.md) — Shipment documents: rate con, BOL, cargo photo, POD
  - [ADR 0021](docs/decisions/0021-time-zones.md) — Facility time zones and the header clock
  - [ADR 0022](docs/decisions/0022-roles-and-approvals.md) — Roles, owner and admin approvals
  - [ADR 0023](docs/decisions/0023-account-menu-and-profile.md) — Account menu and user profile
  - [ADR 0024](docs/decisions/0024-menu-under-the-logo.md) — Main menu under the logo
  - [ADR 0025](docs/decisions/0025-stabilization-custody-dispatch-replay.md) — Stabilization: table protection, custody, freight rules, replay access, pickup evidence, unsaved changes

Where ADRs disagree, the newer one applies; amended ADRs say so at the top.

## What works today

- **Directories**: Company Fleet (trucks and drivers), Brokers, Carriers, Facilities,
  Warehouses & Cross-docks — contacts, equipment and skills, credentials, area rules,
  approvals and review tags, site rules, warehouse ownership and fees, a sites map;
- **Crews and statuses**: solo and true-team crews with conflict-safe history, service /
  movement / duty / availability statuses, tractor–trailer couplings;
- **Shipments**: references, multi-PU/DEL stops, appointment revisions, cargo lines,
  status changes with pickup / delivery / POD confirmations, rate con PDF → draft;
  documents on the shipment: the rate con PDF, BOL and cargo photo (required before any pickup:
  a stop confirmation, a trip pickup or a local pickup at the shipper), POD (required to close);
  load requirements, carrier assignment and an explained resource-fit check;
- **Trips**: confirmed / planned loads, utilisation, driver replacement, TONU, pay;
  a load plan with ordered stops, quantity allocations and capacity per segment; consolidation,
  split and requirement rules checked at publish and again at dispatch (also for trips without
  a plan); loading, dispatch manifest, delivery outcomes, returns and POD uploads;
- **Local Schedule**: local pickups, deliveries and service tasks with actual events;
- **Warehouse**: expected inbound from local legs and trips, receiving, handling units, bins,
  holds, adjustments and reservations with a full history; the same pallets can never be in
  stock twice, and freight leaving a warehouse is taken from a unit through a reservation;
- truck routing (HERE) and maps (Mapbox);
- **Overview**: week / month — miles, RPM, dispatchers, drivers, warehouse costs;
- time zones: each site's zone comes from its map point; pickup and delivery times show in the
  facility's local time; a clock in the top bar picks the zone for all other times;
- users and roles: Owner, Admin, Dispatcher, Accounting, HR, Safety, Warehouse manager,
  Read-only; dispatcher changes to drivers, trucks, crews and warehouse sites wait for an admin's
  approval; first passwords are set or generated by the owner (no email is sent); Light / Dark /
  System themes.

Not implemented yet: finance allocations, historical import from Excel (only a local dry
run exists; Phase 3b is a deferred gate) and real tracking (the simulator is hidden).
Documents are kept in the database (4 MB per file); object storage, OCR and e-signatures are
not built. Open gates are listed in the [implementation status](docs/IMPLEMENTATION_STATUS.md).

## Environment and dependencies

Verified on Windows with Python 3.11, Node 24, npm 11 and PostgreSQL 17. Run commands
from the project root unless stated otherwise.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.lock
.\.venv\Scripts\python.exe -m pip install --no-deps --no-build-isolation -e ./backend
Set-Location frontend
npm.cmd ci --ignore-scripts --no-audit --no-fund
Set-Location ..
~~~

The Python lock pins runtime, dev and build packages; the npm lock contains integrity
hashes. Other operating systems and Python versions are not verified.

## PostgreSQL and synthetic data

The local installation uses a portable PostgreSQL in `.local/postgres/` (no Docker, no
Windows service). To start it again:

~~~powershell
.\.venv\Scripts\python.exe scripts/local_postgres.py start
~~~

A new local installation takes explicit steps:

~~~powershell
.\.venv\Scripts\python.exe scripts/local_postgres.py download
.\.venv\Scripts\python.exe scripts/local_postgres.py init
.\.venv\Scripts\alembic.exe -c backend/alembic.ini upgrade head
.\.venv\Scripts\alembic.exe -c backend/alembic.ini check
.\.venv\Scripts\python.exe -m app.seed_demo_clean
.\.venv\Scripts\python.exe -m app.seed_scenarios            # dry run: writes nothing
.\.venv\Scripts\python.exe -m app.seed_scenarios --apply    # resource-demo-v1 fixtures
~~~

- `download` verifies the SHA-256 of the official EDB archive before extracting it.
- `init` creates only a missing local `tms_demo` database, a separate non-superuser
  application role and an ignored `.env` with a generated password. Existing data and
  passwords are never reset. The server listens on `127.0.0.1:55432`; the config rejects
  remote databases and non-demo environments.
- Both seeds are explicit. Re-running them keeps user edits and passwords.
  `seed_scenarios --verify` reports missing or edited fixtures; `--emit-sql FILE` writes
  the statements for the hosted test database instead of connecting to it.

To bring an existing local copy up to the code after a pull, run the same explicit steps
in order (start, `upgrade head`, both seeds, `--verify`) with one command; it never resets,
downgrades or connects to a remote database:

~~~powershell
.\.venv\Scripts\python.exe scripts/update_local.py            # add --install to install the pinned packages first
~~~

Migrations are applied explicitly. There is no startup `create_all`, no automatic seed
or reset and no automatic migration. Downgrades are refused: several older downgrade
functions drop tables or columns with their data, so Alembic stops any downgrade unless
`TMS_ALLOW_DOWNGRADE=disposable-database` is set for a throwaway database, and the newest
revisions refuse even then. Never downgrade a database whose data you keep. To stop the
server and keep the data:

~~~powershell
.\.venv\Scripts\python.exe scripts/local_postgres.py stop
~~~

The Compose file is an alternative scaffold; pulling and starting it is not verified.
Do not start a second PostgreSQL on a busy port or delete the data directory.

## Backend and frontend

Terminal 1:

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
~~~

Terminal 2:

~~~powershell
Set-Location frontend
npm.cmd run dev
~~~

Open http://127.0.0.1:5173. Vite proxies `/api` to the local backend.
`GET /api/v1/health/live` checks the process, `/api/v1/health/ready` the database and
schema revision, `/api/openapi.json` serves the API contract.

`node scripts/open_demo.cjs` opens a separate browser profile and signs in as
`demo.admin`. Demo passwords are generated into the ignored `.local/demo-accounts.json`;
they are never embedded in the UI, code or documentation. Demo accounts:
`demo.admin` (Owner), `demo.dispatcher` (Dispatcher, one warehouse), `demo.viewer` (Read-only).

Security model: database-backed sessions, HttpOnly / SameSite cookies, CSRF and Origin
checks, Argon2 password hashes and login throttling. Every endpoint checks the
organization and role on the server. Writes carry an idempotency key, an optimistic
version and an atomic audit event. The local setup is plain HTTP; keep it bound to
`127.0.0.1`.

## Hosted test stand

https://moduload.vercel.app runs `main` on Vercel with a Supabase database (ADR 0007).
Changes to it are owner decisions, made in this order: apply the new migrations to Supabase
(the readiness check compares the schema revision), then merge to `main` (Vercel deploys it),
then check `/api/v1/health/ready`. Synthetic data is loaded only on request with
`python scripts/seed_hosted.py`, which asks for the connection string without echoing or
saving it. Reruns add missing synthetic records and fill synthetic fields that are still
unknown; nothing a user recorded is overwritten. The stand holds synthetic records only.

## Environment variables

Settings are read from the environment and the ignored `.env` in the project root
(`backend/app/config.py`). Values are never committed or printed.

| Variable | Where it is set | Required | Default / meaning |
|---|---|---|---|
| `TMS_DATABASE_URL` | `.env` (created by `scripts/local_postgres.py init`); Vercel env for the hosted stand | yes, for the API, migrations and seeds | none. Local: loopback PostgreSQL `tms_demo` only; hosted: managed PostgreSQL with `?sslmode=require` only |
| `TMS_DB_PASSWORD` | `.env` (generated) | local setup only | used by `local_postgres.py` |
| `TMS_DEMO_MODE` | `.env` / Vercel | no | `true`; any other value is refused |
| `TMS_DEPLOYMENT` | Vercel env (`hosted`) | hosted only | `local` |
| `TMS_PUBLIC_ORIGINS` | Vercel env | no | empty; extra comma-separated `https://` origins for writes |
| `TMS_HERE_API_KEY` | `.env` / Vercel env (server side) | no | none; without it truck routing reports "not configured" |
| `VITE_MAPBOX_TOKEN` | `frontend/.env.local` / Vercel env (public, URL-restricted token) | no | none; maps show "not configured" |
| `TMS_TEST_DATABASE_URL` | the shell running pytest | for the PostgreSQL tests | none; without it those tests are **skipped, not passed** |
| `TMS_ALLOW_DOWNGRADE` | the shell, for a throwaway database only | no | unset: every downgrade is refused |

## Checks

~~~powershell
.\.venv\Scripts\ruff.exe check backend scripts
.\.venv\Scripts\ruff.exe format --check backend scripts
.\.venv\Scripts\mypy.exe --config-file backend/pyproject.toml backend/app
$env:TMS_TEST_DATABASE_URL = ((Get-Content .env | Where-Object { $_ -like 'TMS_DATABASE_URL=*' }) -replace '^TMS_DATABASE_URL=', '')
try { .\.venv\Scripts\python.exe -m pytest backend/tests } finally { Remove-Item Env:TMS_TEST_DATABASE_URL }
Set-Location frontend
npm.cmd run lint
npm.cmd run typecheck
npm.cmd test
npm.cmd run build
npm.cmd run test:e2e
Set-Location ..
~~~

Without `TMS_TEST_DATABASE_URL` the PostgreSQL tests are skipped, not passed. They use
their own schemas and rolled-back transactions and never reset demo records. The
migration test applies all migrations twice and compares the real schema with the
metadata; a separate test checks RLS and Data API grants in the catalog (schema comparison
does not cover them); concurrency tests use separate connections and their own schema.

The browser E2E run needs the API, the UI, a database with both seeds and Microsoft Edge.
It covers create / edit / persistence / search, the read-only role and a mobile viewport,
the R6 golden path (local pickup → receipt → load plan → dispatch → delivery → POD), and the
unsaved-changes guard (Back / Forward, reload, tab switch); it deactivates its own synthetic
party at the end. Run the golden path on a freshly seeded database: it promises S09's
pallets, so a second run on the same database is refused by the custody rule. Credentials never appear in screenshots,
traces or videos.

`scripts/smoke_local.py` is a separate HTTP smoke test without a database: it needs free
ports 8000 and 5173, expects live=200 / ready=503 and stops only its own processes.
It does not replace the PostgreSQL gate or the browser E2E run.

## Data and layout

Raw XLSX files in `data/raw/` are immutable and ignored; audit reports go to the ignored
`data/staging/`. The `IMPORTANT DISPATCH INFO` sheet is excluded before any cell is read.
See the [data policy](docs/DEMO_DATA_POLICY.md), [data dictionary](docs/data-dictionary.md)
and [import profiles](docs/import-profiles.md).

| Path | Contents |
|---|---|
| `backend/app/` | API, auth, directories, shipments, trips, models, explicit seeds |
| `backend/alembic/` | additive PostgreSQL migrations |
| `backend/tests/` | unit tests and real PostgreSQL integration tests |
| `frontend/src/` | React UI |
| `frontend/e2e/` | browser scenarios |
| `scripts/` | local setup and update, PostgreSQL, hosted seed, browser launcher, workbook discovery |
| `.local/` | ignored runtime files, database, logs, credentials, browser profile |
| `docs/` | spec, status, plans, ADRs, data policy, brand |

PyCharm interpreter: `.venv/Scripts/python.exe`; working directory: the project root.
