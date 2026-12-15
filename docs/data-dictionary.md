# Поточний data dictionary

Реалізована schema `0002_references`; майбутня logical model — master spec §6.

| Таблиця | Поля та призначення |
|---|---|
| organizations | UUID PK, name, timezone, demo_mode=true, created_at/updated_at timestamptz; organization CRUD ще немає |
| users | UUID PK, unique username, Argon2 password_hash, active, created_at; credentials не повертаються API |
| memberships | Composite PK user_id/organization_id, roles JSONB nonempty; підтримує кілька ролей |
| auth_sessions | SHA-256 token_hash PK, composite FK на membership, csrf_token, expires_at/revoked_at/created_at; logout відкликає session |
| parties | Спільні reference fields та roles JSONB: BROKER/CUSTOMER/SHIPPER/RECEIVER/CARRIER/OPERATING_ENTITY |
| locations | Спільні fields, kind CITY/FACILITY/UNRESOLVED, nullable city/state/timezone; IANA timezone перевіряється API |
| equipment_profiles | Спільні fields, nullable nominal_length_in/internal_length_in/internal_width_in/floor_spots/payload_lb; Decimal, known > 0 |
| audit_events | UUID PK, organization_id, actor_id, entity_type/entity_id, action, entity_version, occurred_at; без snapshot raw values |
| command_receipts | UUID PK, FK membership, unique organization/user/key, request_hash, response JSONB, created_at; повтор команди без дублювання запису/audit |
| alembic_version | Поточна revision; не product data |

Спільні reference fields: UUID id, organization_id FK RESTRICT, непорожня name,
nullable notes, active, origin (`MANUAL` або seed `DEMO_SYNTHETIC`), positive
version, created_at/updated_at timestamptz. API scope береться із session,
а не з довіреного organization_id у payload. PATCH вимагає поточну version;
конфлікт повертає 409. Deactivate зберігає запис та історію.

Порожні optional текстові поля нормалізуються до null. Timestamps — timezone-aware;
UI показує local browser timezone. Organization timezone seed — America/Chicago;
редагування організації ще немає. Decimal повертається API як рядок.

`DEMO_52FT`: nominal_length_in=624, решта physical/capacity fields=null.
Номінал не визначає usable dimensions, pallet count або допустимий payload.
Location з kind FACILITY — лише reference, не warehouse inventory чи facility access scope.

Shipment, handling unit, local task, receipt, inventory, trip і allocation tables
ще немає. Audit reference edit не є freight/custody event. Membership permissions
ADMIN/READ_ONLY — demo implementation defaults за ADR 0005.