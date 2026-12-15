# Cubature — Master Product & Engineering Specification

**Версія:** 1.2 · 15 грудня 2026 · Зміна: підтверджено mixed fleet, direct/warehouse/standard freight, carriers, maps та regulatory-aware scheduling. Статус: специфікація для поетапної реалізації; OPEN/PROPOSED не затверджені  
**Призначення:** єдине джерело контексту для AI coding agents (Codex, ChatGPT тощо), розробника та власниці продукту.  
**Ринок:** внутрішні вантажні перевезення США: звичайні multi-stop loads, direct partials та warehouse consolidation, власний і залучений транспорт різних розмірів. Lombard — один зі складських сценаріїв, не обов'язкова точка кожного shipment.  
**Мова:** документація українською; код, API, назви полів та початковий UI англійською (US English).  
**Назва [CONFIRMED]:** Cubature — погоджено власницею 15 грудня 2026. Попередня робоча назва: Partial Freight TMS.  
**Режим даних:** лише навчальний прототип; вихідні Excel надані як видозмінені дані, не як реальні бізнес-записи.

---

## 0. Інструкція агенту: прочитати ПЕРЕД будь-якою роботою

Цей документ описує продукт, а не існуючу реалізацію. Не стверджуй, що код, БД, інтеграція чи функція вже існують, доки не перевіриш репозиторій. Власниця продукту має практичний досвід US logistics; завдання системи — усунути ручне зіставлення Local Schedule і Chicago Planning, а не навчати її базовій диспетчеризації.

Позначення вимог:
- **[CONFIRMED]** — безпосередньо визначено власницею в поточному запиті.
- **[OBSERVED]** — підтверджено оглядом наданих Excel; зміст окремих неоднозначних полів може потребувати підтвердження.
- **[PROPOSED]** — рекомендоване проєктне рішення, ще не затверджене власницею.
- **[OPEN]** — питання, яке не можна самостійно перетворювати на факт. Для MVP використовувати задокументований безпечний default або вимкнути функцію.

**Межі відновлення контексту:** попередню детальну розмову саме про цю TMS не вдалося знайти в доступній історії. Тому не приписуй власниці раніше погоджених технологій, назв, формул, правил оплати, кольорів, ролей чи функцій. Ця версія відтворює підтверджене ядро з поточного запиту та Excel; решта — пропозиції. Якщо власниця надасть попередній план, зіставити його з цим документом, узгодити розбіжності та оновити ADR (architecture decision records).

### 0.1 Порядок роботи AI-агента

1. Прочитай весь файл та наявні `README.md`, `AGENTS.md`, `docs/decisions/`, `docs/IMPLEMENTATION_STATUS.md` і код, якщо вони існують.
2. Сформуй короткий план найближчого завершеного етапу з переліком файлів, міграцій і тестів. Не пиши весь застосунок одним неконтрольованим патчем.
3. Працюй вертикальними зрізами: модель → міграція → domain service → API → UI → tests → demo. Кожен етап має запускатися і бути перевірюваним.
4. Не змінюй оригінали Excel; використовуй копії лише локально. Не публікуй raw data, credentials, контакти чи приватні документи. Не надсилай дані зовнішнім сервісам без окремого погодження.
5. Не вигадуй точних дат, ваг, ставок, адрес, геокоординат, розмірів і статусів. Невідомі значення зберігай як `null`, позначай причину, показуй warning. Нуль — це окреме від unknown значення.
6. Не запускай destructive migrations, не видаляй записи та не змінюй remote deployment без явного дозволу. Використовуй transactions, rollback, Git та контрольовані міграції.
7. Не відправляй автоматично листи брокерам, не бронюй вантажі, не підключай реальні ELD, не роби зовнішні API calls із демоданими. Mock adapters за замовчуванням.
8. Після кожного етапу онови `docs/IMPLEMENTATION_STATUS.md`: що зроблено, що не зроблено, рішення, тести з фактичними результатами, відомі дефекти, наступний етап. Якщо тест не запускався — так і напиши.
9. Підтримуй українські пояснення для власниці, English code identifiers, типізовані схеми і тестовані правила. Будь-які припущення винеси в ADR.
10. Якщо бракує несуттєвої інформації — продовжуй із явно позначеним demo default. Якщо питання впливає на незворотну зміну, безпеку чи комерційний облік — заблокуй тільки цю дію та зафіксуй питання, решту розробляй.

### 0.2 Незмінні інваріанти

- Shipment ≠ trip ≠ trailer ≠ stop ≠ pallet ≠ warehouse receipt.
- Один shipment може мати багато pickup/delivery stops, багато handling units і більше одного transportation leg.
- Один trip може перевозити кілька shipment allocations; статус і фінанси кожного shipment залишаються окремими.
- Не ототожнювати `FTL/LTL` з фактичним зайняттям трейлера. Позначка FTL не дає автоматичного права консолідувати: потрібен дозвіл/правила сумісності.
- Expected ≠ received ≠ loaded ≠ delivered. План не створює фактичну подію.
- Жодного подвійного використання фізичної вантажної одиниці; історія руху зберігається.
- Невідомий обсяг або вага не може непомітно перетворюватися на 0 і проходити capacity validation.
- Підсумковий рядок Excel не є новим shipment. Підсумки рахуються з нормалізованих записів, без подвоєння.
- Автоматичний план — пропозиція. Публікація, dispatch та підтвердження фізичних подій — контрольована дія користувача.

---

## 1. Product vision і межі MVP

### 1.1 Підтверджений процес

[CONFIRMED] Local Schedule — планування локальних пікапів, доставка вантажів на склад консолідації у Lombard, Illinois. Chicago Planning New — планування відправлень сформованим 52-футовим трейлером зі складу. Обидві таблиці дозволено використовувати для прототипної БД як навчальні матеріали. Написання «Домбард» у запиті трактовано як Lombard на підставі повторюваних `Lombard`, `lombard`, `lmbrd` у Local Schedule.

[PROPOSED] Побудувати multi-user web TMS з центральним shipment registry, local dispatch board, warehouse inventory, outbound planning board та execution tracking. Основний результат — координатор бачить, що саме має бути підібране, що вже на складі, що зарезервоване під рейс, що фактично завантажене, чи можливе наступне відправлення, коли доставити та які витрати виникли.

### 1.1a Уточнення власниці — повний операційний scope [CONFIRMED, 2026-12-15]

- Підтримувати 52-ft trailers, straight/box trucks номінальних 22–26 ft,
  усі варіанти **корисної внутрішньої довжини 200–322 in**, small straights,
  Sprinters і cargo vans. Діапазон 200–322 in уточнений власницею як внутрішня
  довжина, не wheelbase, exterior чи номінальна довжина. Це не глобальний
  min/max для всього fleet: менші vans та довші trailers теж допустимі.
- Звичайний commercial load: один broker, один перевізник/водій, одна або
  кілька PU та одна або кілька DEL. Один shipment не дублюється через stops.
- Direct partial: одна машина збирає та доставляє кілька окремих shipments;
  склад не обов'язковий, capacity перераховується на кожному segment.
- Warehouse consolidation: різні inbound resources/locations → фактичне
  приймання → consolidation/storage/handling → outbound resource. Видимі
  окремі витрати local leg, unloading, handling/consolidation, storage,
  loading, outbound carrier. Метод allocation і тарифи залишаються OPEN.
- Власні drivers/vehicles та багато зовнішніх carriers з їх drivers/vehicles.
  Carrier не замінюється одним умовним driver. Розміри належать конкретній
  машині/профілю, не людині. Заміна driver не змінює capacity машини.
- Американські manufacturer/fleet specifications використовувати як
  versioned довідкові джерела із model/configuration/source URL/date.
  Catalog specification не дорівнює перевіреним габаритам конкретного unit.
- Maps та route visibility потрібні для цих сценаріїв. Наявність карти,
  geocoding, truck-safe routing, live tracking та HOS — окремі можливості.
  Provider і зовнішня передача addresses/coordinates не погоджені цим уточненням.
- Час плану враховує applicable driving/duty/rest limits, доступність водія,
  service/waiting/warehouse consolidation. Sprinter/cargo van не отримує
  автоматичний статус «без регуляцій»: applicability залежить від actual/rated
  vehicle/combination weights, operation/jurisdiction, cargo та exceptions.
  HOS, ELD та CDL requirements визначаються окремо. Unknown не означає exempt.

Джерела й межі: `docs/US_EQUIPMENT_AND_REGULATIONS.md`; рішення зрізу Phase 1:
ADR 0006. Цей scope — вимоги продукту, не твердження про готові operational modules.

### 1.2 Єдина модель для ordinary loads і partial freight

У partial freight комерційний load може займати лише кілька spots, а транспортний trip об'єднує кілька таких loads. Стандартна модель «одна заявка = один водій = один трейлер = одна доставка» руйнує зв'язок між local і OTR, не підтримує кілька пікапів та складування, дублює revenue та заважає перераховувати вільне місце на кожному відрізку. Наш продукт повинен планувати на рівні фізичного вантажу та його переміщень, не втрачаючи комерційний контекст.

### 1.3 Модулі й пріоритети

| ID | Модуль | MVP |
|---|---|---|
| M01 | Shipment registry + references + stops | P0 |
| M02 | XLSX import / staging / review / linkage | P0 |
| M03 | Local dispatch / driver schedule | P0 |
| M04 | Lombard warehouse / receiving / inventory / picking | P0 |
| M05 | Outbound planning / trip builder / capacity timeline | P0 |
| M06 | Appointments / dispatch / tracking / exceptions / POD | P0, manual tracking |
| M07 | Finance / trip profitability | P1, basic draft totals in MVP |
| M08 | Reports / KPI / exports | P1 |
| M09 | Suggested consolidation & stop order | P1, deterministic baseline after P0 |
| M10 | Broker portal / driver mobile / live maps / ELD / EDI | P2, separate approval |

MVP не повинен бути ERP, автоматичною біржею вантажів, повноцінною бухгалтерією, сертифікованою HOS-системою чи реальним driver tracking. Не реалізовувати multi-tenant SaaS billing, AI chatbot, GPS surveillance, OCR rate confirmations та 3D bin packing до завершення core workflow.

### 1.4 Критерій успіху

З одного екрану знайти shipment, побачити всі pickup/delivery stops, planned/actual кількість, поточну локацію, local task, receipt, outbound trip, delivery/POD і пов'язані витрати. З outbound board — створити рейс із кількох сумісних shipments, перевірити readiness, capacity на всіх відрізках і time windows, призначити trailer/driver, підтвердити завантаження та завершити delivery. Власниця може повторити цей сценарій у локальному демо без ручного редагування БД.

---

