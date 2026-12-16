// Resource directory API shapes (backend app/directories.py, app/crews.py; ADR 0018).

export type FeatureDefinition = {
  code: string; scope: 'VEHICLE' | 'DRIVER' | 'PARTY' | 'LOCATION'; label: string;
  value_type: 'PRESENCE' | 'PRESENCE_COUNT' | 'PRESENCE_ITEMS' | 'CHOICE' | 'TAG';
  allowed_values: string[] | null; number_label: string | null; supports_strength: boolean;
  requires_note: boolean; help_text: string | null;
};
export type Trait = {
  code: string; label: string; value_type: FeatureDefinition['value_type'];
  presence: 'YES' | 'NO' | 'UNKNOWN' | null; quantity: number | null; items: string[] | null; choice: string | null;
  strength: 'PREFERRED' | 'REQUIRED' | null; number_value: string | null; note: string | null;
  source: string; reviewed_on: string | null; updated_at: string | null;
};
export type TraitDraft = {
  code: string; presence: string; quantity: string; items: string[]; choice: string; strength: string;
  number_value: string; note: string; reviewed_on: string; set: boolean;
};

export type ContactMethod = {
  id?: string; kind: string; value: string; extension: string | null; label: string; priority: number;
  hours: string | null; timezone: string | null; notes: string | null; active: boolean;
};
export type Contact = {
  link_id: string; contact_id: string; display_name: string; title: string | null; purpose: string;
  primary_for_purpose: boolean; is_designated_poc: boolean; link_active: boolean; active: boolean;
  version: number; origin: string; preferred_channel?: string | null; notes?: string | null;
  verification?: string; methods?: ContactMethod[];
};
export type ContactList = { hidden: boolean; items: Contact[]; duplicates?: { contact_id: string; display_name: string; kind: string }[] };

export type SiteProfile = {
  location_id: string; exists: boolean; version: number | null; capabilities?: string[];
  operator_party_id?: string | null; shipping_hours?: string | null; receiving_hours?: string | null;
  appointment_instructions?: string | null; access_instructions?: string | null;
  long_loading?: string; long_unloading?: string; typical_load_minutes?: number | null; typical_unload_minutes?: number | null;
  dock_high_only?: string; liftgate_required?: string; strict_appointment?: string; poc_only?: string; airport?: string;
  escort_required?: string; ownership?: string | null; fee_mode?: string | null; fee_rate?: string | null;
  fee_unit?: string | null; cost_assessment?: string | null; handling_speed?: string | null;
};
export type PartyProfile = {
  party_id: string; exists: boolean; version: number | null; channel_label: string | null;
  approval_status: string; do_not_use: boolean; do_not_use_reason: string | null;
  allowed_channels: string[] | null; channel_policy: string; service_areas: string | null;
  service_notes: string | null; account_reference: string | null;
};

export type StatusValue = { value: string; effective_at: string | null; available_from: string | null; source: string | null; reason: string | null };
export type Crew = {
  id: string; vehicle_id: string; vehicle: string | null; kind: 'SOLO' | 'TRUE_TEAM'; state: string;
  planned_start: string | null; planned_end: string | null; actual_start: string | null; actual_end: string | null;
  reason: string | null; end_reason: string | null; replaces_id: string | null; source: string; version: number;
  members: { driver_id: string; name: string; slot: 'PRIMARY' | 'SECONDARY'; ownership: string }[];
  blockers: string[]; slot?: string;
};
export type StatusEvent = { id: string; axis: string; value: string; effective_at: string; recorded_at: string | null; available_from: string | null; source: string; reason: string | null; corrects_event_id: string | null };
export type VehicleState = {
  as_of: string; service: StatusValue; movement: StatusValue; crew: Crew | null; assignment: string;
  future: Crew[]; history: Crew[]; status_history: StatusEvent[];
  coupling: { id: string; tractor: string | null; trailer: string | null; trailer_id: string; tractor_id: string; actual_start: string; version: number } | null;
  cargo_space_from: 'SELF' | 'TRAILER' | 'NONE'; warnings: string[];
};
export type DriverState = {
  as_of: string; duty: StatusValue; availability: StatusValue; current: Crew | null;
  future: Crew[]; history: Crew[]; status_history: StatusEvent[];
};
export type Credentials = {
  visible_types: string[]; restricted: boolean;
  items: { credential_type: string; status: string; evidence_status: string; expires_on: string | null; expired_by_date: boolean; source: string; notes: string | null }[];
};
export type Area = { region_kind: 'CITY' | 'STATE'; city: string | null; state: string; mode: 'ALLOW' | 'PREFER' | 'AVOID'; reason: string; notes: string | null };

