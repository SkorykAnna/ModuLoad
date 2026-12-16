# Cubature — план довідників, ресурсів і сценаріїв перевірки

Дата: **2026-12-16**. Статус: **план, не реалізація**.
Підстава: запит власниці та уточнення POC only / No border areas у цій сесії.
Рішення: [ADR 0018](decisions/0018-resource-directories-and-demo-scenarios.md).
Базова специфікація: [TMS_MASTER_SPEC.md](TMS_MASTER_SPEC.md), зокрема §0.2, §6, §12.

## 0. Мета та межі цього документа

Підготувати перевірюваний набір довідників і сценаріїв: знайти машину за cargo
space та payload, водія за можливостями й обмеженнями, призначити solo або true
team, вибрати брокера/керієра/місце завантаження/склад, зберегти контакти, побачити
точки на карті й перевірити різні комбінації shipments.

Цей етап документації **не створює таблиць або seed**, не застосовує міграцій,
не змінює deployment і не імпортує Excel. Агент реалізації має виконувати §14
послідовно, фіксуючи фактичні результати після кожного зрізу.

- **CONFIRMED** — безпосередні вимоги власниці, включно з уточненнями нижче.
- **PROPOSED** — конкретний інженерний спосіб виконання; його можна уточнити в ADR.
- **OPEN** — невизначена бізнес-семантика; не перетворювати її на автоматичне правило.
- Усі наведені нижче назви, габарити, payload, кількості, miles, адреси, контакти
  й координати сценаріїв — **DEMO_SYNTHETIC**, а не відомості про реальних осіб/машини.

«Окремі бази» реалізувати як окремі розділи/довідники в одній PostgreSQL БД,
зі спільними ідентифікаторами та FK. Фізично окремі databases не потрібні.
`partial-freight-tms` і `tms_demo` не перейменовувати. Наявний функціонал і записи
зберегти; changes — additive, без reset або безумовного overwrite.

## 1. Вихідний стан, перевірений за кодом

| Уже є в коді | Чого цей код ще не доводить |
|---|---|
| `parties` із BROKER/CARRIER/SHIPPER/RECEIVER та іншими ролями | Окремі робочі екрани брокерів і керієрів, їхні контакти/оцінки |
| `drivers`, `vehicles`, ownership COMPANY/CONTRACTED, carrier link | Поточні екіпажі, true team, історія призначень, операційні статуси |
| `locations`, CITY/FACILITY, адреса, timezone, coordinates | Профілі shipper/receiver sites, склади/cross-docks, custody/stock |
| Equipment profiles, usable measures, payload, nominal/GVWR/GCWR | Верифіковані capacities конкретних units або правила dispatch |
| Shipments, multi-PU/DEL stops, cargo lines, appointment revisions | HU, local tasks, receiving, inventory, trips, allocation, POD |
| Mapbox UI, geocoding, tracking simulators | Дорожній/truck-safe маршрут, реальні miles/GPS/ETA/HOS |
| Admin/Dispatcher/Read-only, membership facilities | Повне покриття permissions майбутніх складських сутностей |
| Локальний importer dry-run | Staging/review/commit або дозвіл переносити raw у hosted DB |

У репозиторії є Alembic до `0008_tracking`. Поточну revision локальної/hosted БД
для реалізації перевірити окремо, без друку connection URL. Старі результати
`0002_references` у README/status не є доказом актуального стану інсталяції.

Перед розширенням явно розглянути незавершені Phase 1 gates. Наявність коду
Phase 2/3 не дозволяє пропустити resource/RBAC/migration integrity.

## 2. Підтверджені вимоги та тлумачення

1. Близько десяти різних водіїв, машин і грузів; конкретний fixture manifest — §12.
2. Водій не зобов'язаний мати машину. Машина може бути без водія або мати true
   team із двох різних водіїв. Поточне призначення видно з обох карток.
3. Видимі ремонти/активність/рух машин; відпочинок/простій/рух водіїв.
4. Окремі Company Fleet (дві вкладки), Carriers, Brokers, Facilities,
   Warehouses & Cross-docks; contacts у відповідних картках.
5. Для вибору вантажного транспорту важливі **корисний cargo space та payload**.
   Вага самої машини, exterior/nominal length не є cargo capacity.
6. Вантажі: local/long miles, direct/partial, 2 PU → 1 DEL, 1 PU → 2 DEL,
   company fleet або передані вигаданому carrier; warehouse сценарій окремий.
7. Вигадані назви/адреси дозволені для demo; точки мають відображатися на карті.
8. Можна брати процесні ідеї з Excel; raw values/контакти не стають public fixtures.
9. **POC only** = робота через визначену контактну особу (Point of contact only).
   Це не PO/POD-only і не автоматичне «лише email».
10. **No border areas** = водій не їздить до міст поблизу кордонів, наприклад
    **El Paso та Laredo**. Це не позначка імміграційного статусу й не лише
    заборона міжнародного перетину. Не забороняти весь Texas за цим тегом.
11. Два телефони одного водія: основний і запасний; схема має підтримувати й більше.

## 3. Навігація та межі довідників

| Розділ UI (English) | Вміст | Зв'язки |
|---|---|---|
| Company Fleet → Trucks | COMPANY vehicles; filter service/movement/assigned crew | Cargo space, payload, equipment, поточний crew, history |
| Company Fleet → Drivers | COMPANY drivers; filter duty/availability/assigned truck | Phones, skills, credentials, operating preferences, history |
| Carriers | Parties з роллю CARRIER | Contacts, contracted vehicles/drivers, assignments |
| Brokers | Parties з роллю BROKER | Contacts, communication preferences, review tags, shipment refs |
| Facilities | Фізичні shipper/receiver sites | Party/operator, address, map, rules, shipping/receiving contacts |
| Warehouses & Cross-docks | Storage/cross-dock sites; tabs All/Warehouses/Cross-docks | Ownership, fees, contacts, service review, map |
| Settings → Equipment Profiles | Шаблони cargo measures/features | Copy явно, без перезапису конкретних vehicles |
| Settings → Other Parties / Locations | Сумісність із рештою старих довідників | CITY/UNRESOLVED та parties інших ролей не губляться |

Одна компанія може одночасно бути BROKER і CARRIER: один `party_id`, дві role
views. Не копіювати party через зміну розділу. Один site може бути одночасно
SHIPPER, RECEIVER, WAREHOUSE, CROSS_DOCK: один `location_id`, capabilities/roles.
Carrier office не є facility автоматично; company-owned warehouse не є company truck.

Company screens за замовчуванням показують COMPANY. Contracted resources — у
carrier detail та optional `All resources` view з явним ownership, без дублів.
Старі URL/API зберегти або дати сумісний redirect; не видаляти записи й endpoint
лише через нове меню. Planned modules можна згорнути, але не вдавати готовими.

## 4. Пропонована модель даних

Нижче — логічні назви, не вже створені таблиці. Остаточні назви затвердити у
міграційному зрізі. Усі tenant-owned rows мають organization_id; composite FK
перевіряють однакову organization. Mutable roots — version, created/updated UTC.

| Сутність/розширення | Ключові дані та правила |
|---|---|
| `parties` | Зберегти identity/roles; додати role-specific profiles за потреби |
| `facility_profiles` | location_id unique, site roles, operator_party_id nullable, shipping/receiving hours, appointment/contact rules |
| `warehouse_profiles` | location_id unique, WAREHOUSE/CROSS_DOCK/BOTH, ownership, fee mode; не inventory |
| `contact_people` | display_name, role/title, preferred channel, active, notes; необов'язкова персональна назва (Dispatch desk) |
| `contact_methods` | contact_id, PHONE/EMAIL/TELEGRAM/WHATSAPP/OTHER, value, extension, label PRIMARY/BACKUP/OTHER, priority, active |
| `party_contacts`, `location_contacts`, `driver_contacts` | Типізовані same-org FK; purpose, primary_for_purpose, is_designated_poc |
| `feature_definitions` | stable code, entity scope, label, value type, allowed values, active, sort order; версія каталогу |
| `vehicle_features` | vehicle_id + definition_id unique, presence nullable, quantity nullable, note/source/date |
| `driver_traits`, `party_tags`, `location_tags` | Typed values, author/date/source, review note; не довільний JSON без validation |
| `driver_credentials` | credential type, status, expiry nullable, verification metadata; чутливі права окремо |
| `driver_area_preferences` | region kind CITY/STATE/AREA, canonical ID/name/state, ALLOW/PREFER/AVOID, strength, notes |
| `resource_status_events` | Типізований target vehicle або driver (XOR), status axis, value, effective_at, recorded_at, actor, reason, source |
| `crew_assignments` | vehicle_id, SOLO/TRUE_TEAM, planned interval окремо від actual interval, state, version, source |
| `crew_assignment_members` | assignment_id, driver_id, slot PRIMARY/SECONDARY; два distinct drivers лише для team |
| `vehicle_couplings` | tractor_id + trailer_id, valid interval, state/version; optional extension для 52-ft scenario |
| `shipment_carrier_assignments` | shipment_id, COMPANY/EXTERNAL_CARRIER, carrier_id, assignment state, revision, notes |
| `shipment_requirements` | Cargo/equipment/site/driver service requirements; confirmed vs unknown, snapshots later |
| `demo_scenario_manifest` | scenario_version, synthetic IDs, clock anchor, seed results, provenance; без raw source data |

