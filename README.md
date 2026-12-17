# ModuLoad

An educational Partial Freight TMS prototype for the US market: partials, multi-pickup /
multi-delivery shipments, consolidation and a mixed fleet.

- Hosted test stand: **https://moduload.vercel.app** (Vercel + Supabase, synthetic data only)
- Requirements: [master spec](docs/TMS_MASTER_SPEC.md)
- Actual results and next gates: [implementation status](docs/IMPLEMENTATION_STATUS.md)
- Contribution rules: [CONTRIBUTING.md](CONTRIBUTING.md)

## What works today

- **Directories**: Company Fleet (trucks and drivers), Brokers, Carriers, Facilities,
  Warehouses & Cross-docks — contacts, equipment and skills, credentials, area rules,
  approvals and review tags, site rules, warehouse ownership and fees, a sites map;
- **Crews and statuses**: solo and true-team crews with conflict-safe history, service /
  movement / duty / availability statuses, tractor–trailer couplings;
- **Shipments**: references, multi-PU/DEL stops, appointment revisions, cargo lines,
  status changes with pickup / delivery / POD confirmations, rate con PDF → draft;
  load requirements, carrier assignment and an explained resource-fit check;
- **Trips**: confirmed / planned loads, utilisation, driver replacement, TONU, pay;
- truck routing (HERE) and maps (Mapbox);
- **Overview**: week / month — miles, RPM, dispatchers, drivers, warehouse costs;
- users and roles; Light / Dark / System themes.

Not implemented yet: warehouse execution (receipts / inventory), local tasks, finance,
historical import from Excel (only a local dry run exists) and real tracking (the
simulator is hidden).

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

Migrations are applied explicitly. There is no startup `create_all`, no automatic seed
or reset and no automatic migration. Destructive downgrades are refused. To stop the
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
`demo.admin` (Admin), `demo.dispatcher` (Dispatcher), `demo.viewer` (Read-only).

Security model: database-backed sessions, HttpOnly / SameSite cookies, CSRF and Origin
checks, Argon2 password hashes and login throttling. Every endpoint checks the
organization and role on the server. Writes carry an idempotency key, an optimistic
version and an atomic audit event. The local setup is plain HTTP; keep it bound to
`127.0.0.1`.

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
metadata; concurrency tests use separate connections.

The browser E2E run needs the API, the UI, the seed and Microsoft Edge. It covers
create / edit / persistence / search, the read-only role and a mobile viewport, and
deactivates its own synthetic party at the end. Credentials never appear in screenshots,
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
| `scripts/` | local setup, PostgreSQL, browser launcher, workbook discovery |
| `.local/` | ignored runtime files, database, logs, credentials, browser profile |
| `docs/` | spec, status, plans, ADRs, data policy, brand |

PyCharm interpreter: `.venv/Scripts/python.exe`; working directory: the project root.
