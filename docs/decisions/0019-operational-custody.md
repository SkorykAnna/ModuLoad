# ADR 0019 — Local execution and custody milestones

Date: 2026-12-17. Status: accepted prototype implementation decisions.

The owner requested completion of the remaining resource-directory plan. R6 proceeds
with synthetic records. Phase 3 historical import remains explicitly deferred: profile
approval and selected historical rows are still required; no raw workbook is imported.
This reviews the dependency gate without claiming Phase 3 complete.

Implementation order: local tasks and independent transport legs; physical receiving and
inventory; ordered trip allocations and capacity; loading, manifests and delivery. Each
step requires PostgreSQL, API and UI evidence before its completion is recorded.

Local tasks have explicit planned intervals, optional resources and independent actual
events. Maintenance needs no shipment. A cargo leg references an existing cargo line and
records its own expected quantity; partial pickups remain incomplete. Event times must
have an offset and cannot be in the future. Failed pickups require a reason and remain
in history. An event never implicitly creates a warehouse receipt or delivery confirmation.

Assignment commands serialize per organization. Legacy trips have no scheduling interval;
an open assigned trip conservatively blocks that resource for local work until released.
The same check runs when a trip acquires a resource. This is a conservative prototype
default, not a claim that travel or HOS feasibility is known.

All writes require Admin or Dispatcher, optimistic versions and idempotency keys. Read-only
users can inspect. Organization boundaries apply to every relation; facility scope applies
to warehouse custody. No migrations, seeds or actual events run on application startup.
Existing shipment and trip features remain available. New tables use additive migrations.

Browser history stores positions and restores a rejected traversal without unmounting the
editor or deleting forward entries. Reload retains the browser's beforeunload confirmation.

Completion and remaining limitations are recorded in IMPLEMENTATION_STATUS.md, not inferred
from this design decision.
