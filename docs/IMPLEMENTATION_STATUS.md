# ModuLoad implementation status

Updated: **2026-12-18**. This page records what is actually built and verified. The
[master spec](TMS_MASTER_SPEC.md) describes the target; the
[resource directory plan](RESOURCE_DIRECTORY_DEVELOPMENT_PLAN.md) is the current work package.
Sections below the milestone table are dated branch reports kept as history; the table and
"Current state" are the present.

## Current state (2026-12-18)

| Place | State | How it was checked |
|---|---|---|
| branch `stabilize` | ADR 0025 fixes, migrations `0022_protect_all_tables` and `0023_custody_sources`; **not merged, not deployed** | full checks below, Vercel Sandbox |
| `main` (GitHub) → https://moduload.vercel.app | menu under the logo (ADR 0024) and everything before it; schema expected `0021_user_profile` | production deployment READY, `/api/v1/health/ready` = 200 on 2026-12-18 |
| hosted database (Supabase) | revision `0021_user_profile`; **0022 and 0023 not applied** | read-only query on 2026-12-18: 57 public tables, all with RLS, no policies, no `anon` / `authenticated` table or sequence privileges. Not re-checked after that moment |
| hosted demo data | `resource-demo-v1` loaded earlier (verify reported 66 fixtures, none missing or edited); the 2026-12-18 seed changes (consolidation agreements, V08 equipment) are not loaded there | not re-checked |
| the owner's Windows copy | on `main` (`673861d`) | `scripts/update_local.py` replaces the ignored `.local/update_local.py` once `stabilize` is merged |

Before `stabilize` is merged: apply `0022` and `0023` to Supabase (health compares the schema
revision), then merge; hosted dispatch will then refuse trips whose permissions, weights,
payload or required equipment are unknown until those are recorded.

## Stabilization (ADR 0025, 2026-12-18)

Fixes by priority, each with a regression test that reproduces the audit finding:

1. **Table protection** — `0022` enables RLS on every table of the schema and revokes Data API
   roles where they exist. `test_every_table_has_row_level_security_and_no_api_grants` checks a
   fresh chain and an upgrade from 0021 (17 open tables before, 0 after) and that a non-owner
   role sees no rows.
2. **Custody** — receipts carry their source (`0023`); one origin rule for legs, en-route trip
   allocations and direct receipts; legs and trips leave warehouses only through unit
   reservations; trip deliveries are received against their allocation.
   `test_custody.py`: the 6 + 6 reproduction, two local tasks, en-route allocations, quantity
   edits, warehouse-to-warehouse transfer, cancellation, concurrent receipt vs leg.
3. **Publish and dispatch** — `app/dispatch_rules.py` (consolidation, split, hard requirements,
   capacity) for publish and again at dispatch under the schedule lock; shipment, truck and
   driver changes reopen published plans; trips without a plan are checked too.
   `test_dispatch_rules.py`: both reproductions, split, truck change, a payload change outside
   shipment edits, legacy trips, a weight edit racing dispatch.
4. **Replay access** — access checks before the stored response; `test_replay.py` (lost facility
   → 404 and nothing written; restored → same body, no new unit or audit; other payload → 409;
   lost role → 403).
5. **Pickup evidence** — all three pickup paths need BOL + photo and share the stop lock with
   removal; `test_documents.py` (trip pickup reproduction, replacement, local pickup, concurrent
   confirm vs remove).
6. **Unsaved changes** — `frontend/src/app/unsaved.ts`; `tests/unsaved.test.tsx` and
   `e2e/unsaved.spec.ts` (directory edit → other tab; unsaved load plan → reload).
7. **Setup and docs** — downgrades refused unless `TMS_ALLOW_DOWNGRADE=disposable-database`
   (`test_downgrade_is_refused_unless_the_database_is_disposable`); tracked
   `scripts/update_local.py` and `scripts/seed_hosted.py`; environment variables in the README.

Checks on `stabilize` (Vercel Sandbox, Ubuntu, Python 3.14, PostgreSQL 18, Node 22, Edge):
see the last section of this page.

## Milestones