## 2. Source audit: фактична структура Excel

### 2.1 Охоплення аналізу

Обидві книги відкриті напряму як XLSX (OOXML). Перевірено назви всіх вкладок, наявність значень, репрезентативні рядки, формули та приклади зміни схем. Оригінали не модифіковано. Це не повний бухгалтерський аудит і не повна перевірка кожного shipment або кольору.

| Файл | Вкладок | Рядків з непорожніми значеннями | Примітка |
|---|---:|---:|---|
| `Local Schedule.xlsx` | 51 | 37 420 | `Now`, `02.24`, `01.24` ... `Copy of 01.20` |
| `Chicago Planning New (1).xlsx` | 18 | 10 618 | `NOW`, `February 2024` ... `February 2023`, dispatch info, 3 порожні Sheet-вкладки |

Це **кількість рядків із хоча б одним непорожнім значенням**, включно із заголовками, нотатками, підсумками, повторними stop rows та іншими записами; це НЕ кількість унікальних shipments, trips чи виконаних перевезень. Дата у назві історичного місяця не є гарантією року кожної клітинки.

### 2.2 Local Schedule: сучасний профіль `Now` (попереднє мапування)

У `Now` немає стабільного рядка заголовків із назвою кожного поля. Профіль виведено з повторюваних патернів; його має підтвердити importer preview.

| Excel | Значення / приклад | Canonical field / застереження |
|---|---|---|
| A | reference або `PU1/ ...` | `references[]`, `stop_sequence_hint`; raw identifier |
| B | шестизначний внутрішній номер у багатьох нових рядках | `shipment_internal_ref_candidate` (string) |
| C | числа ставок у `Now`, імена в архівних рядках | `amount_candidate` або `person_label`, залежно від профілю та row type |
| D | broker / company combo | `broker_label_raw`, `operating_company_label_candidate` |
| E | local assignee, cancel text, `EVTS - ...` | `assignment_raw`, `status_candidate`, `cost_candidate` окремо |
| F | origin, pickup city або `lmbrd` | `origin_location_raw` |
| G | destination, іноді кінцеве місто за межами Midwest | `destination_location_raw`; не завжди кінцева точка локального leg |
| H | pickup date або date separator | `pickup_date_candidate`, `group_date_hint` |
| I | pickup time, time window, operational note | `pickup_window_candidate` |
| J | delivery date / appointment / operational note | `delivery_date_or_window_candidate` |
| K | trailer/equipment number, час, spots text | `equipment_ref_candidate` або `delivery_time/space_hint` залежно від рядка |
| L | `FTL`, `FTL/ 24`, `10 spots +-` | `service_type_raw`, `pallet_or_spots_hint` |
| M | часто числова вага; трапляються підозрілі значення | `weight_candidate`, не імпортувати без валідації |
| N–Q+ | notes, company, address, additional identifiers | `extra_fields_raw`, `notes`, `reference_candidates` |

Приклади, що вимагають окремих моделей:
- `Now!30:31`: `PU1` / `PU2` мають спільний внутрішній ref, різні origin і pickup windows, але повторюють суму та вагу. Не рахувати як два незалежні commercial shipments; не сумувати повторену загальну вагу/ставку без підтвердження її scope.
- `Now!70:71`: ще один multi-pickup із різними числами ваги. Не застосовувати до нього правило «завжди дедуплікувати вагу»; зберігати рівень вимірювання як unknown, доки не встановлено shipment/stop scope.
- `Now!35:38`: canceled/cancelled by broker; це історія, а не активний рейс.
- `Now!3:5`, `122:124`, `192:194`: локальні movements, сервіс, трейлерні задачі; деякі без shipment ID. Потрібен незалежний `local_task` з `task_type`.
- `01.24!154`, `01.24!241`: destination явно Lombard; це хороші приклади inbound candidates.
- Частина Local Schedule описує локальні доставки, прямі FTL, maintenance, trailer drops, а не тільки pickups на склад. Не примушувати всі рядки проходити Lombard.

### 2.3 Local Schedule: історичні відмінності

`02.24` / `01.24`: колонка C може бути іменем OTR assignee, D — broker, E — local assignee, H/I/J — різні поєднання дат/часу. Наприклад, `02.24!4:8` — схоже на delivery-related rows, а `02.24!15:18` — pickup-style rows. `6.23` має equipment у J, FTL у K, weight у L, company у M. `01.22` має internal ref в A, broker у C, origin E, destination F; структура зсунута. `Copy of 01.20` — ще один профіль із окремими колонками дат/ваги/кількості. Не використовувати один positional parser для всіх 51 вкладок.

### 2.4 Chicago Planning: профіль `NOW` (header row 1)

| Excel | Заголовок / спостереження | Canonical destination |
|---|---|---|
| A | `S` (комбіновані references, PU prefixes) | `shipment_reference_raw`, parsed references |
| B | `Broker` | party candidate, combo split via alias table |
| C / D | `City`, `State` | delivery city/state |
| E | `TYPE` (FTL/LTL) | `booked_service_type` |
| F | `expected pallets` | `expected_pallet_count` / raw quantity notation |
| G | `spots` | `floor_spots_expected` / raw |
| H | `receiver name` | consignee label / notes on non-shipment rows |
| I | `tracking` | raw tracking note, parsed event only after review |
| J | `on time?` | historical on-time flag candidate |
| K | unnamed | raw extra |
| L | unnamed, amount values and SUM in archive | `revenue_candidate` (verify scope/currency) |
| M | `exp` | signed expense candidate (may include local cost) |
| N | `weight` | `weight_candidate` (US lb default only after profile approval) |
| O | `booked by` | booked-by label |
| P | `del#` | appointment/delivery confirmation raw; trailer on trip rows |
| Q | `date` | delivery date candidate |
| R | `NEW DEL TIME` | current appointment raw |
| S | `Original DEL Time` | original appointment raw; preserve history |
| T | unnamed, values e.g. `1 A`, `2 C`, numbers | warehouse location candidate (not confirmed) |
| U | unnamed, PO/confirmation strings | `references[]` (PO, delivery refs, unknown) |
| V / W / X | `PU CITY`, `PU DATE`, `PU TIME` | pickup city/date/window |

Наявні ознаки:
- `NOW!14:15` — спільний shipment із PU1/PU2, окремі pallets/spots/weight, різні pickup cities; ставка заповнена один раз. `NOW!26:28` — три пікапи для одного shipment.
- `NOW!76`: рядок LTL із одним pallet / одним spot; інші рядки позначені FTL з малим числом spots. TYPE не є фізичним footprint.
- `NOW!13`, `16`, `20`, `23`, `37`: кількість може бути `4 on the way pu`, `13/12`, `40ft`, `45642.0`, `12?`; це різні семантики або Excel date coercion. Не інтерпретувати slash без підтвердження; не трактувати 45642 як 45 642 pallets.
- `February 2024!3:5`: два shipment rows + summary `RDY`, `trip 13319`, trailer candidate у P, L5=`SUM(L3:L4)` з cached total 3515. Це trip group, а не три shipments. `!11:13`: інша група, підсумок `Out`, `Delivered`, сума у L. `!15:17`: single-load dispatch, expense, `Delivered, no POD yet`, `LATE` — окремі виміри стану.
- `January 2024!12:14`, `!16:18`, `!27:30`: архівні групи з trip summary; формула є сильнішим доказом membership, ніж сусідство рядків, але і її потрібно перевіряти на references/row types.
- `February 2023` має компактнішу структуру: destination разом у C, type/pallets у D, spots E, receiver F, amount H, expense I, weight J, booked by K, delivery window M, location hint N, PO O. Окремий parser profile.
- `IMPORTANT DISPATCH INFO` містить списки компаній, contact/credentials-like поля та operational restrictions. **Повністю виключити з автосіду й будь-якого зовнішнього обміну.** Не намагатися логінитися. Якщо потрібні demo brokers/carriers — створити вигадані назви та `example.test` адреси. `Sheet30`, `Sheet26`, `Sheet34` порожні за значеннями, пропускати з report.

### 2.5 Зіставлення двох книг

Виконано попередню heuristic перевірку: Local B = рівно 6 цифр (або Excel `.0`) + F/G; Chicago A містить окремий шестизначний numeric token + broker/city та валідний US state у D. Результат — число **унікальних кандидатів**, а не доведені joins.

| Пара вкладок | Local candidates | Chicago candidates | Спільні candidate IDs |
|---|---:|---:|---:|
| `Now` / `NOW` | 311 | 64 | 0 |
| `02.24` / `February 2024` | 547 | 77 | 61 |
| `01.24` / `January 2024` | 620 | 392 | 354 |

Наприклад, `02.24!98` ↔ `February 2024!73` — candidate ref 148069; `01.24!65` ↔ `January 2024!168` — candidate ref 147104. Не підтверджено всі додаткові атрибути цих пар. Нуль у парі Now не означає відсутність зв'язків в інших місяцях; поточні зрізи різні. Join має шукати між вкладками і сусідніми періодами, а не тільки по назві місяця.

---

## 3. Domain glossary і модель фізичного потоку

| Термін | Значення в системі |
|---|---|
| Shipment / commercial load | Договірна одиниця вантажу: refs, broker, pickup/delivery instructions, revenue, permissions. |
| Shipment stop | Зобов'язання отримати/доставити вантаж у визначеному місці й вікні. Не тотожне stop конкретного trip. |
| Handling unit (HU) | Фізична одиниця або однорідна партія з quantity, weight, footprint, stackability, destination. |
| Leg | Етап руху певної кількості HU від одного місця до іншого. |
| Local task | Завдання водію: pickup, delivery, shuttle, trailer move, maintenance тощо. |
| Warehouse receipt | Фактичне приймання конкретного вантажу, час, кількість, стан. |
| Inventory position | Поточна фізична локація та доступний/зарезервований стан HU. |
| Trip / outbound load plan | Рейс транспортного засобу з ordered stops і allocations. |
| Trailer | Конкретне обладнання; має незалежну доступність, місткість, статус. |
| Spot | Умовне зайняття місця під pallet footprint, не тотожне pallet count. |
| Appointment | Заплановане time window, тип, local timezone, version history. |
| POD | Proof of delivery. Delivered і POD received — різні стани. |
| Accessorial | Додатковий revenue/cost: detention, layover, lumper тощо; лише за підтвердженими записами. |

### 3.1 Наскрізна схема

```mermaid
flowchart LR
    A[Commercial shipment] --> B[Pickup stops]
    B --> C[Local tasks and legs]
    C --> D[Warehouse receiving]
    D --> E[Available inventory]
    E --> F[Outbound allocations]
    F --> G[Trip and ordered stops]
    G --> H[Dispatch and delivery]
    H --> I[POD and closeout]
    B --> J[Approved direct movement]
    J --> G
    D --> K[Discrepancy or hold]
    K --> E
```

