"""Road route preview for a shipment (ADR 0011). Computes on request; stores nothing."""

from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.auth import CurrentUser, Writer
from app.config import Settings
from app.db.reference_models import Location, Vehicle
from app.db.session import Database
from app.db.shipment_models import ShipmentStop
from app.errors import ApiError
from app.geocoding import is_mappable
from app.permissions import can_write
from app.road_routing import (
    HAZMAT_CLASSES,
    VEHICLE_CLASSES,
    RoutingUnavailable,
    call_here,
    compliance,
    here_params,
    summarize,
)
from app.tracking import shipment_for

router = APIRouter(prefix="/api/v1/shipments/{shipment_id}/road-route", tags=["Routing"])

Cargo = Literal["ALCOHOL", "CANNABIS_MEDICAL", "CANNABIS_ADULT_USE", "HEMP"]


class RouteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vehicle_class: Literal["CARGO_VAN", "SPRINTER", "SMALL_STRAIGHT", "STRAIGHT_TRUCK", "TRACTOR"]
    vehicle_id: UUID | None = None
    gross_weight_lb: int | None = Field(default=None, ge=1_000, le=200_000)
    modes: list[Literal["short", "fast"]] = Field(default=["short", "fast"], min_length=1)
    hazmat_class: str | None = None
    cargo: list[Cargo] = Field(default=[], max_length=4)


@router.get("/options")
def options(shipment_id: UUID, principal: CurrentUser) -> dict[str, Any]:
    return {
        "vehicle_classes": [
            {
                "code": v.code,
                "label": v.label,
                "height_in": v.height_in,
                "width_in": v.width_in,
                "length_in": v.length_in,
                "gross_weight_lb": v.gross_weight_lb,
                "axles": v.axles,
            }
            for v in VEHICLE_CLASSES.values()
        ],
        "hazmat_classes": list(HAZMAT_CLASSES),
    }


@router.post("")
def road_route(
    shipment_id: UUID, payload: RouteInput, principal: Writer, session: Database, request: Request
) -> dict[str, Any]:
    if not can_write(principal.roles, "shipments"):
        raise ApiError(403, "ROLE_FORBIDDEN", "Your role cannot calculate routes.")
    if payload.hazmat_class is not None and payload.hazmat_class not in HAZMAT_CLASSES:
        raise ApiError(422, "HAZMAT_CLASS_UNKNOWN", "Use a US DOT hazard class such as 3 or 2.1.")
    settings: Settings = request.app.state.settings
    if settings.here_api_key is None:
        raise ApiError(
            503, "ROUTING_NOT_CONFIGURED", "Road routing needs TMS_HERE_API_KEY on the server."
        )
    shipment = shipment_for(session, principal, shipment_id)
    rows = session.execute(
        select(ShipmentStop, Location)
        .outerjoin(Location, Location.id == ShipmentStop.location_id)
        .where(ShipmentStop.shipment_id == shipment.id)
        .order_by(ShipmentStop.sequence)
    ).all()
    points = [
        (float(loc.latitude), float(loc.longitude))
        for _, loc in rows
        if loc is not None
        and is_mappable(loc)
        and loc.latitude is not None
        and loc.longitude is not None
    ]
    if len(rows) < 2 or len(points) != len(rows):
        raise ApiError(
            422,
            "ROUTE_NOT_MAPPABLE",
            "Every stop needs a facility with a full street address (street, city, state, ZIP) "
            "that was found on the map.",
        )
    states = [(loc.state or "") if loc is not None else "" for _, loc in rows]

    vehicle_class = VEHICLE_CLASSES[payload.vehicle_class]
    weight = payload.gross_weight_lb or vehicle_class.gross_weight_lb
    weight_source = "REQUEST" if payload.gross_weight_lb else "CLASS_DEFAULT"
    if payload.vehicle_id is not None and payload.gross_weight_lb is None:
        vehicle = session.scalar(
            select(Vehicle).where(
                Vehicle.id == payload.vehicle_id,
                Vehicle.organization_id == principal.organization_id,
            )
        )
        if vehicle is None:
            raise ApiError(404, "NOT_FOUND", "This vehicle is not available.")
        recorded = vehicle.gcwr_lb or vehicle.gvwr_lb
        if recorded:
            weight, weight_source = int(recorded), "VEHICLE_RECORD"

    api_key = settings.here_api_key.get_secret_value()

    def compute(mode: str) -> dict[str, Any]:
        params = here_params(
            points[0], points[-1], points[1:-1], vehicle_class, weight, mode,
            payload.hazmat_class,
        )  # fmt: skip
        return {"mode": mode, **summarize(call_here(api_key, params))}

    try:
        with ThreadPoolExecutor(max_workers=len(payload.modes)) as pool:
            results = list(pool.map(compute, payload.modes))
    except RoutingUnavailable as error:
        raise ApiError(502, "ROUTING_FAILED", str(error)) from None
    return {
        "provider": "HERE",
        "advisory": True,
        "vehicle": {
            "class": vehicle_class.code,
            "label": vehicle_class.label,
            "height_in": vehicle_class.height_in,
            "width_in": vehicle_class.width_in,
            "length_in": vehicle_class.length_in,
            "axles": vehicle_class.axles,
            "gross_weight_lb": weight,
            "gross_weight_source": weight_source,
        },
        "hazmat_class": payload.hazmat_class,
        "cargo": payload.cargo,
        "states": states,
        "routes": results,
        "compliance": compliance(states, vehicle_class, payload.hazmat_class, set(payload.cargo)),
    }
