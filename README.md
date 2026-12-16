# ModuLoad

Навчальний прототип Partial Freight TMS для США: partials, multi-PU/DEL,
консолідація, змішаний флот. Тестовий стенд: **https://moduload.vercel.app**
(Vercel + Supabase, лише синтетичні дані); локальний запуск — нижче.

Що вже працює (деталі й перевірки — у status):
- довідники parties / locations (повна адреса → координати) / equipment / drivers / vehicles;
- shipments: references, multi-PU/DEL, appointment revisions, cargo lines, статуси
  з підтвердженнями pickup/delivery/POD, rate con PDF → чернетка;
- trips: confirmed/planned вантажі, завантаженість, заміна водія, TONU, нарахування;
- truck routing (HERE), карта (Mapbox);
- головна: тиждень/місяць — милі, RPM, диспетчери, водії, склад;
- users/roles, теми Light/Dark/System.

Ще не реалізовано: склад (receipt/inventory), локальні задачі, фінанси, імпорт історії
з Excel (є лише локальний dry-run), реальний трекінг (прихований симулятор).

Вимоги: [master spec](docs/TMS_MASTER_SPEC.md). Фактичні результати й наступні
gates: [implementation status](docs/IMPLEMENTATION_STATUS.md).

## Спробувати поточну інсталяцію

Адреса: **http://127.0.0.1:5173**. Якщо процеси зупинені, запустити PostgreSQL,
backend і frontend командами нижче. Для входу в окремому локальному вікні Edge:

~~~powershell
node scripts/open_demo.cjs
~~~

Помічник відкриває окремий project browser profile та входить як `demo.admin`.
Особистий профіль браузера не використовується. Для ручного входу паролі
`demo.admin` і `demo.viewer` згенеровані в ignored `.local/demo-accounts.json`.
Паролі не вбудовані в UI, код чи документацію.

1. **Parties → New party**: створити контрагента, вибрати ролі, зберегти.
2. Відкрити запис, змінити нотатки, зберегти й оновити сторінку.
3. Спробувати пошук та **Include inactive**; неактивні записи зберігають історію.
4. **Locations**: міста, штати та timezone; невідомі значення можна залишити порожніми.
5. **Equipment Profiles → DEMO_52FT**: номінальна довжина 624 in; реальні
   габарити й місткість невідомі, тому порожні.
6. **Sign out** і вхід як `demo.viewer`: довідники доступні лише для перегляду.

Початковий seed: 6 вигаданих контрагентів, 6 city-level локацій, 1 профіль.
Excel не імпортовано. Admin/Read-only — запропоновані демо-права, не затверджена
production role matrix; деталі в [ADR 0005](docs/decisions/0005-cubature-local-reference-demo.md).

## Середовище та залежності

Перевірено на Windows, Python 3.11.1, Node 24.22.1, npm 11.19.1, PostgreSQL 17.12.
Усі команди з кореня проєкту, якщо не зазначено інше.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.lock
.\.venv\Scripts\python.exe -m pip install --no-deps --no-build-isolation -e ./backend
Set-Location frontend
npm.cmd ci --ignore-scripts --no-audit --no-fund
Set-Location ..
~~~

Downloads Python/npm дозволені власницею. Python lock фіксує 44 runtime/dev/build
packages; npm lock містить integrity hashes. Інші OS/Python versions не перевірені.

## PostgreSQL і синтетичні дані

Поточна інсталяція використовує portable PostgreSQL у `.local/postgres/` без Docker
і Windows service. Для повторного запуску достатньо:

~~~powershell
.\.venv\Scripts\python.exe scripts/local_postgres.py start
~~~

Для нової локальної інсталяції — окремі явні кроки:

~~~powershell
.\.venv\Scripts\python.exe scripts/local_postgres.py download
.\.venv\Scripts\python.exe scripts/local_postgres.py init
.\.venv\Scripts\alembic.exe -c backend/alembic.ini upgrade head
.\.venv\Scripts\alembic.exe -c backend/alembic.ini check
.\.venv\Scripts\python.exe -m app.seed_demo_clean
~~~

Download перевіряє SHA-256 офіційного EDB archive перед extraction. Init створює
лише відсутню локальну БД `tms_demo`, окрему application role без superuser та
ignored `.env` із generated password. Existing data/passwords не скидаються.
Сервер слухає `127.0.0.1:55432`. Config відхиляє remote DB та non-demo environment.
Seed явний, повторний запуск зберігає користувацькі edits і паролі.