export const STATUS_VALUES: Record<string, string[]> = {
  SERVICE: ['AVAILABLE', 'MAINTENANCE', 'OUT_OF_SERVICE', 'UNKNOWN'],
  MOVEMENT: ['PARKED', 'IN_TRANSIT', 'AT_STOP', 'UNKNOWN'],
  DUTY: ['RESTING', 'IDLE', 'DRIVING', 'ON_DUTY_NOT_DRIVING', 'UNKNOWN'],
  AVAILABILITY: ['AVAILABLE', 'UNAVAILABLE', 'UNKNOWN'],
};
export const words = (value: string | null | undefined) => value ? value.toLowerCase().replaceAll('_', ' ').replace(/^./, c => c.toUpperCase()) : '—';
export const STATUS_TONE: Record<string, string> = {
  AVAILABLE: 'good', IN_TRANSIT: 'info', DRIVING: 'info', AT_STOP: 'info', PARKED: 'neutral', IDLE: 'neutral',
  RESTING: 'neutral', ON_DUTY_NOT_DRIVING: 'info', MAINTENANCE: 'warn', OUT_OF_SERVICE: 'bad', UNAVAILABLE: 'bad', UNKNOWN: 'muted',
};

export function blankTrait(code: string): TraitDraft {
  return { code, presence: '', quantity: '', items: [], choice: '', strength: '', number_value: '', note: '', reviewed_on: '', set: false };
}
export function traitDraft(trait: Trait): TraitDraft {
  return {
    code: trait.code, presence: trait.presence ?? '', quantity: trait.quantity === null ? '' : String(trait.quantity),
    items: trait.items ?? [], choice: trait.choice ?? '', strength: trait.strength ?? '',
    number_value: trait.number_value ? String(Number(trait.number_value)) : '', note: trait.note ?? '', reviewed_on: trait.reviewed_on ?? '', set: true,
  };
}
/** Payload for PUT /traits: the server re-validates every rule; this only shapes the values. */
export function traitPayload(definition: FeatureDefinition, draft: TraitDraft): Record<string, unknown> {
  if (!draft.set) return { code: draft.code, clear: true };
  const base: Record<string, unknown> = { code: draft.code, note: draft.note.trim() || null, reviewed_on: draft.reviewed_on || null,
    number_value: definition.number_label && draft.number_value.trim() ? draft.number_value.trim() : null };
  if (definition.value_type === 'TAG') return base;
  if (definition.value_type === 'CHOICE') return { ...base, choice: draft.choice || null, strength: definition.supports_strength ? draft.strength || null : null };
  return {
    ...base, presence: draft.presence || null,
    quantity: definition.value_type === 'PRESENCE_COUNT' && draft.presence === 'YES' && draft.quantity.trim() ? Number(draft.quantity) : null,
    items: definition.value_type === 'PRESENCE_ITEMS' && draft.presence === 'YES' ? draft.items : null,
  };
}
/** Short text for a trait chip: "Straps ×12", "Body sides: soft", "Liftgate". */
export function traitChip(trait: { code: string; label?: string; quantity: number | null; choice: string | null; presence?: string | null }): string {
  const label = trait.label ?? words(trait.code);
  if (trait.choice) return `${label}: ${words(trait.choice).toLowerCase()}`;
  if (trait.quantity) return `${label} ×${trait.quantity}`;
  return label;
}
export const inches = (value: string | null) => value === null ? '?' : String(Number(value));
export function cargoSpace(l: string | null, w: string | null, h: string | null): string {
  if (l === null && w === null && h === null) return 'Unknown';
  return `${inches(l)} × ${inches(w)} × ${inches(h)} in`;
}
export function localInput(iso: string | null | undefined): string {
  if (!iso) return '';
  const date = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
export const toIso = (local: string) => local ? new Date(local).toISOString() : null;
export const when = (iso: string | null | undefined) => iso ? new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '—';
