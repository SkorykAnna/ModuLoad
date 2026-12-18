import { useEffect, useRef, useState, type FormEvent } from 'react';
import { actionHeaders, ApprovalRequested, errorMessage, type Identity, type Kind, type Page, type RecordData, request, type ResourceOption } from '../api/client';
import { labels, navigate, type Route } from '../app/navigation';
import { canWrite, changesNeedApproval } from '../app/permissions';

const roles = ['BROKER', 'CUSTOMER', 'SHIPPER', 'RECEIVER', 'CARRIER', 'OPERATING_ENTITY'];
export const measures = {
  nominal_length_in: 'Nominal length (in)', internal_length_in: 'Usable cargo length (in)', internal_width_in: 'Usable cargo width (in)',
  internal_height_in: 'Usable cargo height (in)', door_width_in: 'Door opening width (in)', door_height_in: 'Door opening height (in)',
  wheel_well_width_in: 'Width between wheel wells (in)', floor_spots: 'Floor spots', payload_lb: 'Payload capacity (lb)',
  gvwr_lb: 'GVWR (lb)', gcwr_lb: 'GCWR (lb)',
} as const;
type Measure = keyof typeof measures;
const LEGACY: Measure[] = ['nominal_length_in', 'gvwr_lb', 'gcwr_lb'];
export const categories: Record<string, string> = {
  UNKNOWN: 'Unknown', TRAILER: 'Trailer (e.g. 53/52 ft)', TRACTOR: 'Tractor', STRAIGHT_TRUCK: 'Straight / box truck (22–26 ft)',
  SMALL_STRAIGHT: 'Small straight', SPRINTER: 'Sprinter', CARGO_VAN: 'Cargo van',
};
const statuses: Record<string, string> = { UNVERIFIED: 'Unverified', CATALOG: 'Public catalog value', UNIT_CONFIRMED: 'Confirmed on this unit' };
const singular: Record<Kind, string> = { parties: 'party', locations: 'location', 'equipment-profiles': 'equipment profile', drivers: 'driver', vehicles: 'vehicle' };
const intros: Record<Kind, string> = {
  parties: 'Brokers, customers, shippers, receivers, and carriers.',
  locations: 'City and facility references with explicit time zones.',
  'equipment-profiles': 'Reusable equipment templates. Nominal length, usable space and weights are separate; unknowns stay blank.',
  drivers: 'Company drivers and drivers of contracted carriers. Dimensions belong to vehicles, not drivers.',
  vehicles: 'Concrete units: trailers, box trucks, small straights, Sprinters and cargo vans, company or carrier-owned.',
};
const hasMeasures = (kind: Kind) => kind === 'equipment-profiles' || kind === 'vehicles';
const hasOwnership = (kind: Kind) => kind === 'drivers' || kind === 'vehicles';

