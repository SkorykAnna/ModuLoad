# ModuLoad — directories, resources and verification scenarios plan

Date: **2026-12-16**. Status (updated 2026-12-18): R0–R6 implemented and merged to `main`;
the audit fixes of [ADR 0025](decisions/0025-stabilization-custody-dispatch-replay.md) were
merged and deployed on 2026-12-18. See the [implementation status](IMPLEMENTATION_STATUS.md) for
evidence and the gates still open. The brief in §19 is the historical R0–R5 brief; §19.1 is the
current one.
Basis: the owner's request and her clarifications of *POC only* and *No border areas*.
Decision record: [ADR 0018](decisions/0018-resource-directories-and-demo-scenarios.md).
Base specification: [TMS_MASTER_SPEC.md](TMS_MASTER_SPEC.md), especially §0.2, §6 and §12.

## 0. Goal and limits of this document

Prepare a verifiable set of directories and scenarios: find a truck by cargo space and payload,
a driver by capabilities and restrictions, assign a solo driver or a true team, choose a broker
/ carrier / loading site / warehouse, keep contacts, see points on the map and check different
shipment combinations.

The plan itself created no tables or seed. Implementation follows §14 slice by slice and
records actual results after every slice.

- **CONFIRMED** — direct owner requirements, including the clarifications below.
- **PROPOSED** — a concrete engineering approach; it may be refined in an ADR.
- **OPEN** — undefined business meaning; never turn it into an automatic rule.
- All names, dimensions, payloads, quantities, miles, addresses, contacts and coordinates of
  the scenarios below are **DEMO_SYNTHETIC**, not information about real people or vehicles.

"Separate databases" are implemented as separate sections / directories in one PostgreSQL
database with shared identifiers and foreign keys. Physically separate databases are not
needed. `partial-freight-tms` and `tms_demo` keep their names. Existing features and records
are preserved; changes are additive, without reset or unconditional overwrite.

## 1. Starting point, checked against the code

| Already in the code (2026-12-16) | What that code did not yet prove |
|---|---|
| `parties` with BROKER / CARRIER / SHIPPER / RECEIVER and other roles | Separate broker and carrier screens, their contacts and assessments |
| `drivers`, `vehicles`, ownership COMPANY / CONTRACTED, carrier link | Current crews, true teams, assignment history, operational statuses |
| `locations`, CITY / FACILITY, address, timezone, coordinates | Shipper / receiver site profiles, warehouses / cross-docks, custody / stock |
| Equipment profiles, usable measures, payload, nominal / GVWR / GCWR | Verified capacities of specific units or dispatch rules |
| Shipments, multi-PU / DEL stops, cargo lines, appointment revisions | HUs, local tasks, receiving, inventory, trips with allocations, POD |
| Mapbox UI, geocoding, tracking simulators | Real miles / GPS / ETA / HOS |
| Admin / Dispatcher / Read-only, membership facilities | Full permission coverage of future warehouse entities |
| Local importer dry run | Staging / review / commit or permission to move raw data to the hosted DB |

At planning time the repository head was migration `0008_tracking` on one branch and
`0012_confirmations` on `main`. The revision of a local / hosted database must be checked
separately, without printing the connection URL. Old `0002_references` results in README /
status are no proof of the state of an installation.

Before extending, review the open Phase 1 gates explicitly. Phase 2 / 3 code does not allow
skipping resource / RBAC / migration integrity.

## 2. Confirmed requirements and interpretation

1. About ten different drivers, vehicles and loads; the concrete fixture manifest is §12.
2. A driver does not have to have a vehicle. A vehicle may have no driver or a true team of
   two different drivers. The current assignment is visible from both cards.
3. Repairs / activity / movement of vehicles; rest / idle / driving of drivers are visible.
4. Separate Company Fleet (two tabs), Carriers, Brokers, Facilities and Warehouses &
   Cross-docks; contacts in the relevant cards.
5. Choosing a cargo vehicle depends on **usable cargo space and payload**. The vehicle's own
   weight and its exterior / nominal length are not cargo capacity.
6. Loads: local / long miles, direct / partial, 2 PU → 1 DEL, 1 PU → 2 DEL, company fleet or
   handed to a fictional carrier; a warehouse scenario separately.
7. Fictional names / addresses are allowed for the demo; points must appear on the map.
8. Process ideas may come from Excel; raw values / contacts never become public fixtures.
9. **POC only** = work through a designated contact person (*Point of contact only*). It is not
   PO / POD-only and not an automatic "email only".
10. **No border areas** = the driver does not go to cities near the borders, for example
    **El Paso and Laredo**. It is not an immigration-status flag and not only a ban on crossing
    the border. Do not ban the whole of Texas because of this tag.
11. Two phones for one driver, primary and backup; the schema supports more.

## 3. Navigation and directory boundaries

| UI section | Contents | Relations |
|---|---|---|
| Company Fleet → Trucks | COMPANY vehicles; filters service / movement / assigned crew | Cargo space, payload, equipment, current crew, history |
| Company Fleet → Drivers | COMPANY drivers; filters duty / availability / assigned truck | Phones, skills, credentials, operating preferences, history |
| Carriers | Parties with the CARRIER role | Contacts, contracted vehicles / drivers, assignments |
| Brokers | Parties with the BROKER role | Contacts, communication preferences, review tags, shipment refs |
| Facilities | Physical shipper / receiver sites | Operator, address, map, rules, shipping / receiving contacts |
| Warehouses & Cross-docks | Storage / cross-dock sites | Ownership, fees, contacts, service review, map |
| Settings → Equipment Profiles | Templates of cargo measures / features | Copied explicitly, never overwriting specific vehicles |
| Settings → all records | Compatibility with the original directories | CITY / UNRESOLVED locations and parties of other roles are not lost |

One company may be both BROKER and CARRIER: one `party_id`, two role views. Never copy a party
when moving between sections. One site may be SHIPPER, RECEIVER, WAREHOUSE and CROSS_DOCK at
once: one `location_id` with capabilities. A carrier office is not automatically a facility; a
company-owned warehouse is not a company truck.

Company screens show COMPANY by default. Contracted resources appear in the carrier detail and
in an optional "All resources" view with explicit ownership, without duplicates. Old URLs / APIs
stay or redirect compatibly; records and endpoints are not removed because of the new menu.
Planned modules may be collapsed but are never presented as finished.

## 4. Data model

The plan proposed the logical entities below; the implemented tables are listed in ADR 0018
and the [data dictionary](data-dictionary.md) (for example one `site_profiles` table instead of
separate facility / warehouse profiles, and one `contact_links` / `entity_traits` table with
typed nullable foreign keys instead of one table per owner). All tenant-owned rows have
`organization_id`; composite foreign keys enforce the same organization. Mutable roots have a
version and created / updated UTC.

| Entity / extension | Key data and rules |
|---|---|
| `parties` | Keep identity / roles; add role-specific profiles where needed |
| facility profile | unique location, site roles, nullable operator party, shipping / receiving hours, appointment / contact rules |
| warehouse profile | unique location, WAREHOUSE / CROSS_DOCK / BOTH, ownership, fee mode; not inventory |
| `contact_people` | display name, role / title, preferred channel, active, notes; an impersonal name (Dispatch desk) is fine |
| `contact_methods` | PHONE / EMAIL / TELEGRAM / WHATSAPP / OTHER, value, extension, label PRIMARY / BACKUP / OTHER, priority, active |
| party / location / driver contact links | typed same-org foreign keys; purpose, primary for purpose, designated POC |
| `feature_definitions` | stable code, entity scope, label, value type, allowed values, active, sort order; a catalog version |
| vehicle features | one row per vehicle and definition: nullable presence, nullable quantity, note / source / date |
| driver traits, party tags, location tags | typed values, author / date / source, review note; never unvalidated free JSON |
| `driver_credentials` | credential type, status, nullable expiry, verification metadata; sensitive rights separate |
| `driver_area_preferences` | region kind CITY / STATE, canonical name / state, ALLOW / PREFER / AVOID, notes |
| `resource_status_events` | typed target vehicle XOR driver, status axis, value, effective at, recorded at, actor, reason, source |
| `crew_assignments` | vehicle, SOLO / TRUE_TEAM, planned interval separate from the actual interval, state, version, source |
| `crew_assignment_members` | driver, slot PRIMARY / SECONDARY; two distinct drivers only for a team |
| `vehicle_couplings` | tractor + trailer, valid interval, state / version; extension for the 52-ft scenario |
| `shipment_carrier_assignments` | COMPANY / EXTERNAL_CARRIER, carrier, assignment state, revision, notes |
| `shipment_requirements` | cargo / equipment / site / driver service requirements; confirmed vs unknown |
| demo scenario manifest | scenario version, synthetic IDs, clock anchor, seed results, provenance; no raw source data |

