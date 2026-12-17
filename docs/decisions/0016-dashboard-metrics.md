# ADR 0016 — Overview page: week / month, miles, RPM, dispatchers, drivers, warehouse

Status: accepted for the prototype (2026-12-16). Owner request: week and month charts of
miles and RPM, dispatcher statistics (dollars, RPM), driver earnings and miles, load counts
and warehouse costs per load.

## Decision

- New data (migration `0011_stats`):
  - `shipments.loaded_miles` + `miles_source` (MANUAL / RATECON / ROUTE). Unknown = null.
  - `trips.miles` — all trip miles (including deadhead) for per-mile driver pay.
  - `drivers.pay_type` (PER_MILE / PERCENT / FLAT_PER_LOAD) + `pay_rate`. Without terms both
    are null; earnings then show "not set" rather than $0.
  - `shipment_charges.direction` RECEIVABLE / PAYABLE; new payable kinds `WAREHOUSE` and
    `OTHER_COST`.
- `GET /api/v1/dashboard?period=week|month` computes the current period and the previous
  period of the same length.
- Definitions (also shown in the UI):
  - a load's date = the first active pickup appointment, otherwise `created_at`;
  - loads = BOOKED / ACTIVE / DELIVERED / CLOSED; DRAFT is not counted; CANCELLED only as TONU;
  - revenue = receivable charges; RPM = revenue / loaded miles, only over loads with miles
    (coverage "N of M have miles" is shown);
  - dispatcher = the user who created the load (there is no separate dispatcher field yet);
  - driver = the trip driver; only CONFIRMED loads count; miles = `trips.miles`, otherwise
    the sum of loaded miles (marked `*`).
- Miles come from a rate con (the parser looks for "Miles: 1,245" / "612 mi"), from the
  "Save N mi as loaded miles" button of the truck route, or manually on the load panel.
- UI: KPIs with the delta to the previous period, three separate charts (revenue and miles
  as bars, RPM as a line with gaps), no dual axes, one brand colour, hover tooltips and a
  "Table" switch. Dispatcher / driver / warehouse tables with inline bars.

## Limitations

- Driver pay is a simple model (one rate); bonuses, deductions and detention pay are not.
- Periods are in UTC; the organization's local time zone is not configurable yet.
- Historical Excel data is not imported (Phase 3b waits for the dry-run report).