| Milestone | Actual state | Gate |
|---|---|---|
| Phase 0 — discovery / bootstrap | ADR 0001–0004, data policy, source profiles | Passed |
| Phase 1 — PostgreSQL foundation, auth, references | migrations 0001–0006, sessions, RLS on Supabase, throttling, users / roles / facility scope | Passed (real PostgreSQL tests) |
| Phase 1 — mixed fleet (ADR 0006) | carriers, drivers, vehicles, equipment measures | Passed |
| Phase 1 — resource directories (plan R1–R4, ADR 0018) | Company Fleet / Brokers / Carriers / Facilities / Warehouses & Cross-docks, contacts, traits, credentials, areas, statuses, crews, couplings, synthetic pack, sites map | **Passed on branch** — evidence below |
| Phase 2a — shipments (FR-01) | registry, references, multi-PU / DEL, appointment revisions, cargo lines, confirmations (ADR 0017) | Passed |
| Phase 2 — requirements and carrier responsibility (plan R5) | load requirements, carrier assignments with history, explained resource fit, S01–S12 | **Passed on branch** |
| Phase 2b — maps, tracking simulators (ADR 0009) | map, simulated providers (hidden in the UI) | Passed |
| Phase 3a — import dry run (ADR 0010) | local read-only reader, profiles, classifier, value-free report | Unit tests; the real dry run is run by the owner locally |
| Truck routing (ADR 0011), addresses (ADR 0012), rate con PDF (ADR 0013), brand (ADR 0014), trips (ADR 0015), overview (ADR 0016) | as described in the ADRs | Passed |
| Phase 3b — importer staging / review / commit | **Deferred** (ADR 0019): needs approved profiles and a reviewed selection; the synthetic packs do not depend on it | Gate recorded, not passed |
| Phase 4 — local tasks and legs (plan R6 step 2) | local tasks, legs, actual events, resource booking guard shared with trips (`0015`); legs from a warehouse take a unit reservation (`0023`) | Passed on `main`; custody fixes on `stabilize` (ADR 0025) |
| Phase 5 — receiving and inventory (plan R6 step 3) | receipts, handling units, ledger, holds, reservations, facility scope, Warehouse screen (`0016`); receipt sources (`0023`) | Reopened by the audit; fixed on `stabilize`. **Open:** unit split lineage (spec §6), receiving trip deliveries in a browser scenario |
| Phase 6 — trip load plans (plan R6 step 4) | ordered stops, quantity allocations, segment capacity, publish revisions, plan editor (`0017`); consolidation / split / requirement rules (ADR 0025) | Reopened by the audit; fixed on `stabilize`. **Open:** stacking and floor-spot geometry stay estimates |
| Phase 7 — loading, dispatch, delivery, POD (plan R6 step 5) | LOAD against reservations, manifests, delivery outcomes, returns, POD references (`0018`) and POD files (`0019`); dispatch re-checks freight rules (ADR 0025) | Reopened by the audit; fixed on `stabilize`. **Open:** HOS / appointment feasibility are not checked |
| Roles and approvals (ADR 0022) | owner / admin / dispatcher / accounting / HR / safety / warehouse / read-only; area guards; dispatcher fleet changes queued for admin approval; owner-only user admin, ownership transfer (`0020`) | **Passed** |
| Time zones (ADR 0021) | site zone from the map point (offline), facility-local appointment / pickup / delivery / receipt / local task times, header clock with a display-zone picker; admin-set first passwords | **Passed** |
| Shipment documents (ADR 0020) | rate confirmation kept from the import, BOL + cargo photo before a pickup, POD file to close, soft removal, viewer cannot open files (`0019`) | **Passed** |
| Stabilization (ADR 0025) | table protection, custody, freight rules, replay access, pickup evidence, unsaved changes (`0022`, `0023`) | Passed on `stabilize`; **not merged or deployed** |
| Phase 8–11 | finance allocations, optimizer, real tracking / HOS, import commit | **Not started.** Not to begin before `stabilize` is merged and the open gates above are reviewed |

## Resource directory plan — slices R0–R5 (2026-12-16 / 17)

**R0 (ADR 0017, merged to `main`):** stop confirmations for statuses, dirty guard, stable child IDs,
server-search pickers, admin lock, tracking idempotency, batched queries, shared command module,
importer SUM fix.

**R1 – R3 (migration `0013_directories`):**
- `site_profiles` (capabilities, rules, hours, warehouse ownership / fees / cost / speed),
  `party_profiles` (approval, Do not use, channel policy), contacts (people, methods, links with
  primary per purpose and designated POC), the feature catalog and `entity_traits`,
  `driver_credentials`, `driver_area_preferences`, `resource_status_events`, crews with
  btree_gist exclusion constraints, `vehicle_couplings`; `locations.coordinate_precision` and the
  `DEMO_POINT` status.