Не створювати фіктивний receipt, якщо pickup відбувся on the way або direct movement. У моделі підтримати cross-dock без довгого storage, mixed warehouse + en-route pickup, local final delivery, returns і canceled-before-pickup. Після pickup cancellation не дозволяти знищити вантаж: exception workflow має визначити return / hold / redirect з повною історією.

### 3.2 Ролі (пропозиція)

| Role | Основні права |
|---|---|
| Admin | configuration, roles, demo imports, audit; не обходить physical invariants |
| Booking | створення shipment, refs, customer instructions, appointments, commercial terms |
| Local Dispatcher | local tasks, routes, assignment, pickup status, ETA |
| Warehouse Operator | receipt, inspection, bin moves, count correction request, picking/loading/unloading |
| OTR Planner / Dispatcher | trip draft, allocation, validation, dispatch, tracking, exception handling |
| Accounting / Analyst | finance, reports, review, controlled exports |
| Read-only | лише дозволені записи й звіти; без фінансів за замовчуванням |

Одна людина може мати кілька ролей. MVP має server-side RBAC (не тільки hidden button). Scope: organization + facility, навіть якщо demo містить одну організацію. Не створювати окрему базу на кожну роль.

---

## 4. Functional requirements: detailed workflows

### FR-01 — Shipment registry

Create / edit / clone (new identity) / search / filter / archive. Мінімум для draft: internal ID generated, origin/destination candidates, creation time; для booking confirmation потрібні parties, reference, applicable stops/windows, service type/permissions. `UNKNOWN` допустимо в imported draft, але блокує planning readiness де потрібне поле. Shipment details показує commercial, stops, cargo, assignments, inventory, route, finance, documents, activity. External IDs зберігати many-to-one з `reference_type`, issuer, normalized value, raw value. Один номер не є глобально унікальним для всіх broker/account.

Acceptance: два PU одного load видно як один shipment із двома stops; search знаходить його за будь-яким ref; зміна appointment не стирає original; дубль створює review candidate, а не silent overwrite.

### FR-02 — Local schedule / dispatch

Daily/weekly grid у timezone операційної бази; за замовчуванням America/Chicago. Відображати driver rows / time, unassigned pool, pickup/delivery windows, route sequence, planned travel & service, task type, equipment, pickup readiness. Planned order не є GPS. Drag-and-drop assignment через API з preview конфліктів; keyboard-accessible alternative (select driver, sequence, time). Не змішувати availability водія і availability trailer. Дозволити task без shipment (maintenance/trailer movement) та task з кількома shipments.

Flow: planner creates task from selected pickup stop(s) → assign resources → validate → dispatch → actual arrival → pickup quantity/condition → departure → warehouse arrival/receive або direct delivery. Failed pickup: reason, rebook, history, notification draft. Відрізняти actual pickup від planned pickup; якщо source row лише містить assignment, статус залишається imported/unknown.

Acceptance: конфлікт двох overlapping tasks одного driver відхилено; local delivery не створює inventory; pickup частини вантажу не закриває решту; скасований task не зникає з history.

### FR-03 — Warehouse receiving / inventory

Inbound expected queue генерується з approved local/direct legs; receiving operator обирає shipment/stop, вводить received pallets/HU, actual weight/spots (якщо відомо), condition, location, receiver, timestamp, notes. За потреби роздрукувати demo label HU ID/QR (без зовнішніх сервісів). Не вимагати scanned barcode у MVP. Receipt може бути частковим. Розбіжності expected vs received, damage, unknown owner, hold виносяться в exceptions; доступна для planning лише verified available quantity. Bin location: facility → zone → bin (наприклад, `1-A` як candidate зі source, не як факт геометрії). Warehouse board: expected, on hand, reserved, staged, loaded, hold; inventory aging, destination/lane, earliest departure.

Movements: `RECEIVE`, `PUTAWAY`, `MOVE`, `RESERVE`, `RELEASE`, `STAGE`, `LOAD`, `UNLOAD`, `ADJUST`, `RETURN`. Не дозволяти negative stock; adjustment із reason та audit; correction через reversing movement, не редагування старої події. Для transfer reservation не змінює фізичну локацію; `LOAD` змінює custody на trip. Inventory balance = ledger projection, reconciled per HU/location/status.

Acceptance: received 8 із expected 10 → 8 available, 2 pending; reservation 6 залишає 2 free; cancel release повертає 6; два concurrent reservation requests не можуть перевищити 8; damage hold не dispatchable.

### FR-04 — Outbound trip builder

Створення trip із Lombard або іншого дозволеного origin, departure date, target lane, equipment type, carrier/driver, ordered stops, planned appointments. Pool: ready warehouse freight, inbound expected freight окремою смугою, approved en-route pickups; search by state, city, date, broker, weight, spots, readiness, permissions. Add/remove allocations — на рівні HU/quantity, а не просто рядок shipment. Default: no split; split можливий тільки за дозволом shipment rule і на цілих disjoint units. Планувальник бачить current vs projected capacity та blocker reasons.

Trip states: draft → planned → staged/ready → dispatched → in_transit → completed → closed; canceled до dispatch, after dispatch exception workflow. Trip can contain multiple pickup/delivery actions at same stop. Planner може змінювати послідовність, lock окремі stops або allocations. Не перекомпоновувати dispatched trip автоматично. Створювати plan revision, optimistic lock та audit при публікації. `Save draft` дозволяє incomplete draft; `Publish plan` вимагає hard constraints та підтверджені необхідні поля; `Dispatch` додатково вимагає actual load confirmation, assignments та approved en-route plan.

Acceptance: три shipments в одному trailer; одна доставка вивільняє capacity; наступний pickup може її використати; tentative freight видно, але не видається за on-hand; один HU не можна активувати у двох trips; скасування draft не змінює actual stock.

### FR-05 — Loading / manifest / dispatch

Warehouse operator відкриває picklist/manifest, підтверджує HU IDs, quantity, condition, planned vs actual, trailer. Loading sequence допомагає доступу до early deliveries, але оператор підтверджує реальну можливість. Якщо actual weight/footprint відрізняються, revalidate plan, stop dispatch on hard violation. Missing HU → hold або approved plan revision. Seal number optional, mandatory only per policy. Manifest immutable snapshot при dispatch, revisions after exception не переписують старий документ. Generate local printable HTML/PDF later; MVP browser print / CSV with no private info by default.

### FR-06 — Appointments / tracking / exceptions

Window types: `EXACT`, `RANGE`, `BY`, `FROM`, `FCFS`, `OPEN_24H`, `UNKNOWN`. Зберігати original raw, local date, time zone, UTC interval, confidence, current version. Appointment change requires reason, source, actor, time. Не підміняти `by 1pm` фіксованим 13:00; не трактувати `24/7` як нічний slot; appointment unknown не означає unrestricted. Track actual arrival/departure and manual ETA, ETA source timestamp and freshness. Exceptions: missed appointment, pickup failed, missing/damaged freight, over-capacity, equipment unavailable, unapproved split, location unknown, late ETA, POD missing, incorrect source, financial mismatch. Severity info/warning/blocker; assign owner, resolution, due date, related entities, evidence, status. Critical rule violations не обходяться звичайним override.

### FR-07 — Delivery and POD

At each delivery stop record arrival, actual unload/delivery per HU, accepted/short/damaged/refused quantity, recipient label optional, notes, departure. Delivery partial status if remainder not delivered; refused HU stays in custody, replan/return. Upload POD file to local storage (safe mime/size; no public bucket); POD required policy per shipment. `DELIVERED` may precede `POD_RECEIVED`; no false on-time result from missing actual. Finance close only when required evidence/expenses reviewed or explicitly flagged through policy.

### FR-08 — Financial view

Read/write draft commercial charges and actual cost entries with currency USD and Decimal (never float), scope (shipment/trip/local task/warehouse), source, category, status `ESTIMATED/ACTUAL/APPROVED/VOID`, payer/payee, notes. Preserve negative expense raw; normalize signed display with explicit direction, not absolute value blindly. Do not infer invoicing from source `exp`. Local costs, OTR carrier cost, fuel/tolls/handling etc. separate. Trip-level revenue from unique shipment charge allocation; don't count summary formulas as revenue. Financial totals show completeness; estimated vs actual separate. Settlement and invoices out of MVP.

### FR-09 — Search / reporting / export

Global search by shipment, external ref, trip number, trailer, location, broker. Saved filters: not picked up, at warehouse, missing weight/spots, ready to plan, reserved, dispatched, late risk, delivered no POD, unresolved import. Reports: local workload, warehouse dwell, departure readiness, outbound capacity, service, revenue/cost/margin, data quality. CSV export selected filters and columns, metadata as-of UTC, no credential data, sanitize CSV injection. User sees how metric denominator is defined.

---
## 5. Capacity, consolidation and route planning engine

### 5.1 Equipment profiles: mixed US fleet, без фіксованої місткості

Оновлення v1.2 [CONFIRMED]: 52 ft нижче — лише один nominal profile. Обов'язкові
також straight/box trucks (зокрема будь-яка внутрішня довжина 200–322 in), small
straights, Sprinters/cargo vans. Profiles і concrete vehicles окремі; nullable
usable length/width/height, rear door opening, wheel-well clearance, payload,
GVWR/GCWR та external dimensions не взаємозамінні. Публічні specs — довідкові,
підтверджені unit measurements — окреме джерело; зберігати provenance.

[CONFIRMED] Цільовий трейлер у запиті — 52 ft. [OPEN] Чи це точна внутрішня довжина, номінальна довжина чи робоча назва типу обладнання. У seed створити `DEMO_52FT`, номінальна довжина 624 in; usable internal dimensions, floor spots, payload limit, equipment/axle restrictions задаються окремо. Не підміняти 52 на 53. Для тестів дозволений явно умовний профіль: 26 spots, payload 40 000 lb, usable width 100 in, internal length 620 in; це не підтверджені реальні specs чи legal limits. Адміністратор повинен мати змогу змінювати профіль; trip зберігає його snapshot. Реальне завантаження вимагає перевірки габаритів, gross/axle weight, equipment та applicable regulations кваліфікованим персоналом; система MVP не сертифікує законність/безпечність фізичного розміщення.

### 5.2 Pallets, floor spots, linear feet, stacking

