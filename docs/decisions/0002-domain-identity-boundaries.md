# ADR 0002 — Межі сутностей та identity

Дата: 2026-12-15. Статус: **CONFIRMED invariants (§0.2); PROPOSED schema (§6)**.

Commercial shipment має references, parties та commercial terms. Його stops
описують зобов'язання. Cargo line/HU описують фізичний вантаж; transportation leg
описує рух. Local task може існувати без shipment (maintenance), а warehouse
receipt фіксує actual приймання. Inventory — проєкція movement ledger.
Outbound trip має власні stops і allocations конкретних HU/кількостей.
Trip, trailer та shipment не взаємозамінні. Direct delivery не створює receipt.

UUID — внутрішня технічна identity. Source reference зберігається рядком разом
з raw value, issuer/account scope і provenance; six-digit token не є доказом
глобальної унікальності. O06 залишається OPEN. Немає автоматичного merge.
Повторні PU rows не означають окремий shipment або дозвіл сумувати rate/weight.

Перший baseline створює тільки organizations; operational schema не заморожена.
Майбутні зв'язки перевірятимуть organization scope через composite constraints
та server-side authorization. Unknown measures/permissions залишаються null/
UNKNOWN; expected/received/loaded/delivered мають незалежні події.

Це архітектурний контракт, не доказ реалізації shipment чи custody workflow.
