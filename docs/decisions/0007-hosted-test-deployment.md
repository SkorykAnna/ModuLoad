# ADR 0007 — Hosted test deployment (Vercel + Supabase)

Date: 2026-12-15. The deployment was **explicitly requested by the owner** (GitHub
SkorykAnna/ModuLoad, Vercel team ModuLoad, a free Supabase project). It is a test stand,
not production; data is synthetic only (`DEMO_SYNTHETIC`).

- `TMS_DEPLOYMENT=local` (default) — unchanged: loopback `tms_demo` only.
- `TMS_DEPLOYMENT=hosted` — managed PostgreSQL with `?sslmode=require`; hosts
  `*.vercel.app` (Vercel routes only this project's hosts) and custom domains from
  `TMS_PUBLIC_ORIGINS`; writes only from the same HTTPS origin; `Secure` session cookie;
  a 5 s `statement_timeout` per session.
- Vercel: the frontend is `frontend/dist`; the API is the Python function `api/index.py`
  behind the `/api/*` rewrite. Dependencies come from `requirements.txt`
  (generated from `requirements.lock`).
- Supabase exposes the `public` schema through its Data API. Migration `0004_rls` enables
  RLS without policies and revokes the `anon` / `authenticated` grants; the backend uses
  its own role. Every later table gets the same treatment. Locally those roles do not exist
  and behaviour is unchanged.
- Migrations are applied explicitly (never at start-up) and **before** the merge that
  deploys code needing them, because `/health/ready` compares `SCHEMA_REVISION`.
  Seeds are applied explicitly.
- The secret `TMS_DATABASE_URL` is entered only by the owner (Vercel env / local env);
  it never goes into Git, logs or chat.

Login throttling uses the `login_throttle` table (0005) because functions are stateless.
Limitation: no security audit. Vercel Deployment Protection restricts access to the stand;
without it the link should not be shared.