Never store `driver.current_vehicle_id` and `vehicle.current_driver_id` independently as two
sources of truth. Both API fields are a projection of one active assignment. Crew membership is
not the assignment of a specific load, a transport trip or proof of pickup. A driver is not an
auth user; demo drivers need no logins.

Do not use an unchecked `entity_type + entity_id` without foreign keys for tags / contacts. Status
events may use two nullable foreign keys with an "exactly one target" CHECK. Archiving is
deactivation; historical links are RESTRICT, no cascade of operational history.

## 5. Trucks: cargo space, payload and equipment

### 5.1 Card fields

- Unit code / name, category, ownership, carrier (for contracted), active, notes.
- **Usable cargo length × width × height (in)**, **payload capacity (lb)**.
- Optional: door opening width / height, wheel-well clearance, usable floor spots, source /
  review date, measurement confidence. Units are shown next to every field.
- Unknown is null / "Unknown", never 0. Known dimensions / payload are > 0.
- Existing `nominal_length_in`, `gvwr_lb`, `gcwr_lb` are kept for compatibility but removed from
  the main capacity form / table. Payload is never derived from them.
- A nominal 52 ft does not set the usable length. Cargo dimensions belong to the trailer when
  the power unit is a tractor. A tractor never gets a duplicate of the trailer's capacity.
- A bulkhead, wheel wells or upfit may reduce usable space; no automatic subtraction without
  confirmed measurements. Catalog ≠ UNIT_CONFIRMED.

### 5.2 Equipment catalog (all owner requirements)

| Code | UI label | Values |
|---|---|---|
| PALLET_JACK | Pallet jack | Yes / No / Unknown; optional count |
| LIFTGATE | Liftgate | Yes / No / Unknown; optional capacity lb |
| RAMPS | Ramps | Yes / No / Unknown; optional count / capacity |
| TRUE_DOCK_HIGH | True dock high | Yes / No / Unknown; optional deck height in; never derived from the vehicle category |
| STRAPS | Straps | Presence + quantity |
| BLANKETS | Blankets | Presence + quantity |
| ELD | ELD equipped | Yes / No / Unknown; equipment, not proof of legal applicability |
| BODY_SIDES | Body sides | HARD / SOFT / OTHER / UNKNOWN; not two contradictory checkboxes |
| SIDE_DOOR | Side door | Yes / No / Unknown; optional opening dimensions |
| REEFER | Reefer | Yes / No / Unknown; optional temperature range; not proof of cold-chain execution |
| BULKHEAD | Bulkhead | Yes / No / Unknown; optional removable / movable |

The UI may look like a checklist but must support unknown separately. A missing tick must never
silently mean a verified "no". `No → quantity = 0`, `Unknown → quantity = null`; `Yes` allows an
unknown quantity or an integer ≥ 1. With `quantity > 0` presence must be Yes. Straps and
blankets are separate counts. Profile features are copied only by an explicit action; evidence
never becomes UNIT_CONFIRMED.

## 6. Drivers: capabilities, documents, preferences

### 6.1 Card structure

Name / demo code; COMPANY / CONTRACTED + carrier; active; primary / backup phones; current truck /
crew; duty / availability; notes; allowed / preferred / avoided areas; skills; credentials;
tracking assessment. A driver without a vehicle is a normal record.

| Owner requirement | English field / label | Representation |
|---|---|---|
| PPE | PPE available | Yes / No / Unknown + items: vest, safety shoes, hard hat, gloves, etc. |
| Hazmat certificate | Hazmat credential | NOT_RECORDED / PENDING_REVIEW / VERIFIED / EXPIRED / NOT_HELD; type / source / expiry |
| TWIC card | TWIC card | The same credential model; nullable expiry |
| Citizen / green card / work authorization / not legal | Work authorization record | Restricted structured record: US_CITIZEN / PERMANENT_RESIDENT / WORK_AUTHORIZED / NOT_AUTHORIZED / UNKNOWN; evidence status separately |
| No borders | Avoid border areas | List of cities / areas, including El Paso, TX / Laredo, TX; never derived from work authorization |
| Local | Local preferred / Local only | scope LOCAL + strength PREFERRED / REQUIRED, nullable radius / miles |
| Only long miles | Long haul only | scope LONG_HAUL + strength REQUIRED; nullable minimum trip miles |
| No English | English communication | NONE / LIMITED / WORKING / UNKNOWN; self-reported / reviewed source |
| Good tracking / bad tracking | Tracking reliability | GOOD / NEEDS_ATTENTION / UNKNOWN + dated note |
| Strong solo | Strong solo experience | Reviewed operating skill; not a multiplier of allowed driving hours |
| True team | Team capable | Capability; an active TRUE_TEAM crew requires two specific drivers |
| Zones / states | Operating areas | Structured state / city preferences + free notes |

**Sensitive fields:** "not legal" is stored as `NOT_AUTHORIZED` only when entered explicitly,
marked with its source / unverified state; never infer anything about a person from citizenship,
language, address or tags. These are demo records, not a check of legal status or regulatory
compliance. Work authorization / document details are Admin-only by default; a Dispatcher sees
the relevant service capabilities without document identifiers. Real scans / document numbers
are not needed for the synthetic demo.

A hazmat certificate, endorsement, training and approval of a specific move are not the same.
Until a dedicated module exists a hazmat shipment gets no automated approval from one checkbox.
TWIC / PPE / escort are separate fields, not interchangeable permissions.

Undefined radius / local threshold / long-mile threshold stay null. They may be configured for
the demo explicitly; never attribute numbers to the owner. A LOCAL_ONLY and LONG_HAUL_ONLY
conflict is rejected or requires clarification before the preferences are activated.

No border areas applies to canonical city / area rules. The demo marks Laredo / El Paso
explicitly. Dallas / Houston are not blocked just because of TX. Without a road route the result
is `transit through avoided area: UNKNOWN`, not "checked". A radius from the border and transit
remain OPEN until a separate rule exists; no invented geofence.

## 7. Statuses and assignments: independent dimensions

### 7.1 Vehicles

- `active` — exists in the working directory / archived.
- `service_status`: AVAILABLE / MAINTENANCE / OUT_OF_SERVICE / UNKNOWN.
- `movement_status`: PARKED / IN_TRANSIT / AT_STOP / UNKNOWN.
- Assignment: UNASSIGNED / SOLO / TRUE_TEAM with calculated current drivers.
- Optional `available_from`, status reason, location / time / source / freshness.

"Active" does not mean "free". A vehicle may be active, IN_TRANSIT and busy. Maintenance does not
erase the crew but blocks new confirmed use; if a repair is recorded during active work, show a
visible conflict rather than rewriting the movement fact or freight status. Editing planned stops
does not change the current location.

### 7.2 Drivers

- `active` — working record / archived.
- `duty_status`: RESTING / IDLE / DRIVING / ON_DUTY_NOT_DRIVING / UNKNOWN.
- `availability`: AVAILABLE / UNAVAILABLE / UNKNOWN; nullable `available_from`.
- Assignment: current vehicle / crew and future assignments separately.
- "On the road" as being with a crew and `DRIVING` as actually driving are different: in a team
  one driver may be DRIVING and the other RESTING on the same vehicle.
- RESTING alone does not mean a confirmed HOS reset; legal clocks are not computed.

### 7.3 Assignment commands and integrity

1. `Plan assignment` creates a future assignment without actual start / status events.
2. `Activate assignment` is a separate manual action with an effective time; not a pickup /
   dispatch.
3. `Reassign` closes the old actual interval and opens a new one atomically, with a reason.
4. `End assignment` releases the link without deleting history or changing cargo custody.
5. SOLO has one driver, TRUE_TEAM exactly two distinct drivers at activation; a draft may be
   incomplete with a blocker. A driver may be unassigned.
6. One driver has no overlapping committed assignments; one vehicle has no overlapping crew
   groups. Two drivers **in one** team group are allowed.
