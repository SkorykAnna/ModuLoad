# ADR 0007 — Hosted test deployment (Vercel + Supabase)

Дата: 2026-12-15. Розгортання **явно запитане власницею** (GitHub
SkorykAnna/ModuLoad, Vercel team ModuLoad, Supabase free project). Це тестовий
стенд, не production; дані лише synthetic (`DEMO_SYNTHETIC`).

- `TMS_DEPLOYMENT=local` (default) — без змін: тільки loopback `tms_demo`.
- `TMS_DEPLOYMENT=hosted` — managed PostgreSQL з `?sslmode=require`;
  Host: `*.vercel.app` (Vercel маршрутизує лише hosts цього проєкту) та
  custom domains з `TMS_PUBLIC_ORIGINS`; write-запити — тільки same-origin https;
  session cookie `Secure`; statement_timeout 5 s на сесію.
- Vercel: фронтенд — `frontend/dist`; API — Python function `api/index.py`,
  rewrite `/api/*`. Залежності — `requirements.txt` (з `requirements.lock`).
- Supabase відкриває schema `public` через Data API. Migration `0004_rls`
  вмикає RLS без policies і відкликає права `anon`/`authenticated`; backend
  працює власною роллю. Локально ролей немає — поведінка незмінна.
- Міграції застосовуються явно (не при старті). Seed — явно з машини власниці.
- Secret `TMS_DATABASE_URL` вводить лише власниця (Vercel env / локальний env);
  не потрапляє в Git, логи чи чат.

Обмеження: немає login throttling (stateless functions; потрібна окрема
таблиця/сервіс), немає security audit. Доступ до стенду обмежує Vercel
Deployment Protection; без неї посилання не поширювати.
