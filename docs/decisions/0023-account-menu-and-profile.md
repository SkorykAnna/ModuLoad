# ADR 0023 — Account menu, user profile and a compact top bar

Date: 2026-12-18. Status: accepted prototype implementation decision.

## Context

The top bar carried a long clock (seconds, date, full zone name), a three-word theme switch and
separate Password and Sign out buttons. Users had no name or email, so the bar could only show
a username.

## Decision

- `users` gains optional `full_name` (≤ 100) and `email` (≤ 254, checked format) in migration
  `0021_user_profile`. Both are additive and nullable. Nothing is ever emailed: the address is
  for reference only.
- Everyone edits their own name and email (`PUT /api/v1/auth/profile`, CSRF checked). Admins
  edit other users' (`PUT /api/v1/admin/users/{id}/profile`, audited as `UPDATE_PROFILE`) with
  the same limit as passwords: the owner and admins only by the owner. The owner can fill them
  in when creating a user.
- The top bar: organization and DEMO on the left, then the theme as three icon buttons (light,
  dark, same as this device). On the right a short clock (`5:13 AM EST`, date in its tooltip)
  that opens the zone list, and an avatar with initials that opens the account menu: name,
  username, email, roles and organization, **Profile and password**, **Sign out**.
- On phones the theme moves into the side menu; the clock and the avatar stay in the bar.

## Consequences

Sign out is one click further away. Usernames, roles and facility access still come only from
the owner.
