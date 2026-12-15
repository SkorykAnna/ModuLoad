# ADR 0009 — Maps and simulated tracking providers (Phase 2b)

Дата: 2026-12-15. Рішення власниці: бізнес-акаунтів MacroPoint, Trucker Tools чи
ELD немає → **моделюємо** підключення; карта — **Mapbox**; geocoding дозволено
лише для синтетичних демо-адрес.

- Locations: `address_line`, `postal_code`, `latitude/longitude` (обидва або жодного),
  `geocode_status` NONE / MANUAL / GEOCODED + `geocode_source`. Seed заповнює лише
  порожні координати демо-локацій приблизними центрами міст.
- Geocoding виконується **в браузері** (Mapbox Geocoding v6) публічним токеном з
  URL-обмеженнями; сервер Mapbox не викликає. Результат зберігається як GEOCODED,
  користувач може виправити вручну (MANUAL).
- Карта: Mapbox GL JS з CDN Mapbox (без npm-залежності). Плановий маршрут — прямі
  лінії між зупинками, **не** дорожня маршрутизація і не truck-safe route.
- Tracking: `tracking_sessions` (одна активна на shipment) + `tracking_events`
  (PING / ARRIVED / DEPARTED, координати, ETA, `external_id` унікальний у межах
  сесії → повторна доставка не дублює подію, сирий payload провайдера в `raw`).
- Адаптери `app/tracking_providers.py`: MacroPointSim, TruckerToolsSim, EldSim
  мають різні форми payload і однаковий `normalize` → спільна модель подій.
  Справжній адаптер замінює `simulate`/`payload` на API/webhook клієнт.
- Кнопка «Receive next update» імітує надходження webhook; час подій — симульований
  годинник від старту сесії (крок 30 хв). Не є GPS, HOS чи юридичним доказом.
- Жодних персональних даних водія (телефонів) не зберігається.
