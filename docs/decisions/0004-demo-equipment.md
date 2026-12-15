# ADR 0004 — Номінальний 52 ft і невідомі capacities

Дата: 2026-12-15. Статус: **CONFIRMED nominal target; OPEN O01/O02/O07**.

Власниця назвала 52 ft; не підміняти на 53 ft. Майбутній `DEMO_52FT` матиме
nominal_length_in=624. Usable dimensions, payload та floor spots — окремі поля.
26 spots / 40,000 lb / 620×100 in зі специфікації — лише синтетичні тестові
значення, не реальні характеристики або legal limits.

На цьому етапі equipment seed і capacity engine ще не створені. В подальшому
не виводити spots з nominal length, pallets зі spots, stacking з ratio або
consolidation permission з FTL. Невідомі required measures блокуватимуть
publish/dispatch; збереження неповного draft залишається можливим.

Оновлення зрізу Phase 1 (ADR 0005): явний synthetic seed тепер створює
`DEMO_52FT` з nominal_length_in=624; usable dimensions, payload і floor spots
залишені null. Capacity engine та publish/dispatch не реалізовані.
