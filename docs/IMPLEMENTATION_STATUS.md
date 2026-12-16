# Стан реалізації ModuLoad

Оновлено: **2026-12-16**. Розділи з датою або позначкою «історичне» описують
результати на той момент; актуальний стан — таблиця нижче та останні зрізи. Master spec v1.0 прочитано повністю (790 рядків)
до початкових змін. На прямий запит власниці назву змінено на **ModuLoad**;
spec v1.1 змінює branding, а не бізнес-вимоги.

## Поточний milestone

| Етап | Фактичний стан | Gate |
|---|---|---|
| Phase 0 — discovery/bootstrap | Виконано локальний discovery та bootstrap, ADR 0001–0004 | Source exclusions/privacy checks пройдені; proposed defaults не стали затвердженими правилами |
| Phase 1 — PostgreSQL foundation | Реальна PostgreSQL 17.12, дві additive migrations | **Passed**: upgrade, повторний upgrade, metadata comparison, constraints, readiness=200 |
| Phase 1 — local auth/reference slice | Local sessions, organization scope, demo Admin/Read-only; parties, locations, equipment profiles; synthetic seed та UI | **Passed**: API/PG permission/idempotency/version tests, browser create/edit/refresh/read-only |
| Phase 1 — mixed fleet (ADR 0006) | Carriers, drivers, vehicles, розширені equipment measures; migration `0003_fleet`; UI, seed, tests | **Passed** у Vercel Sandbox (див. розділ нижче) |
| Phase 1 — login throttling | Migration `0005_login_throttle`; 10 невдалих спроб на username / 30 на адресу за 15 хв → 429 на 15 хв; ключі — SHA-256 | **Passed**: 37 tests на PostgreSQL 18; застосовано в Supabase |
| Phase 1 — users, roles, facility scope (ADR 0008) | Admin/Dispatcher/Read-only, сторінка Users, facility scope, тимчасові паролі з обов'язковою зміною; migration `0006_users_roles` | **Passed**: 41 backend tests на PostgreSQL; frontend див. нижче |
| Phase 1 — решта | Не завершена | Решта resources (за потреби) і повне permission coverage нових модулів |
| Phase 2a — shipments (FR-01) | Shipments, references (пошук за будь-яким), multi-PU/DEL stops, appointment revisions (оригінал зберігається, DST-перевірка), cargo lines, readiness для BOOKED, статуси, clone, duplicate review; migration `0007_shipments`; UI | **Passed** у Vercel Sandbox: 43 backend tests; frontend — див. зріз |
| Phase 2b — карта й трекінг (ADR 0009) | Координати локацій + geocoding у браузері, карта Mapbox, tracking sessions/events, симулятори MacroPoint / Trucker Tools / ELD; migration `0008_tracking` | Див. результати перевірки нижче |
| Phase 3a — import dry run (ADR 0010) | Локальний read-only XLSX reader, профілі листів, класифікатор рядків, нормалізатори, приватний detail + звіт без значень; `python -m app.importer` | Unit tests на синтетичних книгах; реальний dry-run — запускає власниця локально |
| Truck road routing (ADR 0011) | HERE truck routing short/fast, класи транспорту, hazmat, толи, правила регульованих вантажів; трекінг прихований в UI | Unit + PostgreSQL integration з підміненим HERE; живий виклик перевіряє власниця |
| Адреси (ADR 0012) | Facility: street/city/state/ZIP обов'язкові, suite/dock; координати лише з US Census Geocoder; карта/маршрут лише для повних адрес; міграція 0009 | Unit + PostgreSQL integration з офлайн-геокодером |
| Rate con PDF (ADR 0013) | pypdf + правила → форма перевірки → локації (геокод) + shipment DRAFT; скани не підтримуються | Unit (текст і синтетичний PDF) + PostgreSQL integration + frontend model tests |
| Фірмовий стиль (ADR 0014) | Палітра ModuLoad, Inter, SVG-логотип/favicon, теми Light/Dark/System з вибором у профілі | Frontend tests + PostgreSQL integration (preferences) |
| Трипи й диспетчинг (ADR 0015) | Trips (confirmed/planned, завантаженість), заміна водія з причиною, TONU, нарахування; rate con (кілька) у New shipment; повні facility в стопах; лого → головна; міграція 0010 | Unit + PostgreSQL integration + frontend tests |
| Overview dashboard (ADR 0016) | Тиждень/місяць: дохід, милі, RPM, диспетчери, водії, склад; міграція 0011 | Див. зріз нижче |
| Виправлення за рев'ю (ADR 0017) | Підтвердження pickup/delivery/POD для статусів, захист незбережених змін, стабільні ID дочірніх записів, пошукові селекти, блокування змін адмін-прав, ідемпотентний advance трекінгу, пакетні запити, спільний модуль команд; міграція 0012 | Див. зріз нижче |
| Phase 3b–11 | Не розпочато | Staging tables/review/commit після перегляду dry-run звіту |

