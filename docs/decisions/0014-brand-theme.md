# ADR 0014 — Фірмовий стиль ModuLoad: Light / Dark / System

Статус: ACCEPTED, 2026-12-16 (палітра й правила — від власниці).

## Рішення

1. Токени CSS (`--ml-*`) у `frontend/src/app/styles.css`, дві теми через
   `html[data-theme]`. Light: 70% білий/Cloud Gray `#F2F5F7`, 20% Midnight Navy
   `#142C3D` (навігація, текст), 8% Route Teal `#007D78` (кнопки, активне, маршрути),
   2% Cargo Amber `#E4A33B` (попередження). Dark: Deep Midnight `#0D1B26`, Navy
   `#142C3D` панелі, Bright Route Teal `#36BFB3`, Cloud White `#F2F5F7` текст;
   функціональні `#A8BEC9`, `#345064`, `#F27D7D`, `#67C99D`, `#78B8EF`.
2. Бурштин не використовується для дрібного тексту на білому: текст попереджень у
   світлій темі — `#8A5A0F`. Кнопки dark: темний текст на `#36BFB3`.
3. Шрифт Inter (Bunny Fonts — GDPR-friendly дзеркало Google Fonts), fallback Segoe
   UI/system-ui; табличні цифри (`tabular-nums`).
4. Вибір теми — у профілі користувача (`users.ui_theme` LIGHT/DARK/SYSTEM, міграція
   0009, `PUT /api/v1/auth/preferences`, будь-яка роль, лише своє). Кеш у localStorage
   лише для відсутності «спалаху» до входу. System стежить за `prefers-color-scheme`.
5. Логотип відтворено вектором (`docs/brand/`, `frontend/public/favicon.svg`,
   компонент `Brand`). Карта: Mapbox light-v11 / dark-v11, маршрут — фірмовий teal.
