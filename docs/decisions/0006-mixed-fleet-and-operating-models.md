# ADR 0006 — Mixed fleet, carriers and independent operating models

Date: 2026-12-15. Requirement scope **CONFIRMED** by the owner; the schema / UI below is a
**PROPOSED engineering implementation** for the next Phase 1 slice.

Confirmed: 52-ft trailers, straight trucks of nominal 22–26 ft with any interior length of
200–322 in, small straights, Sprinters and cargo vans. This does not limit the whole fleet
to 200–322 in. Confirmed operating models: direct partial, warehouse consolidation and the
ordinary multi-stop load; warehousing is optional. Warehouse handling / consolidation /
storage costs are separate from linehaul. Formulas and rates are not defined and are not
invented.

Phase 1 implements resources: many carriers as parties with the CARRIER role; drivers and
vehicles with COMPANY / CONTRACTED ownership, a nullable carrier relation in drafts and a
mandatory carrier for CONTRACTED. A driver has no dimensions; a vehicle has its own unit
measures and an optional profile template. Relations are scoped to the organization in the
service layer and by composite PostgreSQL foreign keys. New relations require an active
CARRIER or an active equipment profile. Existing links are not removed on deactivation.

A profile is a reusable template; a vehicle is a specific unit. Changing the profile does
not overwrite unit measures. Capacity confidence UNVERIFIED / CATALOG / UNIT_CONFIRMED, a
source note and a reviewed date are explicit; a web catalog is never marked unit-confirmed.
One review status for the whole set of measures is a limitation of this slice; planning
will need per-field evidence / snapshots. The registry does not prove availability or an
allowed dispatch.

The prototype does not derive HOS / CDL / ELD applicability from category, length or
payload. Regulations, clocks and an ETA engine are later planning milestones after the
domain gates. The maps requirement is recorded in the spec. Reference sources:
`docs/US_EQUIPMENT_AND_REGULATIONS.md`.

This milestone adds no placeholder shipment / custody / finance / ETA modules. Current
behaviour and actual test results are recorded in the implementation status.