## Зріз виправлень за рев'ю (ADR 0017) — 2026-12-16

Виконано всі 11 пунктів рев'ю + згортання «Planned workflows» у меню.
- Shipment: незбережені зміни блокують статус і попереджають при виході/reload;
  refresh з панелей не затирає введене; CLOSED доступний після DELIVERED.
- Статуси ACTIVE / DELIVERED / CLOSED потребують підтверджень pickup / delivery / POD
  (`stop_confirmations`, історія виправлень); перевірка і на API, і в UI.
- Імпортер: SUM через порожні рядки не падає (тест `test_trip_sum_over_a_blank_row…`).
- Адмін-права: advisory lock + повторна перевірка виконавця; тест на двох
  реальних з'єднаннях (`test_admin_concurrency.py`) — один запит 200, другий 403.
- Стабільні ID references / stops / cargo lines; чужий ID → 422.
- Пошукові селекти контрагентів/локацій замість перших 100; поточне значення — за ID.
- Трекінг: `expected_progress` (повтор не просуває), маршрут сесії заморожений.
- Пакетні запити в списку й detail shipments; спільний `app/commands.py`.
- Документація: README/AGENTS/status актуалізовані, старі розділи позначені історичними.
- Перевірки (Vercel Sandbox, PostgreSQL 18): ruff/format OK, mypy OK (38 files),
  pytest **102 passed**, migration gate (upgrade → check → downgrade до 0011 → upgrade) OK;
  frontend eslint 0 errors (1 старий warning), tsc OK, vitest **32 passed**, build OK.
  Скриншоти сторінки shipment (підтвердження, незбережені зміни, пошук) переглянуті.
- `0012_confirmations` застосована на Supabase до merge (RLS увімкнено, ролі anon/authenticated без прав).

## Зріз dashboard (ADR 0016) — 2026-12-16

- Міграція `0011_stats`: loaded miles вантажу, милі трипу, pay terms водія, payable charges
  (WAREHOUSE / OTHER_COST).
- `GET /api/v1/dashboard?period=week|month`, `PUT /api/v1/shipments/{id}/miles`,
  `PATCH /trips/{id}` приймає `miles`; rate con парсер витягує милі.
- Головна: KPI з дельтами, графіки дохід/милі/RPM по днях (tooltip + table view),
  таблиці диспетчерів, водіїв (заробіток за pay terms), складських витрат по вантажах.
- Перевірки (Vercel Sandbox, PostgreSQL 18): ruff OK, mypy OK, pytest 99 passed,
  migration gate (upgrade → check → downgrade -1 → upgrade) OK, seed OK;
  frontend eslint 0 errors (1 старий warning), tsc OK, vitest 30 passed, build OK.
  Скриншоти light/dark на синтетичних 22 вантажах переглянуті.
- `0011_stats` застосована на Supabase до merge.

## Зріз Phase 3a — import dry run (ADR 0010) — 2026-12-15

