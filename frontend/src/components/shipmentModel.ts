// Draft model for the shipment editor; mirrors backend/app/shipments.py ShipmentInput.
export type AppointmentDraft = { kind: string; local_start: string; local_end: string; timezone: string; raw: string; reason: string };
export type StopDraft = {
  id?: string; stop_type: 'PICKUP' | 'DELIVERY'; location_id: string; unresolved_location: string;
  instructions: string; service_duration_min: string; appointment: AppointmentDraft; revisions?: number;
};
export type Confirmation = { event: 'PICKED_UP' | 'DELIVERED'; local_time: string; timezone: string; occurred_at: string; pod_reference: string | null; notes: string | null };
export type CargoDraft = {
  id?: string; pickup_stop: number; delivery_stop: number; commodity: string; quantity: string; quantity_unit: string;
  pallets: string; floor_spots: string; linear_in: string; weight_lb: string; stackable: '' | 'yes' | 'no'; raw_quantity: string; notes: string;
  piece_length_in?: string; piece_width_in?: string; piece_height_in?: string;
};
export type RefDraft = { id?: string; ref_type: string; raw_value: string; issuer_party_id: string };
export type ShipmentDraft = {
  service_type: string; booking_party_id: string; consolidation_permission: '' | 'yes' | 'no'; split_permission: '' | 'yes' | 'no';
  notes: string; references: RefDraft[]; stops: StopDraft[]; cargo_lines: CargoDraft[];
  booking_label?: string; planned_distance_mi?: string;
};
export type ShipmentDetail = {
  id: string; internal_ref: string; status: string; service_type: string; booking_party_id: string | null;
  consolidation_permission: boolean | null; split_permission: boolean | null; notes: string | null; origin: string; version: number;
  booking_label?: string; planned_distance_mi?: string | null; distance_source?: string | null;
  references: { id: string; ref_type: string; raw_value: string; issuer_party_id: string | null }[];
  stops: {
    confirmations?: Confirmation[];
    id: string; sequence: number; stop_type: 'PICKUP' | 'DELIVERY'; location_id: string | null; unresolved_location: string | null; timezone?: string | null;
    instructions: string | null; service_duration_min: number | null;
    appointment: null | { revision: number; revisions: number; kind: string; local_start: string | null; local_end: string | null; timezone: string | null; utc_start: string | null; utc_end: string | null; raw: string | null; reason: string | null };
  }[];
  cargo_lines: { id: string; pickup_stop_id: string; delivery_stop_id: string; commodity: string | null; quantity: string | null; quantity_unit: string; pallets: string | null; floor_spots: string | null; linear_in: string | null; weight_lb: string | null; stackable: boolean | null; raw_quantity: string | null; notes: string | null; piece_length_in?: string | null; piece_width_in?: string | null; piece_height_in?: string | null }[];
  readiness: string[]; possible_duplicates: { shipment_id: string; internal_ref: string; ref_type: string; raw_value: string }[];
};

export const blankAppointment: AppointmentDraft = { kind: 'UNKNOWN', local_start: '', local_end: '', timezone: '', raw: '', reason: '' };
export const blankStop = (stop_type: 'PICKUP' | 'DELIVERY'): StopDraft => ({ stop_type, location_id: '', unresolved_location: '', instructions: '', service_duration_min: '', appointment: { ...blankAppointment } });
export const blankCargo = (pickup_stop = 0, delivery_stop = 1): CargoDraft => ({ pickup_stop, delivery_stop, commodity: '', quantity: '', quantity_unit: 'PALLET', pallets: '', floor_spots: '', linear_in: '', weight_lb: '', stackable: '', raw_quantity: '', notes: '' });
export const blankShipment = (): ShipmentDraft => ({ service_type: 'UNKNOWN', booking_party_id: '', consolidation_permission: '', split_permission: '', notes: '', references: [], stops: [blankStop('PICKUP'), blankStop('DELIVERY')], cargo_lines: [blankCargo()] });

const tri = (value: boolean | null): '' | 'yes' | 'no' => (value === null ? '' : value ? 'yes' : 'no');
const fromTri = (value: '' | 'yes' | 'no') => (value === '' ? null : value === 'yes');
const text = (value: string | number | null | undefined) => (value === null || value === undefined ? '' : String(value));
const minutes = (value: string | null) => (value ? value.slice(0, 16) : '');
const orNull = (value: string) => (value.trim() === '' ? null : value.trim());

export function draftFrom(detail: ShipmentDetail): ShipmentDraft {
  const index = new Map(detail.stops.map((stop, position) => [stop.id, position]));
  return {
    service_type: detail.service_type, booking_party_id: text(detail.booking_party_id),
    consolidation_permission: tri(detail.consolidation_permission), split_permission: tri(detail.split_permission), notes: text(detail.notes),
    booking_label: detail.booking_label ?? 'UNKNOWN', planned_distance_mi: detail.planned_distance_mi ? String(Number(detail.planned_distance_mi)) : '',
    references: detail.references.map(ref => ({ id: ref.id, ref_type: ref.ref_type, raw_value: ref.raw_value, issuer_party_id: text(ref.issuer_party_id) })),
    stops: detail.stops.map(stop => ({
      id: stop.id, stop_type: stop.stop_type, location_id: text(stop.location_id), unresolved_location: text(stop.unresolved_location),
      instructions: text(stop.instructions), service_duration_min: text(stop.service_duration_min), revisions: stop.appointment?.revisions ?? 0,
      appointment: stop.appointment ? { kind: stop.appointment.kind, local_start: minutes(stop.appointment.local_start), local_end: minutes(stop.appointment.local_end), timezone: text(stop.appointment.timezone), raw: text(stop.appointment.raw), reason: '' } : { ...blankAppointment },
    })),
    cargo_lines: detail.cargo_lines.map(line => ({
      id: line.id, pickup_stop: index.get(line.pickup_stop_id) ?? 0, delivery_stop: index.get(line.delivery_stop_id) ?? 0,
      commodity: text(line.commodity), quantity: text(line.quantity), quantity_unit: line.quantity_unit, pallets: text(line.pallets),
      floor_spots: text(line.floor_spots), linear_in: text(line.linear_in), weight_lb: text(line.weight_lb), stackable: tri(line.stackable),
      raw_quantity: text(line.raw_quantity), notes: text(line.notes),
      piece_length_in: text(line.piece_length_in ?? null), piece_width_in: text(line.piece_width_in ?? null), piece_height_in: text(line.piece_height_in ?? null),
    })),
  };
}