Поля quantity незалежні: `pallets`, `floor_spots`, `linear_inches`, `weight_lb`, optional length/width/height per HU, stackability, orientation, handling constraints. Pallets count ≠ floor spots. Приклад: 14 pallets на 7 spots можливі лише при дозволеному та підтвердженому stacking; сам факт 14/7 у джерелі не доказ фізичної можливості. 40ft у полі pallets — length hint 480 in, не 40 pallets; користувач має підтвердити, що це зайнята довжина, а не інший коментар. `13/12` зберігати raw, не ділити та не вважати expected/actual без мапування. Якщо quantity range 12–15 spots підтверджено як range, conservative upper bound 15 для планування; actual 12 після receiving може звільнити space. Не конвертувати spots у linear feet без перевіреного layout; обидві перевірки застосовувати лише коли потрібні й валідні.

For draft, represent `capacity_known`, `capacity_upper_bound`, `unknown_allocations_count`. Unknown -> blocker at publish/dispatch, not green indicator. Stackable values: yes/no/unknown plus maximum layers, permitted top load and handling constraints if known. No stacking inferred from ratio. Use simple 2D floor layout later; for MVP conservative declared floor spots/linear inches/weight, manual loading verification and explicit warnings for geometry and axle distribution.

### 5.3 Segment-based capacity: core algorithm

For route stops `s0 ... sn`, an allocation has `pickup_stop_index`, `delivery_stop_index`, handling unit quantity, known capacity measures, verified permissions. Warehouse-origin cargo is picked up at `s0`; en-route cargo has later pickup. For each leg between stops `i` and `i+1`, active cargo satisfies `pickup_index <= i < delivery_index`. Compute sums of `spots`, `weight_lb`, and `linear_inches` if modeled, plus unknown counts. At each stop, unload before loading only if physically confirmed feasible; same-stop actions have explicit order. Capacity limits apply to each segment, not just trip total or initial manifest. Do not allow delivery before pickup. Distinguish planned from actual onboard cargo and show both; actual delivery frees actual capacity only after confirmation.

```python
# Conceptual pseudocode, not production code.
def validate_plan(trip, allocations, equipment):
    issues, segments = [], []
    for a in allocations:
        check_unique_units(a, issues)
        check_pickup_before_delivery(a, issues)
        check_permissions_and_readiness(a, issues)
    for i in range(len(trip.stops) - 1):
        active = [a for a in allocations if a.pickup_index <= i < a.delivery_index]
        sums = sum_known_measures(active)  # preserve unknowns separately
        if sums.missing_required:
            issues.append(blocker('CAPACITY_UNKNOWN', segment=i))
        for measure in equipment.required_measures:
            if sums.known[measure] > equipment.limit[measure]:
                issues.append(blocker('CAPACITY_EXCEEDED', segment=i, measure=measure))
        segments.append(segment_summary(i, active, sums, equipment))
    return ValidationResult(issues=issues, segments=segments)
```

Example: A 10 spots / 14 000 lb and B 12 spots / 18 000 lb start at Lombard. At stop 1 unload A; at stop 2 pick up C 10 spots / 9 000 lb. Peaks: 22 spots / 32 000 lb, then 12 / 18 000, then 22 / 27 000. Trip aggregate 32 spots does not mean overload; if C pickup precedes unloading A, 32 spots exceeds demo cap 26. Show an explanatory per-segment timeline. A 27-spot allocation with no split permission must fail regardless of revenue.

### 5.4 Hard constraints vs soft preferences

| Hard blockers for approval | Soft scoring / warnings |
|---|---|
| Insufficient verified quantity, duplicate reservation, wrong custody | More deadhead miles, low fill, avoidable dwell |
| Capacity exceeds configured required limits or required values unknown | Excessive stops, handling, route deviation |
| Pickup after delivery, overlapping exclusive equipment/driver assignments | Preferred carrier/lane/driver, preferred sequence |
| Missing required approvals, no co-load/split permission, incompatible equipment/cargo | Estimated margin, cargo age, future opportunity |
| Hard time window infeasible with known travel/service inputs | Appointment risk buffer, uncertain travel estimates |
| Required compliance/availability inputs missing for dispatch | Non-critical metadata completeness |

Dangerous goods, refrigeration, food-grade, odor, fragile/oversized, high-value, no-stack, seal/exclusive-use etc. are restriction fields and compatibility checks. MVP should reject unsupported dangerous/special handling or require explicitly configured rules; do not automate compliance classification. `service_type=FTL` default `consolidation_permission=UNKNOWN`, never infer allowed from historical grouping. Explicit approved permission required for new shared plan. Historical group can display read-only with `permission_unverified` and must not dispatch.

### 5.5 Appointments, ETA and route feasibility

Persist `Location.timezone` as IANA zone (America/Chicago, America/New_York etc.), never infer from state alone where ambiguous. `appointment.local_start/local_end`, `timezone`, date and precision -> UTC conversion with DST ambiguity validation. For exact appointment store target and configured tolerance (default zero until policy set); range uses earliest/latest. For `BY` only end known, do not synthesize source earliest; for FCFS store facility operating windows if verified. Travel provider interface returns distance, estimated duration, source, confidence and timestamp. Demo use fixed synthetic matrix; no geocoding/real road routing required. If travel/service estimates missing, route feasibility `UNKNOWN` and block formal approval where timing is required. No claim that route is truck-safe based on generic passenger-car distances.

Forward schedule: `arrival = previous_departure + travel`; `service_start = max(arrival, window_start)` if known; `departure = service_start + service_duration`; validate latest and facility operating hours. Track waiting and lateness separately, handle pickup and delivery constraints, departure cutoff and breaks via configurable availability. Backward slack optional. Store original appointments and revisions, display source timezone next to times. Actual ETA re-evaluates risk but does not change planned window automatically. Driver availability / remaining drive hours from user-approved estimates; no real HOS/legal compliance guarantee. Add HOS/ELD adapter only after separate validation and approval.

### 5.6 Optimization roadmap

Уточнення v1.2 до §5.5: майбутній ETA має окремі компоненти driving, waiting,
service/handling, consolidation/storage dwell і mandatory rest. Regulatory
applicability та remaining driver clocks мають джерело/дату й UNKNOWN state;
не обирати режим лише з equipment category або ELD exemption. Для assessed
non-HOS operations availability/rest policy усе одно потрібна. Карта не є
підтвердженням truck-safe route. Реальний routing/ELD adapter потребує окремого
дозволу; source research не надає такого дозволу.

P0 manual deterministic planner with exact validation. P1 explainable recommendation engine:
1. Candidate pool = available/expected/en-route groups separated, authorized only; filter cargo/equipment compatibility and feasible time constraints.
2. Generate seed trips by common lane/geographical region and departure cutoff; don't require identical destination state if incremental detour is acceptable.
3. Start with priority shipments (earliest due, aging, locked items) and attempt feasible insertion of pickup and delivery pair into ordered stops. Evaluate every insertion with capacity/appointments/resources, keep best K deterministic candidates.
4. Score feasible candidates using configurable normalized components: cost/mile, additional miles, fill, on-time risk, number of handling events, age, margin, utilization. Hard constraints never traded off against profit. Do not default to profit maximization when rates missing.
5. Return top plans with score breakdown, excluded shipments + reasons, assumptions, segment occupancy, ETA and financial completeness. Tie-break stable (e.g. due date then shipment ID); never change current plan without approval.
6. Optional P2 OR-Tools pickup-and-delivery VRP with time windows/multi-dimensional capacity, warehouse availability and optional dropped freight penalties. Solver time limit, deterministic seed, baseline fallback, infeasible diagnostic, no fabricated solution. Keep model separate from persistence.

Benchmark with synthetic matrix and seed datasets: feasibility 100% for published plans, no duplicates, compare baseline vs optimized miles/fill/time, record data coverage and runtime. No claim of actual financial savings from synthetic runs.

---

## 6. Data model — PostgreSQL logical schema (proposed)

Primary keys UUID unless noted. Every organization-owned entity has `organization_id`, created_at/updated_at UTC, actor where applicable. Use unique keys on normalized refs scoped by issuer/account only where verified. `version` for optimistic locking on editable aggregate roots. FK integrity with RESTRICT for operational history; no cascade delete of dispatched or financial records. Date/time aware, decimal money and weights, nullable unknowns. Store raw quantities separately from typed values.

