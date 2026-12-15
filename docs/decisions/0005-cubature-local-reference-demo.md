# ADR 0005 — Cubature та локальні довідники

Дата: 2026-12-15.

**CONFIRMED:** власниця назвала продукт Cubature та попросила підготувати БД
і функціонал, який можна перевірити через UI. Назву змінено в UI/API/README
і master spec v1.1; решта бізнес-вимог spec не змінена.

**Implementation scope:** спочатку реальний PostgreSQL gate baseline, потім
наступний зріз Phase 1: local auth/session, server-side permissions, organization
scope, parties/locations та явний synthetic seed. Робочі UI дії: login/logout,
пошук/створення/редагування контрагентів і локацій, перевірка збереження після
refresh. Shipment, cargo, inventory та trips не підміняються довідниками.

**PROPOSED demo defaults:** Admin може змінювати reference data, Read-only лише
читати; решта ролей і facility-scoped операцій залишаються для наступного зрізу
Phase 1. Sessions у PostgreSQL, opaque random cookie, Argon2 password hash,
CSRF token + exact local Origin для writes. Немає external auth provider.
Це не затверджена production role matrix.

PostgreSQL portable binaries з офіційно рекомендованого EDB, checksum перед
запуском; runtime/data/logs/credentials тільки у ignored `.local/`. Loopback
127.0.0.1:55432, без Windows service. Окремий bootstrap superuser; application
role не superuser. Немає reset, drop DB, автоматичних startup migrations/seed.
Технічна назва `tms_demo` збережена, щоб не змінювати існуючі safety guards.

Seed явний, повторюваний без overwrite користувацьких edits, тільки вигадані
організації/контрагенти/локації. Невідомі адреси й габарити — null. Доданий demo
52-ft profile не означає реальну місткість. Excel не використовується для seed.

Джерела binary distribution:
- https://www.postgresql.org/download/windows/
- https://www.enterprisedb.com/download-postgresql-binaries

Реальні результати DB/API/UI перевірок — у implementation status.

## Реалізація цього зрізу

Встановлено PostgreSQL 17.12, archive build 17.12-4. SHA-256:
`a8cc32b7b87f849fe02f53a07a08f5f3fea1941bd607d347f1454e0502806a08`.
Офіційний checksum: https://get.enterprisedb.com/postgresql/postgresql-17.12-4-windows-x64-binaries.zip.sha256.
Міграції baseline та `0002_references` пройдені на реальному сервері.

Membership зберігає масив roles; реалізовані demo ADMIN/READ_ONLY. Organization
визначається session; facility scope та UI адміністрування users ще не реалізовані.
Довідники parties/locations/equipment_profiles мають server-side scope, validation,
optimistic version, idempotency receipt та audit у спільній транзакції. Невідомі
значення null, timestamps timezone-aware. Delete замінено явною деактивацією.

Cookie HttpOnly/SameSite=Strict; Secure=false лише для поточного loopback HTTP.
Production deployment, TLS, login throttling, повний permission matrix та security
review залишаються окремою роботою. Власниця не затверджувала ці demo defaults як
production business rules.