7. Primary / secondary are crew slots, not a statement of who is driving now.
8. Future reservations and the current assignment are shown separately; a null end is an open
   interval, half-open `[start, end)`; adjacent intervals are allowed.
9. PostgreSQL exclusion constraints for resource intervals (or a proven transactional locking
   solution), sorted row locks, idempotency + optimistic versions. If `btree_gist` is needed,
   check its availability locally and on the hosted database; a fallback must pass the same
   concurrent test and never rely on the UI.
10. Deactivating an assigned resource requires ending / reassigning first or explicit conflict
    handling; no silent breaking of the link.
11. A COMPANY ↔ CONTRACTED cross-owner crew is not confirmed by default without an explicit
    operational agreement; how to allow such exceptions is OPEN.
12. The current truck / driver detail reads the same projection; no manual two-way
    synchronization of two foreign keys. The current status has an as-of and a source
    MANUAL / DEMO_SYNTHETIC.

The first slice allows entering synthetic / manual resource statuses without shipment events.
When the execution module exists, actual status transitions connect to its events with
provenance. Until then a driver status change never shows "shipment delivered".

## 8. Brokers, carriers, facilities, warehouses / cross-docks

### 8.1 Brokers

Identity, company name, active, contacts, an optional synthetic account / reference, service
notes, preferred communication, review state and tags. Missing real MC / DOT numbers are never
invented as verified; internal IDs are enough for the demo.

| Owner request | Code / UI label | Rule |
|---|---|---|
| Good rate | GOOD_RATES / Good rates | Subjective reviewed tag; not an automatic rate |
| Good broker | GOOD_BROKER / Good broker | Dated internal assessment |
| Only emails | EMAIL_ONLY / Email only | Preferred / required channel; a contact e-mail is needed for a complete profile |
| Only calls | CALLS_ONLY / Calls only | A phone contact is needed; messages / calls are not automated |
| No replies | NO_REPLIES / Often unresponsive | Review note / date, not a technical delivery status |
| Only TG–WhatsApp | MESSAGING_ONLY / Telegram / WhatsApp only | Allowed channel set, contact handles |
| Be careful | CAUTION / Be careful | Visible caution + reason |
| Not approved | approval_status = NOT_APPROVED | A separate workflow field next to PENDING / APPROVED / UNKNOWN |
| Scammer | SUSPECTED_SCAM / Suspected scam | Unverified internal assessment with reason / source / date; not a statement about a real company |
| No extra | NO_EXTRA_PAY / No extra pay | Commercial preference / note; not an automatic refusal of expense / revenue |
| Double brokers | DOUBLE_BROKERING_CONCERN / Double-brokering concern | Review flag with an evidence note; not an automatic legal conclusion |
| Tracking must | TRACKING_REQUIRED / Tracking required | Shipment service requirement; the simulator does not satisfy real tracking |
| Highway only | HIGHWAY_ONLY / Highway onboarding only | A requirement on the onboarding channel, not a road type or an integration |
| DAT | DAT / DAT | Platform / source tag, no API / login |
| Selectus | SELECTUS / Selectus | Platform / source tag, no API / login |

Exclusive channels are modelled as one `allowed_channels` set + strictness, so Email only and
Calls only can never be active as contradictory flags at the same time. Approval status and
reputation tags are separate. NOT_APPROVED / explicit DO_NOT_USE blocks new operational approval;
CAUTION / GOOD_RATES are warnings / filters. Setting DO_NOT_USE, its reason and the override policy
belong to the Admin; the history is kept. Old records and incomplete drafts are not blocked.

### 8.2 Carriers

A separate CARRIER directory with company name, active, Dispatch / After-hours contacts, approval
state, service areas / notes, contracted drivers / vehicles and an internal service review. A
broker / platform / phone is never automatically a carrier assignment.

A shipment handed to a carrier keeps its own stops / cargo / booking broker. A carrier may be
chosen without known external driver / truck; those fields stay null and the UI shows "Carrier
assigned; resource details pending". UNKNOWN capacity does not become confirmed when a carrier is
chosen. Resources of one carrier can never be assigned to another.

### 8.3 Facilities (shipper / receiver sites)

Site name, roles SHIPPER / RECEIVER / BOTH, optional operating party; address line, city / state /
postal code / country, timezone, map point / precision / source; contacts by purpose SHIPPING /
RECEIVING / APPOINTMENTS / SECURITY; hours and appointment instructions.

| Code | UI label | Data |
|---|---|---|
| LONG_LOADING | Long loading | Yes / No / Unknown; nullable typical minutes, source / date |
| LONG_UNLOADING | Long unloading | Separate from loading; not actual detention |
| DOCK_HIGH_ONLY | Dock high only | Required / Not required / Unknown |
| LIFTGATE_REQUIRED | Liftgate always required | Required / Not required / Unknown |
| STRICT_APPOINTMENT | Strict appointment | Required / Not required / Unknown; tolerance null until a rule exists |
| POC_ONLY | Point of contact only | Designated contact; a draft is allowed without a POC, with a completeness warning |
| AIRPORT | Airport site | Site type / tag; not an automatic security clearance |
| ESCORT_REQUIRED | Escort required | Required / Not required / Unknown; instructions / contact, booking status later |

A site rule never erases a shipment stop's instructions; an override needs a reason / source and a
separate revision. Planning / dispatch take a snapshot of the rules current at confirmation. If a
site is both dock-high-only and liftgate-required, show both requirements and check the real
configuration; they are not mutually exclusive.

POC-only does not reveal contact details to a read-only user without the right permission and
creates no automatic phone call. The primary facility contact and the POC of a specific shipment
may differ; a shipment-specific POC is a later extension.

### 8.4 Warehouses & Cross-docks

One site card with service types STORAGE / CROSS_DOCK / BOTH. `ownership`: COMPANY / EXTERNAL /
UNKNOWN. `fee_mode`: FREE / PAID / MIXED / UNKNOWN. Own does not mean free; external does not mean
paid. Paid does not mean a known amount: rate / unit / currency are nullable and no finance entry
is created automatically.

| Requirement | Model / label | Rule |
|---|---|---|
| Ours / not ours | Ownership | Structured field |
| Paid / free | Fee mode | Structured field, independent of ownership |
| Cheap / expensive | cost_assessment LOW / HIGH / UNKNOWN | Internal relative assessment; not a monetary rate |
| They lose freight | LOSS_CONCERN / Loss concern | Dated operational review, not a fact of a specific loss |
| They damage freight | DAMAGE_CONCERN / Damage concern | Review + note, not a damage receipt |
| Fast / slow | handling_speed FAST / SLOW / UNKNOWN | Nullable typical estimate; actual dwell only from events |

Contacts: receiving / dispatch / after-hours, POC, phone / e-mail, access / gate instructions. The
same site may have the facility constraints of §8.3. Storage capacity, bin slots, inventory and
custody are not created by registering a warehouse profile.

## 9. Contacts, notes and permissions

### 9.1 Behaviour

- Several contact people / desks per broker / carrier / facility / warehouse; several methods
  each. Driver: at least a primary and a backup phone without a second driver identity.
- Method: label, value, extension for phones, priority, preferred channel, nullable availability /
  hours / timezone, notes, active, verification UNKNOWN / REVIEWED.
- E-mail is validated by format; a phone keeps its raw display and a normalized value where
  possible; an unclear country / number is never "fixed" automatically.
- Primary uniqueness is per owner + purpose + channel, not one primary for all e-mails / phones of a
  company. A POC may have two methods. A shared dispatch desk may be linked to several sites
  without copying the contact identity.
- A repeated number in different cards shows a duplicate hint, never an auto-merge.
- Contact notes are never mixed with credentials or password storage.
- Deactivating a contact keeps the history; a POC-only site with an inactive POC shows a warning.
- Copying a number / e-mail is a local UI action. No automatic SMS / e-mail / calls / WhatsApp API.
- Synthetic e-mails: `dispatch@<fictional>.example.test`; phones in the reserved fictional range
  `+1 202 555 0100` … `+1 202 555 0199`; a Demo contact badge. No automatic dial / send action.

### 9.2 Permission matrix

