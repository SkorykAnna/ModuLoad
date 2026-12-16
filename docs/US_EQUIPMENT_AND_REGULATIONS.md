# US equipment та правила часу: довідкові джерела

Перевірено 2026-12-15. Це source research для ModuLoad, не сертифікація unit,
carrier або legal compliance. Різні model years, roof/wheelbase/body/upfit
мають різні usable dimensions і payload; не застосовувати максимуми різних
конфігурацій до однієї машини.

## Публічні приклади для каталогу

| Приклад US configuration | Внутрішні L × W × H, in | Payload, lb | Джерело / межі |
|---|---|---|---|
| Penske 12-ft small box | 144 × 78 × 73 | до 3,100 | Typical rental fleet, не конкретний unit |
| Penske 16-ft small box | 192 × 91 × 78 | до 4,300 | Typical rental fleet |
| Penske 22-ft box | 263 × 97 × 97 | до 10,000 | Nominal 264 in ≠ internal 263 in |
| Penske 26-ft box | 311 × 97 × 97 | до 10,000 | Nominal 312 in ≠ internal 311 in |
| Sprinter WORKER, 144-in wheelbase, standard roof, MY2027 lineup | 133 × 70 × 68 | 4,211 | GVWR 9,050; wheelhouse width 53; rear door W/H 61/61 |
| 52-ft trailer | unknown × unknown × unknown | unknown | Власниця підтвердила nominal 624 in, не виробника/usable capacity |

Penske прямо зазначає, що specs типового rental fleet різняться за make/model/year:
[US fleet dimensions](https://www.pensketruckrental.com/trucks-and-vans/).
Ці приклади не описують усі commercial straight trucks. Наприклад,
[Penske CDL commercial box trucks](https://www.pensketruckrental.com/commercial-truck-rental/commercial-trucks/medium-duty-trucks/22-26-foot-box-truck-cdl-required/common-questions)
мають інші заявлені payload limits; типова довжина сама не визначає payload.

[Mercedes-Benz US cargo van lineup](https://www.mbvans.com/en/sprinter/cargo-van):
на момент перевірки visible lineup містить MY2027, хоча SEO title згадує 2026.
Для наведеного прикладу взято одну конфігурацію WORKER 144 standard roof;
wheelbase 144 in, exterior length 234 in та cargo bed 133 in — різні виміри.
GVWR не є payload; GCWR у каталозі не означає, що кожен solo van працює як combination.

Власниця окремо підтвердила internal range **200–322 in** для straight variants.
Це безперервне введення виміру, не enum 22/24/26 ft. Custom sizes дозволені.

## HOS, ELD, CDL і planning

FMCSA описує applicability для interstate commercial operations, зокрема
поріг 10,001 lb за applicable rated/actual vehicle або combination weight;
placard-required hazmat та passenger criteria — окремі підстави.
Отже Sprinter/cargo van не є універсально exempt тільки через назву.
[FMCSA applicability](https://www.fmcsa.dot.gov/faq/how-do-i-determine-whether-i-am-subject-fmcsas-safety-regulations),
[rated/actual weight guidance](https://www.fmcsa.dot.gov/regulations/if-vehicles-gvwr-plate-andor-vin-number-are-missing-its-actual-gross-weight-10001).

Для стандартних property-carrying HOS: до 11 driving hours після 10 consecutive
off-duty; 14-hour driving window; 30-minute interruption після 8 cumulative
driving hours; 60/70 duty hours за 7/8 днів. Exceptions, split sleeper, cycle,
jurisdiction та actual clocks треба оцінювати окремо, не припускати повний
новий clock при кожному shipment.
[FMCSA HOS summary](https://www.fmcsa.dot.gov/regulations/hours-service/summary-hours-service-regulations).

ELD exemption не дорівнює HOS exemption: наприклад, short-haul timecard rules
можуть прибирати RODS/ELD requirement, а не всі driving/duty limits.
[FMCSA ELD rule](https://www.fmcsa.dot.gov/hours-service/elds/general-information-about-eld-rule).
Non-CDL також не є синонімом non-HOS. Intrastate rules/спеціальні exceptions
не реалізовані. Навіть assessed non-HOS service не означає unlimited driving:
availability, operational rest policy і appointments потрібні для ETA.

Майбутні planning inputs: operation/jurisdiction, actual/rated single/combination
weights, hazmat applicability, assessed HOS/ELD regime + evidence/date/reviewer,
remaining driving/duty/cycle clocks, breaks/rest, availability, service/waiting
та consolidation dwell. UNKNOWN блокує висновок «feasible» там, де ці дані потрібні.

## Maps

Maps requirement CONFIRMED. Map display, geocoding, road distance/time matrix,
truck-safe routing та live tracking — окремі adapters. Generic car route не
доводить clearance/weight/hazmat access. Provider/licensing та передача addresses
зовнішньому API лишаються OPEN; цей milestone не виконує таких integrations.