Не зберігати незалежно `driver.current_vehicle_id` і `vehicle.current_driver_id`
як два джерела істини. Обидва API fields — проєкція одного active assignment.
Crew membership не є assignment конкретного вантажу, транспортним рейсом або
доказом pickup. Driver не дорівнює auth user; login для кожного demo driver не потрібен.

Для tags/contacts не використовувати неперевірений `entity_type + entity_id`
без FK. Для status events допустимі два nullable FK з CHECK «рівно один target».
Архівування — deactivate; історичні зв'язки RESTRICT, без cascade operational history.

## 5. Trucks: cargo space, payload та оснащення

### 5.1 Поля картки

- Unit code/name, category, ownership, carrier (для contracted), active, notes.
- **Usable cargo length × width × height (in)**, **payload capacity (lb)**.
- Optional: door opening width/height, wheel-well clearance, usable floor spots,
  source/review date, measurement confidence. Показувати units біля кожного поля.
- Unknown — null/«Unknown», не 0. Відомі dimensions/payload > 0.
- Existing `nominal_length_in`, `gvwr_lb`, `gcwr_lb` зберегти для сумісності;
  прибрати з основної форми/таблиці capacity цього зрізу. Не виводити з них payload.
- Номінальні 52 ft не задають usable length. Cargo dimensions належать trailer,
  якщо power unit — tractor. Tractor не отримує дубльовану місткість trailer.
- Bulkhead, wheel wells або upfit можуть зменшувати usable space; не робити
  автоматичних віднімань без підтверджених вимірів. Catalog ≠ UNIT_CONFIRMED.

### 5.2 Каталог оснащення (усі вимоги власниці)

| Code | UI label | Значення |
|---|---|---|
| PALLET_JACK | Pallet jack | Yes / No / Unknown; optional count |
| LIFTGATE | Liftgate | Yes / No / Unknown; capacity lb optional |
| RAMPS | Ramps | Yes / No / Unknown; count/capacity optional |
| TRUE_DOCK_HIGH | True dock high | Yes / No / Unknown; dock height in optional, не виводити з vehicle category |
| STRAPS | Straps | Presence + quantity |
| BLANKETS | Blankets | Presence + quantity |
| ELD | ELD equipped | Yes / No / Unknown; це оснащення, не підтвердження legal applicability |
| BODY_SIDES | Body sides | HARD / SOFT / OTHER / UNKNOWN; не дві суперечливі галочки |
| SIDE_DOOR | Side door | Yes / No / Unknown; opening dimensions optional |
| REEFER | Reefer | Yes / No / Unknown; temperature range optional, не доказ cold-chain execution |
| BULKHEAD | Bulkhead | Yes / No / Unknown; removable/movable optional |

UI може виглядати як checklist, але має окремо підтримувати unknown. Відсутня
галочка не повинна мовчки означати перевірене «немає». `No → quantity=0`,
`Unknown → quantity=null`; `Yes` дозволяє невідому quantity або ціле число ≥1.
При `quantity>0` presence має бути Yes. Стрепи й blankets — окремі counts.
Features profile копіюються лише явною дією; evidence не стає UNIT_CONFIRMED.

## 6. Drivers: можливості, документи, preferences

### 6.1 Структура картки

Name/demo code; COMPANY/CONTRACTED + carrier; active; primary/backup phones;
current truck/crew; duty/availability; notes; allowed/preferred/avoided areas;
skills; credentials; tracking assessment. Водій без машини — нормальний запис.

| Вимога власниці | Proposed English field/label | Представлення |
|---|---|---|
| PPE | PPE available | Yes/No/Unknown + items: vest, safety shoes, hard hat, gloves тощо |
| Hazmat certificate | Hazmat credential | NOT_RECORDED / PENDING_REVIEW / VERIFIED / EXPIRED / NOT_HELD; type/source/expiry |
| TWIC card | TWIC card | Та сама модель credential; expiry nullable |
| Citizen / green card / work authorization / not legal | Work authorization record | Restricted structured record: US_CITIZEN / PERMANENT_RESIDENT / WORK_AUTHORIZED / NOT_AUTHORIZED / UNKNOWN; evidence status окремо |
| No borders | Avoid border areas | List city/area, зокрема El Paso, TX / Laredo, TX; preference не виводиться з work authorization |
| Local | Local preferred / Local only | scope LOCAL + strength PREFERRED/REQUIRED, radius/miles nullable |
| Only long miles | Long haul only | scope LONG_HAUL + strength REQUIRED; minimum trip miles nullable |
| No English | English communication | NONE / LIMITED / WORKING / UNKNOWN; self-reported/reviewed source |
| Good tracking / bad tracking | Tracking reliability | GOOD / NEEDS_ATTENTION / UNKNOWN + dated note |
| Strong solo | Strong solo experience | Reviewed operating skill; не множник допустимих driving hours |
| True team | Team capable | Capability; active crew TRUE_TEAM вимагає двох конкретних drivers |
| Зони/штати | Operating areas | Structured state/city preferences + free notes |

**PROPOSED обробка чутливих полів:** «not legal» зберегти за змістом як
`NOT_AUTHORIZED` лише при явному введенні, з позначенням джерела/неперевіреності;
не робити автоматичний висновок про людину з громадянства, мови, адреси або тегів.
Це записи demo, не перевірка правового статусу або відповідності регуляціям.
Work authorization / document details — Admin-only за замовчуванням; Dispatcher
бачить релевантні service capabilities без документальних ідентифікаторів.
Справжні скани/номери документів не потрібні для synthetic demo.

Hazmat certificate, endorsement, training і допуск конкретного перевезення не
ототожнювати. До спеціального модуля hazmat shipment не отримує automated approval
через одну галочку. TWIC/PPE/escort — окремі поля, а не взаємозамінні дозволи.

Невизначені radius/local threshold/long-mile threshold залишити null. Дозволити
налаштувати їх для demo явно; не приписувати власниці числа. Конфлікт LOCAL_ONLY
та LONG_HAUL_ONLY відхиляти або вимагати уточнення до активації набору preferences.

No border areas застосовувати до canonical cities/area rules. У demo позначити
Laredo/El Paso явно. Dallas/Houston не блокувати лише через TX. Відсутність
дорожнього маршруту означає `transit through avoided area: UNKNOWN`, не «перевірено».
Радіус від кордону та проїзд транзитом — OPEN до окремого правила; не вигадувати геозону.

## 7. Статуси й призначення: незалежні виміри

### 7.1 Vehicles

- `active` — існує в робочому довіднику / archived.
- `service_status`: AVAILABLE / MAINTENANCE / OUT_OF_SERVICE / UNKNOWN.
- `movement_status`: PARKED / IN_TRANSIT / AT_STOP / UNKNOWN.
- Assignment: UNASSIGNED / SOLO / TRUE_TEAM, з calculated current drivers.
- Optional `available_from`, status reason, location/time/source/freshness.

«Активна» не означає «вільна». Машина може бути active, IN_TRANSIT і зайнятою.
Maintenance не стирає crew, але блокує нове підтверджене використання; якщо
ремонт зафіксовано під час активної роботи, створювати видимий conflict, не
переписувати факт руху або freight status. Поточна location не змінюється від
редагування planned stops.

### 7.2 Drivers

- `active` — робочий запис / archived.
- `duty_status`: RESTING / IDLE / DRIVING / ON_DUTY_NOT_DRIVING / UNKNOWN.
- `availability`: AVAILABLE / UNAVAILABLE / UNKNOWN; `available_from` nullable.
- Assignment: current vehicle/crew + future assignment окремо.
- «В дорозі» як перебування з crew і `DRIVING` як фактичне керування — різні
  значення: у team один driver може DRIVING, другий RESTING на тій самій машині.
- RESTING сам по собі не означає підтверджений HOS reset; не обчислювати legal clocks.

### 7.3 Assignment commands та integrity