| Data / action | Admin | Dispatcher | Read-only |
|---|---|---|---|
| Basic directories / cargo measures / status view | Read / write | Read / write operational records | Read |
| Feature definitions / catalog management | Read (catalog comes from migrations) | Read | Read |
| Operational contacts and notes | Read / write | Read / write in permitted scope | Hidden |
| Driver sensitive authorization / document details | Read / write | Redacted; service capability only | Hidden |
| Plan / activate / reassign crews, manual operational status | Yes | Yes, permitted scope | No |
| Approval / DO_NOT_USE policy | Yes | Read; may flag a review concern | Read sanitized disposition |
| Warehouse / site access | Own organization + facility grant | Own organization + facility grant | Same scope |
| Explicit synthetic seed CLI | Authorized operator only | No UI seed / reset | No |

This is a prototype matrix, not an approved production role matrix. Server-side field filtering
applies to list / search / export / command receipts too, not only to hidden tabs. Organization
scope on every endpoint; facility scope for restricted site data and the future warehouse
workflow. A public operational site summary is not access to warehouse stock.

Audit: actor / action / time / entity / version plus sanitized changed-field names and safe
operational diffs. Passwords, raw Excel, document numbers and contact values are never written to
logs. Sensitive value history exists only in specially scoped storage if needed, never as a side
effect of generic logging.

## 10. Shipments, requirements and carrier responsibility

- Keep the existing multi-stop and cargo line APIs. `service_type` (STANDARD / DIRECT_PARTIAL /
  WAREHOUSE_CONSOLIDATION) is separate from the commercial booking label FTL / LTL / PARTIAL /
  UNKNOWN; FTL does not allow co-loading.
- `consolidation_permission`, `split_permission` and stackability are nullable.
- Distance: nullable decimal `planned_distance_mi`, source MANUAL_ESTIMATE / DEMO_SYNTHETIC /
  ROUTING_PROVIDER, as-of. Loaded / deadhead / total miles are separate; straight-line distance is
  never treated as road miles.
- Broker / booking party, references, pickup / delivery facilities, appointments, timezone, expected
  cargo count / weight / dimensions, requested equipment features.
- Expected cargo measures are not actual received / measured values. Unknown weight is not 0.
- Multiple PUs → one commercial identity with separate cargo lines / stop links. 1 PU → 2 DEL:
  disjoint cargo lines / quantities to each DEL; the same physical unit is never delivered twice.
  HUs are added at the corresponding domain gate.
- External carrier assignment: party + accepted / pending state; an own-fleet assignment proposal
  separately. Carrier changes keep their history; a "sold" load means handing over execution, not
  copying the shipment or automatically approved revenue / cost.
- The first slice shows a *Resource proposal* / *Carrier assignment*, never "Trip dispatched".
  Trips / allocations / warehouse legs come only with their phases.
- The requirement comparison returns `SATISFIED / UNSATISFIED / UNKNOWN` with reasons; a draft can
  always be saved. Formal approval is blocked while a required dimension / payload / feature is
  unknown.
- Equipment / driver / site warnings: payload, physical dimensions / door, liftgate, dock high,
  strap count, unavailable truck, resting / unavailable driver, area conflict, tracking service
  unavailable, POC missing, strict appointment.
- Thresholds / hardness come from configuration and confirmed requirements, not arbitrary global
  business rules. `No English`, citizenship and subjective tags never become an automatic legal /
  compliance score.

## 11. Map and fictional addresses

### 11.1 Two independent paths

**A. Mandatory deterministic demo:** every seeded site has an authored synthetic map point in its
city, a display address, `geocode_status = DEMO_POINT`, `coordinate_precision =
APPROXIMATE_CITY_POINT`. The point is stored in PostgreSQL and shown after a refresh. A fictional
street address is never presented as a verified building at those coordinates. A precise rooftop
geocode is not guaranteed.

**B. Address search check:** a real address is geocoded by the server through the US Census
Geocoder (ADR 0012), whose results may be stored. No result leaves the coordinates null; a city
centre is never substituted as a successful street match.

