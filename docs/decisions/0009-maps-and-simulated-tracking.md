# ADR 0009 — Maps and simulated tracking providers (Phase 2b)

Date: 2026-12-15. Owner decision: there are no MacroPoint, Trucker Tools or ELD business
accounts, so the connections are **simulated**; the map is **Mapbox**; geocoding is allowed
only for synthetic demo addresses.

- Locations: `address_line`, `postal_code`, `latitude / longitude` (both or neither),
  `geocode_status` and `geocode_source`. Address geocoding later moved to the US Census
  Geocoder on the server (ADR 0012); authored demo points are `DEMO_POINT` (ADR 0018).
- Map: Mapbox GL JS from the Mapbox CDN (no npm dependency) with a public, URL-restricted
  token. The planned route is straight lines between stops unless a truck route was
  requested (ADR 0011).
- Tracking: `tracking_sessions` (one active per shipment) and `tracking_events`
  (PING / ARRIVED / DEPARTED, coordinates, ETA). `external_id` is unique per session, so a
  repeated delivery does not duplicate an event; the raw provider payload is kept in `raw`.
- Adapters in `app/tracking_providers.py`: MacroPointSim, TruckerToolsSim and EldSim have
  different payload shapes and a common `normalize` into one event model. A real adapter
  replaces `simulate` / `payload` with an API or webhook client.
- "Receive next update" simulates an incoming webhook; event times use a simulated clock
  from the session start (30-minute steps). It is not GPS, HOS or legal evidence. The
  simulator is hidden in the UI until real tracking is planned.
- No driver personal data (phones) is stored by tracking.