| Table | Key columns and relations |
|---|---|
| organizations | id, name, timezone, demo_mode |
| users, memberships | user_id, organization_id, role, facility_scope; auth subject unique |
| parties, party_aliases | id, organization_id, type (broker/customer/shipper/receiver/carrier/operating_entity), display_name; alias raw, normalized, source, confidence; roles can be many via party_roles |
| locations, location_aliases | id, name, address fields, city, state, zip, country, timezone, geocode status, lat/lon nullable; alias scoped to organization |
| facilities, warehouse_bins | facility_id -> location, type; bin code, zone, active, optional capacity; unique facility+code |
| equipment_profiles | nominal_length_in, internal_length/width/height_in, payload_lb, floor_spots, required_measures, restrictions JSON; revision |
| vehicles (includes trailers/tractors/straight trucks/vans) | concrete equipment_ref/name, category, profile_id nullable, company/contracted, carrier_party_id, unit dimensions/capacities and provenance; status/availability/location/maintenance in later resource scheduling slice |
| drivers, resource_availability | driver label, company/contracted, carrier_party_id; driver is distinct from vehicle/profile; interval, resource type/id, available/unavailable, reason; no personal docs in demo |
| shipments | id, organization_id, internal_ref, booking party/account, booked_by, service_type, consolidation_permission, split_permission, cargo_class, lifecycle status, currency, version |
| shipment_references | shipment_id, issuer_party_id nullable, type, raw_value, normalized_value, source row link; index for lookup, collisions reviewed |
| shipment_stops | shipment_id, sequence, type PICKUP/DELIVERY, location_id or unresolved raw, instructions, service_duration_min nullable, status; unique shipment+sequence |
| appointments | stop_id (shipment or trip stop via dedicated FK or explicit typed relation), original appointment id, revision, kind, local date/time fields, timezone, utc_start/end, raw, source, reason, active flag |
| cargo_lines | shipment_id, pickup_stop_id, delivery_stop_id, commodity, expected_qty, quantity_unit, expected_pallets/spots/linear_in/weight, stackability, restrictions, raw quantity, validation_state |
| handling_units | cargo_line_id, unit_code, parent_unit_id for approved splits, quantity/unit, measured pallets/spots/weight, dimensions, condition, active; individually identified or aggregate lot with exact quantity tracking |
| local_tasks | task_no, task_type, status, planned date, actual start/end, source, notes, version |
| local_task_stops | task_id, sequence, location_id, appointment_id or snapshot, actual arrival/departure |
| local_task_allocations | task_stop_id, cargo_line/HU id, action, qty; allow multiple shipments, no allocation for maintenance |
| transport_legs | cargo_line/HU, qty, origin, destination, local_task_id or trip_id, status, planned/actual timestamps; movement facts separate |
| warehouse_receipts, receipt_lines | receipt_id, facility, shipment, inbound task/leg, received_at, operator; HU, expected/actual qty, weight/spots, damage, bin, discrepancy |
| inventory_movements | immutable id, HU, from/to location/custody, event_type, qty, source_event/idempotency key, actor, occurred_at, reversal_of |
| inventory_positions | projection by HU/bin/custody/status, qty_on_hand, qty_reserved, version; transactionally maintained, reconciled with ledger |
| trips | trip_no, origin facility, carrier/driver/tractor/trailer nullable in draft, equipment profile snapshot, status, departure, lane, version, locked_at |
| trip_stops | trip_id, sequence, location_id, planned windows and ETA, actual arrival/departure, service duration, locked flag |
| trip_allocations | trip_id, cargo_line/HU, qty, pickup_trip_stop_id, delivery_trip_stop_id, state (tentative/reserved/loaded/delivered/released), expected/actual measurements, capacity source, plan_revision |
| resource_assignments | resource type/id, local_task_id or trip_id, start/end, status; overlap check for exclusive resources |
| plan_revisions, manifest_snapshots | trip_id, revision number, immutable JSON snapshot, validation result, actor, published_at; manifest with actual loaded units |
| tracking_events | shipment/trip/task/stop association via explicit FKs or validated typed references, event_type, occurred_at, recorded_at, location, ETA, source, raw note |
| exceptions | related entities, category, severity, status, owner, due_at, reason, resolution, evidence, timestamps |
| documents | shipment/trip/receipt link, type BOL/POD/RATE_CONFIRMATION/OTHER, local storage key, safe filename, MIME, sha256, uploaded_by, status |
| financial_entries | scope shipment/task/trip via validated FK, direction revenue/cost, category, amount DECIMAL(14,2), currency, estimate/actual/approved/void, source, original signed amount, supersedes_id |
| financial_allocations | entry_id, target shipment/trip, allocated_amount, method, revision; sum constraints, remainder rounding explicit |
| import_batches, import_rows | file_hash, source_file_name, sheet, row_number, row_type, parser_profile/version, raw_cells JSON, normalized_candidate JSON, warnings, state, content_hash |
| import_links, import_issues | row_id, entity_type/id or candidate IDs, confidence, review decision, field provenance; issue severity and resolution |
| audit_events | entity type/id, action, actor, before/after sanitized JSON, correlation_id, occurred_at; append-only |
| settings, feature_flags | organization-scoped, versioned; thresholds, demo settings, integration flags |

### 6.1 Database integrity beyond FKs

- A trip stop referenced by allocation must belong to the same trip; cargo pickup/delivery stops to the same shipment. Enforce via composite FKs/checks where possible + service checks.
- All relation targets must have same organization; deny cross-org lookup by guessed UUID. PostgreSQL RLS optional defense-in-depth; API permission checks mandatory.
- Inventory reservation and consumption within single DB transaction with row-level locks (lock sorted HU IDs), unique idempotency key and constraints `available >= 0`, `reserved <= on_hand`. For distinct units use partial unique active allocation; aggregate lots require locked sum check.
- Resource conflict use exclusion constraint on active intervals where feasible or serialized service lock; check local and OTR together.
- `quantity > 0` for active allocation; valid measure units; `null` permitted for draft measurements but check nonnegative known values; money nonnegative normalized with direction.
- Split actual lot creates parent-child lineage and quantity conservation. Parent cannot remain allocatable when child holds its quantity.
- Prevent writes to immutable events via service authorization and DB grants; correction is compensating event. Use on-commit event/outbox for optional background jobs later.

### 6.2 Independent lifecycle state machines

Shipment: `DRAFT -> BOOKED -> ACTIVE -> DELIVERED -> CLOSED`, with `CANCELLED` before custody, `EXCEPTION` as separate flag rather than destructive status. Detailed status projection from all cargo units: pending pickup / partly picked / picked up / at warehouse / reserved / staged / in transit / partly delivered / delivered. Multi-leg shipment may have mixed states: display counts instead of forcing misleading single status.

Local task: `DRAFT -> ASSIGNED -> DISPATCHED -> IN_PROGRESS -> COMPLETED`; `CANCELLED` pre-start, `FAILED` with reason; rebook as new task linked to old. Warehouse custody: `EXPECTED` (not stock) → `AVAILABLE` / `HOLD` → `RESERVED` → `STAGED` → `ON_TRIP` → `DELIVERED` or `RETURNED`; release/correction allowed with audit. Trip: `DRAFT -> PLANNED -> READY -> DISPATCHED -> IN_TRANSIT -> COMPLETED -> CLOSED`. `CANCELLED` pre-dispatch, `ABORTED` only through controlled physical recovery workflow. Documents: `MISSING -> UPLOADED -> VERIFIED` / `REJECTED`. Exceptions: `OPEN -> ACKNOWLEDGED -> RESOLVED` or `WAIVED` for permitted non-hard issues only.

Historical source `RDY`, `Set`, `Out`, `Delivered`, `LATE`, `no POD yet` are imported state hints with confidence; not enough to generate fabricated actual times or ledger movements. Historical groups may have `IMPORTED_UNVERIFIED` evidence state and separate read-only history, not active inventory. For clean demo workflows generate new synthetic events with `origin=DEMO_SYNTHETIC` clearly distinguished.

---

## 7. Import, normalization, data quality and seed strategy

### 7.1 Directory convention and protection

```
project/
  data/raw/Local Schedule.xlsx
  data/raw/Chicago Planning New (1).xlsx
  data/staging/             # local only
  data/fixtures/            # small fabricated public-safe test fixtures only
  docs/TMS_MASTER_SPEC.md
```

Gitignore `data/raw/`, `data/staging/`, local DB exports, `.env`, documents/uploads, logs with raw contents. Only fixture schemas, generated synthetic examples and migration code in repo. Do not publish or embed Excel contact fields or credential-like material even if user says demo. Generate deterministic pseudonyms for parties/people in any public seed; use broad city/state and omit street address/contact data unless intentionally approved. Keep raw import restricted to local dev and authorized reviewers; no API key in source. Exclude `IMPORTANT DISPATCH INFO` at sheet-selection stage before staging raw cells.

### 7.2 Import pipeline, dry-run first

1. Validate file extension, size, ZIP/XLSX structure, limit decompression, reject macros/unsafe paths, disable external links and formula execution. Hash bytes SHA-256; store file metadata. Python XLSX reader can extract values/styles/formulas and cached results without executing formulas. Use reviewed dependency (e.g. openpyxl in project, not mandatory), preserve number_format, cell data_type, Excel epoch, row/col coordinates, merges, hidden rows, fill/style id, formula expression, cached value. Never execute user Excel formulas or follow hyperlinks.
2. List sheets with dimensions, nonempty counts, detected profile, warnings. Skip blank sheets; exclude dispatch info. User can select sheet(s) and preview.
3. Detect row types: `HEADER`, `DATE_SEPARATOR`, `SHIPMENT`, `MULTI_PICKUP`, `MULTI_DELIVERY`, `LOCAL_TASK`, `TRIP_SUMMARY`, `NOTE`, `EQUIPMENT_AVAILABILITY`, `UNKNOWN`. `TRIP_SUMMARY` detection: anchored RDY/Out/trip number and/or summary formula + context; `Set` alone may just be note. Do not classify by color alone. Profile + evidence confidence; ambiguous goes to review. Preserve group date from nearest valid separator but no auto-overwrite explicit date.
4. Apply versioned sheet parser. Proposed profiles: `local_now`, `local_2024_archive`, `local_2023_shifted`, `local_2022_legacy`, `local_2020_legacy`, `chicago_2023_24_wide`, `chicago_feb2023_compact`. Each profile includes column rules, row-type predicates, date conventions, unit assumptions and fixtures; don't claim coverage of all months until reviewed. Allow manual mapping UI or JSON mapping file per sheet. Preview per profile before commit.
5. Normalize typed values, store raw alongside; mark missing/ambiguous. Build candidate entities with field provenance. Do not auto-create 48k loads from nonempty rows.
6. Match shipments across sources with deterministic exact ref candidates, contextual checks and review queue. Group PU1/PU2/DEL1/DEL2 under same identity when validated, separate stops and quantity scope. Parse trip summary groups based on formulas/ranges + boundaries and explicit trip refs; check against duplicate shipments and conflicting groups.
7. Dry-run report: counts read/ignored/parsed/ambiguous/invalid/duplicates/links/trip groups, sample rows and errors, profile coverage, source totals vs candidate totals where semantics known. No changes to live operational tables. Provide downloadable report sans sensitive fields.
8. User approves selected candidates with conflicts resolved; import idempotently in transaction(s) with batch state and row outcomes. Audit. Partial commit by explicit selection, never silently skip hard failures. Roll back uncommitted batch; committed history correction through explicit reversal/archive, not blanket deletion.
9. Repeat same file/profile: identical rows no duplicate entities/events; changed content -> new revision/review, not silent overwrite. Keep source mapping and fingerprint. Cross-month duplicate detection independent of file hash.

### 7.3 Parser rules (must test)

**IDs:** use strings, preserve leading zeros and raw display. Numeric Excel `148849.0` -> `148849` when integral and confirmed as ID; scientific notation parsed via decimal exact integer if representable, retain warning if precision lost (Excel numeric precision cannot be recovered). Split tokens around `//`, `/`, prefixes `PU1`, `PU2`, `DEL1`, but not blindly: external refs may contain slashes, spaces or dashes; keep raw and typed candidate list. Six-digit token not inherently internal ID; validate in relevant namespace. `trip 13319` distinct from shipment ref. Equipment number may share numeric format with order, parse by row/column context. Do not interpret arbitrary numeric values as dates in ID fields.

**Dates:** respect workbook date system (1900 vs 1904), use number formats + field role. Excel serials and fraction-of-day time (0.375 = 09:00), numeric date-time, strings `1/2 7AM`, `7:00-15:00`, `6;30`, `by 1pm`, `till 18:00`, `FCFS`, `24/7`. Normalize semicolon in clear time format, not all delimiters. Resolve omitted year only with profile/sheet/date context and record inferred provenance. Examples of inconsistent serials in archival sheets -> warning, do not fix automatically. Handle date rollover for overnight windows only if explicit/approved rule. Excel auto-converted values such as `45642` in pallets column -> quarantine, do not guess intended slash notation. Preserve original delivery time S separate from revised R, original raw and history.

