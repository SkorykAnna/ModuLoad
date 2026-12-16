// Rate confirmation draft (backend/app/ratecon.py) → editable review rows → shipment draft.
import { blankAppointment, blankCargo, blankStop, type AppointmentDraft, type ShipmentDraft } from './shipmentModel';

export type ParsedStop = {
  stop_type: 'PICKUP' | 'DELIVERY'; company: string | null; address_line: string | null; address_line2: string | null;
  city: string | null; state: string | null; postal_code: string | null; date: string | null; timezone: string | null;
  appointment: { kind: string; start: string | null; end: string | null; raw: string } | null; source: string[]; issues: string[];
};
export type ParsedRatecon = {
  references: Partial<Record<'load_number' | 'po' | 'bol' | 'pickup_number' | 'delivery_number', { value: string; source: string }>>;
  rate: { total: string | null; linehaul: string | null; accessorials: { label: string; amount: string }[]; currency: string; source: string | null };
  equipment: string | null; commodity: string | null; weight_lb: string | null; loaded_miles?: string | null;
  handling_units: { count: number; unit: string } | null;
  dimensions: { length: string; width: string; height: string; unit: string }[];
  stops: ParsedStop[]; issues: string[];
};
export type ReviewStop = {
  stop_type: 'PICKUP' | 'DELIVERY'; company: string; address_line: string; address_line2: string; city: string; state: string;
  postal_code: string; date: string; kind: string; start: string; end: string; timezone: string; raw: string; issues: string[];
};
export type Review = {
  load_number: string; po: string; bol: string; pickup_number: string; delivery_number: string;
  commodity: string; weight_lb: string; miles: string; units: string; unit: string; dims: string; equipment: string;
  total: string; linehaul: string; accessorials: string; stops: ReviewStop[]; issues: string[];
};

const KIND: Record<string, string> = { RANGE: 'WINDOW', EXACT: 'EXACT', BY: 'BY', FCFS: 'FCFS', AFTER: 'EXACT' };

export function reviewFrom(parsed: ParsedRatecon): Review {
  const ref = (key: keyof ParsedRatecon['references']) => parsed.references[key]?.value ?? '';
  return {
    load_number: ref('load_number'), po: ref('po'), bol: ref('bol'), pickup_number: ref('pickup_number'), delivery_number: ref('delivery_number'),
    commodity: parsed.commodity ?? '', weight_lb: parsed.weight_lb ?? '', miles: parsed.loaded_miles ?? '',
    units: parsed.handling_units ? String(parsed.handling_units.count) : '', unit: parsed.handling_units?.unit ?? 'PALLET',
    dims: parsed.dimensions.map(d => `${d.length}x${d.width}x${d.height} ${d.unit.toLowerCase()}`).join('; '),
    equipment: parsed.equipment ?? '', total: parsed.rate.total ?? '', linehaul: parsed.rate.linehaul ?? '',
    accessorials: parsed.rate.accessorials.map(a => `${a.label} $${a.amount}`).join('; '),
    stops: parsed.stops.map(stop => ({
      stop_type: stop.stop_type, company: stop.company ?? '', address_line: stop.address_line ?? '', address_line2: stop.address_line2 ?? '',
      city: stop.city ?? '', state: stop.state ?? '', postal_code: stop.postal_code ?? '', date: stop.date ?? '',
      kind: stop.appointment ? KIND[stop.appointment.kind] ?? 'UNKNOWN' : 'UNKNOWN',
      start: stop.appointment?.start ?? '', end: stop.appointment?.end ?? '', timezone: stop.timezone ?? '',
      raw: stop.appointment?.raw ?? '', issues: stop.issues,
    })),
    issues: parsed.issues,
  };
}

export const addressComplete = (stop: ReviewStop) =>
  Boolean(stop.address_line.trim() && stop.city.trim() && /^[A-Z]{2}$/.test(stop.state) && /^\d{5}(-\d{4})?$/.test(stop.postal_code.trim()));

/** What the API needs for a facility location of this stop (the server geocodes it). */
export function locationPayload(stop: ReviewStop): Record<string, unknown> {
  return {
    name: (stop.company.trim() || `${stop.address_line.trim()}, ${stop.city.trim()}`).slice(0, 200),
    kind: 'FACILITY', address_line: stop.address_line.trim(), address_line2: stop.address_line2.trim() || null,
    city: stop.city.trim(), state: stop.state, postal_code: stop.postal_code.trim(), timezone: stop.timezone || null,
    notes: 'Created from a rate confirmation import.',
  };
}