- API: `app/directories.py`, `app/crews.py` (see plan §15.1).
- UI: the Directories menu (Company Fleet with Trucks / Drivers tabs, Brokers, Carriers, Facilities,
  Warehouses & Cross-docks) with server filters, a Now / Demo clock switch, detail tabs (Overview,
  Equipment / Skills / Review tags, Contacts / Phones, Status & crew, Credentials & areas, Roles &
  rules, Ownership & fees, Trucks & drivers of a carrier) and a sites map. Legacy reference pages
  stay under "Settings & all records". Nominal / gross measures moved to "Reference measures (not
  cargo capacity)".

**R4 – R5 (migration `0014_scenarios`, `app/seed_scenarios.py`, `app/scenarios.py`):**
- `shipment_requirements`, `shipment_carrier_assignments`, `demo_scenario_manifests`; booking label,
  planned distance + source, piece dimensions on cargo lines.
- `GET /shipments/{id}/resource-check` explains every check (payload, cargo space with door opening
  and rotation, equipment, straps / blankets, crew, team, driver duty / availability, area,
  transit, scope, TWIC / hazmat, tracking, broker approval, POC, appointment, escort, carrier
  resources); accepting an assignment is blocked while a blocking check remains.
- UI: the "Requirements & resource fit" panel on the shipment page; booking label, planned distance
  and piece dimensions in the shipment editor.
- Seed `resource-demo-v1`: 12 company vehicles (V01–V12), 2 contracted vehicles, 10 company + 2
  contracted drivers, 8 brokers, 6 carriers, 12 facilities + 4 warehouses / cross-docks with
  authored demo points, 10 crews, 12 shipments S01–S12 with requirements and carrier assignments,
  contacts and traits; 66 fixtures in the manifest.

## Plan R6 — operational execution (2026-12-17)

Decisions: [ADR 0019](decisions/0019-operational-custody.md). API (all under `/api/v1`):

| Area | Endpoints |
|---|---|
| Local Schedule | `GET/POST /local-tasks`, `GET /local-tasks/{id}`, `POST /local-tasks/{id}/actions` (ASSIGN / DISPATCH / CANCEL), `POST /local-tasks/{id}/events` |
| Warehouse | `GET /warehouse/facilities`, `GET /warehouse/expected?facility_id=`, `POST /warehouse/receipts`, `GET /warehouse/inventory`, `GET /warehouse/units/{id}`, `POST /warehouse/units/{id}/movements`, `POST /warehouse/units/{id}/reservations`, `POST /warehouse/reservations/{id}/release` |
| Trip plans | `GET/PUT /trips/{id}/plan`, `POST /trips/{id}/plan/publish`, `GET /trips/{id}/plan/revisions/{n}` |
| Execution | `GET /trips/{id}/execution`, `POST /trips/{id}/execution/events`, `GET/POST /shipments/{id}/pods` |

Screens: Local Schedule, Warehouse (expected inbound, receiving, stock, unit history, holds,
reservations), and on each trip a Load plan editor and a Loading and delivery panel.

Master-spec acceptance covered by tests (`backend/tests/integration/`):

| Requirement | Evidence |
|---|---|
| FR-02: overlapping tasks of one driver refused; a cancelled task stays; partial pickup leaves the rest; a pickup creates no inventory | `test_local_dispatch.py`, `test_schedule_concurrency.py` (local vs trip race: one 201, one 409) |
| FR-03: 8 of 10 received → 8 available, 2 pending (here 4 of 6); reserve, release; two concurrent reservations never exceed stock; damage hold not usable | `test_warehouse.py`, `test_two_concurrent_reservations_never_exceed_stock` |
| FR-04: three shipments in one truck; a delivery frees capacity for the next pickup; one unit never on two trips; cancelling a draft restores stock; publish blocked over capacity | `test_trip_plans.py` |
| FR-05 / FR-07: dispatch needs first-stop freight on board; immutable manifest; delivered / short / damaged / refused; refused stays on board until returned (on hold); complete only when nothing is on board; POD separate from delivery | `test_execution.py` |
| Golden E2E | `frontend/e2e/operations.spec.ts` in Microsoft Edge: local pickup → keyboard receipt → plan publish → load → dispatch → deliver → POD, and a 390 px Warehouse view |

## Shipment documents (2026-12-17)

