# ADR 0011 — Truck routes through the HERE Routing API v8

Status: ACCEPTED for the test stand, 2026-12-16.

## Context

The owner postponed tracking (the MacroPoint / Trucker Tools / ELD simulators are hidden in
the UI with `TRACKING_ENABLED = false`; tables and API remain). The priority is a route on
the map with the fewest miles that respects the truck type (Sprinter … 53'), bridges and
clearances, weight, tolls, hazmat and regulated freight.

Mapbox Directions supports only max height / width / weight, without hazmat or toll costs.
The owner created a HERE account (Limited plan) and added the key to Vercel as
`TMS_HERE_API_KEY` (Sensitive). The key never reaches the browser, Git or API responses.

## Decision

1. `POST /api/v1/shipments/{id}/road-route` (Admin / Dispatcher, CSRF) requests HERE
   `transportMode=truck` routes for the `short` (fewest miles) and `fast` modes in parallel;
   `departureTime=any`, `currency=USD`. Intermediate stops are `via` points.
2. Vehicle classes (PROPOSED, typical catalog values, not measurements of specific units):
   Cargo van, Sprinter high roof, Small straight 16', Box truck 26', Tractor + 53'. Height /
   width / length are sent in cm and weight in kg. When a vehicle with GCWR / GVWR is chosen,
   its recorded weight is used.
3. Hazmat: the US DOT class maps to `vehicle[shippedHazardousGoods]` (1 explosive,
   2.1 / 2.2 gas, 2.3 poisonousInhalation, 3 / 4 flammable, 5 organic, 6 poison,
   7 radioactive, 8 corrosive, 9 other).
4. Alcohol, cannabis and hemp do not change routing; they are rules by stop state:
   interstate cannabis (adult-use is Schedule I; state-licensed medical is Schedule III since
   04.2026, but interstate only between DEA registrants) → BLOCK; intrastate → WARN; hemp
   and alcohol → WARN about documents / licences; hazmat → WARN about the CDL H endorsement.
5. Nothing is stored: a route is advice, not a plan or a permit. The response contains
   miles, time, tolls, HERE notices about violated restrictions and the geometry
   (≤ 1,500 points).
6. Vercel function `maxDuration` 30 s; HERE timeout 8 s per request.

## Limitations

- Coverage of local restrictions depends on HERE data; the result is advisory.
- HOS, fuel, oversize permits and saving the chosen route are not implemented.
- HERE Limited plan: roughly 1,000 requests a day; one calculation costs 2 requests.
