# ADR 0001 — Local modular monolith

Date: 2026-12-15. Status: **PROPOSED; used as a reversible prototype default**.
This is not an owner-approved production stack.

Starting workspace: only the master spec, two XLSX workbooks and `.idea`; no code, Git,
README, migrations or tests. Following spec §12.1 the stack is Python 3.11+,
FastAPI / Pydantic, SQLAlchemy / Alembic / PostgreSQL and React / TypeScript / Vite.
Critical rules belong to backend domain services; transactions belong to PostgreSQL.

First slice: configuration, health, organization baseline and the application shell.
Auth / RBAC, parties, locations, resources and operational endpoints follow in the next
Phase 1 slice. Until auth exists the API exposes no business data, only health. The UI
has no placeholder forms, numeric KPIs or Excel data.

All processes listen on loopback. The database URL accepts only a local PostgreSQL and
the `tms_demo` database; demo mode is mandatory. No telemetry and no external adapters.
The database password is set locally and never committed; `.env.example` holds no secrets.
Dependencies are pinned with lock files after a compatibility check.

Permission update, 2026-12-15: the owner explicitly chose *Allow dependency downloads
only* for Python / npm packages. This covers local installation and verification; it does
not change the PROPOSED status of the stack and does not allow external integrations,
transfer of raw data or deployment.

Verification milestone: an exact-version Python snapshot in `backend/requirements.lock`
includes build tools for an offline editable install; npm uses
`frontend/package-lock.json` and `npm ci --ignore-scripts`. Verified on Windows with
Python 3.11.1 and Node 24.22.1. The frontend toolchain moved to ESLint 10 / Vite 8 /
Vitest 5 after a package metadata compatibility check; this is a local engineering
decision, not a change of product requirements. Actual results are in the implementation
status.

SQLite does not replace PostgreSQL integration tests. Without PostgreSQL, SQL rendering
and unit tests do not mean the database gate passed. Moving to another database, a public
host or a production environment needs a separate decision and permission.
