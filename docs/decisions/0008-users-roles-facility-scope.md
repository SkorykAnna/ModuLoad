# ADR 0008 — Users, roles and facility scope (Phase 1)

Date: 2026-12-15. Owner decision: a minimal role set **Admin, Dispatcher, Read-only**;
facility scope from the start; users are created by an Admin in the UI. The other roles of
spec §3.2 (Booking, Warehouse Operator, OTR Planner, Accounting) come with their modules.

| Role | Current rights |
|---|---|
| Admin | all directories, the equipment catalog, users, approvals / Do not use, work-authorization records |
| Dispatcher | parties, locations, drivers, vehicles, contacts, traits, crews, statuses, Hazmat / TWIC records; no equipment profiles or users |
| Read-only | viewing; contact values and driver credentials are hidden |

- The server checks permissions (`app/permissions.py`); the UI only hides unavailable
  actions. The role is read from the membership on every request, so a change applies
  immediately.
- `memberships.roles` is limited by a CHECK to known values (migration 0006).
- Facility scope: `memberships.all_facilities` or an explicit `membership_facilities` list
  (only FACILITY locations of the same organization). There are no facility-bound records
  yet; `facility_allowed()` becomes mandatory for Phase 5 warehouse records. Directories
  are visible to every role.
- A new user or a password reset shows a temporary password **once** to the admin; only an
  Argon2 hash is stored. `password_change_required` blocks the API
  (403 `PASSWORD_CHANGE_REQUIRED`) until the password is changed. Reset and deactivation
  revoke sessions; changing one's own password revokes the other sessions.
- Lock-out protection: an admin cannot remove their own Admin role or deactivate
  themselves; the organization always keeps at least one active Admin, also under
  concurrent edits (ADR 0017).
- Audit: `audit_events` with `entity_type = user` (CREATE / UPDATE / RESET_PASSWORD).
- Admin endpoints do not use idempotency receipts because a response may contain a
  temporary password that must not be stored.
