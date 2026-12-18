# ADR 0015 — Trips, confirmed and planned partials, driver change, TONU, charges

> **Amended by [ADR 0025](0025-stabilization-custody-dispatch-replay.md)** (2026-12-18): a trip without a load plan is no longer dispatched without checks; consolidation permission, known weights and payload and the shipments' hard requirements are checked at dispatch.

Status: ACCEPTED, 2026-12-16. Owner decisions (answers given the same day).

## Decision

1. A **trip** is one truck run (`trips`, number `TR-000001`). Each rate con is a separate
   shipment with its own references and rate; several shipments travel on one trip
   (`trip_shipments`). A shipment can be on only one trip at a time.
2. **Commitment**: `CONFIRMED` (it goes) or `TENTATIVE` (a planned partial that may not go).
   TENTATIVE reserves space, and utilisation is shown as two numbers, "confirmed" and "with
   planned", against the truck's floor spots / payload. Unknown quantities are not guessed:
   the known part is counted and the rest is flagged.
3. Trip statuses: PLANNED → DISPATCHED → IN_PROGRESS → COMPLETED (and CANCELLED;
   DISPATCHED can return to PLANNED). Dispatch needs a driver and a truck. Assigning to a
   trip creates no actual events (pickup / delivery).
4. **Driver / truck replacement** after dispatch goes only through `driver-changes` with a
   reason (BREAKDOWN — recovery, LOAD_SOLD, HOS, DRIVER_UNAVAILABLE, OTHER), hand-over place,
   time and notes; the history is kept. In PLANNED it is a plain assignment.
5. **Charges** (`shipment_charges`): LINEHAUL, ACCESSORIAL, TONU; USD; source MANUAL or
   RATECON (a rate con import records linehaul + accessorials or an all-in total).
6. **TONU**: the broker cancels after dispatch → the shipment (BOOKED / ACTIVE) becomes
   CANCELLED and TONU is recorded as revenue; TONU is never deleted. A cancelled shipment does
   not count towards trip utilisation.
7. New shipments are numbered `ML-000001` (previously `CB-`; old numbers are not changed).
8. UI: "New shipment" starts with importing one or more rate cons (several → one trip, each
   Confirmed or Planned); a stop picks or creates a facility with a full address (name,
   street, suite / dock, city, state, ZIP; time zone by state); the shipment page has a
   Dispatch panel; a new Trips section.

## Open

- Carrier payables, time-based detention and HOS calculation come later.
- Recovery as a separate trip segment with a transload is not planned now (the simpler
  "replacement with a reason and history" model was chosen).
