# Політика навчальних даних

- Оригінали `data/raw/` лише читати. Не перейменовувати і не переписувати.
- Raw Excel, staging reports, fingerprints, exports, uploads, DB dumps,
  локальні credentials та журнали не потрапляють у Git.
- Не читати клітинки `IMPORTANT DISPATCH INFO`, не використовувати контакти,
  operational restrictions або credentials звідти навіть у demo.
- Не надсилати workbooks чи derived values зовнішнім API або telemetry.
- Для публічних fixtures: вигадані identifiers/parties, `example.test`,
  жодних реальних адрес, людей, телефонів. Явний `app.seed_demo_clean` додає лише
  synthetic reference data з `origin=DEMO_SYNTHETIC`; не читає Excel та не створює
  shipments, custody events, inventory або trips. Повторний seed не переписує edits.
- Source-derived history відокремлена від `DEMO_SYNTHETIC` events. Історичний
  `Delivered` не є підставою створити timestamp, POD або stock movement.
- Немає reset/import/dispatch команд у foundation. Додавати лише у відповідній
  фазі з review, idempotency, перевіркою demo environment та тестами.
