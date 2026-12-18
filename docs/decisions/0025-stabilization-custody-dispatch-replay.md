# ADR 0025 — Stabilization: table protection, custody, one set of freight rules, replay access, pickup evidence, unsaved changes

Date: 2026-12-18. Status: accepted prototype implementation decision.
Amends: ADR 0007 (table protection), ADR 0015 (dispatch of trips without a plan), ADR 0019
(custody and plan rules), ADR 0020 (pickup evidence). Those ADRs keep their history; where they
differ, this record applies.

## Context

An audit after R6 reproduced defects outside the test coverage of the time (134 backend and 58
frontend tests passed):

1. Migrations 0009 and 0011–0014 created 17 tables without row level security, including
   `contact_methods` and `driver_credentials`, on a fresh or local database.
2. The same 6 pallets could be received twice (picked on a leg, received directly without the
   leg, then again on the leg): two handling units with 12 in stock.
3. Two FTL shipments with `consolidation_permission = false` were published on one shared
   segment; a weight raised to 200 000 lb after publish (payload 12 000 lb) was flagged by the
   plan but dispatch still passed. Trips without a plan bypassed every cargo rule.
4. An idempotent replay returned a stored warehouse unit (201) to a user who had lost access to
   its facility and got 404 from the normal read.
5. With a trip pickup recorded, the only BOL could still be removed (200).
6. Unsaved-changes protection existed in a few editors only, each with its own listener.

## Decisions

### 1. Table protection (migration `0022_protect_all_tables`)

Every table and partitioned table of the migration's schema gets RLS (no policies) and, where
the Supabase `anon` / `authenticated` roles exist, all their privileges on tables and sequences
are revoked. The migration reads the catalog, so it also covers tables that later migrations
forgot; it is idempotent. The table owner (the backend role, locally and hosted) is unaffected
by RLS without policies. A PostgreSQL test checks the catalog on a fresh chain and on an upgrade
from 0021, and that a non-owner role sees no rows. Future migrations keep adding RLS per ADR
0007; the test fails if one does not.

### 2. Custody of a physical quantity (migration `0023_custody_sources`, `app/custody.py`)

- A cargo line of Q units leaves the shipper by exactly one of three routes, all counted against
  the same Q: a local leg from the shipper's site (expected while open, picked once failed or
  completed), a trip allocation picked up en route (planned while open, picked once closed), or a
  DIRECT warehouse receipt (freight that reached the dock outside our tracked transport).
- Every receipt records its source: DIRECT, LEG, TRIP (a trip delivered it to this site) or
  RETURN. Existing rows were classified from what they already recorded.
- Stock moves between custodians without touching Q: a leg or a trip that leaves one of our
  warehouses takes freight from a handling unit through a reservation (`transport_legs.unit_id`,
  `reservation_id`); a pickup is a `LOAD` against it. A leg from a warehouse without a unit is
  refused (`UNIT_REQUIRED`). A trip delivery to our site is received against its allocation.
- That is why the rule is not a global sum of receipts: the same freight may be received at
  several warehouses one after another.
- Commands that create a promise lock the cargo line first, in id order: legs, trip plans and
  receipts are checked one after another. A refused request writes no unit, ledger entry or
  audit event. A cargo quantity cannot drop below what already left or is promised to leave the
  shipper (`QUANTITY_COMMITTED`); cargo used by legs or receipts keeps its quantity
  (`CARGO_IN_USE`, unchanged).

### 3. One set of freight rules for publish and dispatch (`app/dispatch_rules.py`)

- Consolidation: shipments that share a segment (or a trip without a plan) all need
  `consolidation_permission = true`. Unknown is not a permission.
- Split: without `split_permission = true` every cargo line travels whole on the trip.
- Hard requirements: explicitly required equipment, team, TWIC / hazmat, tracking, straps and
  blankets must be satisfied (unknown blocks); known facts that rule a resource out (truck out of
  service, driver unavailable, broker not approved, avoided area, operating scope, missing POC)
  block too. Capacity: per segment for a plan; whole load for a trip without a plan; unknown
  payload or weight blocks.
- Policy for changes after publish: a shipment edit or cancellation returns the published plans
  of planned trips that carry it to DRAFT; so does a truck or driver change on the trip. The
  published revision stays unchanged as history. Dispatch evaluates all rules again on current
  data. Shipment edits, status changes, dispatch, couplings and vehicle / driver / equipment
  edits take the organization's schedule lock, so nothing changes between the check and the
  commit.
- Synthetic data: S01, S04, S09 and S10 record a consolidation agreement; V08 records a liftgate
  and a dock-high deck. Existing databases keep their values (seeds never overwrite edits).

### 4. Replay re-checks access (`app/commands.py` and callers)

Callers check the current role and record scope before an idempotency key can return a stored
response. A warehouse replay returns the stored unit only after the unit passes the current
facility scope (404 otherwise, nothing written); a document upload checks the shipment first; a
replayed contact shows contact values as the caller may see them now. The same key with another
request stays a conflict.

### 5. Pickup evidence for every pickup path (`app/documents.py`)

A pickup is recorded by a stop confirmation, a trip pickup at the shipper, or a local leg pickup
at the shipper; all three require the stop's BOL and cargo photo and take the stop row lock
before checking. Removing a BOL or photo takes the same lock and is refused while it is the only
one of its kind behind any recorded pickup; removing a POD takes the shipment lock that closing
takes. Removal stays soft, with who and why.

### 6. One unsaved-changes guard (`frontend/src/app/unsaved.ts`)

Editors register while mounted; one question covers all of them for the menu and links, browser
Back / Forward (history is restored on No), sign out, internal tabs, switching or closing a
record, and reload / closing the tab. A failed save keeps the input; a successful save clears
the flag before navigating. Covered: record editors, shipments, load plans, capabilities, site /
company profiles, contacts, credentials and areas, local tasks, warehouse receipts, users and
the profile page.

### 7. Downgrades

Older downgrade functions drop tables and columns. Alembic now refuses any downgrade unless
`TMS_ALLOW_DOWNGRADE=disposable-database` is set, and new revisions refuse even then. Downgrades
are never run against a database with data anyone keeps.

## Consequences

- Dispatch is refused for trips that were dispatchable before when permissions, weights,
  payload or required equipment are unknown: the data has to be recorded first.
- A local pickup at the shipper now needs the stop's BOL and cargo photo.
- The hosted database needs `0022` and `0023` before code that expects them is deployed.

Open items are listed in IMPLEMENTATION_STATUS.md.
