// Trip / dispatch API shapes (backend/app/trips.py).
export type Load = { pallets: string; floor_spots: string; weight_lb: string };
export type TripShipmentRow = {
  shipment_id: string; internal_ref: string; status: string; commitment: 'CONFIRMED' | 'TENTATIVE'; position: number;
  references: string[]; load: Load & { unknown: Record<string, number> };
};
export type Trip = {
  id: string; trip_number: string; status: string; version: number; notes: string | null; miles: string | null;
  vehicle: { id: string; name: string; category: string } | null; driver: { id: string; name: string } | null;
  shipments: TripShipmentRow[];
  stops: { shipment_ref: string; commitment: string; stop_type: string; place: string | null; city: string | null; appointment_utc: string | null; timezone: string | null; appointment_kind: string }[];
  load: {
    confirmed: Load; with_tentative: Load; capacity: { floor_spots: string | null; payload_lb: string | null };
    over_capacity_confirmed: string[]; over_capacity_with_tentative: string[]; shipments_with_unknown_quantities: number;
  };
  driver_changes: { occurred_at: string; reason: string; from_driver: string | null; to_driver: string | null; location_text: string | null; notes: string | null }[];
};
export type Charge = { id: string; kind: 'LINEHAUL' | 'ACCESSORIAL' | 'TONU' | 'WAREHOUSE' | 'OTHER_COST'; direction: 'RECEIVABLE' | 'PAYABLE'; label: string | null; amount: string; currency: string; source: string; notes: string | null; created_at: string };
export type Dispatch = { trip: Trip | null; commitment: 'CONFIRMED' | 'TENTATIVE' | null; charges: Charge[]; charges_total: string; costs_total: string;
  loaded_miles: string | null; miles_source: 'MANUAL' | 'RATECON' | 'ROUTE' | null; rpm: string | null; load: Load };
export const CHARGE_KIND: Record<Charge['kind'], string> = { LINEHAUL: 'Linehaul', ACCESSORIAL: 'Accessorial', TONU: 'TONU', WAREHOUSE: 'Warehouse cost', OTHER_COST: 'Other cost' };
export const MILES_SOURCE = { MANUAL: 'entered by hand', RATECON: 'from the rate con', ROUTE: 'from the truck route' } as const;

export const REASONS: Record<string, string> = {
  BREAKDOWN: 'Truck broke down (recovery)', LOAD_SOLD: 'Load sold / re-brokered', HOS: 'Driver out of hours',
  DRIVER_UNAVAILABLE: 'Driver unavailable', OTHER: 'Other',
};
export const TRIP_STATUS: Record<string, string> = { PLANNED: 'Planned', DISPATCHED: 'Dispatched', IN_PROGRESS: 'In progress', COMPLETED: 'Completed', CANCELLED: 'Cancelled' };
export const TRIP_NEXT: Record<string, string[]> = { PLANNED: ['DISPATCHED', 'CANCELLED'], DISPATCHED: ['IN_PROGRESS', 'PLANNED', 'CANCELLED'], IN_PROGRESS: ['COMPLETED'] };
export const COMMITMENT: Record<string, string> = { CONFIRMED: 'Confirmed', TENTATIVE: 'Planned — may not go' };

/** Share of capacity as a 0–100 bar width; null when capacity or load is unknown. */
export function share(value: string, capacity: string | null): number | null {
  const v = Number(value), c = Number(capacity);
  if (!capacity || !Number.isFinite(v) || !Number.isFinite(c) || c <= 0) return null;
  return Math.round((v / c) * 100);
}

export const money = (amount: string | number) => `$${Number(amount).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
export const number = (value: string) => Number(value).toLocaleString('en-US', { maximumFractionDigits: 2 });
