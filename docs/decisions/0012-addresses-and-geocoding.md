# ADR 0012 — Full addresses; coordinates only from address geocoding

Status: ACCEPTED, 2026-12-16.

## Context

Owner: addresses are always entered as street, city, state and ZIP; coordinates come from
the address and are never typed in; the map and route are not computed without proper
addresses.

The UI previously allowed manual coordinates and a Mapbox search in the browser. The Mapbox
and HERE terms allow storing geocoding results only on paid "permanent" plans.

## Decision

1. Facility: street address, city, state and ZIP (`12345` or `12345-6789`) are required;
   an optional `address_line2` (suite / dock / building) is not geocoded. City and
   Unresolved locations have no street and do not appear on the map.
2. The API no longer accepts latitude / longitude / geocode_*: the server geocodes the full
   address with the **US Census Geocoder** (free, no key, public-domain data whose results
   may be stored; US only). Statuses: GEOCODED, NOT_FOUND, FAILED (the service did not
   answer), NONE (incomplete address), MANUAL (legacy records only) and DEMO_POINT
   (authored synthetic points, ADR 0018).
3. Geocoding runs again only when the address changed (case- and space-insensitive
   comparison, ZIP by its first 5 digits).
4. `mappable` = a full address and GEOCODED (or DEMO_POINT). The shipment map and
   `road-route` require it for every stop; otherwise 422 `ROUTE_NOT_MAPPABLE`.
5. Migration `0009_addresses`: column `address_line2`, a widened
   `ck_locations_geocode_status_valid`, `ck_locations_postal_code_format` NOT VALID
   (old rows do not block the migration).
6. Demo warehouses use public addresses of city halls (Chicago City Hall, Lombard Village
   Hall, Detroit municipal center) with coordinates fetched once from Census; the demo
   shipment CB-DEMO-1 starts at "Chicago demo shipper".

## Limitations

- Census interpolates a point along the house-number range; new buildings may not be found
  (NOT_FOUND) and the address then needs checking. There is no manual pin.
- Canada and Mexico are not supported.
