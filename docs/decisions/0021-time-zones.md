# ADR 0021 — Time zones: facility time from the map, a display zone for everything else

Date: 2026-12-17. Status: accepted prototype implementation decision.

## Context

Pickup and delivery appointments are agreed in the facility's local time. Until now the zone of
a facility was typed by hand or guessed from the state, which is wrong in split states (El Paso
is Mountain time in Texas, the Florida panhandle is Central). Local Schedule worked in UTC, and
other screens showed times in whatever zone the browser had. Dispatchers work across zones and
need to see the clock of the zone they care about.

## Decision

- **A site's zone comes from its map point.** When a location has coordinates (geocoded address
  or a demo point), its zone is looked up offline with `tzfpy` (timezone-boundary-builder
  polygons, ODbL data; no network call). Without a point, a zone someone entered is kept; without
  that, a state that lies in one zone gives that zone; otherwise the zone stays unknown.
  `app/timezones.py` holds the rule; location responses carry `timezone` and `timezone_source`
  (`MAP`, `ENTERED`, `STATE`). Sites saved earlier get their zone from the map when read and keep
  it when next saved, so no data migration is needed.
- **Facility times are in the facility's zone.** An appointment at a stop with a site always
  uses the site's zone; a zone typed for such a stop is ignored. A stop without a site still
  needs a typed zone. Stop confirmations, trip loading and delivery events, warehouse receipts
  and local tasks (the zone of the first pickup site) are entered and shown in that local time,
  with the zone's short name ("08:00 CST").
- **Everything else follows the header clock.** A clock in the top bar shows the current time;
  its list picks the display zone (US zones, UTC, London, Paris, Kyiv and the device's own).
  The choice is kept per browser. It applies to times not tied to a facility: audit and upload
  times, published plan revisions, resource status times, the Local Schedule day boundaries.
- US zones read the clock in 12 hours with AM / PM ("Jan 14, 8:00 AM CST"); other zones in 24
  hours. Date-and-time input fields follow the device's own setting.
- Instants are still stored in UTC (`timestamptz`); facility wall-clock values keep their zone
  next to them, as before.

## Consequences

`tzfpy` (about 2.5 MB, wheels for Windows, Linux and macOS) becomes a runtime dependency of the
API. A zone typed on a mapped facility is replaced by the map's zone when the site is saved.
