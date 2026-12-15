# ADR 0008 — Users, roles and facility scope (Phase 1)

Дата: 2026-12-15. Рішення власниці: мінімальний набір ролей **Admin,
Dispatcher, Read-only**; facility scope — одразу; користувачів створює Admin
через UI. Решта ролей зі spec 3.2 (Booking, Warehouse Operator, OTR Planner,
Accounting) додаються разом із відповідними модулями.

| Роль | Права зараз |
|---|---|
| Admin | усі довідники, equipment catalog, користувачі |
| Dispatcher | parties, locations, drivers, vehicles; без equipment profiles і users |
| Read-only | перегляд |

- Права перевіряє сервер (`app/permissions.py`); UI лише ховає недоступні дії.
  Роль читається з membership на кожен запит — зміна діє одразу.
- `memberships.roles` обмежено CHECK на відомі значення (migration 0006).
- Facility scope: `memberships.all_facilities` або явний список
  `membership_facilities` (лише locations kind `FACILITY` своєї організації).
  Зараз facility-bound записів ще немає; `facility_allowed()` обов'язковий для
  warehouse-записів Phase 5. Довідники видимі всім ролям.
- Новий користувач і reset пароля → тимчасовий пароль показується **один раз**
  адміну, зберігається лише Argon2 hash; `password_change_required` блокує API
  (403 `PASSWORD_CHANGE_REQUIRED`) до зміни пароля. Reset і деактивація
  відкликають сесії; зміна власного пароля відкликає інші сесії.
- Захист від lockout: адмін не може зняти власну роль Admin чи деактивувати себе;
  в організації завжди лишається ≥1 активний Admin.
- Audit: `audit_events` з `entity_type = user` (CREATE / UPDATE / RESET_PASSWORD);
  users ще не мають optimistic version, тому `entity_version = 1`.
- Admin endpoints не використовують idempotency receipts, бо відповідь може
  містити тимчасовий пароль, який не можна зберігати.