export const sameAddress = (stop: ReviewStop, record: { address_line?: string | null; postal_code?: string | null }) => {
  const clean = (value: string | null | undefined) => (value ?? '').toUpperCase().replace(/[^A-Z0-9]/g, '');
  return clean(stop.address_line) === clean(record.address_line) && clean(stop.postal_code).slice(0, 5) === clean(record.postal_code).slice(0, 5);
};

function appointment(stop: ReviewStop): AppointmentDraft {
  const at = (time: string) => (stop.date && time ? `${stop.date}T${time}` : '');
  const draft = { ...blankAppointment, timezone: stop.timezone, raw: stop.raw.slice(0, 200) };
  const start = at(stop.start), end = at(stop.end);
  const complete = { WINDOW: Boolean(start && end), EXACT: Boolean(start), BY: Boolean(end), FCFS: Boolean(start && end) }[stop.kind] ?? false;
  if (!complete || !stop.timezone) return { ...draft, kind: 'UNKNOWN' };
  return { ...draft, kind: stop.kind, local_start: start, local_end: end };
}

export function shipmentDraftFrom(review: Review, locationIds: string[]): ShipmentDraft {
  const references = ([
    ['BROKER_LOAD', review.load_number], ['PO', review.po], ['BOL', review.bol],
    ['PICKUP', review.pickup_number], ['DELIVERY', review.delivery_number],
  ] as const).filter(([, value]) => value.trim()).map(([ref_type, raw_value]) => ({ ref_type, raw_value: raw_value.trim(), issuer_party_id: '' }));
  const stops = review.stops.map((stop, index) => ({ ...blankStop(stop.stop_type), location_id: locationIds[index] ?? '', appointment: appointment(stop) }));
  const firstPickup = review.stops.findIndex(stop => stop.stop_type === 'PICKUP');
  const lastDelivery = review.stops.map(stop => stop.stop_type).lastIndexOf('DELIVERY');
  const cargo = firstPickup >= 0 && lastDelivery > firstPickup ? [{
    ...blankCargo(firstPickup, lastDelivery), commodity: review.commodity.trim().slice(0, 200), quantity: review.units.trim(),
    quantity_unit: review.unit || 'PALLET', pallets: review.unit === 'PALLET' ? review.units.trim() : '', weight_lb: review.weight_lb.trim(),
    raw_quantity: review.units ? `${review.units} ${review.unit.toLowerCase()}` : '', notes: review.dims ? `Dimensions: ${review.dims}` : '',
  }] : [];
  const notes = ['Imported from a rate confirmation PDF — check every field.', review.equipment && `Equipment: ${review.equipment}.`].filter(Boolean).join(' ');
  return { service_type: 'UNKNOWN', booking_party_id: '', consolidation_permission: '', split_permission: '', notes: notes.slice(0, 4000), references, stops, cargo_lines: cargo };
}

export type ChargeDraft = { kind: 'LINEHAUL' | 'ACCESSORIAL'; label: string; amount: string };

/** Rate lines to store as shipment charges. Without a linehaul, the all-in total is one line. */
export function chargesFrom(review: Review): ChargeDraft[] {
  const money = (value: string) => { const n = Number(value.replace(/[$,\s]/g, '')); return Number.isFinite(n) && n >= 0 && value.trim() ? n.toFixed(2) : null; };
  const accessorials = review.accessorials.split(';').map(part => part.trim()).filter(Boolean).flatMap(part => {
    const match = /^(.*?)\s*\$?\s*([\d,]+(?:\.\d{1,2})?)$/.exec(part);
    const amount = match ? money(match[2]) : null;
    return match && amount ? [{ kind: 'ACCESSORIAL' as const, label: match[1].trim().slice(0, 100) || 'Accessorial', amount }] : [];
  });
  const linehaul = money(review.linehaul);
  if (linehaul) return [{ kind: 'LINEHAUL', label: 'Linehaul', amount: linehaul }, ...accessorials];
  const total = money(review.total);
  return total ? [{ kind: 'LINEHAUL', label: 'All-in rate (rate con total)', amount: total }] : accessorials;
}