According to the [Mapbox Geocoding API](https://docs.mapbox.com/api/search/geocoding/#storing-geocoding-results)
temporary results are not meant to be stored and permanent results need `permanent=true`. ModuLoad
therefore never stores Mapbox geocoding results and never enables a paid mode automatically.
Authored demo points of path A are not stored temporary geocoding results.

The Mapbox public token is a deployment environment variable with URL restrictions; without it
the UI shows a clear fallback list of sites and coordinates and the directories keep working. The
approval of ADR 0009 stays; no new routing provider is connected. The visual map gate needs a
configured token; the fallback does not count as a passed map check.

### 11.2 UX and checks

- A sites map and a shipment map with ordered PU / DEL markers; types differ by icon and text. A
  warehouse / cross-dock marker is separate. Two demo sites may share coordinates; the UI lets the
  user pick either and never loses a marker.
- Marker popup: demo name, address / precision, PU / DEL sequence; contacts only with permission
  and never sent to the provider in a query / telemetry.
- Stop routes are straight lines labelled `Planned connections — not a road route` unless a truck
  route was requested (ADR 0011).
- Simulated tracking is a separate trail with its source / clock; not GPS and not shipment
  execution.
- Area matching uses normalized city / state; the transit check is UNKNOWN without routing data. A
  map pin does not prove truck access, dock height, appointment or mileage.
- Test a missing token, provider failure / no match, partial coordinates, a wrong-state candidate,
  refresh, 2 PU / 2 DEL and a repeated city.
- Never send raw workbook values or real contacts to a geocoder. Permission to invent fixtures is
  not a blanket permission for raw uploads.

## 12. Minimal synthetic scenario manifest

Dataset version `resource-demo-v1`. IDs are deterministic UUIDs from a namespace + a stable code,
never a lookup by display name. All names below are fictional. The tables define the **target set
of scenarios**, not the total count of an already filled database.

### 12.1 Company trucks and the 52-ft extension

All numbers are notional cargo-space limits for tests, not manufacturer specs. Even a match with a
real model does not change the evidence to UNIT_CONFIRMED.

| Code | Category | Cargo L×W×H in | Payload lb | Equipment / state |
|---|---|---|---:|---|
| V01 | CARGO_VAN | 120×60×60 | 2500 | Hard, side door, 4 straps, 4 blankets; AVAILABLE / PARKED |
| V02 | CARGO_VAN | 140×65×68 | 3000 | Hard, 6 straps; AVAILABLE / IN_TRANSIT, D02 |
| V03 | SPRINTER | 170×70×75 | 3200 | Hard, side door, 8 blankets; PARKED, D03 resting |
| V04 | SPRINTER | 180×70×76 | null | Unknown payload / features; OUT_OF_SERVICE, unassigned |
| V05 | SMALL_STRAIGHT | 200×90×90 | 6000 | Liftgate, true dock high, pallet jack, 8 straps; AVAILABLE, D05 |
| V06 | STRAIGHT_TRUCK | 240×96×96 | 9000 | Dock high, ELD, 12 straps, 12 blankets; IN_TRANSIT, team D06 + D07 |
| V07 | STRAIGHT_TRUCK | 288×96×100 | 10000 | Dock high, ramps; MAINTENANCE, unassigned, prior D09 |
| V08 | STRAIGHT_TRUCK | 312×98×102 | 12000 | Soft sides, side door, 16 straps; AVAILABLE, D08 |
| V09 | STRAIGHT_TRUCK | 322×98×102 | 12500 | Dock high, pallet jack, 20 straps; AVAILABLE, unassigned |
| V10 | STRAIGHT_TRUCK | 260×92×92 | 9000 | Reefer, bulkhead, liftgate; AVAILABLE, unassigned |
| V11 | TRACTOR | null | null | ELD, unassigned; no cargo space of its own |
| V12 | TRAILER | 620×100×108 | 40000 | Demo nominal 52 ft; hard, dock high, 24 straps; coupled to V11 |

V11 / V12 extend the ten main company cargo vehicles to keep the 52-ft requirement without mixing
tractor and trailer. 620 / 100 / 108 and 40,000 lb are purely synthetic. Additional contracted
fixtures: CV01 van 150×68×72 / 2800 lb for C01, CV02 straight 288×96×96 / 10000 lb for C02;
ownership CONTRACTED explicitly.

### 12.2 Company drivers

| Code / fictional name | Status / vehicle | Traits / test purpose |
|---|---|---|
| D01 Alex Demo | IDLE / V01 | Local preferred, PPE, primary + backup phone |
| D02 Blair Demo | DRIVING / V02 | Strong solo, tracking GOOD, English WORKING |
| D03 Casey Demo | RESTING / V03 | `available_from` set; long haul preferred |
| D04 Drew Demo | IDLE / none | Local only, liftgate / pallet-jack experience; unassigned allowed |
| D05 Ellis Demo | IDLE / V05 | PPE, TWIC demo VERIFIED, operating IL / IN / WI |
| D06 Finley Demo | DRIVING / V06 | Team capable, PRIMARY team slot, tracking GOOD |
| D07 Gray Demo | RESTING / V06 | Team capable, SECONDARY slot, independent duty status |
| D08 Harper Demo | IDLE / V08 | Long haul only, avoids El Paso / Laredo, tracking NEEDS_ATTENTION |
| D09 Indigo Demo | RESTING / none | Prior V07 assignment ended; English NONE, dispatcher-contact note |
| D10 Jordan Demo | duty UNKNOWN, availability UNAVAILABLE / none | Restricted synthetic work-authorization NOT_AUTHORIZED record; credential review fixture |

For D10, unavailable is an explicitly set demo operational status, not an automatic conclusion from
a document. Credential coverage: D01 UNKNOWN, D02 US_CITIZEN, D03 PERMANENT_RESIDENT, D04
WORK_AUTHORIZED, D10 NOT_AUTHORIZED; D05 TWIC VERIFIED, D08 TWIC EXPIRED, D06 hazmat credential
PENDING_REVIEW. All are synthetic labels without document numbers / scans. PPE unknown / yes / no is
spread over the fixtures explicitly. Contracted CD01 Morgan Demo → C01 / CV01; CD02 Riley Demo →
C02 / CV02.

### 12.3 Brokers and carriers

| Code | Fictional broker | Profile coverage |
|---|---|---|
| B01 | Cedar Route Demo | GOOD_BROKER, GOOD_RATES, EMAIL_ONLY, APPROVED |
| B02 | Blue Lantern Demo | CALLS_ONLY, TRACKING_REQUIRED, APPROVED |
| B03 | Orchard Mile Demo | MESSAGING_ONLY (TG / WhatsApp), SELECTUS |
| B04 | Copper Trail Demo | NO_REPLIES, CAUTION, DAT |
| B05 | Meadow Signal Demo | NO_EXTRA_PAY, HIGHWAY_ONLY |
| B06 | Paper Kite Demo | NOT_APPROVED, no complete operational approval |
| B07 | Silver Harbor Demo | SUSPECTED_SCAM, explicit DO_NOT_USE for a negative test |
| B08 | Willow Compass Demo | DOUBLE_BROKERING_CONCERN, PENDING review |

Carrier fixtures: C01 `Juniper Wheels Demo`, C02 `Amber Line Demo`, C03 `Maple Transit Demo`, C04
`Quartz Cargo Demo`, C05 `Birch Relay Demo`, C06 `Cloud Road Demo`. C01 / C02 have contracted
resources; C03 is an approved carrier with unknown driver / vehicle; C04 pending; C05 inactive; C06
approved with a caution note. Every broker / carrier has a synthetic contact desk + primary method;
at least two brokers have a backup method and one carrier an after-hours desk.

### 12.4 Facilities and warehouses / cross-docks on the map

The addresses below are **fictional display strings**; city / state and the authored approximate
points give the geography but do not prove that a street / building exists. Every record has a
timezone: IL / WI / TX / TN — America/Chicago, Indianapolis — America/Indiana/Indianapolis, Detroit
— America/Detroit, Columbus / Atlanta — America/New_York, El Paso — America/Denver. Never derive
the timezone from the state alone.

| Code / fictional site | Display street / city-state | Lat, lon (synthetic approximate point) | Rules |
|---|---|---|---|
| F01 Cedar Parts | 101 Demo Dock Lane, Lombard IL | 41.8800, -88.0100 | SHIPPER, dock high, strict appt |
| F02 Lantern Supply | 102 Demo Freight Way, Chicago IL | 41.8500, -87.6500 | SHIPPER / RECEIVER, liftgate |
| F03 Orchard Packing | 103 Demo Loading Court, Milwaukee WI | 43.0400, -87.9300 | SHIPPER, long loading |
| F04 Copper Components | 104 Demo Cargo Lane, Indianapolis IN | 39.7700, -86.1600 | RECEIVER, long unloading |
| F05 Meadow Assembly | 105 Demo Transit Way, Detroit MI | 42.3300, -83.0500 | SHIPPER / RECEIVER, strict appt |
| F06 Paper Kite Goods | 106 Demo Dock Court, Columbus OH | 39.9600, -82.9900 | RECEIVER, POC only |
| F07 Silver Distribution | 107 Demo Freight Lane, Dallas TX | 32.7800, -96.8000 | RECEIVER, dock high |
| F08 Willow Border Depot | 108 Demo Cargo Way, Laredo TX | 27.5300, -99.4900 | RECEIVER; border-area negative scenario |
| F09 Juniper Border Depot | 109 Demo Transit Court, El Paso TX | 31.7700, -106.4800 | RECEIVER; border-area negative scenario |
| F10 Amber Air Cargo | 110 Demo Airfreight Lane, Atlanta GA | 33.6500, -84.4300 | Airport scenario, escort, POC; no real airport access claim |
| F11 Maple Retail | 111 Demo Receiving Way, Nashville TN | 36.1600, -86.7800 | RECEIVER, liftgate required |
| F12 Quartz Goods | 112 Demo Shipping Court, Memphis TN | 35.1500, -90.0500 | SHIPPER / RECEIVER, long loading |
| W01 ModuLoad Demo Hub | 201 Demo Hub Lane, Lombard IL | 41.8700, -88.0200 | BOTH, COMPANY, FREE, FAST |
| W02 ModuLoad Demo Storage | 202 Demo Storage Way, Joliet IL | 41.5300, -88.0800 | STORAGE, COMPANY, PAID, rate unknown |
| W03 Birch Transfer Demo | 203 Demo Transfer Court, Indianapolis IN | 39.7600, -86.1800 | CROSS_DOCK, EXTERNAL, PAID, LOW cost, FAST |
| W04 Cloud Storage Demo | 204 Demo Warehouse Lane, Memphis TN | 35.1400, -90.0400 | BOTH, EXTERNAL, PAID, HIGH cost, SLOW, LOSS / DAMAGE concerns |

F06 has a designated POC, F10 a security / escort contact. A separate negative case removes the POC
link **only inside a test transaction**, never from seeded user data. Every W has receiving and
after-hours contacts. The W04 service-concern tags are fictional internal assessments, not the real
reputation of an address / company.

### 12.5 Twelve shipment scenarios

The mile values are manual synthetic estimates, not measured lengths of these routes. Each scenario
has a broker reference, service type, dated appointments in the site timezone, expected cargo lines,
permissions and provenance. Unknown actual events stay null.

| ID | Scenario / stops | Cargo and miles | Assignment / expectation |
|---|---|---|---|
| S01 | Local direct F02 → F01 | 1 crate 48×40×40 in, 600 lb; 25 mi | B01; V05 / D05 proposal, liftgate + dock high; basic direct, no warehouse |
| S02 | Long direct F01 → F07 | 2 pallets 48×40×48, total 2000 lb; 950 mi | B02; company straight proposal; tracking REQUIRED shows the simulator-only gap |
| S03 | Direct partial F03 → F04 | 2 pallets 48×40×48, total 1600 lb; 300 mi | B03; consolidation ALLOWED; only a candidate for a shared trip |
| S04 | 2 PU → 1 DEL: F01, F02 → F05 | Line A 1 pallet / 700 lb, line B 2 pallets / 1300 lb; 330 mi | B01; one shipment identity, total 3 pallets / 2000 lb, no repeated sum |
| S05 | 1 PU → 2 DEL: F05 → F06, F11 | Line A 2 pallets / 1200 lb, line B 1 pallet / 800 lb; 650 mi | B01; 3 expected pallets; delivery subsets independent |
| S06 | 2 PU → 2 DEL: F01, F03 → F06, F10 | A → F06 2 pallets / 1400 lb, B → F10 2 pallets / 1600 lb; 1100 mi | B03; stable cargo-stop mapping, escort / POC requirement at F10 |
| S07 | External carrier F12 → F07 | 3 pallets / 2500 lb; 450 mi | B01, C01 assignment; CV01 payload fits but dimensions / layout still checked |
| S08 | Carrier details pending F07 → F10 | 4 pallets / 3600 lb; 800 mi | B05, C03; driver / truck null; no fabricated availability / capacity |
| S09 | Warehouse path F03 → F11 via W01 | 6 pallets / 5000 lb; 650 total estimate | B01; commercial stops PU / DEL, the W01 leg plan separately; stock stays zero before a receipt |
| S10 | Cross-dock path F01 → F12 via W03 | 4 pallets / 3200 lb; 550 mi | B03; cross-dock handling draft, fees unknown, no automatic financial entry |
| S11 | Restricted area F07 → F08 (variant F09) | 2 pallets / 1800 lb; 430 mi (F09 variant 650 mi) | B01; the D08 proposal shows the border-area conflict; the Dallas origin is allowed |
| S12 | Incomplete / over-capacity draft F02 → F04 | weight = null, cargo 210×95×95 in; 190 mi | B06; V01 fails geometry, V04 unknown payload; the draft saves, approval is blocked |

For S07 the first-slice fit stays UNKNOWN until layout verification, even when the total payload
fits. A pallet count never guarantees a fit. S09 / S10 get no fictitious commercial delivery /
pickup to imitate a receipt. Until Phases 4–7 they are a **description / plan of legs**, not a
working warehouse workflow; after those phases the scenarios run through actual domain commands in
a separate demo run.

Common cargo defaults for S03–S11 where dimensions are not specified: each pallet is 48×40×48 in
**synthetic**, stackable = UNKNOWN; totals are never duplicated between stops. S02 tracking
required, S06 escort and S12 broker not approved are intentional blockers; not all 12 examples are
expected to be ready.

Additional variants come from a test factory, not from damaging the seed: FTL with unknown co-load
permission; 14 pallets / 7 spots without stacking approval; a paid warehouse without a rate; an
expired credential; a missing backup phone; the 101st broker in a picker; two admins editing
concurrently; a team with one driver; overlapping assignments.

## 13. Seed, clock and working with Excel

### 13.1 CLI contract

```text
python -m app.seed_scenarios --dataset resource-demo-v1 --base-date 2027-01-11 --dry-run
python -m app.seed_scenarios --dataset resource-demo-v1 --base-date 2027-01-11 --apply
python -m app.seed_scenarios --dataset resource-demo-v1 --verify
python -m app.seed_scenarios --dataset resource-demo-v1 --emit-sql resource-demo-v1.sql
```

- `--dry-run` — manifest / counts / validation without writes; the default is a dry run.
- `--apply` — an explicit operator action with a demo-environment and organization guard, in one
  transaction; no start-up seed or import side effect. Hosted mode additionally needs
  `--allow-hosted`.
- Stable IDs, the seed version and the base date are recorded in the manifest. Changing the base
  date on a re-run does not move stored appointments / events; that needs a new scenario version
  or a separate explicit procedure, never a reset / overwrite.
- Missing rows are created; existing edits / contacts / statuses / credentials are never
  rewritten. A partially present dataset is reported as created / existing; conflicts are never
  cured by a silent overwrite.
- Do not use count-based shortcuts ("10 drivers exist, so no seed is needed"). Check the concrete
  manifest IDs / relationships.
- The dry-run report contains only synthetic codes / counts. `--verify` never prints contact
  values, even if the user already changed a fixture.
- Tests use their own scope / schema / transaction. Never reset `tms_demo` or Supabase.
- The baseline `app.seed_demo_clean` stays compatible; it never starts creating all the new
  scenarios on an old installation by surprise.
- Local seed first. A hosted synthetic apply is a separate deployment step under ADR 0007 after the
  local gate.

### 13.2 Time and current states

Fixture clock: a configurable base date and an explicit `demo_as_of` (base date 09:00
America/Chicago). The UI shows "Demo as of …" and never presents future or historical appointments
as today's actual loads. List filters for the demo dataset use the same anchor; sign-in and session
expiry stay in real UTC.

Recorded status snapshots (D02 / V02, the V06 team) are synthetic resource state events with a
synthetic source and timestamps from the anchor. They create no pickup / delivery or inventory
events. Planned assignments after `demo_as_of` do not become current. The current projection takes
an explicit `as_of` (the "Demo clock" switch); the two time scales are never mixed silently.

### 13.3 Excel as a source of process ideas

The raw workbooks were not read for this plan. The patterns already documented in spec §2 are
enough: multi-PU, different pallets / spots, mixed service, notes, trip summaries. The request
allows taking ideas from Excel but does not ask to copy cells.

Any additional local analysis uses the read-only parser with `IMPORTANT DISPATCH INFO` excluded
**before its cells are read**, preferably the owner-run dry run with the shareable report of
ADR 0010. Raw values never go to tool output, logs, Git or an external service. Fixtures get new
names, phones, addresses, IDs and amounts independent of the original; renaming a company while
keeping its real address / contacts is not allowed. Historical import / review / commit is a
separate milestone, not a directory seed.

## 14. Implementation order: small complete slices

Every slice: schema / migration → service / permissions → API → UI → tests → explicit demo →
status. Do not create runtime scaffolds of all future modules in advance. New Alembic revision
numbers follow the **actual head**, never an assumed free number. Existing migrations are never
rewritten.

### R0 — Current baseline and fixes from the previous review

**Scope:** repo / docs, `shipments.py`, `users.py`, importer, shipment UI, tracking.

1. Read all spec / status / ADRs; check the actual branch / head / schema without secrets.
2. Describe the remaining Phase 1 gates explicitly; check code, the local installation and the
   hosted stand separately. Do not repeat bootstrap or seed without need.
3. Fix the dry-run `trip_groups` KeyError on a blank row inside a SUM range with a synthetic
   regression test; do not read real Excel to reproduce it.
4. Shipment dirty guard, status actions without losing the draft, edit rights separate from
   transition / history rights; the existing delivered → closed UI bug.
5. Keep stable cargo line / reference IDs; a nested diff update instead of delete / recreate.
   Version conflict / retry tests including cargo-stop reorder.
6. Last-admin concurrency guard + versioned user edits; two concurrent transactions.
7. Do not replace the formal delivered / closed status with an unconfirmed delivery; until the
   execution module exists, mark manual demo states and record transition gates in an ADR. No fake
   actual events to pass a check.
8. Tracking advance idempotency; a stable route snapshot per session; concurrent starts → a
   controlled 409, not a generic database-unavailable error.
9. Remove the 100-record truncation from selectors and keep the current (also inactive) selected
   value; batch list / detail queries; a shared command helper after regression tests.
10. Update README / status / data dictionary / contributor guide: current facts separate from
    history.

**Gate:** backend / frontend checks; PostgreSQL migrations fresh + repeat + metadata; targeted
regression / concurrency tests; no lost existing edits / IDs.

### R1 — Directory sections and site profiles (Phase 1 resources)

**Scope:** reference models / services / routes; additive site-profile migrations; navigation /
role-filtered parties; equipment form.

- Company Fleet tabs Trucks / Drivers; Carriers / Brokers; Facilities; Warehouses & Cross-docks;
  legacy views for other roles / cities / profile settings.
- Typed site / warehouse profiles on locations, ownership / fee mode, party links.
- Main truck fields: cargo dimensions / payload; legacy gross / nominal fields hidden from the
  primary capacity UI while their data stays. Same-org composite links.
- Search / sort / pagination / server filters; deep links to the current record are kept.

**Gate:** the same party with two roles without duplicates, the same site with several
capabilities, unknown fields preserved, own / external and paid / free independent; legacy routes /
records intact.

### R2 — Contacts and structured traits (Phase 1 resources)

**Scope:** contact / feature models + migrations, typed schemas / catalog definitions, permission
serializers, editor sections / search filters.

- All catalogs of §5 / 6 / 8, primary / backup, POC, channel rules, counts.
- Fields with different meanings are separate typed controls, not 60 unconstrained booleans.
- Scoped sensitive credentials; audits without value leakage; date / source / notes.
- Add / modify contacts without automatic messaging; archiving keeps history.

**Gate:** null / no / yes / count validation, exclusive flags, primary uniqueness, cross-org and
read-only denial, sensitive fields absent from unauthorized responses.

### R3 — Resource statuses and crew assignments (Phase 1 → Phase 4 boundary)

**Scope:** a resources domain service / router; migrations for status events and crew intervals;
a separate projection; UI assignment dialog / history.

- SOLO / TRUE_TEAM, optional assignment, change / end, future vs current.
- Driver duty vs vehicle movement vs service status; stale / as-of labels.
- Interval conflicts serialized transactionally; commands idempotent / versioned.
- Tractor / trailer coupling as sub-slice R3b; the driver belongs to the crew of the power unit and
  cargo capacity comes from the coupled trailer. No trip / local-task runtime before its Phase 4 / 6
  milestone.

**Gate:** simultaneous assignment requests cannot double-book; two drivers on one TRUE_TEAM valid;
three invalid; team resting / driving at the same time valid; reassignment history and both cards
agree; no fabricated shipment events.

### R4 — Synthetic directory pack and map (Phase 1 acceptance)

**Scope:** a standalone explicit seed module + synthetic fixtures / manifest; separation of map /
geocoding storage; UI filters for the dataset / demo clock.

- Create the §12.1–12.4 targets and contacts / traits / status fixtures after the R1–R3 schemas.
- Dry run / apply / verify of §13; a preservation test for an edited existing fixture.
- Map pins persist with source / precision labels; all 16 sites can be inspected; the no-token
  fallback is separate from the actual map gate; geocoder no-match / permission guards.
- Own / external, paid / free, a carrier without drivers, unknown dimensions, two phones.

**Gate:** manifest complete, a repeated seed creates no duplicates / overwrites; local UI tasks
performed; coordinates persist; the configured map renders; no raw Excel involved.

### R5 — Shipment scenario pack and resource requirements (Phase 2)

**Scope:** shipment requirements / carrier assignment migrations + service / API / UI; stable cargo
identities from R0; scenario factory S01–S12.

- Distance source / manual estimates, resource / carrier proposals, feature comparisons.
- Multi-PU / DEL disjoint quantities, booking versus readiness, site restrictions.
- Explicit source / permissions / missing measures; no operational trips / custody yet.
- S09 / S10 future workflow descriptions live in the fixture manifest; the UI shows the planned
  warehouse path clearly, without pretend receiving buttons.

**Gate:** all 12 scenarios representable, intended blockers match §12.5, a carrier-only assignment
is allowed as incomplete, no shipment duplication, no stock.

### R6 — Operational execution after the foundation (master spec Phases 3–7)

Not part of one directory change. Its own sequential gates:

1. Phase 3: finish importer staging / review / matching; a local raw commit only for a separately
   reviewed selection; public fixtures need no historical import. If the synthetic demo moves on
   without a historical import, record the deferred gate and its reason; do not call Phase 3 done.
2. Phase 4: local tasks / transport legs / resource reservation without double booking; actual
   arrival / pickup commands, independent status histories.
3. Phase 5: receipt / HU / inventory ledger; S09 expected → received; partial / hold.
4. Phase 6: trips / stops / allocations, segment capacity, permissions, assigned crew, manual
   planning first; S03 / S09 / S10 full route and conservation of disjoint cargo.
5. Phase 7: loading / dispatch / delivery / POD, confirmed actuals, exception recovery; never an
   automatic delivered from simulated GPS or crew status.

**Gate:** master T09 / T14 / T15 / T26 / T27 / T33 / T37 and the golden E2E; warehouses /
cross-docks become operational only after this evidence. Finance / optimizer / HOS integrations are
not added as if ready at this stage.

## 15. API / UI contract

### 15.1 API

Keep `/api/v1` and the current auth / CSRF / Origin / RBAC. Implemented endpoints:

| API family | Action / contract |
|---|---|
| `/directory/parties?role=BROKER\|CARRIER` | role filter + pagination / search / approval / tag filters; the same party identity |
| `/directory/trucks`, `/directory/drivers` | ownership / status / features / assignment filters, `as_of` |
| `/directory/sites?view=facilities\|warehouses` | profile view over the location identity; capability / ownership / fee filters |
| `/locations/{id}/site-profile`, `/parties/{id}/profile` | versioned profile read / write |
| `/contacts?owner=party:\|location:\|driver:`, `/contacts/{id}`, `/contact-links/{id}` | typed scoped relationships; versioned commands; per-role value access |
| `/feature-definitions?scope=VEHICLE\|DRIVER\|PARTY\|LOCATION` | server-provided labels / types / allowed values; the client never defines rules |
| `/traits?target=vehicle:\|driver:\|party:\|location:` | validated aggregate update; enums / exclusivity / counts |
| `/drivers/{id}/credentials`, `/drivers/{id}/areas` | restricted endpoint + sanitized projection; city / state rules |
| `/resources/crew-assignments` (+ `/activate`, `/end`, `/cancel`, `/reassign`) | draft / plan, activate, reassign, end; version + Idempotency-Key |
| `/resources/status-events`, `/resources/{vehicles\|drivers}/{id}/state` | explicit effective time / source / reason; corrections linked, history retained |
| `/resources/couplings` | tractor / trailer intervals |
| `/resources/demo-clock` | dataset and `demo_as_of` of the synthetic pack |
| `/shipments/{id}/requirements` | versioned load requirements |
| `/shipments/{id}/carrier-assignments` (+ `/accept`, `/cancel`) | versioned responsibility history; optional external resource details |
| `/shipments/{id}/resource-check` | read-only proposed fit with issues; not an actual dispatch |

Lists are server-paginated with a sort allowlist and no unbounded `.all()` over the whole history.
Services own transactions; routers own validation / auth.

Conflict / overlap / stale → 409 with a structured code; another organization → 404; an
unauthorized write → 403; an invalid payload → 422. Domain constraint errors are never masked as
503. Correlation IDs without sensitive exception text. An idempotent replay re-checks current
permissions; receipts never return sensitive fields to a user whose rights were reduced.

### 15.2 UI

- Dense tables with filters kept in the URL; search by name / code / contact only with permission;
  columns cargo L×W×H, payload, service / movement, assigned crew, availability.
- Drivers list: status, truck or Unassigned, Solo / Team, operating scope, avoided areas; work
  authorization never in the general table.
- Detail sections: Overview / Capabilities / Contacts / Assignments / History. Site detail:
  Address & Map / Rules / Contacts; Warehouse: Ownership & Fees.
- Shared dirty guard: menu, tab / entity change, browser Back / Forward, reload, status / clone
  commands; a conflict reload never wipes a draft without an explicit action.
- Pickers with searchable paging, the current inactive option visible, no first-100 trap.
- Unknown / Unavailable / Unassigned are different texts, not only different colours.
- Viewing history is not blocked by a disabled fieldset for read-only users when history is
  allowed. Add / edit controls are separate from read-only controls.
- A manual status update shows its effective time / source. The team dialog chooses two drivers and
  shows conflicts / availability before confirmation.
- Empty / loading / error / retry / stale states; keyboard navigation; a 390 px viewport.
- Operational fit explanations in UI language, for example `Liftgate required at delivery`,
  `Driver avoids Laredo, TX`, `Payload unknown`, `Crew member missing`.

## 16. Acceptance matrix

Tests run on synthetic data, on real PostgreSQL for relational / concurrent gates. Every ID links to
test or manual evidence in the [implementation status](IMPLEMENTATION_STATUS.md). An existing green
baseline does not mean these gates passed.

| ID | Check | Expectation |
|---|---|---|
| R-T01 | Read-only vs Dispatcher vs Admin, another organization's UUID | Server-side denial / redaction; not only a hidden button |
| R-T02 | BROKER + CARRIER party | Two role views, one identity, shared contacts without duplication |
| R-T03 | FACILITY + WAREHOUSE + CROSS_DOCK site | One location, independent capabilities, no stock |
| R-T04 | COMPANY + PAID and EXTERNAL + FREE warehouse | Both allowed; an unknown fee amount stays null |
| R-T05 | Driver without a vehicle / vehicle without a driver | Kept, Unassigned visible |
| R-T06 | Two drivers on one vehicle | TRUE_TEAM valid; SOLO with two invalid |
| R-T07 | Team with a duplicate driver / 3 drivers / 1 driver at activation | 422 / 409; a draft with a missing crew member explicitly incomplete |
| R-T08 | One driver on two vehicles at once | One commit, the other a conflict; real concurrent PG test |
| R-T09 | Two crew groups on one vehicle | Overlap blocked; adjacent intervals allowed |
| R-T10 | Future assignment / actual activation | The future does not change current / status; activation is a separate command |
| R-T11 | Reassign + retry | One change, the old interval kept, both cards agree |
| R-T12 | Vehicle in transit; one team driver resting | Valid; the other driver's duty is not rewritten |
| R-T13 | Vehicle maintenance | New confirmed use blocked; history / old crew not erased |
| R-T14 | Null payload / dimensions / nominal length only | Draft allowed; fit UNKNOWN, no inferred capacity |
| R-T15 | V11 tractor + V12 trailer | Cargo measures only from the trailer; no sum of two capacities |
| R-T16 | Straps Yes / No / Unknown + count | Cross-field rules of §5; null ≠ 0 |
| R-T17 | Hard / soft, good / bad tracking, exclusive channels | Typed alternatives; invalid combinations rejected |
| R-T18 | D01 two phones / deactivate the primary | Identity unchanged, backup kept, explicit new primary |
| R-T19 | Sensitive driver fields | Absent from unauthorized detail / list / search / receipts / export / logs |
| R-T20 | POC-only site without a designated contact | Completeness issue; corrected after adding a POC |
| R-T21 | D08 to Laredo / El Paso vs Dallas | Area conflict for the listed cities; not the whole of TX; transit UNKNOWN |
| R-T22 | Tracking-required broker + simulator | The real-tracking requirement is not satisfied; the simulated source is visible |
| R-T23 | 2 PU → 1 DEL / 1 PU → 2 DEL | One shipment, disjoint cargo mapping, totals without doubling |
| R-T24 | Shipment notes edit | Existing cargo / ref IDs unchanged |
| R-T25 | Unsaved shipment → status / navigation / history back | No silent loss; confirmation / save flow |
| R-T26 | Contracted carrier without driver / truck | An incomplete responsibility assignment is allowed, null kept |
| R-T27 | External resource of another carrier / organization | Link rejected |
| R-T28 | S09 / S10 warehouse plan | Creates no receipt / inventory / fees; phase-gated execution |
| R-T29 | Map seeded with 16 sites → refresh | Coordinates / source / precision persist, markers inspectable |
| R-T30 | Fake address without a geocode result | No fake success; the authored point clearly separate |
| R-T31 | Temporary geocode result → save | Persistence blocked unless a permitted storage path; no paid auto-enable |
| R-T32 | The 101st broker / location / vehicle | The picker finds and selects it; an inactive linked option stays visible |
| R-T33 | Seed twice + an edited fixture | No duplicates, no overwrite, the manifest reports divergence |
| R-T34 | Seed dry run / non-demo environment | Zero writes / guarded refusal, no credentials output |
| R-T35 | SUM with a blank row | Dry-run report without a KeyError, raw file not modified |
| R-T36 | Two admins demote each other concurrently | At least one active admin remains |
| R-T37 | Tracking advance retry / route edit | One step per key; the session route stable / revision explicit |
| R-T38 | Archive a resource / contact | Historical links kept; current commitments handled explicitly |
| R-T39 | Fresh migrations + repeated upgrade + metadata compare | Actual PostgreSQL pass; no start-up create_all / reset |
| R-T40 | Main UI desktop + 390 px + keyboard | Core forms / filters / assignment / contacts / history usable |
| R-T41 | Fixture `demo_as_of` vs wall clock | Consistent current crew / list dates; sessions still real UTC |
| R-T42 | S12 invalid geometry / unknown weight / not-approved broker | Correct separate issues; saving a draft allowed |

Required checks per milestone: backend Ruff check / format, mypy, targeted + regression pytest;
frontend lint / typecheck / test / build; a real PostgreSQL migration / integrity gate; browser
checks of new user flows. Skipped / not-run checks stay explicitly skipped / not run. Performance
comparisons use representative synthetic data and query counts, never invented latency promises.

## 17. Further useful features (PROPOSED, after the main scope)

1. Availability until / from and a dated maintenance reason; no invented HOS engine.
2. Expiring credential reminders inside the UI; no automatic messages.
3. Saved views: `Unassigned trucks`, `Drivers resting`, `Liftgate available`, `Team ready`,
   `Needs profile review`, `POC missing`, `Warehouse fees unknown`.
4. Facility opening hours / appointment timezone, parking / overnight access, gate instructions;
   unknown hours never mean 24/7.
5. Site service-time estimates separately for loading / unloading, actual dwell later.
6. An equipment count checklist before departure with dated evidence; no automatic dispatch.
7. User-visible change history and freshness review dates for subjective tags.
8. Clone a reference profile as a new identity without copying verification, actual statuses,
   sensitive documents or active assignments.

These additions are no reason to postpone R1–R5 or to widen their scope silently.

## 18. Open decisions and safe defaults

| Question | Default until clarified |
|---|---|
| Local radius / long-haul minimum miles | null; the preference is shown, a threshold comparison is UNKNOWN |
| Full list of border areas / radius / transit | Explicit El Paso / Laredo + a user-editable city list; transit UNKNOWN |
| Whether broker / site tags block a specific action | Hardness only from an explicit policy; subjective tags are warnings |
| Exact meaning of No extra / Highway only beyond the demo | The §8 labels + notes; no automatic financial / onboarding integration |
| Role access to sensitive driver fields and contacts | The §9 matrix; an explicit policy, no public defaults |
| Real documentation / regulatory requirements | Never defined by demo flags; a separate assessed workflow |
| Existing Mapbox account storage / billing configuration | Authored demo pins; no permanent API mode auto-enabled |
| Cross-owner crew assignment exceptions | Not activated without an explicit operational agreement |
| Historical import phase deferred for the synthetic workflow | Record the gate decision before R6; never declare it done |

POC only and No border areas **are already clarified by the owner**; do not ask about their core
meaning again. Local dependency downloads need no new permission. Real integrations / messages /
data need separate permissions.

## 19. Implementation brief

```text
Read CONTRIBUTING.md, the entire docs/TMS_MASTER_SPEC.md, README.md,
docs/IMPLEMENTATION_STATUS.md, all docs/decisions/, and
docs/RESOURCE_DIRECTORY_DEVELOPMENT_PLAN.md.
Implement the next unfinished R0–R5 slice of the resource-directory plan.
Start by inspecting current code and the actual DB revision without printing secrets.
Explicitly review remaining Phase 1 gates. Preserve existing functions, IDs,
records, edits and credentials; no reset, destructive migration, automatic seed,
historical import, deployment or external messaging.
Use additive PostgreSQL/Alembic migrations, same-org composite FKs, server-side
permissions, idempotent commands, optimistic versions and concurrent PG tests.
Drivers and vehicles are independent; derive current assignments from one
history-aware crew model, supporting one solo driver or exactly two true-team
drivers. Keep service, movement, duty and availability statuses independent.
POC only means designated point of contact. No border areas means avoiding
specified near-border cities such as El Paso and Laredo, not banning Texas.
Use cargo-space dimensions and payload for truck fit; retain legacy nominal/gross
fields without using them as capacity. Unknown remains null.
Implement all requested structured features, counts, contacts and scoped traits
for the current slice. Do not fake future custody/trip/execution functionality.
Only explicit, deterministic synthetic seed after relevant schema/API/UI gates;
use resource-demo-v1 manifest, dry run first, preserve edited fixtures on rerun.
Map demo points are authored approximate locations, not verified addresses.
Do not store temporary geocoding results or auto-enable paid provider modes.
Run appropriate backend/frontend checks, real PG gate and targeted browser flows.
Update implementation status with commands, actual results, limits and next slice.
Report what is implemented separately from what remains only planned.
```

### 19.1 Current brief (2026-12-18)

```text
Read CONTRIBUTING.md, README.md, docs/TMS_MASTER_SPEC.md, docs/IMPLEMENTATION_STATUS.md
(milestones and "Current state" first) and docs/decisions/ through ADR 0025.
R0–R6 and the stabilization (migrations 0022–0023; shared custody, freight-rule, replay and
unsaved-change guards) are on main and the hosted stand. Do not start Phase 8 while the gates marked
Open in the milestone table are unreviewed; Phase 3b stays deferred.
Keep: additive migrations only (never rewrite an applied one), RLS on every new table,
custody counted through app/custody.py, publish/dispatch rules through app/dispatch_rules.py,
access checks before any idempotent replay, editors registered with app/unsaved.ts.
No reset, downgrade on a kept database, automatic seed, historical import, deployment or
remote database change without the owner's explicit approval for that batch.
Report locally verified results separately from the unverified hosted state.
```

