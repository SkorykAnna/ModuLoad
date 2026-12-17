# US equipment and time rules: reference sources

Checked 2026-12-15. This is source research for ModuLoad, not a certification of any unit,
carrier or legal compliance. Model years, roof / wheelbase / body / upfit options have
different usable dimensions and payloads; never apply the maxima of different
configurations to one vehicle.

## Public catalog examples

| US configuration example | Interior L × W × H, in | Payload, lb | Source / limits |
|---|---|---|---|
| Penske 12-ft small box | 144 × 78 × 73 | up to 3,100 | Typical rental fleet, not a specific unit |
| Penske 16-ft small box | 192 × 91 × 78 | up to 4,300 | Typical rental fleet |
| Penske 22-ft box | 263 × 97 × 97 | up to 10,000 | Nominal 264 in ≠ interior 263 in |
| Penske 26-ft box | 311 × 97 × 97 | up to 10,000 | Nominal 312 in ≠ interior 311 in |
| Sprinter WORKER, 144-in wheelbase, standard roof, MY2027 lineup | 133 × 70 × 68 | 4,211 | GVWR 9,050; wheelhouse width 53; rear door W / H 61 / 61 |
| 52-ft trailer | unknown × unknown × unknown | unknown | The owner confirmed nominal 624 in, not the manufacturer or usable capacity |

Penske states that the specs of its typical rental fleet vary by make / model / year:
[US fleet dimensions](https://www.pensketruckrental.com/trucks-and-vans/).
These examples do not describe all commercial straight trucks. For example,
[Penske CDL commercial box trucks](https://www.pensketruckrental.com/commercial-truck-rental/commercial-trucks/medium-duty-trucks/22-26-foot-box-truck-cdl-required/common-questions)
list different payload limits; a typical length alone does not define payload.

[Mercedes-Benz US cargo van lineup](https://www.mbvans.com/en/sprinter/cargo-van): at the
time of checking, the visible lineup was MY2027 although the SEO title mentioned 2026. The
example uses one configuration, WORKER 144 standard roof; the 144-in wheelbase, the 234-in
exterior length and the 133-in cargo bed are different measures. GVWR is not payload; a GCWR
in the catalog does not mean every solo van operates as a combination.

The owner separately confirmed an interior range of **200–322 in** for straight variants.
It is a continuous measurement input, not an enum of 22 / 24 / 26 ft. Custom sizes are allowed.

## HOS, ELD, CDL and planning

FMCSA describes applicability for interstate commercial operations, including the
10,001 lb threshold for the applicable rated / actual vehicle or combination weight;
placard-required hazmat and passenger criteria are separate grounds. A Sprinter or cargo van
is therefore not universally exempt because of its name.
[FMCSA applicability](https://www.fmcsa.dot.gov/faq/how-do-i-determine-whether-i-am-subject-fmcsas-safety-regulations),
[rated / actual weight guidance](https://www.fmcsa.dot.gov/regulations/if-vehicles-gvwr-plate-andor-vin-number-are-missing-its-actual-gross-weight-10001).

Standard property-carrying HOS: up to 11 driving hours after 10 consecutive off-duty hours;
a 14-hour driving window; a 30-minute interruption after 8 cumulative driving hours; 60 / 70
duty hours in 7 / 8 days. Exceptions, split sleeper, cycle, jurisdiction and actual clocks
must be assessed separately; never assume a fresh clock for every shipment.
[FMCSA HOS summary](https://www.fmcsa.dot.gov/regulations/hours-service/summary-hours-service-regulations).

An ELD exemption is not an HOS exemption: for example, short-haul timecard rules can remove
the RODS / ELD requirement but not all driving / duty limits.
[FMCSA ELD rule](https://www.fmcsa.dot.gov/hours-service/elds/general-information-about-eld-rule).
Non-CDL is not a synonym for non-HOS either. Intrastate rules and special exceptions are not
implemented. Even an assessed non-HOS service does not mean unlimited driving: availability,
an operational rest policy and appointments are needed for an ETA.

Future planning inputs: operation / jurisdiction, actual / rated single / combination weights,
hazmat applicability, the assessed HOS / ELD regime with evidence / date / reviewer, remaining
driving / duty / cycle clocks, breaks / rest, availability, service / waiting and
consolidation dwell. UNKNOWN blocks a "feasible" conclusion wherever these data are needed.

## Maps

The maps requirement is CONFIRMED. Map display, geocoding, a road distance / time matrix,
truck-safe routing and live tracking are separate adapters. A generic car route does not
prove clearance / weight / hazmat access. Providers in use: Mapbox (display, ADR 0009),
US Census Geocoder (addresses, ADR 0012) and HERE (truck routes, ADR 0011).
