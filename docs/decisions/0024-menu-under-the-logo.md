# ADR 0024 — Main menu under the logo, optionally pinned as a bar

Date: 2026-12-18. Status: accepted prototype implementation decision.

## Context

A dark navigation column down the left side is what most TMS products look like, and it took
width from every screen even when nobody was switching pages. Some people still want the menu
always in view.

## Decision

- No side column. The ModuLoad logo at the left of the header is the menu button: it opens a
  panel under it with three groups — Operations, Directories (with All records), and
  Administration or My requests — each page with a one-line description. The open page is
  marked with the logo's amber module. An amber dot on the logo means approvals are waiting.
- **Pin as a bar under the header** turns the menu into one slim row: operations and admin
  pages as tabs, directories and all records behind a Directories button, and an unpin button
  at the end. The choice is remembered per browser (`moduload.menuPinned`); hidden is the
  default.
- On phones the panel spans the screen width, holds the theme switch, and cannot be pinned.
- Escape or a click outside closes the panel and the Directories list.

## Consequences

Changing pages takes two clicks when the menu is not pinned. Tests open the menu first.
