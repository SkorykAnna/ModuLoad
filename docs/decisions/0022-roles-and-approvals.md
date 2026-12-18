# ADR 0022 — Roles: owner, admins, area roles and change requests

Date: 2026-12-18. Status: accepted prototype implementation decision.

## Context

Three roles (Admin, Dispatcher, Read-only) did not match how a carrier works. The owner wants
to be the only one who hands out roles; admins run operations; dispatchers book and move
freight but should not change driver files, truck records or crews on their own; accounting,
HR, safety and warehouse staff each need their own slice.

## Decision

| Role | Changes | Sees |
|---|---|---|
| OWNER (one per organization) | everything; the only role that adds users, gives roles and hands ownership over | everything |
| ADMIN | everything operational; approves change requests; resets passwords and switches accounts on or off (not for the owner or other admins) | everything |
| DISPATCHER | shipments, trips, local tasks, rates and charges, paperwork, parties, facilities, warehouse work; **asks** for driver / truck changes, driver contacts and documents, crews and warehouse sites | freight, warehouse, money |
| ACCOUNTING | nothing yet (finance edits come with the finance module) | freight, money, documents (files too) |
| HR | drivers and the fleet, their documents (all credential types) | directories only — no freight |
| SAFETY | trucks and drivers' compliance documents | directories only — no freight |
| WAREHOUSE | receiving, stock and reservations at the chosen facilities | freight (read), warehouse |
| READ_ONLY | nothing | freight, warehouse, money; no files or contact values |

- The server enforces it: `app/permissions.py` holds the matrix; freight, warehouse and money
  routers carry an area guard (`403 AREA_FORBIDDEN`); each write checks its own area. The
  frontend mirrors the matrix to hide what a role cannot use.
- **Change requests.** When a dispatcher changes something that needs approval, the API stores
  the call (method, path, JSON body) in `change_requests` and answers `202 APPROVAL_REQUESTED`;
  nothing changes. Driver and truck **notes** and traits (PPE and the like) save at once. An
  identical pending request is not stored twice.
- **Approving** means an owner or admin sends the stored call again with
  `X-Change-Request: <id>`. It passes all the usual checks under the approver's name; the
  request closes as APPROVED in the same transaction. A call that differs from the stored one is
  refused (`CHANGE_REQUEST_MISMATCH`); a record changed since the request fails its version
  check, and the admin rejects the request with a note. Requesters see their requests and may
  withdraw them. Every request, approval, rejection and withdrawal is an audit event.
- **Ownership**: migration `0020_roles` makes the longest-standing active admin of each
  organization its owner; a partial unique index keeps one owner per organization. The owner
  hands over with "Make owner" and stays an admin.

## Consequences

Dispatchers keep working on freight without waiting; fleet records stay under admin control
with a visible queue. The approval queue replays API calls, so new gated endpoints only need
one `gate()` call. Finance editing for Accounting and Safety's repair log are later steps.
