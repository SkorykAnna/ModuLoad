# ADR 0011 — Маршрут для трака через HERE Routing API v8

Статус: ACCEPTED для тестового стенду, 2026-12-16.

## Контекст

Власниця відклала трекінг (MacroPoint / Trucker Tools / ELD-симулятори приховані в UI,
`TRACKING_ENABLED = false`; таблиці й API залишились). Пріоритет — маршрут на карті,
мінімальний за милями, з урахуванням типу трака (Sprinter … 53'), мостів/габаритів,
ваги, толів, hazmat і регульованих вантажів.

Mapbox Directions має лише max_height/width/weight, без hazmat і вартості толів.
Власниця створила акаунт HERE (Limited plan) і додала ключ у Vercel як
`TMS_HERE_API_KEY` (Sensitive). Ключ ніколи не потрапляє в браузер, Git чи відповіді API.

## Рішення

1. `POST /api/v1/shipments/{id}/road-route` (Admin/Dispatcher, CSRF) рахує маршрут
   через HERE `transportMode=truck` для режимів `short` (мінімум миль) і `fast`
   паралельно; `departureTime=any`, `currency=USD`. Проміжні stops — `via`.
2. Класи транспорту (PROPOSED, типові каталожні значення, не виміри конкретних одиниць):
   Cargo van, Sprinter high roof, Small straight 16', Box truck 26', Tractor + 53'.
   Висота/ширина/довжина → см, вага → кг. Якщо обрано vehicle з GCWR/GVWR — береться
   записана вага.
3. Hazmat: клас US DOT → `vehicle[shippedHazardousGoods]` (1 explosive, 2.1/2.2 gas,
   2.3 poisonousInhalation, 3/4 flammable, 5 organic, 6 poison, 7 radioactive,
   8 corrosive, 9 other).
4. Алкоголь, канабіс, hemp не впливають на маршрутизацію — це правила за штатами
   стопів: міжштатний канабіс (adult-use — Schedule I; state-licensed medical — Schedule
   III з 04.2026, але interstate лише між DEA-registered) → BLOCK; intrastate → WARN;
   hemp і алкоголь → WARN про документи/ліцензії; hazmat → WARN про CDL H endorsement.
5. Нічого не зберігається: маршрут — підказка, не план і не дозвіл. Відповідь містить
   милі, час, толи, notices HERE про порушені обмеження та геометрію (≤1500 точок).
6. Vercel function `maxDuration` 30 с; таймаут HERE 8 с на запит.

## Обмеження

- Покриття місцевих заборон залежить від даних HERE; результат — advisory.
- HOS, паливо, permits для oversize і збереження обраного маршруту — не реалізовані.
- Limited plan HERE: приблизно 1000 запитів на день; один розрахунок = 2 запити.