Decision: [ADR 0020](decisions/0020-shipment-documents.md). API: `GET/POST /shipments/{id}/documents`,
`GET /shipments/{id}/documents/{doc}/file`, `POST /shipments/{id}/documents/{doc}/remove`.
UI: a Documents panel on every shipment (checklist per stop, upload, open, remove with a reason);
the rate-confirmation import stores the PDF; the trip's delivery panel uploads the POD file.

| Requirement | Evidence | Result |
|---|---|---|
| Type from the file's bytes; RATE_CON only PDF, CARGO_PHOTO only image; 4 MB limit; stop rules; viewer cannot open files; soft removal with a reason | `test_documents.py::test_types_stops_privacy_and_removal` | Passed |
| PICKED_UP needs BOL + cargo photo; trip PICKUP event needs them at that site; CLOSED needs a POD file per delivery; papers in use cannot be removed | `test_documents.py::test_pickup_needs_bol_and_photo_and_closing_needs_pod`, `test_execution.py`, `test_reference_access.py` | Passed |
| POD file uploaded from the trip, visible in the shipment checklist | `frontend/e2e/operations.spec.ts` | Passed |

Checks (Vercel Sandbox, Ubuntu, Python 3.14, PostgreSQL 18): ruff and mypy clean; `alembic upgrade
head`, `check`, downgrade to `0018_execution` and back; **127 backend tests passed**; frontend
lint, typecheck, **46 vitest tests**, build; Edge E2E: operations and navigation passed.

## Menu under the logo (2026-12-18)

Decision: [ADR 0024](decisions/0024-menu-under-the-logo.md). No side column: the logo opens
the menu; it can be pinned as a bar under the header (per browser). Frontend only, no migration.

Checks on branch `topnav`: frontend lint, typecheck, **58 vitest tests**, build; Edge E2E
**3 passed** (pages opened through the logo menu); screenshots at 1440, 1100 and 390 px,
light and dark, open, pinned and phone — no horizontal overflow.

## Account menu and user profile (2026-12-18)

Decision: [ADR 0023](decisions/0023-account-menu-and-profile.md). Migration `0021_user_profile`
(optional `full_name`, `email` on users).

| Requirement | Evidence | Result |
|---|---|---|
| Own name and email saved and normalized; bad email refused; blank clears; CSRF required; owner sets another user's profile and at creation | `test_roles.py::test_profile_name_and_email` | Passed |
| Avatar menu with name, email, roles, Profile and password, Sign out; Escape closes; icon theme buttons | `frontend/tests/account.test.tsx` | Passed |

Checks on branch `topbar`: ruff, ruff format, mypy clean; migrations up / check / down to
`0020_roles` / up; **134 backend tests passed**; frontend lint, typecheck, **57 vitest tests**,
build; Edge E2E **3 passed** (sign-in now confirmed through the account menu); screenshots at
1440, 1280, 820 and 390 px in light and dark, no horizontal overflow.

## Roles and approvals (2026-12-18)

Decision: [ADR 0022](decisions/0022-roles-and-approvals.md). Migration `0020_roles`
(roles constraint, one owner per organization, `change_requests`).

| Requirement | Evidence | Result |
|---|---|---|
| Dispatcher driver change is queued (202), deduplicated, notes save at once; admin approves by replaying the exact call; tampered or repeated approval refused; rejection with a note; dispatcher cannot approve | `test_roles.py::test_dispatcher_asks_admin_approves_or_rejects`, `test_directories.py::test_rt19…` (credential via approval) | Passed |
| Owner alone adds users and gives roles; OWNER not grantable; admins reset passwords and switch accounts off, not for the owner; HR edits drivers directly but sees no freight; accounting reads freight but cannot write; ownership transfer | `test_roles.py::test_owner_admin_and_area_roles` | Passed |
| Two racing role changes leave the owner in charge; two admins booking one driver: one wins | `test_admin_concurrency.py` | Passed |
| UI: hint on the driver form, approval notice instead of an error, Approvals badge, field-by-field “now → requested”, Approve applies the change | Edge walk-through on the seeded sandbox | Passed |

Also on this branch: the main menu collapses to a rail of icons (remembered per browser) and is a
drawer on phones, with theme, password and sign-out inside it; US time zones show 12-hour
AM / PM times.