export function shipmentPayload(draft: ShipmentDraft, version?: number): Record<string, unknown> {
  const appointment = (item: AppointmentDraft) => {
    const uses = { UNKNOWN: [false, false], EXACT: [true, false], WINDOW: [true, true], BY: [false, true], FCFS: [true, true] }[item.kind] ?? [false, false];
    return {
      kind: item.kind, local_start: uses[0] ? orNull(item.local_start) : null, local_end: uses[1] ? orNull(item.local_end) : null,
      timezone: orNull(item.timezone), raw: orNull(item.raw), reason: orNull(item.reason),
    };
  };
  return {
    service_type: draft.service_type, booking_party_id: orNull(draft.booking_party_id),
    consolidation_permission: fromTri(draft.consolidation_permission), split_permission: fromTri(draft.split_permission), notes: orNull(draft.notes),
    booking_label: draft.booking_label || 'UNKNOWN', planned_distance_mi: orNull(draft.planned_distance_mi ?? ''),
    references: draft.references.filter(ref => ref.raw_value.trim()).map(ref => ({ ...(ref.id ? { id: ref.id } : {}), ref_type: ref.ref_type, raw_value: ref.raw_value.trim(), issuer_party_id: orNull(ref.issuer_party_id) })),
    stops: draft.stops.map(stop => ({
      ...(stop.id ? { id: stop.id } : {}), stop_type: stop.stop_type, location_id: orNull(stop.location_id),
      unresolved_location: stop.location_id ? null : orNull(stop.unresolved_location), instructions: orNull(stop.instructions),
      service_duration_min: stop.service_duration_min.trim() === '' ? null : Number(stop.service_duration_min), appointment: appointment(stop.appointment),
    })),
    cargo_lines: draft.cargo_lines.map(line => ({
      ...(line.id ? { id: line.id } : {}), pickup_stop: line.pickup_stop, delivery_stop: line.delivery_stop, commodity: orNull(line.commodity), quantity: orNull(line.quantity),
      quantity_unit: line.quantity_unit, pallets: orNull(line.pallets), floor_spots: orNull(line.floor_spots), linear_in: orNull(line.linear_in),
      weight_lb: orNull(line.weight_lb), stackable: fromTri(line.stackable), raw_quantity: orNull(line.raw_quantity), notes: orNull(line.notes),
      piece_length_in: orNull(line.piece_length_in ?? ''), piece_width_in: orNull(line.piece_width_in ?? ''), piece_height_in: orNull(line.piece_height_in ?? ''),
    })),
    ...(version ? { version } : {}),
  };
}

/** Remove a stop and keep cargo indices pointing at the same stops; lines on the removed stop are dropped. */
export function removeStop(draft: ShipmentDraft, position: number): ShipmentDraft {
  const shift = (value: number) => (value > position ? value - 1 : value);
  return {
    ...draft,
    stops: draft.stops.filter((_, index) => index !== position),
    cargo_lines: draft.cargo_lines.filter(line => line.pickup_stop !== position && line.delivery_stop !== position)
      .map(line => ({ ...line, pickup_stop: shift(line.pickup_stop), delivery_stop: shift(line.delivery_stop) })),
  };
}

/** Swap two neighbouring stops and remap cargo indices. */
export function moveStop(draft: ShipmentDraft, position: number, offset: -1 | 1): ShipmentDraft {
  const target = position + offset;
  if (target < 0 || target >= draft.stops.length) return draft;
  const stops = [...draft.stops];
  [stops[position], stops[target]] = [stops[target], stops[position]];
  const map = (value: number) => (value === position ? target : value === target ? position : value);
  return { ...draft, stops, cargo_lines: draft.cargo_lines.map(line => ({ ...line, pickup_stop: map(line.pickup_stop), delivery_stop: map(line.delivery_stop) })) };
}

/** Mirrors the server rule (ADR 0017): which confirmation a status still needs, if any. */
export function evidenceMissing(detail: ShipmentDetail, target: string): string | null {
  const done = (stop: ShipmentDetail['stops'][number], event: string) => (stop.confirmations ?? []).find(item => item.event === event);
  const deliveries = detail.stops.filter(stop => stop.stop_type === 'DELIVERY');
  if (target === 'ACTIVE' && !detail.stops.some(stop => done(stop, 'PICKED_UP'))) return 'Confirm a pickup first';
  if (target === 'DELIVERED' && deliveries.some(stop => !done(stop, 'DELIVERED'))) return 'Confirm every delivery first';
  if (target === 'CLOSED' && deliveries.some(stop => !done(stop, 'DELIVERED'))) return 'Confirm every delivery first';
  return null;
}
