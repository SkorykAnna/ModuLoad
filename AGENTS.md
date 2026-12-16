# Контекст для наступної AI-сесії

Назва продукту **ModuLoad** (2026-12-16, раніше Cubature) погоджена власницею. Технічний каталог
`partial-freight-tms` та DB `tms_demo` не перейменовуються автоматично.

Перед змінами прочитай **увесь** `docs/TMS_MASTER_SPEC.md`, `README.md`,
`docs/IMPLEMENTATION_STATUS.md` та `docs/decisions/`. Специфікація описує ціль,
а статус — фактично реалізоване. Поточні інструкції власниці мають пріоритет.

- Рухайся послідовно за §12, невеликими перевірюваними етапами. Не починай
  Phase 2, поки незавершені gates Phase 1 явно не розглянуті.
- CONFIRMED / OBSERVED — докази; PROPOSED / OPEN — не затверджені правила.
  Рішення для локального прототипу позначай в ADR, не приписуй їх власниці.
- Shipment, shipment stop, physical handling unit, local task, receipt,
  inventory, trip, trip stop та allocation — різні сутності.
- План не створює actual event; expected ≠ received ≠ loaded ≠ delivered.
  Unknown зберігається як null, не 0. FTL не дає дозволу на consolidation.
- Номінальний трейлер 52 ft; реальні dimensions/capacities невідомі.
- Excel у `data/raw/` незмінні й локальні. Похідні звіти — `data/staging/`.
  `IMPORTANT DISPATCH INFO` виключати ДО читання клітинок цього листа.
  Жодних raw values, контактів або credentials у Git, логах чи зовнішніх сервісах.
  Публічні fixtures тільки синтетичні; не робити автоматичного historical import.
- Власниця явно дозволила тестовий стенд: GitHub SkorykAnna/ModuLoad, Vercel
  (team ModuLoad), Supabase — див. ADR 0007; Mapbox (карта), HERE (маршрути,
  ADR 0011), US Census Geocoder (адреси, ADR 0012). Інших external integrations,
  destructive migrations, reset даних або повідомлень третім особам — немає.
- Власниця явно дозволила Python/npm dependency downloads для локальної
  інсталяції та перевірок. Не запитуй цей дозвіл повторно. Це не дозвіл
  на external integrations, передачу Excel або deployment.
- Документація українською, code/API/UI англійською. Не змінюй master spec
  задля узгодження з неповною реалізацією.
- Міграції — Alembic/PostgreSQL. Не використовуй SQLite як доказ PG integrity.
  Немає startup create_all або автоматичного seed/reset.
- Після етапу онови status: зміни, команди, фактичні результати, обмеження,
  наступні кроки. Skipped / not run не є passed.
- Запуск: див. README. Перевірки: backend Ruff/mypy/pytest, frontend
  lint/typecheck/test/build, окремо реальний PostgreSQL migration gate.

Не додавай runtime-модулі майбутніх фаз як удавано готові функції.

Поточний стан — `docs/IMPLEMENTATION_STATUS.md` (таблиця milestone + останні зрізи);
старі розділи там позначені як історичні. Hosted-стенд: moduload.vercel.app (Supabase);
міграції на Supabase застосовуються ДО merge в main, бо health перевіряє SCHEMA_REVISION.
Локально: `scripts/local_postgres.py start`; не повторюй bootstrap/reset.
Паролі лише в `.local/demo-accounts.json` та `.env`; не друкуй у tool output.
Явний `python -m app.seed_demo_clean` зберігає existing edits. Excel не імпортовано.