1. `Plan assignment` створює майбутнє призначення без actual start/status events.
2. `Activate assignment` — окрема ручна дія з effective time; не pickup/dispatch.
3. `Reassign` закриває старий actual interval і відкриває новий атомарно, з reason.
4. `End assignment` звільняє зв'язок, не видаляє history, не змінює cargo custody.
5. SOLO має одного driver, TRUE_TEAM — рівно двох distinct drivers при activation;
   draft може бути неповним із blocker. Driver може бути unassigned.
6. Один driver не має overlapping committed assignments; один vehicle не має
   overlapping crew groups. Два drivers **в одній** team group — дозволено.
7. Primary/secondary — crew slots, не твердження, хто зараз за кермом.
8. Future reservation і current assignment відображати окремо; null end — відкритий
   interval, half-open `[start, end)`, adjacent intervals дозволені.
9. PostgreSQL exclusion constraints для resource intervals (або доведене
   transactional locking рішення), sorted row locks, idempotency + optimistic
   version. Якщо потрібен `btree_gist`, перевірити доступність локально/hosted;
   fallback має пройти той самий concurrent test, не покладатися на UI.
10. Деактивація assigned resource потребує завершення/reassignment або явного
    conflict handling; жодного непомітного розриву зв'язку.
11. COMPANY↔CONTRACTED cross-owner crew за замовчуванням не підтверджувати без
    явного operational agreement; як саме дозволяти такі винятки — OPEN.
12. Current truck/driver detail читає ту саму проєкцію; жодних ручних двосторонніх
    синхронізацій двох FK. Current status має as-of і source MANUAL/DEMO_SYNTHETIC.

Перший зріз дозволяє вводити synthetic/manual resource status без shipment event.
Після появи execution module actual status transitions підключити до його подій
з provenance. До того не показувати «shipment delivered» через зміну driver status.

## 8. Brokers, carriers, facilities, warehouses/cross-docks

### 8.1 Brokers

Identity, company name, active, contacts, optional synthetic account/reference,
service notes, preferred communication, review state й tags. Відсутні реальні
MC/DOT numbers не вигадувати як перевірені; для demo достатньо internal IDs.

| Запит власниці | Code / UI label | Правило |
|---|---|---|
| Good rate | GOOD_RATES / Good rates | Subjective reviewed tag; не автоматична ставка |
| Good broker | GOOD_BROKER / Good broker | Dated internal assessment |
| Only emails | EMAIL_ONLY / Email only | Preferred/required channel, contact email потрібний для complete profile |
| Only calls | CALLS_ONLY / Calls only | Phone contact потрібний; повідомлення/дзвінки не автоматизуються |
| No replies | NO_REPLIES / Often unresponsive | Review note/date, не технічний delivery status |
| Only TG–WhatsApp | MESSAGING_ONLY / Telegram / WhatsApp only | Allowed channels set, contact handles |
| Be careful | CAUTION / Be careful | Visible caution + reason |
| Not approved | approval_status=NOT_APPROVED | Окреме workflow поле, поряд PENDING/APPROVED/UNKNOWN |
| Scammer | SUSPECTED_SCAM / Suspected scam | Неперевірена внутрішня оцінка, reason/source/date; не твердження про реальну компанію |
| No extra | NO_EXTRA_PAY / No extra pay | Commercial preference/note; не автоматична відмова в expense/revenue |
| Double brokers | DOUBLE_BROKERING_CONCERN / Double-brokering concern | Review flag з evidence note; не автоматичний юридичний висновок |
| Tracking must | TRACKING_REQUIRED / Tracking required | Shipment service requirement; simulator не задовольняє real tracking |
| Highway only | HIGHWAY_ONLY / Highway onboarding only | Вимога до onboarding channel, не road type і не інтеграція |
| DAT | DAT / DAT | Platform/source tag, без API/логіну |
| Selectus | SELECTUS / Selectus | Platform/source tag, без API/логіну |

Exclusive channels моделювати одним набором `allowed_channels` + strictness,
щоб Email only і Calls only не були одночасно активними суперечливими flags.
Approval status і reputation tags окремі. **PROPOSED**: NOT_APPROVED/explicit
DO_NOT_USE блокує нове operational approval; CAUTION/GOOD_RATES — warning/filter.
Право поставити DO_NOT_USE, reason та override policy — Admin; історію зберегти.
Не блокувати старі записи або можливість створити incomplete draft.

### 8.2 Carriers

Окремий directory CARRIER з company name, active, contacts Dispatch/After-hours,
approval state, service areas/notes, contracted drivers/vehicles, internal
service review. Broker/platform/phone не є carrier assignment автоматично.

Переданий carrier shipment зберігає власні stops/cargo/booking broker. Carrier
можна вибрати без відомих external driver/truck; ці поля залишаються null, UI
показує «Carrier assigned; resource details pending». UNKNOWN capacity не стає
підтвердженою після вибору carrier. Ресурси одного carrier не можна приписати іншому.

### 8.3 Facilities (shipper / receiver sites)

Site name, roles SHIPPER/RECEIVER/BOTH, optional operating party; address_line,
city/state/postal/country, timezone, map point/precision/source; contacts за
purpose SHIPPING/RECEIVING/APPOINTMENTS/SECURITY; hours і appointment instructions.

| Code | UI label | Data |
|---|---|---|
| LONG_LOADING | Long loading | Yes/No/Unknown; typical minutes nullable, source/date |
| LONG_UNLOADING | Long unloading | Окремо від loading; не actual detention |
| DOCK_HIGH_ONLY | Dock high only | Required/Not required/Unknown |
| LIFTGATE_REQUIRED | Liftgate always required | Required/Not required/Unknown |
| STRICT_APPOINTMENT | Strict appointment | Required/Not required/Unknown; tolerance null до встановленого правила |
| POC_ONLY | Point of contact only | Designated contact; record draft allowed без POC, completeness warning |
| AIRPORT | Airport site | Site type/tag; не автоматичний security clearance |
| ESCORT_REQUIRED | Escort required | Required/Not required/Unknown; instructions/contact, booking status later |

Site rule не стирає shipment stop instructions; override з reason/source і
окремою revision. На planning/dispatch брати snapshot правил, актуальний на
підтвердження. Якщо одночасно dock-high-only та liftgate-required — показати
обидві вимоги й перевірити реальну конфігурацію, не вважати їх взаємовиключними.

POC-only не відкриває contact details read-only користувачу без відповідного
права й не створює автоматичний телефонний виклик. Primary facility contact
і конкретний shipment POC можуть бути різними; shipment-specific POC — later extension.

### 8.4 Warehouses & Cross-docks

Одна картка site з `service_types`: STORAGE / CROSS_DOCK / BOTH.
`ownership`: COMPANY / EXTERNAL / UNKNOWN. `fee_mode`: FREE / PAID / MIXED / UNKNOWN.
Свій не означає безкоштовний; чужий не означає платний. Paid не означає відому
суму: rate/unit/currency nullable, без автоматичного створення finance entry.

| Вимога | Model / label | Правило |
|---|---|---|
| Свої / не свої | Ownership | Structured field |
| Платний / неплатний | Fee mode | Structured field, independent ownership |
| Дешево / дорого | cost_assessment LOW / HIGH / UNKNOWN | Internal relative assessment; не monetary rate |
| Гублять | LOSS_CONCERN / Loss concern | Dated operational review, не факт втрати конкретного вантажу |
| Ламають | DAMAGE_CONCERN / Damage concern | Review + note, не damage receipt |
| Швидко / довго | handling_speed FAST / SLOW / UNKNOWN | Typical estimate nullable; actual dwell лише з events |

Contacts: receiving/dispatch/after-hours, POC, phone/email, access/gate
instructions. Same site може мати facility constraints із §8.3. Storage capacity,
bin slots, inventory і custody не створюються від реєстрації warehouse profile.

## 9. Контакти, нотатки й права

### 9.1 Поведінка

- Кілька contact people/desks у broker/carrier/facility/warehouse; кілька methods
  у кожного. Driver: принаймні primary + backup phone без другої driver identity.
- Method: label, value, extension для phone, priority, preferred channel,
  availability/hours/timezone nullable, notes, active, verification UNKNOWN/REVIEWED.
- Email валідувати за форматом, phone зберігати raw display + normalized value
  якщо можливо; невизначену країну/номер не «виправляти» автоматично.
- Primary uniqueness у межах owner + purpose + channel, а не один primary на всі
  emails/phones компанії. POC може мати два methods. Shared dispatch desk можна
  зв'язати з кількома sites без копіювання contact identity.
