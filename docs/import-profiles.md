# Огляд джерел та майбутніх profiles

## Фактичний локальний огляд, 2026-12-15

Оригінали відкриті read-only як OOXML, external links/hyperlinks не відкривались,
формули не виконувались. SHA-256 до/після однакові; значення hashes та детальний
sheet inventory зберігаються лише в ignored `data/staging/workbook-audit.json`.

| Книга | Листів | Виключено | Порожніх дозволених листів | Формульних клітинок у дозволених листах |
|---|---:|---:|---:|---:|
| Local Schedule | 51 | 0 | 0 | 78 |
| Chicago Planning | 18 | 1 | 3 | 2 286 |

`IMPORTANT DISPATCH INFO` виключено до відкриття worksheet XML. Вміст цього
листа не перевірявся. Shared strings є спільним XML pool; аудит утримує лише
значення, на які посилаються дозволені листи, і не виводить їх у звіт.
Більшість листів не містять OOXML `dimension`: це не означає порожній лист.
Рядки рахуються за клітинками, не за metadata dimension.

Structural nonempty rows: Local 37 425; Chicago 10 581 без виключеного листа.
Це включає formula cells та посилання на shared strings. Value-only counts
рахуються окремо у звіті (whitespace-only значення не рахуються); порівнювати
лише однакові визначення та sheet coverage.
Після виключення whitespace-only значень: **Local 37 420**, що збігається з §2;
**Chicago 10 572** для дозволених листів. Значення 10 618 зі spec охоплює інший
scope; sensitive sheet не відкривався задля звірки загального числа.
Ці числа **не є кількістю shipments/trips**. Початкові числа §2 master spec
залишено незмінними; розбіжності не є дозволом перетворювати рядки на сутності.

## Репрезентативні перевірки

Перевірено без публікації значень клітинок:

- Local `Now!30:31`: спільний nonempty internal ref, різні origins, повторена
  rate та weight. Це не встановлює scope чи підтверджену identity.
- Local `Now!70:71`: різні weights. Не застосовувати blanket deduplication.
- Chicago `NOW!14:15`: різні pickup cities, rate тільки в одному рядку.
- Chicago `February 2024!L5`: SUM двох попередніх rate cells. Summary не load.
- У сучасних і архівних листах є PU hints, slash notations, spots/length hints,
  styles та status-like strings. Наявність патерну не визначає бізнес-семантику.

## Мапування — PROPOSED, жоден profile не схвалений

| Profile candidate | Вкладки для першого review | Відмінність / невизначеність |
|---|---|---|
| local_now | Now | C rate candidate, B internal ref candidate; shipment/task змішані |
| local_2024_archive | 01.24, 02.24 | C може бути assignee; дати/час та quantity scope неоднозначні |
| local_2023_shifted | 6.23 | equipment/FTL/weight у зміщених колонках |
| local_2022_legacy | 01.22 | internal ref та location columns інші |
| local_2020_legacy | Copy of 01.20 | окрема схема дат/ваги/кількості |
| chicago_2023_24_wide | NOW, January/February 2024 | pallets ≠ spots; original/revised appointment окремо |
| chicago_feb2023_compact | February 2023 | компактна схема, інші amount/weight/location columns |

Schema mappings взято як candidates зі §2, не підтверджено для кожного листа.
Повторний аудит: `python scripts/audit_workbooks.py` з project root.
Script є discovery utility, не Phase 3 importer: немає staging raw cells,
normalization, joins, entity creation, dry-run UI чи commit.
