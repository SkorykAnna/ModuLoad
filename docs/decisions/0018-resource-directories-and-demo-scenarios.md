# ADR 0018 (у робочій копії власниці — 0011) — Довідники ресурсів, екіпажі й synthetic scenario pack

Дата: **2026-12-16**.
Статус: **CONFIRMED product scope; PROPOSED schema/workflow; implementation pending**.

## Контекст

Власниця попросила детальний план, за яким агент зможе розширити можливості TMS
і наповнити базу синтетичними варіаціями водіїв, машин, вантажів, контрагентів і sites.
Поточна сесія змінює документацію; не виконує міграцій, seed або deployment.

Повний контракт: [RESOURCE_DIRECTORY_DEVELOPMENT_PLAN.md](../RESOURCE_DIRECTORY_DEVELOPMENT_PLAN.md).

## Підтверджено власницею

- Company Trucks і Company Drivers — окремі вкладки одного розділу. Carriers,
  Brokers, Facilities (shipper/receiver sites), Warehouses & Cross-docks — окремі
  довідники. Warehouses мають own/external, paid/free та service notes.
- Водій може не мати машини; машина може мати двох водіїв true team. Показувати
  current assignment з обох боків, незалежні vehicle/driver statuses.
- Для capacity використовувати cargo-space dimensions і payload, а не вагу
  машини або номінальну/exterior довжину. Requested equipment checklist/counts
  повністю наведений у §5 плану; driver traits/documents/preferences — у §6.
- Broker/site/warehouse tags та contacts; кілька телефонів водія з primary/backup.
- Близько десяти варіацій ресурсів і вантажів, ordinary/direct/partial/multi-PU/
  multi-DEL, own fleet/external carrier, warehouses/cross-docks, карта для demo.
- Вигадані names/addresses/fixtures дозволені. Excel може підказувати процесні
  ідеї; це не blanket дозвіл на raw import, передачу контактів або credentials.
- Уточнення в цій сесії: **POC only** — Point of contact only; **No border areas**
  — не їздить до міст біля кордонів, наприклад El Paso/Laredo, не заборона всього TX.

## Інженерні рішення для реалізації (PROPOSED)

1. Одна PostgreSQL БД, окремі UI directories; зберегти party/location identity
   при кількох ролях. «Окремі бази» не трактувати як незалежні databases.
2. Current assignment — проєкція history-aware crew model. SOLO = один driver,
   TRUE_TEAM = два distinct drivers; interval conflict protection на реальному PG.
3. Active/archive, service/movement, duty/availability — окремі осі. Assignment
   і planned route не створюють pickup/receipt/delivery або HOS facts.
4. Typed extensible feature catalogs, tri-state unknown/no/yes, counts та mutually
   exclusive alternatives; не flat unchecked booleans для всієї семантики.
5. Work authorization/doc details — restricted; репутаційні теги — dated internal
   assessments, не підтверджені твердження про реальних людей/компанії. Proposed
   RBAC і safe defaults наведені у §9/18 плану.
6. Existing nominal/gross fields зберегти, але прибрати з основного cargo-fit UI.
   Немає destructive schema cleanup або підміни номіналу реальною місткістю.
7. Deterministic explicit `resource-demo-v1` seed після R1–R3. Dry-run first,
   stable IDs/clock, no overwrite edits, no reset. Manifest §12 включає positive
   та negative cases; count targets не є загальними counts existing DB.
8. Map: authored approximate synthetic pins окремо від verified/geocoded addresses;
   Mapbox storage eligibility перевіряти перед persistence. Платний режим не
   активується автоматично. Наявний дозвіл на synthetic Mapbox за ADR 0009 збережено.
9. R0 усуває review defects/документаційні розбіжності; R1–R4 завершують ресурсний
   foundation; R5 shipment scenarios; R6 тільки через master-spec operational gates.

## Наслідки та пріоритети

Цей ADR уточнює ADR 0006/0008/0009/0010 новим запитом власниці; historical facts
не переписуються як уже виконана робота. Master spec зберігає цільові custody,
capacity, financial та permission інваріанти. Деталі schema/UI/limits з плану
не приписувати власниці як затверджені business rules.

Власниця замовила **план для агента**, тому у цій сесії БД не наповнюється.
Фактичні результати реалізації й нових tests з'являтимуться у implementation status
після окремих зрізів. Реальні інтеграції/повідомлення/автоматичні imports не додані.
