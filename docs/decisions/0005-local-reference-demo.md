# ADR 0005 — Product name and local reference directories

Date: 2026-12-15. Updated 2026-12-16.

**CONFIRMED:** the owner named the product (first *Cubature*, renamed to **ModuLoad** on
2026-12-16) and asked for a database and features that can be checked in the UI. The name
was changed in the UI, API, README and master spec; the other business requirements of the
spec were not changed. A few internal identifiers keep the old technical spelling because
changing them would break existing installations: the local bootstrap role
`cubature_admin` and the namespace of the deterministic synthetic seed IDs.

**Implementation scope:** first a real PostgreSQL baseline gate, then the next Phase 1
slice: local auth / sessions, server-side permissions, organization scope, parties /
locations and an explicit synthetic seed. Working UI actions: sign in / out, search /
create / edit parties and locations, and persistence after a refresh. Shipments, cargo,
inventory and trips are not replaced by directories.

**PROPOSED demo defaults:** Admin may change reference data, Read-only may only read;
other roles and facility-scoped operations were left for a later slice (see ADR 0008).
Sessions live in PostgreSQL with an opaque random cookie, Argon2 password hashes, a CSRF
token and an exact local Origin for writes. No external auth provider. This is not an
approved production role matrix.

PostgreSQL portable binaries come from the officially recommended EDB distribution with a
checksum check before start; runtime, data, logs and credentials stay in the ignored
`.local/`. Loopback `127.0.0.1:55432`, no Windows service. A separate bootstrap superuser;
the application role is not a superuser. No reset, no dropping the database, no automatic
startup migrations or seed. The technical database name `tms_demo` is kept so the existing
safety guards stay unchanged.

The seed is explicit, repeatable and never overwrites user edits; it contains only fictional
organizations, parties and locations. Unknown addresses and dimensions are null. The demo
52-ft profile does not state a real capacity. Excel is not used for seeding.

Binary distribution sources:
- https://www.postgresql.org/download/windows/
- https://www.enterprisedb.com/download-postgresql-binaries

## Implementation of this slice

Installed PostgreSQL 17.12, archive build 17.12-4. SHA-256:
`a8cc32b7b87f849fe02f53a07a08f5f3fea1941bd607d347f1454e0502806a08`.
Official checksum: https://get.enterprisedb.com/postgresql/postgresql-17.12-4-windows-x64-binaries.zip.sha256.
The baseline and `0002_references` migrations passed on a real server.

A membership stores an array of roles; demo ADMIN / READ_ONLY were implemented first. The
organization comes from the session. Parties, locations and equipment profiles have
server-side scope, validation, optimistic versions, idempotency receipts and an audit event
in the same transaction. Unknown values are null, timestamps are timezone-aware. Deleting
is replaced by explicit deactivation.

The cookie is HttpOnly / SameSite=Strict; `Secure=false` only for loopback HTTP (the hosted
stand uses HTTPS). Production hardening and a full security review remain separate work.
The owner has not approved these demo defaults as production business rules.