export type FormState = {
  name: string; notes: string; active: boolean; roles: string[]; kind: string; city: string; state: string; timezone: string;
  address_line: string; address_line2: string; postal_code: string; latitude: string; longitude: string; geocode_status: string; geocode_source: string;
  category: string; measurement_status: string; measurement_source: string; reviewed_on: string;
  ownership: string; carrier_party_id: string; profile_id: string; pay_type: string; pay_rate: string;
} & Record<Measure, string>;
export const blank: FormState = {
  name: '', notes: '', active: true, roles: ['BROKER'], kind: 'UNRESOLVED', city: '', state: '', timezone: '',
  address_line: '', address_line2: '', postal_code: '', latitude: '', longitude: '', geocode_status: 'NONE', geocode_source: '',
  category: 'UNKNOWN', measurement_status: 'UNVERIFIED', measurement_source: '', reviewed_on: '',
  ownership: 'COMPANY', carrier_party_id: '', profile_id: '', pay_type: '', pay_rate: '',
  ...Object.fromEntries(Object.keys(measures).map(key => [key, ''])) as Record<Measure, string>,
};
function fromRecord(record: RecordData): FormState {
  const text = (value: unknown) => (value === null || value === undefined ? '' : String(value));
  return {
    ...blank, name: record.name, notes: text(record.notes), active: record.active, roles: record.roles ?? ['BROKER'],
    kind: record.kind ?? 'UNRESOLVED', city: text(record.city), state: text(record.state), timezone: text(record.timezone),
    address_line: text(record.address_line), address_line2: text(record.address_line2), postal_code: text(record.postal_code), latitude: text(record.latitude), longitude: text(record.longitude),
    geocode_status: record.geocode_status ?? 'NONE', geocode_source: text(record.geocode_source),
    category: record.category ?? 'UNKNOWN', measurement_status: record.measurement_status ?? 'UNVERIFIED',
    measurement_source: text(record.measurement_source), reviewed_on: text(record.reviewed_on),
    ownership: record.ownership ?? 'COMPANY', carrier_party_id: text(record.carrier_party_id), profile_id: text(record.profile_id),
    pay_type: text(record.pay_type), pay_rate: record.pay_rate ? String(Number(record.pay_rate)) : '',
    ...Object.fromEntries(Object.keys(measures).map(key => [key, text(record[key as keyof RecordData])])) as Record<Measure, string>,
  };
}
/** What the dispatcher sees about map placement; coordinates come only from the address. */
export function mapStatus(form: Pick<FormState, 'kind' | 'geocode_status' | 'geocode_source' | 'address_line' | 'city' | 'state' | 'postal_code'>): string {
  const complete = Boolean(form.address_line && form.city && form.state && /^\d{5}(-\d{4})?$/.test(form.postal_code));
  if (!complete) return form.kind === 'FACILITY' ? 'Enter street, city, state and ZIP: the map position is found from the full address when you save.' : 'Not on the map: maps and truck routes need a full street address.';
  switch (form.geocode_status) {
    case 'GEOCODED': return `On the map. Matched: ${form.geocode_source.replace('US Census Geocoder: ', '')}. Changing the address finds it again on save.`;
    case 'NOT_FOUND': return 'Address not found: check the street number, street name and ZIP, then save again.';
    case 'FAILED': return 'The address lookup did not answer. Save again to retry.';
    default: return 'The map position is found from this address when you save.';
  }
}

export function buildPayload(kind: Kind, form: FormState): Record<string, unknown> {
  const base = { name: form.name, notes: form.notes || null, active: form.active };
  if (kind === 'parties') return { ...base, roles: form.roles };
  if (kind === 'locations') {
    // Coordinates are never sent: the server geocodes the full street address (ADR 0012).
    return { ...base, kind: form.kind, city: form.city || null, state: form.state || null, timezone: form.timezone || null,
      address_line: form.address_line.trim() || null, address_line2: form.address_line2.trim() || null,
      postal_code: form.postal_code.trim() || null };
  }
  const equipment = hasMeasures(kind) ? {
    category: form.category, measurement_status: form.measurement_status,
    measurement_source: form.measurement_source || null, reviewed_on: form.reviewed_on || null,
    ...Object.fromEntries(Object.keys(measures).map(field => [field, form[field as Measure] || null])),
  } : {};
  const ownership = hasOwnership(kind) ? {
    ownership: form.ownership, carrier_party_id: form.carrier_party_id || null,
  } : {};
  const pay = kind === 'drivers' ? { pay_type: form.pay_type || null, pay_rate: form.pay_type && form.pay_rate ? form.pay_rate : null } : {};
  return { ...base, ...equipment, ...ownership, ...pay, ...(kind === 'vehicles' ? { profile_id: form.profile_id || null } : {}) };
}
function secondColumn(kind: Kind, record: RecordData): string {
  if (kind === 'parties') return record.roles?.map(role => role.replaceAll('_', ' ')).join(', ') ?? '';
  if (kind === 'locations') return [record.city, record.state].filter(Boolean).join(', ') || 'Unknown';
  if (kind === 'drivers') return record.ownership === 'CONTRACTED' ? 'Contracted carrier' : 'Company driver';
  const category = categories[record.category ?? 'UNKNOWN'] ?? 'Unknown';
  const length = record.internal_length_in ? `${Number(record.internal_length_in)} in usable` : record.nominal_length_in ? `${Number(record.nominal_length_in)} in nominal` : 'length unknown';
  return `${category} · ${length}${kind === 'vehicles' ? ` · ${record.ownership === 'CONTRACTED' ? 'contracted' : 'company'}` : ''}`;
}
const secondHeading: Record<Kind, string> = { parties: 'Roles', locations: 'Location', 'equipment-profiles': 'Type and length', drivers: 'Ownership', vehicles: 'Type, length, ownership' };

function useOptions(source: 'carriers' | 'equipment-profiles', enabled: boolean, selectedId: string) {
  const [options, setOptions] = useState<ResourceOption[]>([]);
  const [error, setError] = useState('');
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    const query = new URLSearchParams(selectedId ? { selected_id: selectedId } : {});
    request<{ items: ResourceOption[] }>(`/resource-options/${source}?${query}`, { signal: controller.signal })
      .then(result => { setOptions(result.items); setError(''); })
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [source, enabled, selectedId]);
  return { options, error };
}

