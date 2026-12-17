"""FROZEN catalog for migration 0013 — do not edit; change app/catalog.py.

Migrations copy this list into `feature_definitions`; the API serves labels and
allowed values from the database, so the browser never invents its own rules.
"""

from typing import Any

PPE_ITEMS = ["VEST", "SAFETY_SHOES", "HARD_HAT", "GLOVES", "SAFETY_GLASSES"]
EXPERIENCE_ITEMS = ["LIFTGATE", "PALLET_JACK", "REEFER", "TEAM_DRIVING", "AIRPORT_DELIVERY"]


def _d(
    code: str, scope: str, label: str, value_type: str, order: int, **extra: Any
) -> dict[str, Any]:
    return {
        "code": code,
        "scope": scope,
        "label": label,
        "value_type": value_type,
        "sort_order": order,
        "allowed_values": extra.get("allowed_values"),
        "number_label": extra.get("number_label"),
        "supports_strength": extra.get("supports_strength", False),
        "requires_note": extra.get("requires_note", False),
        "help_text": extra.get("help_text"),
        "active": True,
    }


FEATURES: list[dict[str, Any]] = [
    # Vehicles: equipment on board (plan §5.2). Missing row = not recorded, not "No".
    _d("PALLET_JACK", "VEHICLE", "Pallet jack", "PRESENCE_COUNT", 10),
    _d("LIFTGATE", "VEHICLE", "Liftgate", "PRESENCE", 20, number_label="Capacity (lb)"),
    _d("RAMPS", "VEHICLE", "Ramps", "PRESENCE_COUNT", 30, number_label="Capacity (lb)"),
    _d(
        "TRUE_DOCK_HIGH",
        "VEHICLE",
        "True dock high",
        "PRESENCE",
        40,
        number_label="Deck height (in)",
        help_text="Not derived from the vehicle category.",
    ),
    _d("STRAPS", "VEHICLE", "Straps", "PRESENCE_COUNT", 50),
    _d("BLANKETS", "VEHICLE", "Blankets", "PRESENCE_COUNT", 60),
    _d(
        "ELD",
        "VEHICLE",
        "ELD equipped",
        "PRESENCE",
        70,
        help_text="Equipment on board; says nothing about whether ELD rules apply.",
    ),
    _d(
        "BODY_SIDES",
        "VEHICLE",
        "Body sides",
        "CHOICE",
        80,
        allowed_values=["HARD", "SOFT", "OTHER", "UNKNOWN"],
    ),
    _d(
        "SIDE_DOOR",
        "VEHICLE",
        "Side door",
        "PRESENCE",
        90,
        help_text="Opening size can go in the note.",
    ),
    _d(
        "REEFER",
        "VEHICLE",
        "Reefer",
        "PRESENCE",
        100,
        help_text="Temperature range in the note; not proof of cold-chain execution.",
    ),
    _d(
        "BULKHEAD",
        "VEHICLE",
        "Bulkhead",
        "PRESENCE",
        110,
        help_text="Removable / movable in the note.",
    ),
    # Drivers: skills and preferences (plan §6.1). Credentials live in their own table.
    _d("PPE", "DRIVER", "PPE available", "PRESENCE_ITEMS", 10, allowed_values=PPE_ITEMS),
    _d(
        "ENGLISH",
        "DRIVER",
        "English communication",
        "CHOICE",
        20,
        allowed_values=["NONE", "LIMITED", "WORKING", "UNKNOWN"],
        help_text="Self-reported or reviewed; never a compliance score.",
    ),
    _d(
        "TRACKING_RELIABILITY",
        "DRIVER",
        "Tracking reliability",
        "CHOICE",
        30,
        allowed_values=["GOOD", "NEEDS_ATTENTION", "UNKNOWN"],
    ),
    _d(
        "STRONG_SOLO",
        "DRIVER",
        "Strong solo experience",
        "PRESENCE",
        40,
        help_text="Reviewed operating skill; does not extend legal driving hours.",
    ),
    _d("TEAM_CAPABLE", "DRIVER", "Team capable", "PRESENCE", 50),
    _d(
        "OPERATING_SCOPE",
        "DRIVER",
        "Local / long haul",
        "CHOICE",
        60,
        allowed_values=["LOCAL", "LONG_HAUL", "ANY"],
        supports_strength=True,
        number_label="Radius / minimum trip (mi)",
        help_text="One value, so Local only and Long haul only cannot both be on.",
    ),
    _d(
        "EQUIPMENT_EXPERIENCE",
        "DRIVER",
        "Equipment experience",
        "PRESENCE_ITEMS",
        70,
        allowed_values=EXPERIENCE_ITEMS,
    ),
    # Brokers / carriers: dated internal review tags (plan §8.1). Approval, DO_NOT_USE and
    # allowed channels (Email only / Calls only / Telegram-WhatsApp only) are on the profile.
    _d("GOOD_RATES", "PARTY", "Good rates", "TAG", 10),
    _d("GOOD_BROKER", "PARTY", "Good broker", "TAG", 20),
    _d("NO_REPLIES", "PARTY", "Often unresponsive", "TAG", 30, requires_note=True),
    _d("CAUTION", "PARTY", "Be careful", "TAG", 40, requires_note=True),
    _d(
        "SUSPECTED_SCAM",
        "PARTY",
        "Suspected scam",
        "TAG",
        50,
        requires_note=True,
        help_text="Unverified internal assessment with reason and date.",
    ),
    _d("NO_EXTRA_PAY", "PARTY", "No extra pay", "TAG", 60),
    _d(
        "DOUBLE_BROKERING_CONCERN",
        "PARTY",
        "Double-brokering concern",
        "TAG",
        70,
        requires_note=True,
    ),
    _d(
        "TRACKING_REQUIRED",
        "PARTY",
        "Tracking required",
        "TAG",
        80,
        help_text="Simulated tracking does not satisfy it.",
    ),
    _d(
        "HIGHWAY_ONLY",
        "PARTY",
        "Highway onboarding only",
        "TAG",
        90,
        help_text="Onboarding channel, not a road type; no integration.",
    ),
    _d("DAT", "PARTY", "DAT", "TAG", 100, help_text="Platform tag; no API or login."),
    _d("SELECTUS", "PARTY", "Selectus", "TAG", 110, help_text="Platform tag; no API or login."),
    # Sites (plan §8.4): service concerns. Site rules are typed columns of the site profile.
    _d("LOSS_CONCERN", "LOCATION", "Loss concern", "TAG", 10, requires_note=True),
    _d("DAMAGE_CONCERN", "LOCATION", "Damage concern", "TAG", 20, requires_note=True),
]
