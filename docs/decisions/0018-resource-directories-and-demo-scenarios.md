# ADR 0018 — Resource directories, crews and the synthetic scenario pack

Date: **2026-12-16** (implemented 2026-12-16 / 17 on branch `resources-r1`).
Status: **CONFIRMED product scope; ACCEPTED prototype schema and workflow**.

This ADR was drafted as number 0011 in a local working copy; 0011 was already taken by the
truck-routing ADR, so it was renumbered to 0018. The full contract is the
[resource directory development plan](../RESOURCE_DIRECTORY_DEVELOPMENT_PLAN.md).

## Context

The owner asked for a detailed plan to extend the TMS and to fill the database with
synthetic variations of drivers, vehicles, loads, parties and sites, and then for its
implementation.

## Confirmed by the owner

- Company Trucks and Company Drivers are tabs of one section. Carriers, Brokers, Facilities
  (shipper / receiver sites) and Warehouses & Cross-docks are separate directories.
  Warehouses have own / external ownership, paid / free fees and service notes.
- A driver may have no vehicle; a vehicle may have two true-team drivers. The current
  assignment is visible from both sides; vehicle and driver statuses are independent.
- Capacity uses cargo-space dimensions and payload, not the vehicle's own weight or its
  nominal / exterior length. The requested equipment checklist and counts are in plan §5;
  driver traits, documents and preferences in §6.
- Broker / site / warehouse tags and contacts; several driver phones with primary / backup.
- About ten variations of resources and loads: ordinary, direct, partial, multi-PU,
  multi-DEL, own fleet and external carrier, warehouses / cross-docks, a map for the demo.
- Fictional names, addresses and fixtures are allowed. Excel may suggest process ideas; that
  is not a blanket permission for a raw import or for passing on contacts or credentials.
- **POC only** means *point of contact only*. **No border areas** means the driver avoids
  specific near-border cities such as El Paso and Laredo; it is not a ban on all of Texas.

## Engineering decisions (prototype)

1. One PostgreSQL database with separate UI directories; party and location identity is
   kept when a record has several roles. "Separate directories" are not separate databases.
2. **One `site_profiles` table** per FACILITY location instead of separate facility and
   warehouse profiles: `capabilities` (SHIPPER / RECEIVER / WAREHOUSE / CROSS_DOCK) are
   independent, so a site keeps one identity. A profile creates no stock, receipt or storage
   capacity.
3. **`party_profiles`**: approval, Do not use (Admin only, with a reason), one channel set and
   a `channel_policy` (ANY / PREFERRED / ONLY), so "Email only" and "Calls only" cannot both
   be on by construction.
4. **Contacts**: `contact_people` + `contact_methods` + `contact_links` (exactly one owner:
   party, location or driver). Primary per purpose is a unique index; a designated POC is a
   flag on the link. The Read-only role does not see contact values.
5. **Traits**: one catalog `feature_definitions` (read-only through the API, created by the
   migration) and one `entity_traits` table with typed nullable foreign keys. Database checks:
   a count only with Yes, No ⇒ 0, Unknown ⇒ null. Typed alternatives (body sides, tracking
   reliability, operating scope) are CHOICE traits, not flat booleans.
6. **Credentials**: HAZMAT / TWIC for Dispatcher and Admin; WORK_AUTHORIZATION for Admin only
   (server-side redaction); notes containing 6+ digits are rejected. Area preferences are an
   exact city + state or a whole state.
7. **Statuses** are append-only `resource_status_events` per axis (SERVICE / MOVEMENT for
   vehicles, DUTY / AVAILABILITY for drivers); corrections link `corrects_event_id`.
8. **Crews**: `crew_assignments` + `crew_assignment_members` with a `tstzrange` and btree_gist
   exclusion constraints (a vehicle and a driver never overlap in PLANNED / ACTIVE / ENDED);
   PostgreSQL 23P01 → 409 `CREW_CONFLICT`. Reassign closes the old interval atomically.
   Tractor + trailer is `vehicle_couplings`; cargo space comes from the trailer only.
9. **Shipment scenarios**: `shipment_requirements`, `shipment_carrier_assignments` (revision
   history, REPLACED instead of deleting) and an explained `resource-check`
   (SATISFIED / UNSATISFIED / UNKNOWN; UNKNOWN never passes as OK). Acceptance is blocked while
   blocking checks remain. "Tracking required" is always UNSATISFIED: only a simulator exists.
10. **Seed `resource-demo-v1`**: the explicit CLI `python -m app.seed_scenarios`, dry run by
    default (a rolled-back transaction), `--apply` locally, `--emit-sql` for the hosted
    database; stable uuid5 IDs, `ON CONFLICT DO NOTHING`; `--verify` reports missing and
    edited fixtures. The demo clock (`demo_scenario_manifests.demo_as_of`) is only for viewing
    statuses; sessions and writes use real UTC.
11. **Map**: authored demo points have `geocode_status = DEMO_POINT`,
    `coordinate_precision = APPROXIMATE_CITY_POINT` and the label "approximate demo point";
    temporary Mapbox geocoding results are never stored. Paid provider modes are not enabled.
12. Existing nominal / gross fields are kept but moved out of the main cargo-fit UI
    ("Reference measures (not cargo capacity)"). No destructive schema clean-up.
13. **R6** (custody, receipts, inventory, execution) is not implemented; it goes through the
    master-spec operational gates.

## Consequences

This ADR refines ADRs 0006 / 0008 / 0009 / 0010 with the owner's new request; historical
facts are not rewritten as completed work. The master spec keeps its custody, capacity,
financial and permission invariants. Schema / UI details from the plan are prototype
decisions, not business rules approved by the owner. Actual results and acceptance evidence
(R-T01 … R-T42) are in the implementation status. No real integrations, messages or
automatic imports were added.