Checks on branch `roles`: ruff, ruff format, mypy clean; migrations up / check / down to
`0019_documents` / up; **133 backend tests passed**; frontend lint, typecheck, **54 vitest
tests**, build; Edge E2E **3 passed** (navigation, operations, reference workspace incl. phone
width — the header clock now wraps on phones).

## Time zones and user passwords (2026-12-17)

Decision: [ADR 0021](decisions/0021-time-zones.md). No schema change.

| Requirement | Evidence | Result |
|---|---|---|
| Zone from the map point, also in split states (El Paso → Mountain, Panama City → Central); entered zone only without a point; one-zone state as the last fallback | `tests/unit/test_timezones.py` | Passed |
| A mapped site's zone overrides a typed appointment zone; UTC instant follows the facility zone; the list carries the first appointment's zone | `test_site_time_zone_follows_the_map` | Passed |
| Wall-clock ⇄ instant in any zone, clock changes (skipped and repeated hour), short zone names | `frontend/tests/timeZone.test.ts` | Passed |
| Header clock in the device zone, switching to another zone; list times in the facility's zone ("07:00 EST" for Detroit) | Edge check against the seeded sandbox | Passed |
| Admin types or generates a first / reset password (≥ 12 characters), user must change it at first sign-in; no email | `test_admin_creates_scoped_user_who_must_change_password`, `test_admin_guards_against_lockout_and_revokes_deactivated_sessions`, `permissions.test.ts` | Passed |

Checks on branch `timezones`: ruff, ruff format and mypy clean; migrations up / check / down / up;
**131 backend tests passed**; frontend lint, typecheck, **51 vitest tests**, build; Edge E2E 2 passed.

### Checks before the R6 merge (Vercel Sandbox, Ubuntu, Python 3.14, PostgreSQL 18, 2026-12-17)

| Check | Command | Result |
|---|---|---|
| Ruff / mypy | `ruff check .`, `ruff format --check .`, `mypy app` | **Passed** |
| Migrations | `alembic upgrade head`, `alembic check`, downgrade to `0015_local_dispatch` and back | **Passed**, `0018_execution (head)` |
| Backend tests | `python -m pytest` with `TMS_TEST_DATABASE_URL` | **125 passed** |
| Frontend | `npm run lint`, `npm run typecheck`, `npx vitest run`, `npm run build` | **Passed**: 45 tests in 16 files |
| Browser E2E | `npx playwright test e2e/operations.spec.ts e2e/navigation.spec.ts` (channel `msedge`, Linux Edge) against a seeded database | **2 passed** |

### Acceptance evidence R-T01 … R-T42

All backend tests below ran on real PostgreSQL in the run above.

