# ADR 0003 — Source profiles та локальний аудит

Дата: 2026-12-15. Статус: **OBSERVED structure; PROPOSED mappings**.

Master spec §2 містить попередній аудит. Поточний аудит перевіряє локальні
workbooks окремо: names, dimensions, nonempty rows, formula/style/merge counts
та ознаки неоднозначних значень без експорту самих клітинок.
Це discovery, не importer, classifier, matcher або seed.

`IMPORTANT DISPATCH INFO` виключається за назвою до читання worksheet XML;
значення shared strings читаються лише для використаних клітинок дозволених
листів. Формули не виконуються, hyperlinks/external links не відкриваються.
Метадані й fingerprints лишаються у ignored `data/staging/`.

Майбутні profiles: local_now, local_2024_archive, local_2023_shifted,
local_2022_legacy, local_2020_legacy, chicago_2023_24_wide,
chicago_feb2023_compact. Жоден поки не схвалений для імпорту.
O03–O05: slash quantities, color codes, rates/weights scope, expense signs
та trip summary membership залишаються OPEN. Не визначати статус із кольору.
Перший import preview — вибрані Jan/Feb 2024 після Phase 2, не всі листи.

Public fixtures генеруються з нуля. Summary/formula rows не є shipments;
historical status hints не створюють actual timestamps чи активний stock.
