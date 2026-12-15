# ADR 0001 — Локальний modular monolith

Дата: 2026-12-15. Статус: **PROPOSED; використано як оборотний prototype default**.
Не є затвердженням production stack власницею.

Початковий workspace: лише master spec, два XLSX та `.idea`; коду, Git,
README, міграцій і тестів немає. Відповідно до §12.1 обрано Python 3.11+,
FastAPI/Pydantic, SQLAlchemy/Alembic/PostgreSQL, React/TypeScript/Vite.
Критичні правила належатимуть backend domain services, транзакції — PostgreSQL.

Поточний зріз: конфігурація, health, organization baseline, app shell.
Auth/RBAC, parties, locations, resources та operational endpoints залишаються
наступним зрізом Phase 1. До auth API не розкриває business data; є лише health.
UI не має удаваних робочих форм, числових KPI чи даних Excel.

Усі процеси слухають loopback. DB URL дозволяє тільки локальний PostgreSQL та
базу `tms_demo`; demo mode обов'язковий. Немає telemetry чи зовнішніх adapters.
DB пароль задається локально, не комітиться; `.env.example` без секретів.
Dependencies фіксуються lock-файлами після перевірки сумісності.

Уточнення дозволу, 2026-12-15: власниця явно обрала
`Allow dependency downloads only` для Python/npm packages. Це дозволяє
локальну інсталяцію та verification, не змінює статус PROPOSED stack і не
дозволяє external integrations, передачу raw data або deployment.

Verification milestone: Python exact-version snapshot у `backend/requirements.lock`
включає build tools для offline editable install; npm використовує
`frontend/package-lock.json` та `npm ci --ignore-scripts`. Перевірено Windows,
Python 3.11.1, Node 24.22.1. Frontend toolchain оновлено до ESLint 10 / Vite 8 /
Vitest 5 після package metadata compatibility check; це локальне engineering
рішення, не зміна product requirements. Фактичні результати — у implementation status.

SQLite не замінює PostgreSQL integration tests. Якщо PG відсутній, SQL rendering
і unit tests не означають проходження DB gate. Перехід до іншої БД, public host
або production environment потребує окремого рішення й дозволу.
