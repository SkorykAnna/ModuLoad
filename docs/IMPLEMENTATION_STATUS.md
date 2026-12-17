# ModuLoad implementation status

Updated: **2026-12-17**. This page records what is actually built and verified. The
[master spec](TMS_MASTER_SPEC.md) describes the target; the
[resource directory plan](RESOURCE_DIRECTORY_DEVELOPMENT_PLAN.md) is the current work package.

## Where the code is

| Place | State (2026-12-17) |
|---|---|
| `main` (GitHub) → https://moduload.vercel.app | R0–R5 merged (`679756f`), production deployment READY, `/api/v1/health/ready` = 200 |
| hosted database (Supabase) | revision **`0014_scenarios`**: migrations 0013 / 0014 applied before the merge, `btree_gist` in schema `extensions`, RLS on every public table (31 feature definitions) |
| hosted demo data | `resource-demo-v1` not loaded yet: the owner runs `.local\seed_hosted.cmd` (asks for the Supabase connection string, never stores it) |
| the owner's Windows copy | on `main`, database at `0014_scenarios`, `resource-demo-v1` loaded and verified (2026-12-17); `.local/update_local.py` repeats the update, log in `.local/update_local.log` |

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
| Phase 3b–11, plan R6 | **Not started**: staging / review / commit, local tasks, receipts / inventory, trip stops / allocations, execution, finance | — |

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

### Checks on the latest branch head (Vercel Sandbox, Ubuntu, Python 3.14, PostgreSQL 18, 2026-12-17)

| Check | Command | Result |
|---|---|---|
| Ruff | `ruff check .`, `ruff format --check .` | **Passed** (83 files) |
| mypy | `mypy app` | **Passed** (49 files) |
| Migrations | `alembic upgrade head`, `alembic check`, `alembic downgrade 0012_confirmations`, `alembic upgrade head`, `alembic current` | **Passed**, `0014_scenarios (head)` |
| Backend tests | `python -m pytest` with `TMS_TEST_DATABASE_URL` | **113 passed** |
| Seed | `seed_demo_clean`; `seed_scenarios` (dry run); `--apply` twice; `--verify` | **Passed**: second apply created 0 rows; verify: 66 fixtures, 0 missing, 0 edited |
| Frontend | `npm run lint`, `npm run typecheck`, `npx vitest run`, `npm run build` | **Passed**: 0 lint findings, typecheck clean, **42 tests** in 13 files, build OK |
| Browser screenshots | Playwright against the seeded database: fleet trucks / drivers, truck crew and equipment, driver credentials and areas, brokers, broker profile, carriers, facilities map, warehouse profile, shipment fit (1360 px, Admin) and driver phones (390 px, Read-only) | **Passed**: 12 pages, no error banners or page errors; reviewed |
| Browser E2E (`npm run test:e2e`, Edge) | needs a local Windows Edge | **Not run** |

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
| R-T25 | `frontend/tests/navigation.test.ts`: in-app links, browser Back / Forward and typed URLs all ask the open editor; a refused Back / Forward is undone with `history.go()` so the history list stays intact. Checked in Chromium (2026-12-17): refused Back keeps `#/shipments?id=…`, allowed Back moves, refused Forward stays. Reload / tab close use `beforeunload` | Passed |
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
| R-T40 | screenshots at 1360 px and 390 px; table rows are focusable and open with Enter | Partly: keyboard path not automated, Edge E2E not run |
| R-T41 | scenario test (demo clock vs wall clock: V06 is a team at `demo_as_of`, unassigned "now") | Passed |
| R-T42 | scenario S12 (geometry, unknown weight, broker not approved as separate issues; draft saved) | Passed |

### Phase 1 gates reviewed

- Resources, RBAC on the new endpoints, organization scope and migration integrity: covered above.
- Facility scope is enforced for users but there are still no facility-bound warehouse records
  (they arrive with Phase 5).
- Historical import stays at the dry run (Phase 3a); the synthetic packs do not depend on it. This
  is a deferred gate, not a completed Phase 3.

### Not implemented (plan R6 and later phases)

Local tasks, transport legs, receipts / handling units / inventory ledger, trip stops and
allocations with segment capacity, loading / manifests / POD execution, finance allocations,
optimizer, real tracking / HOS. Warehouses and cross-docks are directory records with plans only.

## Resume point

1. Local Windows copy: done on 2026-12-17 (`0014_scenarios`, `resource-demo-v1` verified: 66 fixtures,
   none missing or edited). To repeat, run `.local/update_local.py` from PyCharm.
2. Hosted demo data: run `.local\seed_hosted.cmd` once (Supabase is at `0014_scenarios`, demo pack not loaded).
3. R-T40: automate the keyboard path and run the browser check in Edge.
4. Next development slice: plan R6 step 1–2 (importer staging decision, local tasks).

## History

Earlier slice reports (2026-12-15 / 16) are summarized in the milestone table; details live in the
ADRs and the Git history. Highlights: the first PostgreSQL gate passed on a local PostgreSQL 17.12
(Windows) with 36 backend tests; the hosted stand went live on Vercel + Supabase (ADR 0007); the
review-fix slice finished with 102 backend and 32 frontend tests before merge.
