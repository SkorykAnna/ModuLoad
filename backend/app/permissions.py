"""Server-side role permissions and facility scope (ADR 0008)."""

from typing import Literal
from uuid import UUID

Role = Literal["ADMIN", "DISPATCHER", "READ_ONLY"]
ROLES: tuple[Role, ...] = ("ADMIN", "DISPATCHER", "READ_ONLY")
REFERENCE_KINDS = frozenset({"parties", "locations", "equipment-profiles", "drivers", "vehicles"})
# Equipment profiles are fleet catalog definitions; only administrators maintain them.
WRITE_ACCESS: dict[str, frozenset[str]] = {
    "ADMIN": REFERENCE_KINDS | {"shipments"},
    "DISPATCHER": frozenset({"parties", "locations", "drivers", "vehicles", "shipments"}),
    "READ_ONLY": frozenset(),
}


def can_write(roles: tuple[str, ...] | list[str], kind: str) -> bool:
    return any(kind in WRITE_ACCESS.get(role, frozenset()) for role in roles)


def is_admin(roles: tuple[str, ...] | list[str]) -> bool:
    return "ADMIN" in roles


def facility_allowed(
    all_facilities: bool, facility_ids: tuple[UUID, ...], location_id: UUID
) -> bool:
    """Facility-bound records (warehouse, Phase 5) must pass this check server-side."""
    return all_facilities or location_id in facility_ids