**Locations:** whitespace/case/punctuation normalize, state abbreviation map (US states/DC), `lmbrd` -> candidate alias Lombard, IL; `egv` -> candidate alias Elk Grove Village, IL subject to review; don't invent ZIP or coordinates. Same city across states must stay distinct. Ambiguous `PA` origin state-only -> unresolved precision, not a city. Facility vs city distinction, no automatic merge of all Lombard addresses. Location aliases reviewed and cached. Timezone lookup only trusted geography source or user config; uncertain -> no scheduling auto-confirmation.

**Quantities:** separate exact/range/unknown/ambiguous. Accept numeric pallets/spots only in context and plausible bound (flag outliers rather than silently drop); `FTL/ 24`, `15 spots`, `12-15 spots`, `10 spots +-`, `stacked`, `40ft`, `13/12`, `12?` -> raw + candidate + certainty. For split pickups preserve `quantity_scope=STOP/SHIPMENT/UNKNOWN`; same repeated values not automatically additive. Parse weight Decimal and validated unit; unknown weight no zero. Don't sum `expected_pallets` and `spots`.

**Financials:** L Chicago candidate revenue, M expense; formula totals not line revenue; C Local varies by profile (rate vs name). Negative `exp` and `EVTS -450` parse as candidate expense only; explicit currency/scope confirmation. Multiple rows for same shipment may repeat price; dedupe only when same confirmed commercial charge reference/scope. No double counting across both files. Cached formulas may be stale; derive totals in application, compare and flag.

**Statuses:** case-insensitive raw strings `RDY`, `Out`, `canceled`, `cancelled by br`, `Delivered`, `no POD yet`, `LATE`, `ETA`, `set broker`, `set JM`. Each semantic dimension separate; keep notes verbatim in protected staging. No inference of actual status solely from color. Preserve style ids for optional color legend learned from owner, not from guess.

### 7.4 Matching rules and conflict resolution

| Evidence | Action |
|---|---|
| exact verified internal ref in same account + compatible party, stops/date | high confidence proposal; auto-link only when profile approved and no conflicts |
| exact token but different issuer or ambiguous scope | review; do not merge |
| same external ref scoped by issuer + origin/destination + dates | candidate, check multi-stop and revisions |
| city/broker/date similarity without shared ID | suggest candidate only; no auto-link |
| repeated multi-PU row | keep separate pickup stop candidates, one commercial shipment if ref verified |
| mismatched weights/amounts | retain both with field provenance; reviewer chooses scope/value; no averaging |
| multiple competing trip groups or historical status differences | archive both source histories; review latest actual evidence, never overwrite based on sheet order |

Per-field source precedence not universal: warehouse measured actual is stronger than booked estimate for physical count; verified current appointment revision stronger than original for current plan; rate confirmation/approved entry stronger than planning spreadsheet for finance. Source values remain accessible in import detail. Match result stores method, confidence, reviewer, linked source rows, field-level decisions.

### 7.5 Prototype DB seeding — staged, not fabricated history

- Seed configuration (organization, one Lombard facility, demo bin codes, nominal 52 ft profile, synthetic users/roles, fictitious parties). Provide small `seed_demo_clean` entirely fabricated from patterns, deterministic IDs and `demo_mode=true`.
- Build source-driven `seed_demo_import` pipeline with select first: `Local Schedule!01.24, 02.24`, `Chicago!January 2024, February 2024`; review matched IDs and trip groups, add `Now` later as separate snapshot; do not merge all blindly. Extend profile support across 2020–2024 only after tests and approval. Import archived records as historical/unverified; don't create active stock based on old schedule.
- Demo scenario seeds: single partial; 3 shipments consolidated; multi-PU same ref; pallets != spots; direct movement; en-route pickup; canceled pre-pickup; delivered no POD; failed pickup; maintenance; missing weights; duplicate candidate; ambiguous dates; damaged receipt; overcapacity rejection.
- Synthetic scenario time anchor configurable (`DEMO_BASE_DATE`) and deterministic; don't represent 2023/2024 imported records as live 2026. For demonstration of aging, use synthetic clock and mark as-of time.
- Export seed manifest: source hash (local only), sheets/profile versions, counts, fixture IDs, import warnings, date anchor, run command; distinguish actual imported values from invented demo operational events.
- User requested plan, not a populated database yet: no data transformation/DB creation has been performed in this deliverable.

---

## 8. User interface and screen specifications

Design for desktop dispatchers (wide monitor, dense tables) plus usable responsive narrower screen; warehouse touch-friendly receiving. US English interface; optional Ukrainian help later. Use a professional neutral palette, high contrast, state labels + icons (never color only), sticky headers, keyboard navigation, accessible dialog labels, no uncontrolled page-wide horizontal scroll except intentional grid. No unnecessary large cards. Preserve filter state in URL/local preferences, use server pagination and virtualized grids where needed. Tables support column resize/reorder/hide, saved views, sorting/filtering, copy ID, detail drawer, export. Don't implement a generic CRUD UI at expense of dispatch workflows.

### 8.1 App shell / navigation

`Dashboard | Shipments | Local Schedule | Warehouse | Outbound Planning | Trips | Exceptions | Finance | Reports | Imports | Settings` with RBAC. Global search, selected facility, timezone, date filter, notification count, demo badge always visible. User profile and logout. Active page refresh preserves URL and filters. Loading, empty, error, stale data and permission-denied states designed. Every edit displays saved/unsaved/conflict feedback.

### 8.2 Dashboard

Top KPIs: today's local pickups (planned/completed), warehouse ready freight (verified), inbound expected, upcoming trips, exceptions, delivered no POD. Board for upcoming deadlines and action queue, no decorative unrelated stats. Click opens corresponding prefiltered screen. All values show as-of/timezone; no mixing archived and live synthetic data without explicit filter.

### 8.3 Shipments

Grid columns: internal ref, broker, service type, PU city/date, DEL city/state/date, expected/actual pallets, spots, weight, readiness, local task, warehouse status, trip, exceptions, booked by. Advanced filters for source/import confidence, service and permissions. New shipment wizard: references → stops → cargo → commercial terms → review. Detail drawer with tabs `Overview`, `Stops`, `Cargo & Inventory`, `Trips`, `Appointments`, `Documents`, `Finance`, `Activity`, `Source`. Shipment timeline shows actual vs planned event explicitly. Split/multi-stop UI shows parent + each stop/quantity, not duplicated financial totals.

### 8.4 Local Schedule board

Day/Week toggle, date navigation, unassigned tasks list, driver columns or rows, time windows, equipment status, maintenance markers. Card shows task type, shipment refs, route, pickup time, quantity, readiness, assignee and conflict badge. Drag to driver/time opens confirmation summary; bulk assign only if each task valid. Detail: stop sequence, appointment, actual events, warehouse destination selection, ETA and notes. Display final delivery address separately from actual local leg destination. No fake completed pickups from imported data.

### 8.5 Warehouse board

Tabs `Expected inbound | On hand | Reserved / staged | Loaded | Holds | History`. Search or scan optional; receiving form with expected vs actual, quantity scope, discrepancies, bin and confirmation. Inventory grid `HU ID, shipment, qty, pallets, spots, weight, bin, arrived, dwell, destination, status, reservation, trip`. Picklist grouped by trailer/trip and bin. Manual count adjustments require reason. Show expected incoming freight visually separate from actual stock.

### 8.6 Outbound Planning — primary product screen

Three-panel layout (adaptable desktop):

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ Outbound Planning  [Departure] [Facility] [Lane] [Trailer] [Save draft]      │
├──────────────────────┬──────────────────────────┬───────────────────────────┤
│ Freight pool         │ Trip / ordered stops      │ Validation & capacity     │
│ Ready | Expected     │ Lombard: LOAD A, B        │ Segment 1: 22/26 spots    │
│ En-route pickups     │ Stop 1: DEL A             │ 32,000/40,000 lb          │
│ Filters / search     │ Stop 2: PU C              │ Next segment...           │
│ Shipment rows        │ Stop 3: DEL B             │ Blockers / warnings       │
│ Select / add         │ Stop 4: DEL C             │ Revenue / costs / margin  │
│                      │ Reorder / lock / remove   │ [Validate] [Publish]      │
└──────────────────────┴──────────────────────────┴───────────────────────────┘
```

Freight pool separate ready and expected; multi-select, add as allocation, confirm split only if allowed. Trip stops show local time/timezone, planned ETA, action, shipment/HU, cumulative weight/spots, status. Segment capacity panel displays peak and remaining per dimension, unknown counts, `hard blockers` vs warnings, actual vs planned, compatibility and appointment check. Selecting segment highlights onboard cargo. Explain why candidate excluded, not just red border. Add notes, driver/trailer assignment, print manifest after publish, `Revalidate`, `Publish plan` and later `Dispatch` distinct. Optional loading schematic in P1 only with confirmed physical dimensions and stacking; do not depict precise physical loading from spots alone.

### 8.7 Trips / tracking / finance / import UI

Trip grid: trip number, departure, lane, driver/trailer, stops, shipments, peak fill/weight, status, next stop/ETA, exception, revenue completeness. Detail: map placeholder only if mock matrix; stop execution, actual load/unload, POD, manifest revision, closeout. Finance: separate rate and expense rows, compare estimate/actual, drilldown source, allocations and missing cost warnings. Imports wizard: select files/sheets → map profile → classify rows → preview → resolve issues/matches → commit → report. Show original cell references for each field, formulas/cached values as inert text, not credentials. `Dry run` default. Errors: clear corrective action; allow corrected mapping retry without deleting accepted rows.

---

## 9. Technical architecture — proposed, replace only with documented decision

### 9.1 Stack

Python web backend, FastAPI (typed REST, OpenAPI), Pydantic, SQLAlchemy ORM, Alembic migrations, PostgreSQL, pytest. Frontend React + TypeScript + Vite, TanStack Query/Table or comparable controlled grid, accessible component library and CSS. Modular monolith, not microservices; all critical invariants enforced backend. Local development in PyCharm, Docker Compose optional for Postgres and services; alternative local Postgres + Python virtualenv + Node. Keep dependencies locked and choose supported compatible versions at implementation time (not verified in this plan). Use formatter/linter Ruff, frontend ESLint/Prettier, TypeScript strict mode. Optional OR-Tools only when optimizer phase starts. No paid services required for core prototype. SQLite acceptable only for isolated unit tests not validating concurrency/PG-specific constraints; default integration/demo DB PostgreSQL.

Auth: local development users with password hash (Argon2/bcrypt supported library), server-managed session cookie HTTP-only/SameSite/secure in production + CSRF protections if cookie writes, or established auth provider upon approval. Do not implement custom crypto. Demo fixtures use generated credentials printed locally or setup step, not shared hardcoded production password. External deployment and Supabase/Vercel not assumed or required. If chosen later, review data isolation, DB migrations and hosting separately. UI/API same-origin reverse proxy in production; CORS restricted in dev. Files stored locally behind authenticated endpoints; production storage separate decision.

### 9.2 Proposed repository structure

```
partial-freight-tms/
  AGENTS.md                   # short agent contract and link to full spec
  README.md                   # exact reproducible local startup
  .env.example                # placeholders, no secrets
  .gitignore
  compose.yaml
  docs/
    TMS_MASTER_SPEC.md
    IMPLEMENTATION_STATUS.md
    decisions/                # ADRs
    data-dictionary.md
    import-profiles.md
  backend/
    pyproject.toml
    app/
      main.py
      config.py
      db/                      # engine/session/models/migrations config
      auth/
      modules/
        shipments/            # models, schemas, service, repository, router
        local_dispatch/
        warehouse/
        trips/
        planning/
        tracking/
        finance/
        imports/
        reporting/
        audit/
      integrations/           # travel matrix interface, mock adapters
      shared/                 # time, money, errors, enums, permissions
    alembic/
    tests/{unit,integration,fixtures}/
  frontend/
    package.json
    src/{app,features,components,api,types,utils}/
    tests/
  data/{raw,staging,fixtures}/
  scripts/                    # seed, import dry-run, reset demo with safeguards
