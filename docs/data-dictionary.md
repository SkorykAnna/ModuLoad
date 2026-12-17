# Data dictionary

Current schema head: **`0014_scenarios`** (Alembic revisions `0001` … `0014`, all additive).
The future logical model is in master spec §6. Every business table has a UUID `id`,
`organization_id` (scope comes from the session, never from the payload), and — where
records are edited — a positive `version` for optimistic concurrency and
`created_at` / `updated_at` (timestamptz). Unknown values are `null`, never `0`.
Decimals are returned by the API as strings.

## Access and audit

| Table | Purpose and key fields |
|---|---|
| organizations | name, timezone, `demo_mode` (must be true) |
| users | unique username, Argon2 `password_hash`, active, `password_change_required`, `ui_theme`; credentials are never returned |
| memberships | user × organization, `roles` (ADMIN / DISPATCHER / READ_ONLY), `all_facilities` |
| membership_facilities | explicit facility scope of a membership |
| auth_sessions | SHA-256 `token_hash`, `csrf_token`, expiry / revocation |
| login_throttle | failed sign-ins per hashed key, lock-out window |
| audit_events | actor, entity type / id, action, entity version, time; no raw value snapshots |
| command_receipts | idempotency key per user, request hash, stored response; a replay never duplicates a write or an audit event |

## Reference directories

Common reference fields: `name`, `notes`, `active` (deactivation keeps the record and its
history), `origin` (`MANUAL` or `DEMO_SYNTHETIC`).

| Table | Purpose and key fields |
|---|---|
| parties | `roles` (BROKER / CUSTOMER / SHIPPER / RECEIVER / CARRIER / OPERATING_ENTITY); one identity for several roles |
| party_profiles | approval status, Do not use + reason (Admin), allowed channels + `channel_policy`, service areas / notes, account reference |
| locations | kind CITY / FACILITY / UNRESOLVED, street address, `address_line2`, city, state, ZIP, timezone, latitude / longitude, `geocode_status` (NONE / GEOCODED / NOT_FOUND / FAILED / MANUAL / DEMO_POINT), `geocode_source`, `coordinate_precision` |
| site_profiles | per FACILITY: capabilities (SHIPPER / RECEIVER / WAREHOUSE / CROSS_DOCK), hours, appointment / access instructions, long loading / unloading, typical minutes, dock-high only, liftgate required, strict appointment, POC only, escort, airport; warehouse ownership, fee mode / rate / unit, cost and handling speed |
| equipment_profiles | reusable templates: category, nominal and interior dimensions, door / wheel-well widths, floor spots, payload, GVWR / GCWR, measurement status / source / reviewed date |
| drivers | ownership COMPANY / CONTRACTED, carrier party, pay type / rate |
| vehicles | ownership, carrier party, optional profile, own unit measures (usable cargo length / width / height, payload; nominal / gross measures kept as reference only) |

## Contacts, traits, credentials

| Table | Purpose and key fields |
|---|---|
| contact_people | display name, role title, origin, verification, version |
| contact_methods | kind (PHONE / EMAIL / TELEGRAM / WHATSAPP / OTHER), value, normalized value, label PRIMARY / BACKUP / OTHER, active; one active primary per contact and kind |
| contact_links | exactly one owner (party, location or driver), purpose, `primary_for_purpose` (unique per owner and purpose), `is_designated_poc`, active |
| feature_definitions | catalog (read-only): code, scope VEHICLE / DRIVER / PARTY / LOCATION, value type PRESENCE / PRESENCE_COUNT / PRESENCE_ITEMS / CHOICE / TAG, allowed values, number label, strength support, note required |
| entity_traits | one target; presence YES / NO / UNKNOWN, quantity (only with YES; NO ⇒ 0), items, choice, strength, number value, note, reviewed date |
| driver_credentials | HAZMAT / TWIC / WORK_AUTHORIZATION, status, evidence status, expiry, notes (no document numbers); work authorization is Admin-only |
| driver_area_preferences | CITY or STATE, mode ALLOW / PREFER / AVOID, reason BORDER_AREA / OTHER |

## Resource state

| Table | Purpose and key fields |
|---|---|
| resource_status_events | vehicle XOR driver; axis SERVICE / MOVEMENT (vehicle) or DUTY / AVAILABILITY (driver); value, effective time, source, reason, `corrects_event_id`; append-only |
| crew_assignments | vehicle, kind SOLO / TRUE_TEAM, state DRAFT / PLANNED / ACTIVE / ENDED / CANCELLED, planned / actual start and end, `period` tstzrange (exclusion: no overlap per vehicle), `replaces_id` |
| crew_assignment_members | driver, slot PRIMARY / SECONDARY, copied state and period (exclusion: no overlap per driver) |
| vehicle_couplings | tractor + trailer interval (exclusions per tractor and per trailer) |

## Shipments and trips

| Table | Purpose and key fields |
|---|---|
| shipments | `internal_ref` (ML-…), status, service type, booking party, consolidation / split permission, booking label FTL / LTL / PARTIAL / UNKNOWN, loaded miles + source, planned distance + source (MANUAL_ESTIMATE / DEMO_SYNTHETIC / ROUTING_PROVIDER) + as-of |
| shipment_references | type, issuer party, raw and normalized value |
| shipment_stops | sequence, PICKUP / DELIVERY, location or unresolved text, instructions, service minutes |
| appointments | revisioned windows per stop: local start / end, timezone, UTC, reason, active |
| cargo_lines | pickup and delivery stop, commodity, quantity + unit, pallets, floor spots, linear inches, weight, piece L × W × H, stackable, raw quantity |
| stop_confirmations | PICKED_UP / DELIVERED with local time, timezone, POD reference; corrections deactivate the previous row |
| shipment_requirements | required truck features, minimum straps / blankets, tracking / team / hazmat / TWIC / PPE (REQUIRED / NOT_REQUIRED / UNKNOWN) |
| shipment_carrier_assignments | COMPANY_FLEET or EXTERNAL_CARRIER, carrier, vehicle, driver(s), state PROPOSED / PENDING / ACCEPTED / REPLACED / CANCELLED, revision; one current per shipment |
| shipment_charges | LINEHAUL / ACCESSORIAL / TONU / WAREHOUSE / OTHER_COST, RECEIVABLE or PAYABLE, amount, USD, source MANUAL / RATECON |
| trips | `trip_number` (TR-…), status, vehicle, driver, miles |
| trip_shipments | shipment on a trip with commitment CONFIRMED / TENTATIVE and position |
| trip_driver_changes | driver / vehicle replacement with reason, place, time and notes |
| tracking_sessions / tracking_events | simulated provider sessions with a frozen route and normalized events (hidden in the UI) |
| demo_scenario_manifests | dataset, base date, demo clock (`demo_as_of`), fixture fingerprints for `--verify` |

Not implemented yet: handling units, local tasks, receipts, inventory ledger, trip stops and
allocations (master spec Phases 4–7). An audit of a reference edit is not a freight or custody
event.