Міграції `0001_organizations` → `0002_references` застосовуються явно.
Немає startup `create_all`, seed/reset чи автоматичних migrations. Destructive
downgrade відхиляється. Для зупинки зі збереженням даних:

~~~powershell
.\.venv\Scripts\python.exe scripts/local_postgres.py stop
~~~

Compose-файл залишається альтернативним scaffold; його pull/start не перевірено.
Не запускати другий PostgreSQL на зайнятому порту й не видаляти volume/data directory.

## Backend і frontend

Термінал 1:

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
~~~

Термінал 2:

~~~powershell
Set-Location frontend
npm.cmd run dev
~~~

UI: http://127.0.0.1:5173. Vite проксі `/api` веде на localhost backend.
`GET /api/v1/health/live` перевіряє процес; `/api/v1/health/ready` — DB/schema;
`/api/openapi.json` — API contract. Ctrl+C зупиняє відповідний dev process.
Під час запуску агентом PID його процесів записані в ignored
`.local/local-app-processes.json`; не зупиняти сторонні процеси за іменем.

Sessions зберігаються у БД; HttpOnly/SameSite cookie, CSRF/Origin checks,
Argon2 passwords. Reference endpoints перевіряють organization і роль на сервері.
Writes мають idempotency key, optimistic version і атомарний audit event.
Це локальний HTTP demo: немає production hardening, TLS чи login rate limiting.
Не змінювати bind на `0.0.0.0` і не публікувати без окремого рішення.

## Перевірки

~~~powershell
.\.venv\Scripts\ruff.exe check backend scripts
.\.venv\Scripts\ruff.exe format --check backend scripts
.\.venv\Scripts\mypy.exe --config-file backend/pyproject.toml backend/app
$env:TMS_TEST_DATABASE_URL = ((Get-Content .env | Where-Object { $_ -like 'TMS_DATABASE_URL=*' }) -replace '^TMS_DATABASE_URL=', '')
try { .\.venv\Scripts\python.exe -m pytest backend/tests } finally { Remove-Item Env:TMS_TEST_DATABASE_URL }
Set-Location frontend
npm.cmd run lint
npm.cmd run typecheck
npm.cmd test
npm.cmd run build
npm.cmd run test:e2e
Set-Location ..
~~~

Без `TMS_TEST_DATABASE_URL` PostgreSQL tests skipped, не passed. Вони використовують
власні schemas/transactions з rollback; не скидають demo records. Migration test
застосовує міграції двічі та порівнює реальну schema з metadata.

Browser E2E потребує запущених API/UI, seed і встановленого Microsoft Edge.
Перевіряє create/edit/persistence/search, read-only role та mobile viewport.
Створює власний synthetic party і наприкінці деактивує його, зберігаючи історію.
Тести не записують credentials у screenshots/traces/video.

`scripts/smoke_local.py` — окремий HTTP smoke без DB config; потребує вільних
8000/5173, очікує live=200/ready=503, завершує лише власні процеси. Не запускати
паралельно з відкритою demo. Це не заміна реального PG gate або browser E2E.

## Дані та контекст

Raw XLSX у `data/raw/` незмінні, ignored; audit reports у ignored `data/staging/`.
`IMPORTANT DISPATCH INFO` виключається до читання worksheet cells. Discovery
не імпортує history. Деталі: [data policy](docs/DEMO_DATA_POLICY.md),
[dictionary](docs/data-dictionary.md), [import profiles](docs/import-profiles.md).

- `backend/app/`: API, auth, reference data, models, explicit seed.
- `backend/alembic/`: additive PostgreSQL migrations.
- `backend/tests/`: unit та реальні PostgreSQL integration tests.
- `frontend/src/`: React UI (overview dashboard, довідники, shipments, trips, users).
- `frontend/e2e/`: browser scenario.
- `scripts/`: local setup, PostgreSQL, browser launcher, workbook discovery.
- `.local/`: ignored runtime, DB, logs, credentials, browser profile.

PyCharm interpreter: `.venv/Scripts/python.exe`; working directory — project root.
Перед наступною сесією прочитати [AGENTS.md](AGENTS.md), увесь spec, status і ADR.
Наступні кроки — у розділі «Обмеження та наступні кроки» status.