# ADR 0002 — Entity and identity boundaries

Date: 2026-12-15. Status: **CONFIRMED invariants (spec §0.2); PROPOSED schema (spec §6)**.

A commercial shipment has references, parties and commercial terms; its stops describe
obligations. Cargo lines / handling units describe physical freight; a transportation leg
describes movement. A local task may exist without a shipment (maintenance), and a
warehouse receipt records the actual receiving. Inventory is a projection of the movement
ledger. An outbound trip has its own stops and allocations of specific handling units /
quantities. Trip, trailer and shipment are not interchangeable. A direct delivery creates
no receipt.

UUIDs are the internal technical identity. A source reference is stored as a string with
its raw value, issuer / account scope and provenance; a six-digit token does not prove
global uniqueness. O06 remains OPEN. There is no automatic merge. Repeated pickup rows do
not mean separate shipments and do not allow summing rate or weight.

The first baseline creates only organizations; the operational schema is not frozen.
Future links check organization scope with composite constraints and server-side
authorization. Unknown measures and permissions stay null / UNKNOWN; expected, received,
loaded and delivered are independent events.

This is an architectural contract, not evidence that shipment or custody workflows exist.