export function RecordEditor({ kind, id, identity, onSaved, onClose, embedded = false }: { kind: Kind; id: string; identity: Identity; onSaved: (record: RecordData) => void; onClose: () => void; embedded?: boolean }) {
  const [form, setForm] = useState<FormState>(blank);
  const [original, setOriginal] = useState<RecordData | null>(null);
  const [loading, setLoading] = useState(id !== 'new');
  const [saving, setSaving] = useState(false);
  const [dirty, setDirty] = useState(false);
  const dirtyRef = useRef(false);
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  const key = useRef(crypto.randomUUID());
  const writable = canWrite(identity, kind);
  const formRef = useRef<HTMLFormElement>(null);
  const carriers = useOptions('carriers', hasOwnership(kind), original?.carrier_party_id ?? '');
  const profiles = useOptions('equipment-profiles', kind === 'vehicles', original?.profile_id ?? '');
  useEffect(() => {
    const guard = (event: Event) => { if (dirtyRef.current && !window.confirm('Discard unsaved changes?')) event.preventDefault(); };
    window.addEventListener('moduload:before-navigate', guard);
    return () => window.removeEventListener('moduload:before-navigate', guard);
  }, []);
  useEffect(() => {
    if (id === 'new') return;
    const controller = new AbortController();
    request<RecordData>(`/references/${kind}/${id}`, { signal: controller.signal }).then(record => {
      setOriginal(record); setForm(fromRecord(record)); setDirty(false); dirtyRef.current = false; setError(''); setLoading(false);
    }).catch(problem => { if (!controller.signal.aborted) { setError(errorMessage(problem)); setLoading(false); } });
    return () => controller.abort();
  }, [id, kind, reload]);
  useEffect(() => {
    if (!loading) formRef.current?.querySelector<HTMLInputElement>('input')?.focus();
  }, [loading]);
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => { if (dirty) event.preventDefault(); };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);
  function change<K extends keyof FormState>(field: K, value: FormState[K]) {
    setForm(previous => ({ ...previous, [field]: value })); setDirty(true); dirtyRef.current = true; key.current = crypto.randomUUID();
  }
  async function copyProfile() {
    if (!form.profile_id) return;
    setError('');
    try {
      const profile = await request<RecordData>(`/references/equipment-profiles/${form.profile_id}`);
      const copied = fromRecord(profile);
      setForm(previous => ({
        ...previous, category: copied.category,
        ...Object.fromEntries(Object.keys(measures).map(field => [field, copied[field as Measure]])) as Record<Measure, string>,
        // A profile is a template: copied values are never evidence for this specific unit.
        measurement_status: copied.measurement_status === 'UNVERIFIED' ? 'UNVERIFIED' : 'CATALOG',
        measurement_source: copied.measurement_source ? `Copied from profile "${profile.name}": ${copied.measurement_source}` : '',
        reviewed_on: copied.reviewed_on,
      }));
      setDirty(true); dirtyRef.current = true; key.current = crypto.randomUUID();
    } catch (problem) { setError(errorMessage(problem)); }
  }
  async function submit(event: FormEvent) {
    event.preventDefault(); if (!writable) return;
    setSaving(true); setError('');
    const payload = { ...buildPayload(kind, form), ...(original ? { version: original.version } : {}) };
    try {
      const saved = await request<RecordData>(`/references/${kind}${original ? `/${original.id}` : ''}`, { method: original ? 'PATCH' : 'POST', headers: actionHeaders(identity, key.current), body: JSON.stringify(payload) });
      setOriginal(saved); setForm(fromRecord(saved)); setDirty(false); dirtyRef.current = false; key.current = crypto.randomUUID(); onSaved(saved);
    } catch (problem) {
      // Queued for an admin: the record stays as it is until approved, so the form shows it again.
      if (problem instanceof ApprovalRequested) {
        setDirty(false); dirtyRef.current = false; key.current = crypto.randomUUID();
        if (original) setForm(fromRecord(original)); else onClose();
      } else setError(errorMessage(problem));
    }
    finally { setSaving(false); }
  }
  return <section className={embedded ? 'editor embedded-editor' : 'editor panel'} aria-labelledby="editor-title">
    {!embedded && <div className="panel-heading"><div><p className="eyebrow">{id === 'new' ? 'New record' : writable ? 'Record details' : 'Read-only record'}</p><h2 id="editor-title">{id === 'new' ? `New ${singular[kind]}` : original?.name ?? 'Record'}</h2></div>
      <button aria-label="Close record" onClick={onClose}>×</button></div>}
    {loading ? <p className="pad" role="status">Loading record…</p> : <form className="record-form" onSubmit={submit} ref={formRef}>{writable && (kind === 'drivers' || kind === 'vehicles') && changesNeedApproval(identity) && <p className="notice">Changes to this record go to an admin for approval. Notes save at once.</p>}
      {error && <div className="error-banner" role="alert">{error}{id !== 'new' && <button type="button" onClick={() => { if (!dirty || window.confirm('Discard changes and reload the saved record?')) { setLoading(true); setReload(value => value + 1); } }}>Reload latest</button>}</div>}
      {(original || id === 'new') && <>
        <label>Name<input required maxLength={200} value={form.name} onChange={event => change('name', event.target.value)} readOnly={!writable} /></label>
        {kind === 'parties' && <fieldset disabled={!writable}><legend>Party roles</legend>{roles.map(role => <label className="check-label" key={role}><input type="checkbox" checked={form.roles.includes(role)} onChange={event => change('roles', event.target.checked ? [...form.roles, role] : form.roles.filter(value => value !== role))} />{role.replaceAll('_', ' ')}</label>)}</fieldset>}
        {kind === 'locations' && <>
          <label>Location kind<select value={form.kind} disabled={!writable} onChange={event => change('kind', event.target.value)}><option value="UNRESOLVED">Unresolved</option><option value="CITY">City</option><option value="FACILITY">Facility location</option></select></label>
          <label>Time zone<input value={form.timezone} placeholder="Unknown" list="timezones" maxLength={64} onChange={event => change('timezone', event.target.value)} readOnly={!writable || original?.timezone_source === 'MAP'} /><span className="field-help">{original?.timezone_source === 'MAP' ? 'Set from the map position. Pickup and delivery times at this site use this zone.' : 'Filled in from the map once the address is found; until then from the state where it has one zone.'}</span></label><datalist id="timezones"><option value="America/Chicago"/><option value="America/New_York"/><option value="America/Detroit"/><option value="America/Denver"/><option value="America/Los_Angeles"/></datalist>
          {(() => { const facility = form.kind === 'FACILITY'; const need = facility ? ' (required)' : ''; return <>
          <label>Street address{need}<input value={form.address_line} required={facility} maxLength={200} autoComplete="address-line1" placeholder="e.g. 255 E Wilson Ave" onChange={event => change('address_line', event.target.value)} readOnly={!writable} /></label>
          <label>Suite / dock / building (optional)<input value={form.address_line2} maxLength={100} autoComplete="address-line2" placeholder="e.g. Dock 4" onChange={event => change('address_line2', event.target.value)} readOnly={!writable} /></label>
          <div className="form-pair"><label>City{need}<input value={form.city} required={facility} maxLength={100} onChange={event => change('city', event.target.value)} readOnly={!writable} /></label><label>State{need}<input value={form.state} required={facility} maxLength={2} placeholder="IL" onChange={event => change('state', event.target.value.toUpperCase())} readOnly={!writable} /></label></div>
          <label>ZIP{need}<input value={form.postal_code} required={facility} maxLength={10} inputMode="numeric" pattern="[0-9]{5}(-[0-9]{4})?" placeholder="60148" onChange={event => change('postal_code', event.target.value)} readOnly={!writable} /></label>
          </>; })()}
          <p className="field-help" role="status">{mapStatus(form)}</p>
          <p className="field-help">Leave unknown values blank. A city reference is not a warehouse receipt or a verified facility address.</p>
        </>}
        {hasOwnership(kind) && <>
          <label>Ownership<select value={form.ownership} disabled={!writable} onChange={event => change('ownership', event.target.value)}><option value="COMPANY">Company</option><option value="CONTRACTED">Contracted carrier</option></select></label>
          <label>Carrier{form.ownership === 'CONTRACTED' ? ' (required)' : ' (optional)'}<select value={form.carrier_party_id} disabled={!writable} required={form.ownership === 'CONTRACTED'} onChange={event => change('carrier_party_id', event.target.value)}>
            <option value="">No carrier selected</option>
            {carriers.options.map(option => <option key={option.id} value={option.id}>{option.name}{option.active ? '' : ' (inactive)'}</option>)}
          </select></label>
          {carriers.error && <p className="field-help" role="alert">{carriers.error}</p>}
          {kind === 'drivers' && <>
            <label>Pay type<select value={form.pay_type} disabled={!writable} onChange={event => change('pay_type', event.target.value)}><option value="">Not set</option><option value="PER_MILE">Per mile ($)</option><option value="PERCENT">Percent of revenue (%)</option><option value="FLAT_PER_LOAD">Flat per load ($)</option></select></label>
            <label>Pay rate{form.pay_type === 'PER_MILE' ? ' ($ per mile)' : form.pay_type === 'PERCENT' ? ' (%)' : form.pay_type ? ' ($ per load)' : ''}<input type="number" min="0" step="0.0001" max={form.pay_type === 'PERCENT' ? 100 : undefined} value={form.pay_rate} disabled={!writable || !form.pay_type} required={Boolean(form.pay_type)} onChange={event => change('pay_rate', event.target.value)} /></label>
            <p className="field-help">Used for driver earnings on the overview. Leave unset when unknown; earnings then show as not set, never $0.</p>
          </>}
          <p className="field-help">Carriers are parties with the CARRIER role. Add one under Parties first.{kind === 'drivers' ? ' Driver records hold no truck dimensions; assign a vehicle when planning a trip.' : ''}</p>
        </>}
        {hasMeasures(kind) && <>
          {kind === 'vehicles' && <div className="form-pair">
            <label>Equipment profile (optional)<select value={form.profile_id} disabled={!writable} onChange={event => change('profile_id', event.target.value)}>
              <option value="">No profile</option>
              {profiles.options.map(option => <option key={option.id} value={option.id}>{option.name}{option.active ? '' : ' (inactive)'}</option>)}
            </select></label>
            {writable && <button type="button" disabled={!form.profile_id} onClick={copyProfile}>Copy measures from profile</button>}
          </div>}
          <label>Equipment type<select value={form.category} disabled={!writable} onChange={event => change('category', event.target.value)}>{Object.entries(categories).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          <p className="field-help">Nominal length (e.g. 26 ft = 312 in) and internal usable length are separate values. Straight trucks may have any internal length, typically 200–322 in. Blank means unknown. These values do not certify a safe or legal load, and the vehicle type alone does not decide HOS/ELD/CDL rules.</p>
          {/* Cargo fit uses usable cargo space and payload only (plan §5.1). Nominal length and gross
              weights stay stored for compatibility but are not cargo capacity. */}
          <fieldset className="plain-fieldset"><legend>Cargo space and payload</legend>
            {(Object.entries(measures) as [Measure, string][]).filter(([field]) => !LEGACY.includes(field)).map(([field, label]) => <label key={field}>{label}<input type="number" step="0.01" min="0.01" value={form[field]} placeholder="Unknown" onChange={event => change(field, event.target.value)} readOnly={!writable} /></label>)}
          </fieldset>
          <details className="legacy-measures"><summary>Reference measures (not cargo capacity)</summary>
            {LEGACY.map(field => <label key={field}>{measures[field]}<input type="number" step="0.01" min="0.01" value={form[field]} placeholder="Unknown" onChange={event => change(field, event.target.value)} readOnly={!writable} /></label>)}
            <p className="field-help">A 52 ft nominal trailer or a GVWR does not tell the usable space or payload.</p>
          </details>
          <label>Measurement evidence<select value={form.measurement_status} disabled={!writable} onChange={event => change('measurement_status', event.target.value)}>{Object.entries(statuses).filter(([value]) => kind === 'vehicles' || value !== 'UNIT_CONFIRMED').map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          {form.measurement_status !== 'UNVERIFIED' && <div className="form-pair">
            <label>Source<input required maxLength={1000} value={form.measurement_source} placeholder="Spec sheet, URL or who measured" onChange={event => change('measurement_source', event.target.value)} readOnly={!writable} /></label>
            <label>Reviewed on<input required type="date" value={form.reviewed_on} onChange={event => change('reviewed_on', event.target.value)} readOnly={!writable} /></label>
          </div>}
        </>}
        <label>Notes<textarea rows={3} maxLength={2000} value={form.notes} onChange={event => change('notes', event.target.value)} readOnly={!writable} /></label>
        <label className="check-label"><input type="checkbox" checked={form.active} disabled={!writable} onChange={event => change('active', event.target.checked)} />Active in reference lists</label>
        {original && <p className="field-help">{original.origin === 'DEMO_SYNTHETIC' ? 'Synthetic demo record' : 'Manually created'} · Revision {original.version}<br />Saved {new Date(original.updated_at).toLocaleString('en-US', { timeZoneName: 'short' })}</p>}
        <div className="form-actions"><span aria-live="polite">{saving ? 'Saving…' : dirty ? 'Unsaved changes' : original ? 'Saved' : 'Not saved yet'}</span>{writable && <button className="primary" disabled={saving || (!dirty && !!original)}>{saving ? 'Saving…' : 'Save record'}</button>}</div>
      </>}
    </form>}
  </section>;
}

export function ReferencePage({ kind, route, identity }: { kind: Kind; route: Route; identity: Identity }) {
  const [query, setQuery] = useState(route.q);
  const [page, setPage] = useState<Page | null>(null);
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  const [notice, setNotice] = useState('');
  const writable = canWrite(identity, kind);
  function go(changes: Record<string, string>) { return navigate(kind, { q: route.q, inactive: route.inactive ? '1' : '', offset: String(route.offset), ...changes }); }
  useEffect(() => {
    const controller = new AbortController();
    const queryString = new URLSearchParams({ q: route.q, include_inactive: String(route.inactive), offset: String(route.offset), limit: '25' });
    request<Page>(`/references/${kind}?${queryString}`, { signal: controller.signal }).then(result => { setPage(result); setError(''); }).catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [kind, route.q, route.inactive, route.offset, reload]);
  return <>
    <div className="page-heading row-heading"><div><p className="eyebrow">Reference data</p><h1>{labels[kind]}</h1><p className="intro">{intros[kind]}</p></div>
      {writable && <button className="primary" onClick={() => go({ id: 'new' })}>New {kind === 'equipment-profiles' ? 'profile' : singular[kind]}</button>}</div>
    {!writable && <p className="notice">Read-only access. You can search and inspect records.</p>}
    {notice && <p className="success-banner" role="status">{notice}</p>}
    <div className={`reference-layout ${route.id ? 'has-editor' : ''}`}><section className="panel records-panel" aria-label={labels[kind]}>
      <form className="search-row" onSubmit={event => { event.preventDefault(); go({ q: query, offset: '0' }); }}>
        <label className="search-label">Search by name<input value={query} onChange={event => setQuery(event.target.value)} placeholder={`Search ${labels[kind].toLowerCase()}…`} /></label><button>Search</button>
        <label className="check-label"><input type="checkbox" checked={route.inactive} onChange={event => go({ inactive: event.target.checked ? '1' : '', offset: '0' })} />Include inactive</label>
      </form>
      {error ? <div className="error-banner" role="alert">{error}<button onClick={() => setReload(value => value + 1)}>Retry</button></div> : !page ? <p className="pad" role="status">Loading records…</p> : <>
        <div className="table-scroll"><table><thead><tr><th>Name</th><th>{secondHeading[kind]}</th><th>Status</th><th><span className="sr-only">Action</span></th></tr></thead><tbody>{page.items.map(record => <tr key={record.id} className={record.id === route.id ? 'selected-row' : ''}>
          <td><strong>{record.name}</strong><small>{record.origin === 'DEMO_SYNTHETIC' ? 'Synthetic demo' : 'Manual record'}</small></td><td>{secondColumn(kind, record)}</td>
          <td><span className={`status ${record.active ? 'available' : 'pending'}`}>{record.active ? 'Active' : 'Inactive'}</span></td><td><button onClick={() => go({ id: record.id })} aria-label={`Open ${record.name}`}>Open</button></td>
        </tr>)}</tbody></table>{!page.items.length && <div className="empty-state"><h3>No matching records</h3><p>Try another name or include inactive records.</p></div>}</div>
        <div className="pagination"><span>{page.total} record{page.total === 1 ? '' : 's'} · Showing {page.total ? route.offset + 1 : 0}–{Math.min(route.offset + page.limit, page.total)}</span><div><button disabled={!route.offset} onClick={() => go({ offset: String(Math.max(0, route.offset - page.limit)) })}>Previous</button><button disabled={route.offset + page.limit >= page.total} onClick={() => go({ offset: String(route.offset + page.limit) })}>Next</button></div></div>
      </>}
    </section>
    {route.id && <RecordEditor key={`${kind}:${route.id}`} kind={kind} id={route.id} identity={identity} onClose={() => go({ id: '' })} onSaved={record => { setNotice('Saved to the local database.'); setReload(value => value + 1); go({ id: record.id }); }} />}</div>
  </>;
}
