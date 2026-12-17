# ADR 0014 — ModuLoad brand: Light / Dark / System

Status: ACCEPTED, 2026-12-16 (palette and rules from the owner).

## Decision

1. CSS tokens (`--ml-*`) in `frontend/src/app/styles.css`, two themes through
   `html[data-theme]`. Light: 70 % white / Cloud Gray `#F2F5F7`, 20 % Midnight Navy
   `#142C3D` (navigation, text), 8 % Route Teal `#007D78` (buttons, active state, routes),
   2 % Cargo Amber `#E4A33B` (warnings). Dark: Deep Midnight `#0D1B26`, Navy `#142C3D`
   panels, Bright Route Teal `#36BFB3`, Cloud White `#F2F5F7` text; functional colours
   `#A8BEC9`, `#345064`, `#F27D7D`, `#67C99D`, `#78B8EF`.
2. Amber is not used for small text on white: warning text in the light theme is `#8A5A0F`.
   Dark buttons use dark text on `#36BFB3`.
3. Font Inter (Bunny Fonts, a GDPR-friendly Google Fonts mirror), fallback Segoe UI /
   system-ui; tabular figures (`tabular-nums`).
4. The theme is a user preference (`users.ui_theme` LIGHT / DARK / SYSTEM,
   `PUT /api/v1/auth/preferences`, any role, own account only). A localStorage cache only
   prevents a flash before sign-in. System follows `prefers-color-scheme`.
5. The logo is redrawn as vectors (`docs/brand/`, `frontend/public/favicon.svg`, the `Brand`
   component). Map: Mapbox light-v11 / dark-v11, routes in the brand teal.