- Повтор номера в різних картках показує duplicate hint, не auto-merge.
- Contact notes не змішувати з credentials або password storage.
- Деактивація контакту зберігає історію; POC-only site з неактивним POC показує warning.
- Copy number/email — локальна UI дія. Жодних авто-SMS/email/calls/WhatsApp API.
- Synthetic emails: `dispatch@<fictional>.example.test`; phones у зарезервованому
  вигаданому діапазоні `+1 202 555 0100`…`+1 202 555 0199`; badge Demo contact.
  Для demo не додавати автоматичний dial/send action.

### 9.2 Proposed permission matrix

| Дані/дія | Admin | Dispatcher | Read-only |
|---|---|---|---|
| Basic directories/cargo measures/status view | Read/write | Read/write operational records | Read |
| Feature definitions/catalog management | Read/write | Read | Read |
| Operational contacts і notes | Read/write | Read/write у permitted scope | Hidden by default |
| Driver sensitive authorization/doc details | Read/write | Redacted; service capability only | Hidden |
| Plan/activate/reassign crew, manual operational status | Yes | Yes, permitted scope | No |
| Approval/DO_NOT_USE policy | Yes | Read; flag review concern | Read sanitized disposition |
| Warehouse/site access | Own organization + facility grant | Own organization + facility grant | Same scope |
| Explicit synthetic seed CLI | Authorized operator only | No UI seed/reset | No |

Це **PROPOSED**, а не вже погоджена production role matrix. Застосувати
server-side field filtering також у list/search/export/command receipts,
не тільки приховування tabs. Organization scope на всіх endpoint; facility
scope для restricted site data і майбутнього warehouse workflow. Не плутати
public operational site summary із доступом до складських запасів.

Audit: actor/action/time/entity/version плюс sanitized changed-field names та
безпечні operational diffs. Паролі, raw Excel, document numbers і contact values
не писати в логи. Sensitive value history — лише спеціально scoped storage,
якщо воно потрібне; не створювати його як побічний ефект generic logging.

## 10. Shipments, requirements і carrier responsibility

- Зберегти існуючі multi-stop і cargo line APIs. `service_type` (STANDARD /
  DIRECT_PARTIAL / WAREHOUSE_CONSOLIDATION) окремо від commercial equipment
  booking label FTL/LTL/UNKNOWN; FTL не дозволяє co-load.
- `consolidation_permission`, `split_permission`, stackability nullable.
- Відстань: `planned_distance_mi` nullable Decimal, source MANUAL_ESTIMATE /
  DEMO_SYNTHETIC / ROUTING_PROVIDER, confidence/as_of. Loaded/deadhead/total
  miles окремі, не прирівнювати straight-line distance до road miles.
- Broker/booking party, references, pickup/delivery facilities, appointments,
  timezone, cargo expected count/weight/dimensions, requested equipment features.
- Expected cargo measures не є actual received/measured. Unknown weight не 0.
- Multiple PU → одна commercial identity, окремі cargo lines/stop linkage.
  1 PU → 2 DEL: disjoint cargo lines/quantities до кожного DEL; не доставляти
  одну й ту саму physical unit двічі. HU додавати за відповідним domain gate.
- External carrier assignment: party + accepted/pending state; own fleet assignment
  proposal окремий. Історія carrier changes; «проданий carrier» означає передачу
  виконання, не копію shipment або автоматичне approved revenue/cost.
- На першому зрізі показувати `Resource proposal`/`Carrier assignment`, не «Trip
  dispatched». Trip/allocations/warehouse legs — тільки після відповідних фаз.
- Requirement comparison має повертати `SATISFIED / UNSATISFIED / UNKNOWN`
  з причинами; зберегти draft завжди можна. Formal approval blocked при unknown
  required dimension/payload/feature, доки відповідний approval workflow не реалізовано.
- Equipment/driver/site warnings: payload, physical dimensions/door, liftgate,
  dock high, straps count, unavailable truck, rest/unavailable driver, area
  preference conflict, tracking service unavailable, POC missing, strict appointment.
- Порогові values/hardness — конфігурація та confirmed requirements, не довільні
  глобальні business rules. `No English`, громадянство, subjective tags не
  перетворювати на автоматичний legal/compliance score.

## 11. Карта та вигадані адреси

### 11.1 Два незалежні шляхи

**A. Обов'язковий deterministic demo:** кожен seeded site має authored synthetic
map point у відповідному місті, display address, `coordinate_source=DEMO_SYNTHETIC`,
`precision=APPROXIMATE_CITY_POINT`, `address_verified=false`. Точка зберігається
у PostgreSQL і відображається після refresh. Вигадана street address не видається
за перевірений склад за цими координатами. Точний rooftop geocode не гарантується.

**B. Перевірка address search:** окрема явна дія Mapbox для дозволеної synthetic
test query; preview candidate/precision → user selects → save лише за дозволеного
storage mode. No result лишає coordinates null або попередній явно позначений
manual point; не підставляти центр міста як successful street match.