```

Domain service owns transactions and validation, router only auth/schema/response, repository handles queries. Don't scatter trip rules into UI or SQL alone. Database migrations authoritative; OpenAPI-generated types preferred where practical. Domain events for inventory and actual execution, simple synchronous transactions in MVP, optional worker for long imports later. All import/jobs show explicit progress and final report; no background work claims without real queue state.

### 9.3 API contract (representative, versioned `/api/v1`)

| Verb / endpoint | Purpose / constraints |
|---|---|
| GET/POST `/shipments` | paginated list/filter; create draft |
| GET/PATCH `/shipments/{id}` | details/edit with version; no destructive status patch |
| POST `/shipments/{id}/stops` | create stop and validate sequence |
| POST `/shipment-stops/{id}/appointments` | add revision, preserve original |
| POST `/shipments/{id}/confirm` | explicit booking confirmation |
| GET/POST `/local-tasks` | schedule & create task |
| POST `/local-tasks/{id}/assign` | resource/time overlap validation |
| POST `/local-tasks/{id}/events` | arrival/pickup/complete/failure events, idempotent |
| GET `/warehouse/expected`, `/warehouse/inventory` | separate expected vs actual |
| POST `/warehouse/receipts` | receive selected HU quantities, transaction |
| POST `/warehouse/movements` | move/hold/adjust/release with permission |
| GET/POST `/trips` | list/create draft |
| POST `/trips/{id}/allocations` | tentative/reserve specified units, atomic |
| DELETE `/trips/{id}/allocations/{allocation_id}` | pre-dispatch removal/release only |
| PUT `/trips/{id}/stops/order` | versioned ordered stop IDs, validate references |
| POST `/trips/{id}/validate` | no mutation, detailed issues/segments |
| POST `/trips/{id}/publish` | atomic validation, reservation, immutable revision |
| POST `/trips/{id}/load-confirmations` | verified actual HUs, transaction |
| POST `/trips/{id}/dispatch` | validates actual load, resources, version |
| POST `/trip-stops/{id}/events` | actual arrival, load, unload, departure |
| POST `/trips/{id}/cancel`, `/close` | controlled lifecycle transition |
| POST `/planning/suggestions` | proposal only, mock travel inputs, constraints |
| GET/POST `/exceptions` | filter/open; resolve action separately |
| POST `/documents` | authenticated upload, association and safe validation |
| GET/POST `/finance/entries` | role-gated, normalized charges/costs |
| GET `/reports/{report_key}` | typed metric definition and date filters |
| POST `/imports` | upload local XLSX, batch metadata |
| POST `/imports/{id}/dry-run` | stage/classify/normalize/link preview |
| GET `/imports/{id}/rows`, `/issues` | paginated review |
| POST `/imports/{id}/decisions` | record field/match decisions |
| POST `/imports/{id}/commit` | selected approved rows, idempotent |
| GET `/health/live`, `/health/ready` | app and DB health, no secrets |

Use version field or If-Match; state-changing actions `Idempotency-Key`, structured audit and correlation ID. HTTP 400 malformed, 401 unauth, 403 forbidden, 404 no accessible entity, 409 conflict/invalid transition/duplicate reservation, 422 semantic validation, 429 rate limit if deployed. Errors shape `{code,message,field_errors,issues,correlation_id}`. Example validation response (demo):

```json
{
  "trip_id": "demo-trip-id",
  "plan_version": 3,
  "valid_for_publish": false,
  "segments": [{"from_sequence": 0, "to_sequence": 1, "spots": 22, "spots_limit": 26, "weight_lb": 32000, "weight_limit_lb": 40000, "unknown_required_measures": 0}],
  "issues": [{"code": "APPOINTMENT_UNKNOWN", "severity": "BLOCKER", "entity_id": "demo-stop-id", "message": "Delivery appointment requires confirmation."}]
}
```

IDs above illustrative labels, real API UUID; exact schema implemented and tested in phase. Error messages must be actionable; do not leak raw Excel sensitive data or stack traces.

---

## 10. Finance / analytics: metric definitions

- Shipment revenue = sum unique approved revenue entries assigned to shipment. Trip revenue = sum allocated shipment revenue + explicit trip-level revenue, without counting same charge twice. Multiple-trip shipment allocate using confirmed method; do not count full rate on every trip.
- Trip direct cost = direct trip costs + explicitly allocated local/warehouse expenses. Shared costs distribution P1 configurable by spots, weight, mileage or equal split; denominator known >0, exact cent remainder to deterministic target. Do not silently choose allocation method on imported history.
- Gross contribution = included revenue − included cost; margin% = contribution/revenue ×100 only if revenue >0. Mark partial/estimate if any required component unknown; no claim of net profit (overhead/taxes not accounted for).
- On-time pickup/delivery = actual arrival/service time as defined by agreed policy <= active appointment latest (with tolerance if configured). Report denominator only known actual+valid window, plus missing-data rate; canceled loads excluded with explicit count. Preserve original-appointment KPI optionally separate from revised appointment KPI. Unknown not late or on-time by default.
- Warehouse dwell hours = actual departure from warehouse − actual receipt, per HU/lot; open dwell = as-of − receipt for actual on-hand. Do not use planned dates as actual. Median, p90 optional; show unit weighting policy.
- Trailer utilization = peak onboard spots / spot cap and peak weight / payload cap, per trip; do not average unlike dimensions together. Optional distance-weighted utilization = Σ(segment utilization × segment miles)/Σ miles only with known distance. Peak and departure occupancy distinct. Unknowns marked.
- Consolidation rate = dispatched trips with >1 unique commercial shipment / dispatched trips in period (or alternative explicitly named). Not based on rows.
- Local workload = counts tasks/stops, assigned hours and completed events by driver; maintenance separate. Cost per mile only known actual/estimated denominator labelled separately.
- Data quality: parsed/review/blocked rows, verified match rate, missing required capacity measures, unverified status count, unresolved duplicates. Time period and source filters always present; demo and historical separate.

---

## 11. Testing and acceptance matrix

Testing layers: pure domain unit tests, integration with actual PostgreSQL (transactions, constraints, permissions), import fixture tests, API contract tests, frontend component tests, end-to-end Playwright or equivalent. Use independent demo DB and deterministic clock, fixture factory. Never run destructive reset against production connection. CI checks backend lint/type/test, migrations upgrade on empty DB, frontend lint/type/build/test, E2E core happy path. Report actual results, not assumed passes.

| Test ID | Input / action | Expected |
|---|---|---|
| T01 | Chicago multi-PU shared ref, Local counterpart | one shipment, separate stops, provenance, no duplicate revenue |
| T02 | Local PU1/PU2 repeated weight and rate | quantity scope unresolved, no silent summing; review |
| T03 | `FTL`, 5 spots, consolidation permission unknown | no shared dispatch; permission blocker |
| T04 | 14 pallets/7 spots, stacking permission unknown | keep both; require clearance, no auto-stack |
| T05 | 27 spots against demo cap 26 | publish blocked |
| T06 | 25 spots / 41k lb against demo 40k lb | weight blocker independent of spots |
| T07 | A/B/C segment example §5.3 | valid after unload; invalid reordered pickup before unload |
| T08 | weight null | draft valid for save, publish/dispatch blocked as required |
| T09 | two concurrent reservations same 8 units | committed total <=8; conflict on competing request |
| T10 | received 8 of expected 10 | stock 8; pending 2; no fabricated receipt |
| T11 | damage hold | held cargo excluded; release requires authorization |
| T12 | canceled planned trip | reserved qty released, historical events kept |
| T13 | cancel after dispatch | ordinary cancellation blocked; recovery required |
| T14 | overlapping local & OTR driver assignment | conflict; no double booking |
| T15 | multi-delivery same shipment | partial delivered until all approved qty delivered |
| T16 | delivered no POD | delivered, separate missing document/close blocker per policy |
| T17 | arrival past revised appointment | late by configured current policy; original retained |
| T18 | Chicago to East timezone and DST ambiguous | UTC conversion correct; ambiguous unresolved input flagged |
| T19 | `by 1pm`, `12-15`, `13/12`, `40ft`, Excel serial | correct raw/candidate, no unsupported inference |
| T20 | `RDY` summary with SUM | trip group + validation, no new shipment or duplicate revenue |
| T21 | repeated import exact file | no duplicates; stable report |
| T22 | changed historical row with same ref | new candidate revision, conflict review |
| T23 | `IMPORTANT DISPATCH INFO`, blank tabs | excluded before seed; no contact/credential leakage |
| T24 | CSV field starts `=`, `+`, `-`, `@` | exported as safe literal, not executable formula |
| T25 | user guesses other-org ID | denied/not found; no disclosure |
| T26 | stale plan version concurrent edit | 409 and reload/diff; no overwrite |
| T27 | dispatch missing loaded HU | blocked or approved revised manifest only |
| T28 | historical `Delivered` without actual time | status evidence retained; no fake timestamp/on-time value |
| T29 | cost/revenue duplicate and allocation rounding | exact Decimal sum; no double count |
| T30 | infeasible appointment/travel | blocker with stop and reason; no bogus optimized plan |
| T31 | maintenance without shipment ID | independent local task, no fake shipment |
| T32 | direct local delivery | no warehouse stock created |
| T33 | partial receipt then partial load/delivery/return | conservation of quantity across custody ledger |
| T34 | rejected/refused delivery | remaining cargo still on trip or approved return; exception |
| T35 | missing source unit/currency | review flag, never silent defaults in approved finance |
| T36 | optimizer deterministic repeat | stable result for same data/config; no automatic publish |
| T37 | API retry same idempotency key | no double receipt/event; different payload conflict |
| T38 | unauthorized accounting/document access | server-side denial and audit if applicable |
| T39 | browser refresh on trip detail | correct route and saved filters, no duplicate actions |
| T40 | demo reset safety | refuses non-demo DB, requires explicit environment check |

E2E golden path: create shipment A (two pickups) and B, assign local route → pickup/receive → confirm warehouse counts → create trailer trip → add A/B → validate/publish → stage/load → dispatch → deliver A/B at separate stops → upload demo POD → review financials → close. Second E2E: import dry run → link candidate IDs → approve sample historical batch → inspect provenance → reimport same file → verify counts stable. Third E2E: deliberately overcapacity, late window, duplicate reservation, missing weight, damage hold; confirm blocker and corrective path.

---

## 12. Implementation roadmap — ordered executable milestones

Do not begin optimization before warehouse custody and allocation integrity. Each phase is a separate small mergeable milestone (may split PRs). No promises about dates; use criteria, not fake time estimates.

| Phase | Deliverables | Gate / dependencies |
|---|---|---|
| 0 — Discovery & bootstrap | inspect existing repo if any; create ADR for stack, source profiles, identity and 52ft assumptions; gitignore; README; demo data policy; project skeleton | owner sees proposed decisions; no real integrations |
| 1 — Foundation | PostgreSQL compose/local config, migrations, auth/RBAC, org, parties, locations, equipment/resources, app shell, health | DB fresh migration; role tests; start backend+frontend locally |
| 2 — Shipments | registry, references, multi-stop, appointment revisions, cargo lines/HUs, filters and detail UI | T01/T02/T19 domain fixtures; search by ref; multi-PU without duplicates |
| 3 — Import staging | raw readers, sheet inventory/profiles, row classifier, normalization, matching/review, dry run UI, small selected historical commit | T19–T24/T28; approval required; no credentials; sample lineage visible |
| 4 — Local dispatch | task types, daily/weekly board, resource assignment, stop events, direct/local routing | T14/T31/T32; actual vs planned correct |
| 5 — Warehouse | receiving, quantities/discrepancy, movement ledger, stock/reservation projection, bins, holds, UI | T09–T11/T33; concurrency tested on PG |
| 6 — Manual outbound planning | trips, stops, allocation permissions, capacity segment engine, appointment feasibility, planning board, versioned publish | T03–T08/T12/T26/T30; full hard constraints; no solver needed |
| 7 — Execution | loading confirmations, manifests, dispatch, tracking, delivery/POD, exception recovery, closeout | T13/T15/T16/T27/T34/T37; golden E2E |
| 8 — Finance & reporting | scoped charges, Decimal allocations, completeness, KPI dashboard, export | T17/T29/T35; metrics tested with known fixture values |
| 9 — Recommendations | mock travel matrix, deterministic insertion/scoring, explainable candidates | T30/T36; compare baseline; no automatic dispatch |
| 10 — Harden & portfolio | broader import profiles, performance, accessibility, backup/restore, security review, demo reset, sanitized screenshot/README | clean install, end-to-end and import reproducibility, no raw Excel in Git |
| 11 — Optional production | real integrations, truck routing/ELD, compliance review, deployment, mobile, notifications | separate approval, actual security/legal/operational requirements; not MVP |

### 12.1 First implementation prompt (copy into Codex / PyCharm)

```text
Read docs/TMS_MASTER_SPEC.md in full. Treat CONFIRMED/OBSERVED as evidence and PROPOSED/OPEN as decisions to document, not facts. Inspect the existing repository first. If empty, execute Phase 0 and only the foundational slice of Phase 1: scaffold a Python/FastAPI + PostgreSQL + React/TypeScript modular monolith, secure local-only demo defaults, .gitignore for raw Excel, .env.example without secrets, migrations baseline, health endpoints, and reproducible README. Write ADRs for the chosen stack and the domain separation shipment/trip/stop/HU/warehouse. Do not import contacts, publish data, create a remote deployment, or claim features already implemented. Run actual lint/tests/build/migrations where available, report commands and results, update docs/IMPLEMENTATION_STATUS.md. Stop at a verifiable milestone with blockers and next steps.
```

Subsequent prompt pattern: `Read the spec and implementation status; implement Phase N, preserve previous tests and data, add acceptance tests, update docs. Report files changed, actual test results, migrations, known limitations, next phase.` Do not instruct agent to indiscriminately rewrite whole repo or automatically commit/deploy. Use feature branch and review diff; commits only per owner workflow.

### 12.2 Definition of Done (every phase)

- Code compiles, migrations reproducible, targeted tests and previous regression suite pass or explicitly reported failures.
- Backend validates permissions and domain invariants; frontend has usable workflow and clear error states.
- No destructive source changes, no credentials/raw files in version control; no hidden external network dependency.
- Documentation and ADR updated; demo instructions exact; user can verify via UI or API, with synthetic input/results.
- Limitations and unimplemented items marked; no placeholder advertised as functional. Feature flags off for unsupported integrations.

---

## 13. Non-functional requirements / deployment readiness

Proposed targets (validate with benchmarks, not commitments): local UI initial paginated list <2 s on representative dev machine, common filtered query <500 ms server-side on ~50k staged rows, plan validation <1 s for ~50 stops/200 allocations, dry-run import streaming/chunked for multi-MB XLSX, progress and resumable report. Performance targets may change with hardware; measure p50/p95 with synthetic dataset. Use indexes on org/ref, date/status, facility/bin, trip/stop sequence, import file/sheet/row and foreign keys; avoid N+1 queries and loading every historical row into browser.

Security: least privilege, RBAC, same-org validation, safe file upload, SQL parameterization, output escaping, rate limiting when exposed, secure sessions, audit, secrets management, dependencies scanning. No actual credentials from sheets, no webhooks/email by default, no public unprotected API. Backup PostgreSQL and test restore in demo environment; document migration rollback where safe. Record structured logs without raw source values, passwords, full addresses or documents. Correlation IDs, user-visible error codes, health checks. Document data retention/archival policy before production. Accessibility: keyboard alternative to drag-drop, visible focus, contrast, labels, status text, readable data grid. Date display US English by default, explicit timezone and units. All measures in US customary units for MVP with explicit labels; conversion optional, never mix lb/kg or ft/in silently.

Local run example only (actual commands depend on scaffold): create Python venv via PyCharm interpreter UI; configure `.env` from example; start PostgreSQL (Docker Desktop/Compose or local), apply Alembic migrations, run FastAPI and frontend dev configurations, run `seed_demo_clean` CLI module, open local URL. README must specify tested OS/runtime prerequisites and exact startup commands after code exists. Prefer PyCharm Run Configurations for backend, migrations, seed, pytest and frontend; terminal optional. Never use production credentials for local demo. No source file is loaded into Codex automatically by this MD; user must put it and authorized Excel files in project workspace.

---

## 14. Open decisions / priority review with product owner

These are not blockers for initial scaffold. Resolve before implementing relevant irreversible business rules.

| ID | Question | Safe MVP default |
|---|---|---|
| O01 | Is 52 ft exact nominal or usable length? Actual spot/payload dimensions? | configurable DEMO_52FT profile, no real capacity guarantee |
| O02 | When can booked FTL be co-loaded, split, stacked or transferred? | explicit permission, unknown blocks shared plan |
| O03 | Meaning of slash pallets `13/12`, `15/17`, T column codes, colors and status shorthand? | raw/review, no guessing |
| O04 | Scope/unit of local rate and repeated weights; exp, EVTS costs and sign? | draft candidates, no approved accounting |
| O05 | Actual trip summary grouping for non-formula `Set` rows, older tabs, historical revisions? | review candidates, no auto-trip |
| O06 | Internal ID globally unique or per operating company/account? | issuer/account scoped; conflicts review |
| O07 | Warehouse bins, facility address, loading rules, real capacities, driver schedules? | synthetic bins/resources, unknowns flagged |
| O08 | On-time definition (arrival vs service), grace period, reschedule responsibility? | configurable, no assumed grace, unknown excluded |
| O09 | Required POD/BOL, seal, appointment confirmation, pickup photo? | per-shipment policy, demo POD required for close |
| O10 | Who can publish, override warnings, release holds, approve finance? | RBAC roles in §3, hard violations non-overridable |
| O11 | Frontend style, languages, desktop vs SaaS delivery? | Brand Cubature CONFIRMED; English desktop-first local web; deployment OPEN |
| O12 | Real routing/HOS integration or only manual ETA? | mock matrix/manual, no compliance claim |
| O13 | Profit allocation across shipments/trips and local legs? | explicit Decimal entries, no auto distribution until policy |
| O14 | Source history retention and shareable portfolio anonymization? | raw local-only, synthetic public fixture |
| O15 | Is there an earlier approved TMS spec or existing repo to reuse? | inspect workspace, reconcile when available |
| O16 | Verified per-unit measurements, model/year/body/upfit and payload evidence for mixed fleet? | Public specs marked catalog only; unit confirmation separate; 200–322 in internal range CONFIRMED |
| O17 | Regulatory applicability by jurisdiction/operation, exceptions and driver duty inputs? | UNKNOWN pending documented assessment; no vehicle-label exemption, no compliance certification |
| O18 | Map/geocoding/truck-routing provider, coverage/licensing and permitted data transmission? | Requirement CONFIRMED; integrations disabled pending explicit approval |
| O19 | Warehouse handling/consolidation/storage rates, units and shared-cost allocation policy? | Separate draft cost categories; unknown rates and method remain null/OPEN |

## 15. Agent handoff checklist

- [ ] Read full document and inspect repo; don't treat this document as implemented code.
- [ ] Mark source-derived facts vs proposed decisions in docs; review open questions by phase.
- [ ] Keep shipment, stops, handling units, local tasks, inventory, trip allocations and finance independent.
- [ ] Import with profiles/dry run/provenance; omit dispatch info; never invent historical actuals.
- [ ] Make manual planning correct before optimizer; segment capacity and time windows mandatory.
- [ ] Test transactions, no double allocation, multi-PU and unknown measures.
- [ ] Build in vertical slices, run tests and record actual status; preserve source files and existing code.
- [ ] Provide demo seed and reproducible local launch; no real connections/deployment without approval.

**End of specification.** If context changes, update version/date and record decisions. This file is intended as a living implementation reference, not as proof that a real TMS, seed DB or compliance tool has already been built.
