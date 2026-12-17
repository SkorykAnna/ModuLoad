# ADR 0017 — Review fixes: stop confirmations and save integrity

Status: accepted for the prototype (2026-12-16), following the owner's review list.
This is slice **R0** of the resource-directory plan.

## Decision

1. **Statuses only with confirmed facts.** A new table `stop_confirmations` (PICKED_UP for
   pickup stops, DELIVERED for delivery stops; local time + time zone, POD reference, notes,
   who entered it). A correction adds a new row and deactivates the previous one, so the
   history is kept.
   - BOOKED → ACTIVE: at least one confirmed pickup;
   - ACTIVE → DELIVERED: every delivery stop confirmed (each only after the pickup of its
     cargo);
   - DELIVERED → CLOSED: a POD reference on every delivery.
   A plan, an appointment or simulated tracking is not a confirmation. Times cannot be in the
   future (15-minute tolerance).
2. **Shipment form**: unsaved changes block a status change and warn on navigation or
   reload; a refresh from a panel does not wipe typed values. The CLOSED action is visible
   after DELIVERED.
3. **Stable IDs**: references, stops and cargo lines are updated by ID; only removed rows are
   deleted. A foreign ID → 422.
4. **Party / location pickers** search on the server without the 100-record limit; the
   current value (also an inactive one) is loaded by ID.
5. **Admin rights**: role / active changes are serialized with an advisory lock per
   organization; under the lock the actor is re-checked as an active admin. Tested on two
   real PostgreSQL connections.
6. **Tracking simulator**: `advance` takes `expected_progress` (a retry does not advance a
   second time); the session route is frozen at start (`tracking_sessions.route`).
7. **Performance and duplication**: the shipment list and detail read related rows in
   batches; command idempotency lives in the shared `app/commands.py`.
8. **Importer**: a SUM range with blank rows no longer crashes; it is reported as
   `range_includes_blank_rows`.

Migration `0012_confirmations` (additive).
