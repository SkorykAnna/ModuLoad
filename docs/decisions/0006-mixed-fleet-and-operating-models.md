# ADR 0006 — Mixed fleet, carriers і незалежні операційні сценарії

Дата: 2026-12-15. Scope вимог **CONFIRMED** власницею; schema/UI нижче —
**PROPOSED engineering implementation** для наступного зрізу Phase 1.

Підтверджено 52-ft trailers, straight trucks номінальних 22–26 ft із довільною
внутрішньою довжиною 200–322 in, small straights, Sprinters/cargo vans. Це не
обмеження всього fleet діапазоном 200–322. Підтверджено direct partial,
warehouse consolidation та ordinary multi-stop load; складування не обов'язкове.
Витрати warehouse handling/consolidation/storage відокремлені від linehaul.
Формули/тарифи не визначені й не вигадуються.

Phase 1 реалізує ресурси: багато carriers у parties з роллю CARRIER; drivers
і vehicles з COMPANY/CONTRACTED ownership, nullable carrier relation у draft,
обов'язковим carrier для CONTRACTED. Driver не містить розмірів; vehicle має
власні unit measures та optional profile template. Relations scoped до organization
у service і composite PostgreSQL FKs. Нові relations вимагають active CARRIER
або active equipment profile. Існуючі links не видаляються при деактивації.

Профіль — reusable довідник, vehicle — конкретний unit. Зміна профілю не переписує
unit measures. Capacity confidence UNVERIFIED/CATALOG/UNIT_CONFIRMED, source note
та reviewed date явні; web catalog не позначається unit confirmed. Один review
status для набору measures — обмеження цього зрізу; planning потребуватиме
per-field evidence/snapshot. Registry не доводить availability або дозволений dispatch.

Прототип не виводить HOS/CDL/ELD applicability з category/довжини/payload.
Регуляції, clocks і ETA engine — наступні planning milestones після domain gates.
Maps requirement внесено у spec; live map/routing integrations не підключаються.
Довідкові джерела: `docs/US_EQUIPMENT_AND_REGULATIONS.md`.

Цей milestone не додає удаваних shipment/custody/finance/ETA модулів. Поточна
поведінка й фактичні результати тестів фіксуються в implementation status.