За [Mapbox Geocoding API](https://docs.mapbox.com/api/search/geocoding/#storing-geocoding-results)
temporary результати не призначені для зберігання, а permanent використовує
`permanent=true`. Перед persistence перевірити актуальні умови й можливості
акаунта; не вмикати оплачуваний режим автоматично. Authored demo points зі шляху A
не є збереженими temporary geocoding results. Поточний `mapbox.ts`/save flow має
отримати явну перевірку цього розділення до розширення geocoding.

Mapbox public token — deployment env з URL restrictions; його відсутність
показує зрозумілий fallback зі списком адрес/координат, не ламає directories.
Existing approval ADR 0009 зберігається; новий routing provider не підключати.
Для visual map gate потрібен налаштований token; fallback не рахувати як passed map.

### 11.2 UX і перевірки

- Карта site та карта shipment із ordered PU/DEL markers; типи різняться іконкою
  та текстом. Warehouse/cross-dock marker окремий. Однакові координати двох demo
  sites дозволені; UI має дозволяти вибір обох, а не губити один marker.
- Marker popup: demo name, address/precision, PU/DEL sequence; contacts лише при
  дозволі, і не передавати їх provider-у у query/telemetry.
- Stop route — прямі лінії з написом `Planned connections — not a road route`.
- Simulated tracking — окрема trail із source/clock; не GPS і не виконання shipment.
- Endpoint area matching за нормалізованими city/state; transit check UNKNOWN
  без routing data. Map pin не доводить truck access, dock height, appointment або mileage.
- Тестувати map missing token, provider failure/no match, partial coordinates,
  wrong state candidate, manually moved pin, refresh, 2 PU/2 DEL, repeated city.
- Не відправляти raw workbook values або реальні контакти в geocoder. Запит
  користувача дозволяє вигадувати fixtures; не дає blanket дозволу на raw uploads.

## 12. Мінімальний synthetic scenario manifest

Пропонована версія `resource-demo-v1`. ID — deterministic UUID namespace + stable
code, не пошук за display name. Усі назви нижче вигадані. Таблиці задають
**target набору сценаріїв**, а не загальну кількість у вже наповненій БД.

### 12.1 Company trucks і 52-ft extension

Усі числа — умовні cargo-space limits для тестів, не manufacturer specs.
Навіть збіг із реальною моделлю не змінює evidence на UNIT_CONFIRMED.

| Code | Category | Cargo L×W×H in | Payload lb | Оснащення / стан |
|---|---|---|---:|---|
| V01 | CARGO_VAN | 120×60×60 | 2500 | Hard, side door, 4 straps, 4 blankets; AVAILABLE/PARKED |
| V02 | CARGO_VAN | 140×65×68 | 3000 | Hard, 6 straps; AVAILABLE/IN_TRANSIT, D02 |
| V03 | SPRINTER | 170×70×75 | 3200 | Hard, side door, 8 blankets; PARKED, D03 resting |
| V04 | SPRINTER | 180×70×76 | null | Unknown payload/features; OUT_OF_SERVICE, unassigned |
| V05 | SMALL_STRAIGHT | 200×90×90 | 6000 | Liftgate, true dock high, pallet jack, 8 straps; AVAILABLE, D05 |
| V06 | STRAIGHT_TRUCK | 240×96×96 | 9000 | Dock high, ELD, 12 straps, 12 blankets; IN_TRANSIT, team D06+D07 |
| V07 | STRAIGHT_TRUCK | 288×96×100 | 10000 | Dock high, ramps; MAINTENANCE, unassigned, prior D09 |
| V08 | STRAIGHT_TRUCK | 312×98×102 | 12000 | Soft sides, side door, 16 straps; AVAILABLE, D08 |
| V09 | STRAIGHT_TRUCK | 322×98×102 | 12500 | Dock high, pallet jack, 20 straps; AVAILABLE, unassigned |
| V10 | STRAIGHT_TRUCK | 260×92×92 | 9000 | Reefer, bulkhead, liftgate; AVAILABLE, unassigned |
| V11 | TRACTOR | null | null | ELD, unassigned; no cargo space of its own |
| V12 | TRAILER | 620×100×108 | 40000 | Demo nominal 52 ft; hard, dock high, 24 straps; optional coupling V11 |

V11/V12 — extension до десяти основних company cargo vehicles, щоб зберегти
52-ft requirement без змішування tractor і trailer. Dimensions 620/100/108 та
payload 40000 — суто synthetic, не відомості про actual unit.
Additional contracted fixtures: CV01 van 150×68×72 / 2800 lb для C01,
CV02 straight 288×96×96 / 10000 lb для C02; ownership CONTRACTED явно.

### 12.2 Company drivers

| Code / fictional name | Статус / машина | Traits / test purpose |
|---|---|---|
| D01 Alex Demo | IDLE / V01 | Local preferred, PPE, primary+backup phone |
| D02 Blair Demo | DRIVING / V02 | Strong solo, tracking GOOD, English WORKING |
| D03 Casey Demo | RESTING / V03 | available_from задано; long haul preferred |
| D04 Drew Demo | IDLE / none | Local only, liftgate/pallet-jack experience; unassigned allowed |
| D05 Ellis Demo | IDLE / V05 | PPE, TWIC demo VERIFIED, operating IL/IN/WI |
| D06 Finley Demo | DRIVING / V06 | Team capable, PRIMARY team slot, tracking GOOD |
| D07 Gray Demo | RESTING / V06 | Team capable, SECONDARY slot, independent duty status |
| D08 Harper Demo | IDLE / V08 | Long haul only, avoid El Paso/Laredo, tracking NEEDS_ATTENTION |
| D09 Indigo Demo | RESTING / none | Prior V07 assignment ended; English NONE, dispatcher-contact note |
| D10 Jordan Demo | duty UNKNOWN, availability UNAVAILABLE / none | Restricted synthetic work-authorization NOT_AUTHORIZED record; credential review fixture |

Для D10 unavailable — явно заданий demo operational status, не автоматичний
висновок із документа. Credential coverage manifest: D01 UNKNOWN, D02 US_CITIZEN,
D03 PERMANENT_RESIDENT, D04 WORK_AUTHORIZED, D10 NOT_AUTHORIZED; D05 TWIC VERIFIED,
D08 TWIC EXPIRED, D06 hazmat credential PENDING_REVIEW. Усі — synthetic labels,
без document numbers/scans. PPE unknown/yes/no розподілити по fixture явно.
Contracted CD01 Morgan Demo → C01/CV01; CD02 Riley Demo → C02/CV02.

### 12.3 Brokers і carriers

| Code | Fictional broker | Profile coverage |
|---|---|---|
| B01 | Cedar Route Demo | GOOD_BROKER, GOOD_RATES, EMAIL_ONLY, APPROVED |
| B02 | Blue Lantern Demo | CALLS_ONLY, TRACKING_REQUIRED, APPROVED |
| B03 | Orchard Mile Demo | MESSAGING_ONLY (TG/WhatsApp), SELECTUS |
| B04 | Copper Trail Demo | NO_REPLIES, CAUTION, DAT |
| B05 | Meadow Signal Demo | NO_EXTRA_PAY, HIGHWAY_ONLY |
| B06 | Paper Kite Demo | NOT_APPROVED, no complete operational approval |
| B07 | Silver Harbor Demo | SUSPECTED_SCAM, explicit DO_NOT_USE for negative test |
| B08 | Willow Compass Demo | DOUBLE_BROKERING_CONCERN, PENDING review |

Carrier fixtures: C01 `Juniper Wheels Demo`, C02 `Amber Line Demo`, C03 `Maple
Transit Demo`, C04 `Quartz Cargo Demo`, C05 `Birch Relay Demo`, C06 `Cloud Road
Demo`. C01/C02 мають contracted resources; C03 approved carrier з невідомими
driver/vehicle; C04 pending; C05 inactive; C06 approved + caution note.
Кожен broker/carrier має synthetic contact desk + primary method; щонайменше
два brokers мають backup method, один carrier — after-hours desk.

### 12.4 Facilities та warehouses/cross-docks: карта

Адреси нижче — **вигадані display strings**; city/state і authored approximate
map points дають географічне розташування, але не доказ існування street/building.
Кожний запис має timezone; IL/WI/TX/TN — America/Chicago, Indianapolis —
America/Indiana/Indianapolis, Detroit — America/Detroit, Columbus/Atlanta —
America/New_York, El Paso — America/Denver. Не виводити timezone лише зі штату.

| Code / fictional site | Display street / city-state | Lat, lon (synthetic approximate point) | Rules |
|---|---|---|---|
| F01 Cedar Parts | 101 Demo Dock Lane, Lombard IL | 41.8800, -88.0100 | SHIPPER, dock high, strict appt |
| F02 Lantern Supply | 102 Demo Freight Way, Chicago IL | 41.8500, -87.6500 | SHIPPER/RECEIVER, liftgate |
| F03 Orchard Packing | 103 Demo Loading Court, Milwaukee WI | 43.0400, -87.9300 | SHIPPER, long loading |
| F04 Copper Components | 104 Demo Cargo Lane, Indianapolis IN | 39.7700, -86.1600 | RECEIVER, long unloading |
| F05 Meadow Assembly | 105 Demo Transit Way, Detroit MI | 42.3300, -83.0500 | SHIPPER/RECEIVER, strict appt |
| F06 Paper Kite Goods | 106 Demo Dock Court, Columbus OH | 39.9600, -82.9900 | RECEIVER, POC only |
| F07 Silver Distribution | 107 Demo Freight Lane, Dallas TX | 32.7800, -96.8000 | RECEIVER, dock high |
| F08 Willow Border Depot | 108 Demo Cargo Way, Laredo TX | 27.5300, -99.4900 | RECEIVER; border-area negative scenario |
| F09 Juniper Border Depot | 109 Demo Transit Court, El Paso TX | 31.7700, -106.4800 | RECEIVER; border-area negative scenario |
| F10 Amber Air Cargo | 110 Demo Airfreight Lane, Atlanta GA | 33.6500, -84.4300 | Airport scenario, escort, POC; no real airport access claim |
| F11 Maple Retail | 111 Demo Receiving Way, Nashville TN | 36.1600, -86.7800 | RECEIVER, liftgate required |
| F12 Quartz Goods | 112 Demo Shipping Court, Memphis TN | 35.1500, -90.0500 | SHIPPER/RECEIVER, long loading |
| W01 Cubature Demo Hub | 201 Demo Hub Lane, Lombard IL | 41.8700, -88.0200 | BOTH, COMPANY, FREE, FAST |
| W02 Cubature Demo Storage | 202 Demo Storage Way, Joliet IL | 41.5300, -88.0800 | STORAGE, COMPANY, PAID, rate unknown |
| W03 Birch Transfer Demo | 203 Demo Transfer Court, Indianapolis IN | 39.7600, -86.1800 | CROSS_DOCK, EXTERNAL, PAID, LOW cost, FAST |
| W04 Cloud Storage Demo | 204 Demo Warehouse Lane, Memphis TN | 35.1400, -90.0400 | BOTH, EXTERNAL, PAID, HIGH cost, SLOW, LOSS/DAMAGE concerns |

F06 має designated POC, F10 має security/escort contact. Окремий negative fixture
видаляє зв'язок POC **лише у test transaction**, не із seeded user's data.
Кожен W має receiving та after-hours contacts. Tags service concerns для W04 —
фіктивні internal assessments, не реальна репутація адреси/компанії.

### 12.5 Дванадцять shipment сценаріїв

Mile values нижче — manual synthetic estimates, не виміряна довжина цих маршрутів.
Кожен має broker reference, service type, dated appointments у site timezone,
expected cargo lines, permissions і provenance. Невідомі actual events залишаються null.

| ID | Сценарій / stops | Cargo і miles | Призначення / очікування |
|---|---|---|---|
| S01 | Local direct F02 → F01 | 1 crate 48×40×40 in, 600 lb; 25 mi | B01; V05/D05 proposal, liftgate + dock high; basic direct, no warehouse |
| S02 | Long direct F01 → F07 | 2 pallets по 48×40×48, total 2000 lb; 950 mi | B02; company straight proposal; tracking REQUIRED показує simulator-only gap |
| S03 | Direct partial F03 → F04 | 2 pallets 48×40×48, total 1600 lb; 300 mi | B03; consolidation ALLOWED; лише candidate для shared trip |
| S04 | 2 PU → 1 DEL: F01, F02 → F05 | Line A 1 pallet/700 lb, line B 2 pallets/1300 lb; 330 mi | B01; одна shipment identity, total 3 pallets/2000 lb, не повторна сума |
| S05 | 1 PU → 2 DEL: F05 → F06, F11 | Line A 2 pallets/1200 lb, line B 1 pallet/800 lb; 650 mi | B01; 3 expected pallets; delivery leg subsets independent |
| S06 | 2 PU → 2 DEL: F01, F03 → F06, F10 | A→F06 2 pallets/1400 lb, B→F10 2 pallets/1600 lb; 1100 mi | B03; stable cargo-stop mapping, escort/POC requirement at F10 |
| S07 | External carrier F12 → F07 | 3 pallets/2500 lb; 450 mi | B01, C01 assignment; CV01 payload fits but dimensions/layout still checked |
| S08 | Carrier details pending F07 → F10 | 4 pallets/3600 lb; 800 mi | B05, C03; driver/truck null; no fabricated availability/capacity |
| S09 | Warehouse path F03 → F11 via W01 | 6 pallets/5000 lb; 650 total estimate | B01; commercial stops PU/DEL, W01 transport-leg plan separately; stock remains zero before receipt |
| S10 | Cross-dock path F01 → F12 via W03 | 4 pallets/3200 lb; 550 mi | B03; cross-dock handling draft, fees unknown, no automatic financial entry |
| S11 | Restricted area F07 → F08 (variant F09) | 2 pallets/1800 lb; 430 mi (F09 variant 650 mi) | B01; D08 proposal shows border-area conflict; Dallas origin allowed |
| S12 | Incomplete/over-capacity draft F02 → F04 | weight=null, cargo 210×95×95 in; 190 mi | B06; V01 fails geometry, V04 unknown payload; draft saves, approval blocked |

Для S07 на першому зрізі результат fit — UNKNOWN до layout verification, навіть
якщо total payload вкладається. Не стверджувати, що число pallets гарантує fit.
Для S09/S10 не додавати фіктивний commercial delivery/pickup, щоб імітувати receipt.
До Phase 4–7 це **опис/план legs**, не готовий warehouse workflow; після цих фаз
сценарії виконуються через actual domain commands у окремому demo run.

Common cargo defaults для S03–S11, де dimensions не уточнені: кожна pallet
48×40×48 in **synthetic**, stackable=UNKNOWN; totals не дублюються між stops.
S02 tracking required, S06 escort, S12 broker not-approved — навмисні blockers,
а не очікування, що всі 12 прикладів мають зелену readiness.

Додаткові variants через test factory, не ручне псування seed: FTL з unknown
co-load permission; 14 pallets/7 spots без stacking approval; paid warehouse без
rate; expired credential; відсутній backup phone; 101-й broker у dropdown;
two admins concurrent edit; team з одним driver; overlapping assignments.

## 13. Seed, clock і робота з Excel

### 13.1 Пропонований CLI контракт

Команди нижче **ще не реалізовані**; не виконувати їх, доки агент не додасть
модуль, тести й документацію:

```text
python -m app.seed_scenarios --dataset resource-demo-v1 --base-date 2027-01-11 --dry-run
python -m app.seed_scenarios --dataset resource-demo-v1 --base-date 2027-01-11 --apply
python -m app.seed_scenarios --dataset resource-demo-v1 --verify
```

- `--dry-run` — manifest/counts/validation без writes; default має бути dry run.
- `--apply` — explicit operator action, demo environment + correct organization
  guard, transaction; нема startup seed або import side effect.
- Stable IDs, seed version і base date записати у manifest. Зміна base date при
  повторі не пересуває вже збережені appointments/events; новий scenario version
  або явна окрема процедура, без reset/overwrite.
- Missing rows створювати; existing edits/contacts/statuses/credentials не
  переписувати. Частково наявний dataset — report created/existing/conflicting,
  conflicts не лікувати silent overwrite; inconsistent bundle не apply частково.
- Якщо частина target scope вже є, не використовувати count-based shortcuts
  «в БД 10 водіїв — seed не потрібен». Перевіряти конкретні manifest IDs/relationships.
- Dry-run звіт містить лише synthetic codes/counts. Під час `--verify` не
  друкувати контактні значення, навіть якщо користувач уже змінив fixture вручну.
- Власні scope/schema/transaction для tests. Не reset `tms_demo` або Supabase.
- Baseline `app.seed_demo_clean` лишається сумісним; він не повинен зненацька
  почати створювати всі нові operational scenarios на старій інсталяції.
- Local seed — спочатку. Hosted synthetic apply — окремий deployment крок у межах
  ADR 0007, після local gate; цей документ не є командою виконати deployment зараз.

### 13.2 Час і поточні стани

Fixture clock: configurable `DEMO_BASE_DATE` і explicit `demo_as_of` (наприклад,
base date 09:00 America/Chicago). UI показує «Demo as of …»; не видає future або
історичні appointments за today's actual loads. List filters для demo dataset
використовують той самий anchor; login/session expiration лишаються real UTC.

Зафіксовані status snapshots D02/V02, team V06 — synthetic resource state events
із synthetic source й timestamp від anchor. Вони не створюють pickup/delivery
або inventory events. Planned assignments поза demo_as_of не стають current.
Для app без загального demo clock current projection має явно приймати authorized
demo `as_of`, або seed dates повинні відповідати явно вибраному clock; не змішувати
дві часові шкали непомітно. Реалізацію зафіксувати в ADR зрізу.

### 13.3 Excel як джерело процесних ідей

Ця сесія планування не читала raw workbooks. Достатньо вже задокументованих
патернів spec §2: multi-PU, різні pallets/spots, mixed service, notes, trip summaries.
Поточний запит дозволяє брати ідеї з Excel, але не наказує переносити клітинки.

Якщо агенту реалізації потрібен локальний додатковий аналіз, використовувати
read-only parser із `IMPORTANT DISPATCH INFO`, виключеним **до читання cells**;
переважно owner-run dry-run та shareable report за ADR 0010. Не виводити raw
values у tools/logs/Git або зовнішню модель. Для fixtures написати нові назви,
phones/addresses/IDs/amounts незалежно від оригіналу; не застосовувати просто
перейменування компанії зі збереженням її реальної адреси/контактів.
Historical import/review/commit — окремий milestone, не seed довідників.

## 14. Порядок реалізації: невеликі завершені зрізи

Кожний зріз: schema/migration → service/permissions → API → UI → tests → explicit
demo → status. Не створювати runtime scaffolds усіх майбутніх модулів наперед.
Номери нових Alembic revisions визначати від **фактичного head**, не припускати,
що `0009` завжди вільний. Existing migrations не переписувати заднім числом.

### R0 — Актуальний baseline і виправлення попереднього review

**Scope:** repo/docs, `shipments.py`, `users.py`, importer, shipment UI, tracking.

1. Read all spec/status/ADRs, перевірити actual branch/head/schema без secrets.
2. Явно описати remaining Phase 1 gates; звірити код/локальну інсталяцію/hosted
   окремо. Не повторювати bootstrap або seed без необхідності.
3. Виправити dry-run `trip_groups` KeyError на порожньому рядку в SUM range,
   додати synthetic regression; не читати реальні Excel для відтворення.
4. Shipment dirty guard, status action without losing draft, canEditFields
   окремо від canTransition/canViewHistory; existing delivered→closed UI bug.
5. Зберегти стабільні cargo line/reference IDs; nested diff update замість
   delete/recreate. Version conflict/retry тести, including cargo-stop reorder.
6. Last-admin concurrency guard + versioned user edit; two concurrent transactions.
7. Formal delivered/closed status не підміняти непідтвердженою доставкою; до execution
   module позначити наявні ручні демо-стани й затвердити transition gates у ADR.
   Не створювати fake actual events задля проходження перевірки.
8. Tracking advance idempotency; стабільний route snapshot/revision сесії;
   concurrent starts → controlled 409, а не generic database-unavailable.
9. Прибрати 100-record truncation з selectors, додати active/inactive current
   selected value; batching list/detail queries; shared command helper після
   regression tests. Не вимагати великого rewrite заради DRY.
10. Оновити README/status/data-dictionary/AGENTS: current facts окремо від історії.

**Gate:** backend/frontend checks; PostgreSQL migrations fresh+repeat+metadata;
цільові regression/concurrency tests; жодних втрачених existing edits/IDs.
Підсумки попереднього review — не готові виправлення і не passed checks R0.

### R1 — Розділи довідників і site profiles (Phase 1 resources)

**Scope:** reference models/services/routes; additive site profile migrations;
navigation/role-filtered parties; equipment form.

- Company Fleet tabs Trucks/Drivers; Carriers/Brokers; Facilities; Warehouses &
  Cross-docks; legacy views для other roles/cities/profile settings.
- Extend locations typed site/warehouse profiles, ownership/fee mode, party links.
- Основні truck fields cargo dimensions/payload; legacy gross/nominal hidden from
  primary capacity UI, дані лишаються. Same-org composite links.
- Search/sort/pagination/server filters; current record deep links preserved.

**Gate:** same party дві ролі без дублів, same site кілька capabilities, unknown
fields preserved, own/external та paid/free незалежні; legacy routes/records intact.

### R2 — Contacts і structured traits (Phase 1 resources)

**Scope:** contact/feature models + migrations, typed schemas/catalog definitions,
permission serializers, editor sections/search filters.

- Усі catalogs §5/6/8, primary/backup, POC, channel rules, counts.
- Fields з різною семантикою — окремі typed controls, не 60 необмежених booleans.
- Sensitive credentials scoped; audits без value leakage; date/source/notes.
- Add/modify contact без auto-message actions; archive без втрати history.

**Gate:** null/no/yes/count validation, exclusive flags, primary uniqueness,
cross-org and read-only denial, sensitive fields absent from unauthorized responses.

### R3 — Resource statuses і crew assignments (Phase 1 → Phase 4 boundary)

**Scope:** new resources domain service/router; migrations status events, crew
intervals; separate projection; UI assignment dialog/history.

- SOLO/TRUE_TEAM, optional assignment, change/end, future vs current.
- Driver duty vs vehicle movement vs service status; stale/as_of labels.
- Interval conflicts serialized transactionally; commands idempotent/versioned.
- Tractor/trailer coupling — окремий підзріз R3b; driver належить crew power unit,
  cargo capacity береться з coupled trailer. Немає trip/local-task runtime, доки
  відповідний Phase 4/6 milestone не почався.

**Gate:** simultaneous assignment requests cannot double-book; two drivers on
one TRUE_TEAM valid; three invalid; team rest/driving simultaneous valid;
reassignment history and both cards agree; no fabricated shipment events.

### R4 — Synthetic directory pack і карта (Phase 1 acceptance)

**Scope:** standalone explicit seed module + synthetic fixtures/manifest;
map/geocoding storage separation; UI filters for dataset/demo clock.

- Створити §12.1–12.4 targets, contacts/traits/status fixtures після schemas R1–R3.
- Dry-run/apply/verify §13; preservation test for edited existing fixture.
- Map pins persist, source/precision labels, all 16 sites inspectable; no token
  fallback separate from actual map gate; geocoder no-match/permission guards.
- Own/external paid/free, carrier without drivers, unknown dimensions, two phones.

**Gate:** manifest complete, seed repeat no duplicates/overwrite; local UI tasks
performed; coordinates persist; configured map renders; no raw Excel involved.

### R5 — Shipment scenario pack і resource requirements (Phase 2)

**Scope:** shipment requirements/carrier assignment migrations + service/API/UI;
stable cargo identities from R0; scenario factory S01–S12.

- Distance source/manual estimates, resource/carrier proposals, feature comparisons.
- Multi-PU/DEL disjoint quantities, booking versus readiness, site restrictions.
- Source/permissions/missing measures explicit; no operational trips/custody yet.
- Store S09/S10 future workflow descriptions in fixture manifest; reference UI
  shows planned warehouse path clearly, без удаваних receiving buttons.

**Gate:** all 12 scenarios representable, intended blockers match §12.5,
carrier-only assignment allowed as incomplete, no shipment duplication, no stock.

### R6 — Операційне виконання після foundation (master spec Phases 3–7)

Не реалізувати все як частину одного directory PR. Власні sequential gates:

1. Phase 3: завершити importer staging/review/matching; local raw commit лише за
   окремим reviewed selection, public fixtures не потребують historical import.
   Якщо core synthetic demo рухається далі без historical import, явно зафіксувати
   deferred gate й підставу; не називати Phase 3 завершеною.
2. Phase 4: local task/transport legs/resource reservation без подвійного booking;
   actual arrival/pickup commands, independent status histories.
3. Phase 5: receipt/HU/inventory ledger; S09 expected→received; partial/hold.
4. Phase 6: trip/stops/allocations, segment capacity, permissions, assigned crew,
   manual planning first; S03/S09/S10 full route and disjoint cargo conservation.
5. Phase 7: loading/dispatch/delivery/POD, confirmed actuals, exception recovery;
   no automatic delivered from simulated GPS or crew status.

**Gate:** master T09/T14/T15/T26/T27/T33/T37 та golden E2E; склади/cross-docks
стають operational тільки після цих доказів. Finance/optimizer/HOS integrations
не додаються як нібито готові на цьому етапі.

## 15. API/UI контракт реалізації (PROPOSED)

### 15.1 API

Зберегти `/api/v1` і current auth/CSRF/Origin/RBAC. Орієнтовні endpoints:

| API family | Дія / контракт |
|---|---|
| `/references/parties?role=BROKER|CARRIER` | Role filter + pagination/search; той самий party identity |
| `/references/vehicles?ownership=COMPANY` / `/drivers` | Status/features/assignment filters; detail current crew/history |
| `/facilities` / `/warehouses` | Profile view над location identity; create/update transaction includes location |
| `/parties/{id}/contacts`, `/locations/{id}/contacts`, `/drivers/{id}/contacts` | Typed scoped relationships; versioned commands; per-field access |
| `/feature-definitions?scope=vehicle|driver|party|location` | Server-provided labels/types/allowed values; client не визначає rules |
| `/vehicles/{id}/features`, `/drivers/{id}/traits` | Validated aggregate update; enums/exclusivity/counts |
| `/drivers/{id}/credentials` | Restricted endpoint + sanitized capability projection |
| `/resources/crew-assignments` | Draft/plan, activate, reassign, end; version + Idempotency-Key |
| `/vehicles/{id}/status-events`, `/drivers/{id}/status-events` | Explicit effective time/source/reason; corrections linked, history retained |
| `/shipments/{id}/carrier-assignments` | Versioned responsibility history; optional external resource details |
| `/shipments/{id}/resource-check` | Read-only proposed fit with issues; не actual dispatch |

Lists server-paginated, sort allowlist, no unbounded `.all()` for entire history.
DTO types генерувати з OpenAPI або перевіряти contract tests; не дублювати enums
у непов'язаних UI literals. Сервіси володіють transactions, routers — validation/auth.

Conflict/overlap/stale → 409 із structured code і дозволеними details; чужий org
→ 404, unauthorized write → 403, invalid payload → 422. Domain constraint errors
не маскувати всі під 503. Correlation ID без sensitive exception text.
Replay idempotency має повторно перевіряти поточні permissions; response receipts
не повинні повертати sensitive fields користувачу після зниження його прав.

### 15.2 UI

- Dense tables: saved URL filters, search по name/code/contact лише при дозволі;
  columns cargo L×W×H, payload, service/movement, assigned crew, availability.
- Drivers list: status, truck або Unassigned, Solo/Team, operating area, contact
  action при дозволі; work authorization не в загальній таблиці.
- Detail sections: Overview / Capabilities / Contacts / Assignments / History.
  Site detail: Address & Map / Rules / Contacts; Warehouse: Ownership & Fees.
- Shared dirty guard: menu, tab/entity change, browser Back/Forward, reload,
  status/clone commands; conflict reload не стирає draft без явної дії.
- Pickers із searchable paging, current inactive option visible, no first-100 trap.
- Unknown/Unavailable/Unassigned різні тексти, не лише різний колір.
- View-history не блокувати `fieldset disabled` для read-only users, якщо history
  їм дозволена. Add/edit controls окремо від read-only controls.
- Manual status update показує effective time/source. Team popup обирає двох
  drivers і показує conflicts/availability до confirmation.
- Empty/loading/error/retry/stale states; keyboard navigation; 390px viewport.
- Operational fit explanations на мові UI, наприклад: `Liftgate required at
  delivery`, `Driver avoids Laredo, TX`, `Payload unknown`, `Crew member missing`.

## 16. Acceptance matrix

Тести виконувати на синтетичних даних, real PostgreSQL для relational/concurrent
gates. Кожен ID нижче має бути посиланням на test/manual evidence у status після
реалізації. Наявний зелений baseline не означає, що ці нові gates пройдені.

| ID | Перевірка | Очікування |
|---|---|---|
| R-T01 | Read-only vs Dispatcher vs Admin, чужий org UUID | Server-side denial/redaction; не тільки hidden button |
| R-T02 | BROKER+CARRIER party | Дві role views, одна identity, спільні contacts без duplication |
| R-T03 | FACILITY+WAREHOUSE+CROSS_DOCK site | Один location, independent capabilities, без stock |
| R-T04 | COMPANY+PAID і EXTERNAL+FREE warehouse | Обидва допустимі; fee amount unknown stays null |
| R-T05 | Driver без vehicle / vehicle без driver | Зберігаються, видимий Unassigned |
| R-T06 | Два drivers на одній машині | TRUE_TEAM valid; SOLO invalid із двома |
| R-T07 | Team із duplicate driver / 3 drivers / 1 driver при activation | 422/409; draft з missing crew явно incomplete |
| R-T08 | Driver одночасно на двох machines | Один commit, інший conflict; real concurrent PG test |
| R-T09 | Два crew groups на одну машину | Overlap blocked; adjacent intervals allowed |
| R-T10 | Future assignment / actual activation | Future не змінює current/status; activation окрема команда |
| R-T11 | Reassign + retry | One change, old interval retained, обидві картки узгоджені |
| R-T12 | Vehicle in transit; один team driver resting | Valid; другого driver duty не переписано |
| R-T13 | Vehicle maintenance | Нове confirmed use blocked; history/old crew не стерто |
| R-T14 | Null payload/dimensions / nominal length only | Draft allowed; fit UNKNOWN, не inferred capacity |
| R-T15 | V11 tractor + V12 trailer | Cargo measures тільки від trailer; немає сумування двох capacities |
| R-T16 | Straps Yes/No/Unknown + count | Cross-field rules §5; null != 0 |
| R-T17 | Hard/soft, good/bad tracking, exclusive channels | Typed alternatives; invalid combination rejected |
| R-T18 | D01 два phones / deactivate primary | Identity unchanged, backup preserved, explicit new primary |
| R-T19 | Sensitive driver fields | Відсутні у unauthorized detail/list/search/receipts/export/logs |
| R-T20 | POC-only site без designated contact | Completeness issue; corrected після додавання POC |
| R-T21 | D08 to Laredo/El Paso vs Dallas | Area conflict для зазначених міст; не весь TX; transit UNKNOWN |
| R-T22 | Tracking-required broker + simulator | Real-tracking requirement не satisfied; visible simulated source |
| R-T23 | 2 PU→1 DEL / 1 PU→2 DEL | Один shipment, disjoint cargo mapping, totals без подвоєння |
| R-T24 | Shipment notes edit | Existing cargo/ref IDs не змінюються |
| R-T25 | Unsaved shipment → status/navigation/history back | No silent loss; confirmation/save flow |
| R-T26 | Contracted carrier без driver/truck | Incomplete responsibility assignment допустимий, null preserved |
| R-T27 | External resource іншого carrier/org | Link rejected |
| R-T28 | S09/S10 warehouse plan | Не створює receipt/inventory/fees; phase-gated execution |
| R-T29 | Map seeded 16 sites → refresh | Coordinates/source/precision persist, markers inspectable |
| R-T30 | Fake address no geocode result | No fake success; authored point clearly separate |
| R-T31 | Temporary geocode result → save | Block persistence unless permitted storage path; no paid auto-enable |
| R-T32 | 101-й broker/location/vehicle | Picker знаходить і обирає; inactive linked option visible |
| R-T33 | Seed twice + edited fixture | No duplicates, no overwrite, manifest reports divergence |
| R-T34 | Seed dry run / non-demo environment | Zero writes / guarded refusal, no credentials output |
| R-T35 | SUM із порожнім рядком | Dry-run report без KeyError, raw file not modified |
| R-T36 | Two admins demote each other concurrently | ≥1 active admin залишається |
| R-T37 | Tracking advance retry / route edit | One step per key; session route stable/revision explicit |
| R-T38 | Archive resource/contact | Historical links preserved; current commitments handled explicitly |
| R-T39 | Fresh migrations + repeated upgrade + metadata compare | Actual PostgreSQL pass; no startup create_all/reset |
| R-T40 | Main UI desktop + 390px + keyboard | Core forms/filter/assignment/contact/history usable |
| R-T41 | Fixture demo_as_of vs wall clock | Consistent current crew/list dates; sessions still real UTC |
| R-T42 | S12 invalid geometry/unknown weight/not-approved broker | Correct separate issues; save draft allowed |

Required commands per implementation milestone: backend Ruff check/format,
mypy, targeted + regression pytest; frontend lint/typecheck/test/build;
real PostgreSQL migration/integrity gate; browser E2E for new user flows.
Skipped/not run must remain explicitly skipped/not run. Performance comparison
use representative synthetic data + query counts, не вигадані latency promises.

## 17. Додаткові корисні можливості (PROPOSED, після основного scope)

1. Availability until/from та dated maintenance reason; без вигаданого HOS engine.
2. Expiring credential reminders у самому UI; жодних автоматичних повідомлень.
3. Saved views: `Unassigned trucks`, `Drivers resting`, `Liftgate available`,
   `Team ready`, `Needs profile review`, `POC missing`, `Warehouse fees unknown`.
4. Facility opening hours/appointment timezone, parking/overnight access, gate
   instructions; unknown hours не означають 24/7.
5. Site service-time estimates окремо для load/unload, actual dwell later.
6. Equipment count checklist перед виїздом, dated evidence; не auto dispatch.
7. User-visible change history та freshness review dates для subjective tags.
8. Clone reference profile як нова identity без копіювання перевіреності,
   actual statuses, sensitive documents або active assignments.

Ці доповнення не є причиною відкласти R1–R5 або непомітно розширити їхній scope.

## 18. Відкриті рішення та safe defaults

| Питання | Default до уточнення |
|---|---|
| Local radius / long-haul minimum miles | null; displayed preference, threshold comparison UNKNOWN |
| Повний список border areas / radius / transit | Явні El Paso/Laredo + user-editable city list; transit UNKNOWN |
| Чи broker/site tags мають блокувати конкретний action | Hardness тільки явно задана policy; subjective tags warning |
| Точний зміст No extra / Highway only поза demo | Запропоновані §8 labels + notes; no automatic financial/onboarding integration |
| Role access до sensitive driver fields і contacts | Proposed §9 matrix; реалізувати explicit policy, не public defaults |
| Реальні документаційні/regulatory вимоги | Не визначати через demo flags; окремий assessed workflow |
| Existing Mapbox account storage/billing configuration | Authored demo pins; no permanent API mode auto-enable |
| Cross-owner crew assignment exceptions | Не активувати без explicit operational agreement |
| Historical import phase deferred for synthetic workflow | Записати gate decision перед R6, не оголошувати виконаним |

POC-only та No border areas **вже уточнені власницею**, повторно не запитувати
їхнє основне значення. Немає потреби запитувати дозвіл на локальні dependency
downloads повторно. Реальні інтеграції/повідомлення/дані — окремі дозволи.

## 19. Готовий prompt для агента реалізації

```text
Read AGENTS.md, the entire docs/TMS_MASTER_SPEC.md, README.md,
docs/IMPLEMENTATION_STATUS.md, all docs/decisions/, and
docs/RESOURCE_DIRECTORY_DEVELOPMENT_PLAN.md.
Implement the next unfinished R0–R5 slice of the resource-directory plan.
Start by inspecting current code and actual DB revision without printing secrets.
Explicitly review remaining Phase 1 gates. Preserve existing functions, IDs,
records, edits and credentials; no reset, destructive migration, automatic seed,
historical import, deployment or external messaging.
Use additive PostgreSQL/Alembic migrations, same-org composite FKs, server-side
permissions, idempotent commands, optimistic versions and concurrent PG tests.
Drivers and vehicles are independent; derive current assignments from one
history-aware crew model, supporting one solo driver or exactly two true-team
drivers. Keep service, movement, duty and availability statuses independent.
POC only means designated point of contact. No border areas means avoiding
specified near-border cities such as El Paso and Laredo, not banning Texas.
Use cargo-space dimensions and payload for truck fit; retain legacy nominal/gross
fields without using them as capacity. Unknown remains null.
Implement all requested structured features, counts, contacts and scoped traits
for the current slice. Do not fake future custody/trip/execution functionality.
Only explicit, deterministic synthetic seed after relevant schema/API/UI gates;
use resource-demo-v1 manifest, dry run first, preserve edited fixtures on rerun.
Map demo points are authored approximate locations, not verified addresses.
Do not store temporary geocoding results or auto-enable paid provider modes.
Run appropriate backend/frontend checks, real PG gate and targeted browser flows.
Update implementation status with commands, actual results, limits and next slice.
Report what is implemented separately from what remains only planned.
```
