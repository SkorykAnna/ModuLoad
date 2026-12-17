"""Server-side role permissions and facility scope (ADR 0008, roles widened in ADR 0022).

OWNER runs the company account: the only role that creates users and gives roles. ADMIN does all
operational work, approves change requests, resets passwords and deactivates accounts.
DISPATCHER books and runs freight; changes to driver and truck records, crews and warehouse
sites go to an admin for approval (``app/approvals.py``). ACCOUNTING reads freight, money and
paperwork. HR keeps drivers and the fleet; SAFETY keeps trucks and compliance. WAREHOUSE works
its own warehouses. READ_ONLY browses.
"""

from typing import Literal
from uuid import UUID

Role = Literal[
    "OWNER", "ADMIN", "DISPATCHER", "ACCOUNTING", "HR", "SAFETY", "WAREHOUSE", "READ_ONLY"
]
ROLES: tuple[Role, ...] = (
    "OWNER", "ADMIN", "DISPATCHER", "ACCOUNTING", "HR", "SAFETY", "WAREHOUSE", "READ_ONLY"
)  # fmt: skip
ADMINS = frozenset({"OWNER", "ADMIN"})
REFERENCE_KINDS = frozenset({"parties", "locations", "equipment-profiles", "drivers", "vehicles"})

# What each role may change. Equipment profiles are fleet catalog definitions; admins keep them.
# "warehouse" is receiving, stock and reservations at the user's facilities.
WRITE_ACCESS: dict[str, frozenset[str]] = {
    "OWNER": REFERENCE_KINDS | {"shipments", "warehouse"},
    "ADMIN": REFERENCE_KINDS | {"shipments", "warehouse"},
    "DISPATCHER": frozenset(
        {"parties", "locations", "drivers", "vehicles", "shipments", "warehouse"}
    ),
    "ACCOUNTING": frozenset(),
    "HR": frozenset({"drivers", "vehicles"}),
    "SAFETY": frozenset({"drivers", "vehicles"}),
    "WAREHOUSE": frozenset({"warehouse"}),
    "READ_ONLY": frozenset(),
}

# What each role may see beyond the shared directories. HR and SAFETY see no freight.
READ_ACCESS: dict[str, frozenset[str]] = {
    "OWNER": frozenset({"shipments", "warehouse", "money"}),
    "ADMIN": frozenset({"shipments", "warehouse", "money"}),
    "DISPATCHER": frozenset({"shipments", "warehouse", "money"}),
    "ACCOUNTING": frozenset({"shipments", "warehouse", "money", "documents"}),
    "HR": frozenset(),
    "SAFETY": frozenset(),
    "WAREHOUSE": frozenset({"shipments", "warehouse"}),
    "READ_ONLY": frozenset({"shipments", "warehouse", "money"}),
}

# Changes these roles may only request; an OWNER or ADMIN approves them (ADR 0022).
REQUEST_ONLY: dict[str, frozenset[str]] = {
    "DISPATCHER": frozenset({"drivers", "vehicles", "crews", "warehouse-sites"}),
}
DIRECT_FLEET = frozenset({"OWNER", "ADMIN", "HR", "SAFETY"})


def can_write(roles: tuple[str, ...] | list[str], kind: str) -> bool:
    return any(kind in WRITE_ACCESS.get(role, frozenset()) for role in roles)


def can_read(roles: tuple[str, ...] | list[str], area: str) -> bool:
    return any(area in READ_ACCESS.get(role, frozenset()) for role in roles)


def is_admin(roles: tuple[str, ...] | list[str]) -> bool:
    return bool(ADMINS & set(roles))


def is_owner(roles: tuple[str, ...] | list[str]) -> bool:
    return "OWNER" in roles


def needs_approval(roles: tuple[str, ...] | list[str], area: str) -> bool:
    """True when the user may ask for this change but not make it directly."""
    if area == "warehouse-sites":
        direct = bool(ADMINS & set(roles))
    else:
        direct = bool(DIRECT_FLEET & set(roles))
    requested = any(area in REQUEST_ONLY.get(role, frozenset()) for role in roles)
    return requested and not direct


def can_open_documents(roles: tuple[str, ...] | list[str]) -> bool:
    return can_write(roles, "shipments") or can_read(roles, "documents")


STORAGE_SITES = ("WAREHOUSE", "CROSS_DOCK")


def is_storage(profile: object) -> bool:
    """Warehouses and cross-docks: dispatchers ask before changing them (ADR 0022)."""
    capabilities = getattr(profile, "capabilities", None) or []
    return bool(set(capabilities) & set(STORAGE_SITES))


def facility_allowed(
    all_facilities: bool, facility_ids: tuple[UUID, ...], location_id: UUID
) -> bool:
    """Facility-bound records (warehouse, Phase 5) must pass this check server-side."""
    return all_facilities or location_id in facility_ids
