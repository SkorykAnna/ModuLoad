# ADR 0019 — Local execution, warehouse custody, trip plans and delivery

> **Amended by [ADR 0022](0022-roles-and-approvals.md) and [ADR 0025](0025-stabilization-custody-dispatch-replay.md)** (2026-12-18): writes follow the role matrix of ADR 0022 (not only Admin / Dispatcher); receipts record their source and a direct receipt counts against the freight still at the shipper; legs leave warehouses through unit reservations; publish and dispatch share one set of freight rules; POD files are stored (ADR 0020).

Date: 2026-12-17. Status: accepted prototype implementation decisions (plan R6).

## Scope and the Phase 3 gate

R6 proceeds with synthetic records. Phase 3 historical import stays deferred: profile approval
and a reviewed selection of historical rows are still required, and no raw workbook is imported.
This records the gate without calling Phase 3 complete.

Order of implementation, each with PostgreSQL, API and UI evidence: local tasks and transport
legs (migration `0015`); receiving and inventory (`0016`); trip stops, allocations and capacity
(`0017`); loading, dispatch, delivery and POD (`0018`).

## Local tasks (Phase 4)

Local tasks have explicit planned intervals, optional resources and independent actual events.
Maintenance needs no shipment. A leg references an existing cargo line and records its own
expected quantity; a partial pickup leaves the rest pending. Event times carry an offset and are
never in the future. A failed pickup needs a reason and stays in history. An event never creates
a warehouse receipt or a delivery by itself.

Assignment commands serialize per organization (an advisory lock). Legacy trips have no
scheduling interval, so an open assigned trip conservatively blocks its driver and vehicle for
local work until released. This is a conservative default, not a travel or HOS feasibility claim.

## Receiving and inventory (Phase 5)

- Only an active warehouse or cross-dock within the user's facility scope receives freight.
- A receipt against a local leg cannot exceed what was actually picked up on that leg; a direct
  receipt cannot exceed the cargo line quantity.
- Each receipt creates one handling unit (a homogeneous lot). Quantities are projections of an
  append-only ledger (`RECEIVE`, `ADJUST_IN/OUT`, `HOLD`, `RELEASE_HOLD`, `MOVE`, `LOAD`).
  A correction is a new movement with a reason; no movement is edited.
- Damaged quantity goes on hold at receipt. Held and reserved stock is never available.
- Reservations lock the unit row, so concurrent requests cannot exceed stock.

## Trip load plans (Phase 6)

- A plan is an ordered list of stops and quantity-level allocations. Warehouse freight comes
  from a handling unit through a reservation; en-route freight is picked up at the shipment's
  own pickup site. Cargo already committed elsewhere (other trips, local legs, direct receipts)
  cannot be allocated again.
- Capacity is checked per segment between consecutive stops, by weight against the payload of
  the cargo unit (the coupled trailer for a tractor). Floor spots assume 48 × 40 in pallets two
  wide and are shown as an estimate; unknown spots are a note, unknown weight or payload blocks.
- Save keeps an incomplete draft. Publish requires no blockers and stores an immutable revision.
  A draft plan blocks dispatch. A dispatched trip is never re-planned; cancelling a trip
  releases its reservations.

## Execution (Phase 7)

- Loading a warehouse unit is an inventory `LOAD` against its reservation; custody moves to the
  trip. En-route freight is confirmed as a pickup per allocation.
- Dispatch requires the first stop's freight on board and stores a manifest snapshot; later
  events never rewrite it.
- Delivery records delivered, short, damaged and refused quantities. Refused freight stays on
  board until it is delivered or returned into a warehouse, where it arrives on hold.
- A trip completes only with nothing on board; unloaded reservations are then released.
- Delivery and proof of delivery are separate facts. A POD is recorded as a document reference
  (no file storage in this prototype). Nothing is recorded from simulated GPS or crew status,
  and no shipment becomes delivered by itself.

## Common rules

All writes require Admin or Dispatcher; Read-only users can inspect. Commands are idempotent or
versioned. Organization boundaries apply to every relation; facility scope applies to warehouse
custody. No migration, seed or event runs on application startup. Existing shipment and trip
features remain available; all migrations are additive.

Browser history stores positions and restores a rejected traversal without unmounting the
editor or deleting forward entries. Reload keeps the browser's `beforeunload` confirmation.

Completion and remaining limits are recorded in IMPLEMENTATION_STATUS.md.