- `backend/app/importer/`: `xlsx.py` (безпечне читання), `normalize.py` (ID, дати,
  вікна часу, кількості, вага, гроші, статуси, локації), `profiles.py`,
  `classify.py`, `shapes.py` (маскування), `dry_run.py` (CLI і звіти).
- Запуск з кореня проєкту (книги в `data/raw/`):
  `python -m app.importer` — детальний аналіз `Now`, `01.24`, `02.24`, `NOW`,
  `January 2024`, `February 2024`; інші листи — лише лічильники типів.
  `--all` — усі листи; `--sheets "6.23,February 2023"` — вибрані.
- Результат: `data/staging/dry-run/shareable-report.md|json` (можна передавати),
  `data/staging/dry-run/private/` (не передавати). БД не змінюється.
- Обмеження: профілі PROPOSED; правила класифікації не перевірені на реальних
  даних; staging tables, review UI, matching, commit і знеособлений експорт ще не
  реалізовані.

## Зріз mixed fleet (ADR 0006) — 2026-12-15

Codex зупинився після backend-частини (migration `0003_fleet`, моделі, API,
валідація carrier/profile links). Claude доробив решту зрізу:

- UI: нові розділи **Drivers** і **Vehicles**; поля ownership COMPANY/CONTRACTED,
  вибір carrier (обов'язковий для CONTRACTED), вибір equipment profile для vehicle
  та явна дія «Copy measures from profile». Скопійовані значення ніколи не стають
  UNIT_CONFIRMED (максимум CATALOG).
- Equipment profiles і vehicles показують усі measures: тип, nominal vs internal
  length, width/height, door opening, wheel wells, floor spots, payload, GVWR/GCWR,
  measurement evidence (status + source + reviewed date). Blank = unknown.
- Synthetic seed: профілі DEMO_52FT (TRAILER), DEMO_STRAIGHT_26FT, DEMO_SPRINTER;
  2 drivers (company + contracted для Prairie Transport Demo); 3 vehicles
  (trailer, contracted 26 ft box, Sprinter). Існуючі записи не перезаписуються;
  у вже засіяній локальній БД DEMO_52FT залишиться з category UNKNOWN.
- Tests: backend integration `test_mixed_fleet_drivers_vehicles_and_carrier_links`
  (summary, carrier options, contracted без carrier, non-carrier link,
  nominal ≠ internal, evidence required, CARRIER_IN_USE); оновлено очікування seed.
  Frontend unit `tests/references.test.ts` для payloads.

| Check (Vercel Sandbox, Ubuntu, Python 3.12, PostgreSQL 18, 2026-12-15) | Результат |
|---|---|
| `ruff check` / `ruff format --check` (backend, scripts, api) | **Passed** |
| `mypy --config-file backend/pyproject.toml backend/app` | **Passed**, 12 files |
| `pytest backend/tests` з реальним PostgreSQL | **36 passed**, 1 deprecation warning |
| `alembic upgrade head` → `0004_rls (head)`, `alembic check` | **Passed**; знайдено й виправлено bug у `0003` (FK до unique key, створеного пізніше) |
| Synthetic seed на чистій БД | **Passed**: 6/6/3/2/3, readiness=True |
| npm lint / typecheck / vitest / build | **Passed**; 10 tests, 3 files |
| Vercel production `/api/v1/health/live` | **200** |
| Vercel `/api/v1/health/ready` | **503** до підключення Supabase (очікувано) |
| PostgreSQL 17 (Windows demo DB), e2e Playwright | **Not run** у цьому зрізі |

Наступний крок: локально `alembic upgrade head`, `python -m app.seed_demo_clean`,
повний набір перевірок з README; після цього оновити цю таблицю фактичними
результатами. HOS/ELD/CDL, maps і ETA лишаються наступними milestones.

## Що доступно власниці (історичне, локальна інсталяція 2026-12-15)

ModuLoad запущена локально: **http://127.0.0.1:5173**. Відкрите окреме Edge
вікно з demo Admin session. Перезапуск описано в README. Backend — 127.0.0.1:8000,
PostgreSQL — 127.0.0.1:55432. PID app processes — ignored
`.local/local-app-processes.json`; runtime не є Windows service.

- Login/logout, organization/role у header, реальні active counts на overview.
- Parties: ролі, назва, нотатки; create/edit/deactivate.
- Locations: CITY/FACILITY/UNRESOLVED, city/state/IANA timezone; unknown=null.
- Equipment profiles: nominal/usable dimensions, floor spots/payload; unknown=null.
- Пошук за назвою, include inactive, pagination, URL filters, refresh persistence.
- Detail/editor, validation/error/conflict messages, reload latest, unsaved changes
  guard для UI navigation та page unload, responsive layout.
- Viewer читає записи; write заборонений і в UI, і на API.
- Seed: 6 synthetic parties, 6 city references, DEMO_52FT (624 in nominal;
  реальні dimensions/capacities=null). Browser test залишив власний inactive
  synthetic party, зберігши історію; active counts після test — 6/6/1.

Згенеровані локальні паролі `demo.admin`/`demo.viewer` — тільки
`.local/demo-accounts.json`. Helper `node scripts/open_demo.cjs` читає їх локально,
відкриває project-owned browser profile та не друкує credentials.

## Архітектура та реалізація (основа Phase 1; доповнення — в ADR 0006–0017)

- FastAPI/SQLAlchemy/Alembic, React/TypeScript/Vite; ADR 0005 фіксує цей зріз.
- Portable EDB PostgreSQL 17.12-4 завантажено з офіційного distribution,
  SHA-256 перевірено до extraction. Runtime/data/logs у ignored `.local/postgres/`.
  Docker не потрібен. Окремий bootstrap superuser; app role tms_demo без superuser,
  CREATEDB/CREATEROLE. SCRAM, loopback bind.
- Явні migrations `0001_organizations` → `0002_references`. Немає startup
  create_all/migrate/seed/reset; destructive downgrade відхиляється.
- Users/memberships/sessions, scoped reference tables, audit_events/command_receipts.
  Membership підтримує масив roles; auth session має composite FK user/org.
- Argon2 password hashes, opaque random cookie, SHA-256 token hash у DB,
  expiration/revocation, HttpOnly/SameSite=Strict, CSRF та local Origin checks.
- Server-side organization/role checks; foreign organization ID повертає 404.
  Клієнт не може передати довірений organization_id у create/update payload.
- Idempotency-Key з request hash, PostgreSQL transaction advisory lock, receipt,
  audit і mutation у спільній транзакції. Повторний запит не дублює створення.
  PATCH перевіряє version; stale update повертає 409.
- Nullable optional fields нормалізуються; timezone IANA validation; decimal
  quantities та timezone-aware timestamps. Відомі numeric measures > 0.
- Явний synthetic seed повторюваний без overwrite edits/passwords; Excel не читає.
- Python lock: 44 packages. npm lock включає Playwright; використано встановлений
  Edge, браузер не завантажувався. UI не має зовнішніх fonts/maps/analytics.

## Перевірки Phase 1 (історичні, 2026-12-15)

Актуальні результати перевірок — у зрізах вище.

Команди з project root, frontend-команди з `frontend/`.
PG URL передано з ignored `.env` без друку credentials.

| Команда / check | Результат |
|---|---|
| `ruff check backend scripts` | **Passed** |
| `ruff format --check backend scripts` | **Passed**, 27 files |
| `mypy --config-file backend/pyproject.toml backend/app` | **Passed**, 12 source files |
| `python -m pytest backend/tests -q` з TMS_TEST_DATABASE_URL | **33 passed, 0 skipped**, 8.22 s, 1 deprecation warning |
| `python -m pip check` | **Passed**, no broken requirements |
| `alembic -c backend/alembic.ini upgrade head` на реальній DB | **Passed**, обидві migrations застосовані |
| `alembic ... current` | **0002_references (head)** |
| `alembic ... check` | **Passed**, no new upgrade operations detected |
| PostgreSQL baseline integration | **Passed**, migrations у власній schema, повторний upgrade no-op, metadata/constraints; входить у 33 |
| PostgreSQL reference/access integration | **6 passed**, входять у 33; isolation, role, CSRF/Origin, auth lifecycle, idempotency, stale version/audit, null/validation/search, повторний seed |
| `npm.cmd run lint` | **Passed** |
| `npm.cmd run typecheck` | **Passed** |
| `npm.cmd test` | **7 passed**, 2 test files |
| `npm.cmd run build` | **Passed**, Vite 8.4.4, 21 modules; JS 239.41 kB, CSS 9.14 kB; build не deployment |
| `npm.cmd run test:e2e` | **1 passed**, 18.3 s, Edge; admin create/edit/refresh/search, viewer, 390px viewport |
| Візуальний огляд browser screenshot | **Passed**: локальний equipment editor; screenshot у ignored .local/screenshots/ |
| HTTP через Vite після restart | **200** на /api/v1/health/ready |
| `node scripts/open_demo.cjs` | **Passed**, відкритий локальний Edge з admin session, credentials не надруковані |
| Git ignore/status | Raw/staging, .env/.local, dependencies/build виключені; лише code/docs/config видимі |

Реальні PG tests використовують окремі schemas/transactions та rollback власних
змін; demo database не скидається. Browser E2E деактивує лише створений ним запис.
Screenshot зроблений після login, без password fields; traces/video вимкнені.

Попередній foundation milestone мав **26 passed / 1 skipped** backend та
**7 passed** frontend; це історичний результат, не поточний PG gate.
Попередній `scripts/smoke_local.py` пройшов HTTP/proxy без DB config
(live=200/ready=503); його не повторено на зайнятих demo ports.

## Збережені результати Phase 0

- Початковий workspace: spec, 2 XLSX, IDE metadata; коду/tests/Git не було.
  Створено branch `foundation/phase-0-1`; commits/staging/remote не створювалися.
- AGENTS, README, .gitignore, .env.example, demo policy, dictionary, import profiles.
- Read-only audit: 51 Local / 18 Chicago sheets, 3 blank sheets.
  IMPORTANT DISPATCH INFO виключений до читання його worksheet cells.
- Value-bearing non-whitespace rows: Local 37 420, Chicago 10 572 без excluded
  sheet. Це не shipment counts. 8 source comparisons підтвердили спостереження
  multi-PU/SUM; не затвердили commercial/physical/finance rules.
- Source hashes після audit незмінні; report локальний у
  `data/staging/workbook-audit.json`. Raw values не опубліковано.
- Dependency downloads дозволені явно; початковий download approval blocker знято.
  Локальні tests/build виконано з дозволеним sandbox escalation.

## Обмеження та наступні кроки (актуально)

- Не реалізовано: склад (receipt/inventory/bins), локальні задачі, outbound
  allocations, фінанси (інвойси, settlement), import staging/commit (Phase 3b+ чекає
  dry-run звіту власниці), реальний трекінг (симулятор прихований).
- Ролі Admin/Dispatcher/Read-only — запропоновані для прототипу (ADR 0008), не
  затверджена production matrix. O01–O15 зі spec залишаються OPEN.
- Hosted-стенд — тестовий, лише синтетичні дані; production security не заявляється
  (немає security audit, backup/restore не перевірені).
- Навігація назад/вперед браузером (зміна hash) не блокується guard'ом незбережених
  змін; reload/закриття вкладки та навігація в застосунку — блокуються.
- Межі тижня/місяця на дашборді — у UTC.

Raw Excel залишаються локальними. Немає historical import, source uploads,
external integrations, deployment, destructive migrations/reset чи automatic commits.