| ID | Evidence | Result |
|---|---|---|
| R-T01 | `test_rt01_approval_is_admin_and_contacts_are_scoped`, `test_other_organization_ids_are_not_accessible`, `test_rt19_credentials_and_rt21_area` | Passed |
| R-T02 · R-T03 · R-T04 | `test_rt02_rt03_rt04_one_identity_many_roles_and_independent_site_fields` | Passed |
| R-T05 · R-T06 · R-T07 · R-T09 · R-T10 · R-T11 · R-T12 · R-T13 | `test_rt05_to_rt13_crews_statuses_and_archive` | Passed |
| R-T08 | `test_rt08_one_driver_cannot_be_booked_on_two_trucks_at_once` (two real connections: 201 / 409) | Passed |
| R-T14 | `test_scenarios_r_t14_r_t21_to_r_t42` (V04 payload stays null; fit UNKNOWN) | Passed |
| R-T15 | `test_rt15_tractor_trailer_coupling`, scenario test (cargo space from TRAILER) | Passed |
| R-T16 · R-T17 · R-T20 | `test_rt16_rt17_typed_traits_and_rt20_poc` | Passed |
| R-T18 | `test_rt01_…` (primary phone deactivated, backup promoted, old method kept as history) | Passed |
| R-T19 | `test_rt19_credentials_and_rt21_area` (Dispatcher redaction, Read-only empty, no document numbers) | Passed for detail / list; there is no export endpoint yet |
| R-T21 | `test_rt19_credentials_and_rt21_area`, scenario S11 (`Driver avoids Laredo, TX`; Dallas allowed; transit UNKNOWN) | Passed |
| R-T22 | scenario S02 (`TRACKING` UNSATISFIED, simulator only) | Passed |
| R-T23 | scenario S04 (one shipment, disjoint lines, no doubled totals) | Passed |
| R-T24 | `test_saving_keeps_child_ids_and_status_needs_real_confirmations` | Passed |
| R-T25 | `frontend/e2e/navigation.spec.ts` in Edge: a cancelled browser Back keeps the unsaved shipment and the forward history, an accepted Back / Forward moves, reload asks first; in-app links and the load plan editor use the same guard | Passed |
| R-T26 | scenario S08 (`CARRIER_RESOURCES` UNKNOWN, nulls kept) | Passed |
| R-T27 | scenario test (`RESOURCE_NOT_OF_CARRIER` 422) | Passed |
| R-T28 | scenario S09 (no receipt / inventory / fees created) | Passed |
| R-T29 | scenario test (16 sites, `DEMO_POINT`, precision kept) + sites-map screenshot | Passed |
| R-T30 | `test_facility_needs_full_address_and_coordinates_come_only_from_geocoding` (NOT_FOUND is not mappable; demo points are a separate status) | Passed |
| R-T31 | same test: the API refuses client coordinates; Mapbox results are never stored, no paid mode | Passed |
| R-T32 | `test_rt32_pickers_find_the_101st_record_and_keep_an_inactive_selection` | Passed |
| R-T33 | `test_rt33_seed_is_repeatable_preserves_edits_and_reports_divergence` + CLI run above | Passed |
| R-T34 | `test_rt34_seed_dry_run_writes_nothing_and_hosted_apply_is_refused` + CLI dry run | Passed |
| R-T35 | `test_trip_sum_over_a_blank_row_does_not_crash` | Passed |
| R-T36 | `test_two_admins_cannot_demote_each_other_at_once` | Passed |
| R-T37 | `test_simulated_tracking_follows_the_route_and_respects_roles` (`expected_progress`, frozen route) | Passed |
| R-T38 | `test_rt05_to_rt13_…` (archiving an assigned resource → 409 `RESOURCE_ASSIGNED`), contact history in `test_rt01_…` | Passed |
| R-T39 | `test_fresh_migration_constraints_and_metadata` + the migration commands above | Passed |
| R-T40 | screenshots at 1360 px and 390 px; rows focusable and open with Enter; Edge E2E: receiving completed with the keyboard only, Warehouse at 390 px | Passed in Edge on Linux; a run on the owner's Windows Edge is still useful |
| R-T41 | scenario test (demo clock vs wall clock: V06 is a team at `demo_as_of`, unassigned "now") | Passed |
| R-T42 | scenario S12 (geometry, unknown weight, broker not approved as separate issues; draft saved) | Passed |

### Phase 1 gates reviewed

- Resources, RBAC on the new endpoints, organization scope and migration integrity: covered above.
- Facility scope now applies to warehouse receipts, units and stock (Phase 5).
- Historical import stays at the dry run (Phase 3a); the synthetic packs do not depend on it. This
  is a deferred gate, not a completed Phase 3.

### Not implemented / known limits (current)

- Phase 3b import staging and commit: **deferred gate**, not a completed phase. Finance
  allocations, optimizer, real tracking / HOS: not started.
- Handling units are homogeneous lots; a split with parent–child lineage (spec §6) is not built.
- Floor spots are a nominal 48 × 40 in two-wide estimate; actual loading decides.
- Dispatch checks do not include travel time, HOS or appointment feasibility.
- Broker approval that is merely unknown, cargo-space layout and appointment checks are shown
  in the resource fit but do not block dispatch; explicit requirements and known exclusions do.
- Receipts created before `0023` were classified from their notes (returns) and links (legs).
- The synthetic pack creates no tasks, receipts or plans.

## Resume point

1. Review `stabilize`; apply `0022` and `0023` to Supabase; merge; check `/health/ready`.
2. Hosted demo data (owner decision): `python scripts/seed_hosted.py` adds the new synthetic
   agreements and equipment to records that are missing them; edited records stay as they are.
3. Local: `python scripts/update_local.py` after each pull (migrates to head, explicit seeds,
   verify). `--install` also installs the pinned packages.
4. Next: review the open gates in the milestone table, then decide on Phase 8.

## History

Earlier slice reports (2026-12-15 / 16) are summarized in the milestone table; details live in the
ADRs and the Git history. Highlights: the first PostgreSQL gate passed on a local PostgreSQL 17.12
(Windows) with 36 backend tests; the hosted stand went live on Vercel + Supabase (ADR 0007); the
review-fix slice finished with 102 backend and 32 frontend tests before merge.
