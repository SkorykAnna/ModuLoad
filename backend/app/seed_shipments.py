"""Synthetic demo shipments (DEMO_SYNTHETIC). Idempotent; never overwrites edits."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy.orm import Session

from app.db.shipment_models import (
    Appointment,
    CargoLine,
    Shipment,
    ShipmentReference,
    ShipmentStop,
)
from app.shipments import normalize_reference, to_utc


def demo_id(label: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"cubature:synthetic:{label}")


def seed_shipments(session: Session, organization_id: UUID, actor_id: UUID) -> None:
    location = demo_id
    plans: list[dict[str, Any]] = [
        {
            "label": "shipment:multi-pickup",
            "ref": "CB-DEMO-1",
            "status": "BOOKED",
            "service": "DIRECT_PARTIAL",
            "party": demo_id("party:0"),
            "refs": [("BROKER_LOAD", "AF-10021", demo_id("party:0")), ("PO", "PO 5531", None)],
            "stops": [
                (
                    "PICKUP",
                    location("facility:chicago"),
                    "WINDOW",
                    "2027-01-12T08:00",
                    "2027-01-12T12:00",
                    "America/Chicago",
                ),
                (
                    "PICKUP",
                    location("facility:lombard"),
                    "EXACT",
                    "2027-01-12T14:00",
                    None,
                    "America/Chicago",
                ),
                (
                    "DELIVERY",
                    location("facility:detroit"),
                    "BY",
                    None,
                    "2027-01-13T10:00",
                    "America/Detroit",
                ),
            ],
            "cargo": [(0, 2, "Packaged food", "4", "4", "4"), (1, 2, "Paper goods", "6", "6", "3")],
        },
        {
            "label": "shipment:consolidation",
            "ref": "CB-DEMO-2",
            "status": "DRAFT",
            "service": "WAREHOUSE_CONSOLIDATION",
            "party": demo_id("party:1"),
            "refs": [("CUSTOMER", "BM-7781", demo_id("party:1"))],
            "stops": [
                (
                    "PICKUP",
                    location("location:3"),
                    "FCFS",
                    "2027-01-14T07:00",
                    "2027-01-14T15:00",
                    "America/New_York",
                ),
                ("DELIVERY", location("location:4"), "UNKNOWN", None, None, None),
            ],
            "cargo": [(0, 1, "Retail fixtures", "3", "3", None)],
        },
    ]
    for plan in plans:
        shipment_id = demo_id(str(plan["label"]))
        if session.get(Shipment, shipment_id) is not None:
            continue
        session.add(
            Shipment(
                id=shipment_id,
                organization_id=organization_id,
                internal_ref=plan["ref"],
                status=plan["status"],
                service_type=plan["service"],
                booking_party_id=plan["party"],
                origin="DEMO_SYNTHETIC",
                notes="Synthetic demo shipment; no real customer or freight.",
                created_by=actor_id,
            )
        )
        session.flush()
        for ref_type, raw, issuer in plan["refs"]:
            session.add(
                ShipmentReference(
                    organization_id=organization_id,
                    shipment_id=shipment_id,
                    ref_type=ref_type,
                    issuer_party_id=issuer,
                    raw_value=raw,
                    normalized_value=normalize_reference(raw),
                )
            )
        stop_ids = []
        for sequence, (kind, location_id, appt, start, end, zone) in enumerate(
            plan["stops"],
            start=1,
        ):
            stop = ShipmentStop(
                id=demo_id(f"{plan['label']}:stop:{sequence}"),
                organization_id=organization_id,
                shipment_id=shipment_id,
                sequence=sequence,
                stop_type=kind,
                location_id=location_id,
                service_duration_min=60,
            )
            session.add(stop)
            session.flush()
            stop_ids.append(stop.id)
            local_start = datetime.fromisoformat(start) if start else None
            local_end = datetime.fromisoformat(end) if end else None
            session.add(
                Appointment(
                    stop_id=stop.id,
                    revision=1,
                    kind=appt,
                    local_start=local_start,
                    local_end=local_end,
                    timezone=zone,
                    utc_start=to_utc(local_start, zone),
                    utc_end=to_utc(local_end, zone),
                    created_by=actor_id,
                )
            )
        for pickup, delivery, commodity, quantity, pallets, spots in plan["cargo"]:
            session.add(
                CargoLine(
                    organization_id=organization_id,
                    shipment_id=shipment_id,
                    pickup_stop_id=stop_ids[pickup],
                    delivery_stop_id=stop_ids[delivery],
                    commodity=commodity,
                    quantity=Decimal(quantity),
                    quantity_unit="PALLET",
                    pallets=Decimal(pallets),
                    floor_spots=Decimal(spots) if spots else None,
                    stackable=None,
                )
            )
        session.flush()
