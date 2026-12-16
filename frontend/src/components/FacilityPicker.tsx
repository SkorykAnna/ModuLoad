import { useEffect, useState } from 'react';
import { actionHeaders, errorMessage, request, type Identity, type Page, type RecordData } from '../api/client';
import { SPLIT_TIMEZONE_STATES, STATE_TIMEZONES, US_STATES } from '../app/usStates';

type NewFacility = { name: string; address_line: string; address_line2: string; city: string; state: string; postal_code: string; timezone: string };
const blank: NewFacility = { name: '', address_line: '', address_line2: '', city: '', state: '', postal_code: '', timezone: '' };

export function addressText(location: RecordData | undefined): string {
  if (!location) return '';
  const street = [location.address_line, location.address_line2].filter(Boolean).join(', ');
  const place = [location.city, [location.state, location.postal_code].filter(Boolean).join(' ')].filter(Boolean).join(', ');
  return [street, place].filter(Boolean).join(', ');
}

/** Facility of a stop: pick an existing one by name/street/city/ZIP, or create it with its full address. */
export function FacilityPicker({ value, known, identity, writable, onPick }: {
  value: string; known: RecordData[]; identity: Identity; writable: boolean;
  onPick: (location: RecordData) => void;
}) {
  const [fetched, setFetched] = useState<RecordData | null>(null);
  const current = known.find(item => item.id === value) ?? (fetched?.id === value ? fetched : undefined);
  const [open, setOpen] = useState(!value);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<RecordData[]>([]);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState<NewFacility>(blank);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!value || known.some(item => item.id === value)) return;
    const controller = new AbortController();
    request<RecordData>(`/references/locations/${value}`, { signal: controller.signal }).then(setFetched).catch(() => { /* shown as search */ });
    return () => controller.abort();
  }, [value, known]);

  useEffect(() => {
    if (!open || creating) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      request<Page>(`/references/locations?limit=10&q=${encodeURIComponent(query.trim())}`, { signal: controller.signal })
        .then(page => setResults(page.items)).catch(() => { /* typing continues */ });
    }, 250);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [open, creating, query]);

  const set = (patch: Partial<NewFacility>) => setForm(current => {
    const next = { ...current, ...patch };
    if (patch.state !== undefined && !current.timezone) next.timezone = STATE_TIMEZONES[patch.state] ?? '';
    return next;
  });

  async function save() {
    setError('');
    if (!(form.name.trim() && form.address_line.trim() && form.city.trim() && form.state && /^\d{5}(-\d{4})?$/.test(form.postal_code.trim()))) {
      setError('Name, street, city, state and a 5-digit ZIP are required.'); return;
    }
    setBusy(true);
    try {
      const created = await request<RecordData>('/references/locations', {
        method: 'POST', headers: actionHeaders(identity, crypto.randomUUID()),
        body: JSON.stringify({ name: form.name.trim(), kind: 'FACILITY', address_line: form.address_line.trim(), address_line2: form.address_line2.trim() || null, city: form.city.trim(), state: form.state, postal_code: form.postal_code.trim(), timezone: form.timezone || null }),
      });
      onPick(created); setCreating(false); setOpen(false); setForm(blank);
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }

  if (!open && value && !current) return <p role="status" className="field-help">Loading facility…</p>;
  if (!open && current) return <div className="facility-card">
    <div><strong>{current.name}</strong><span>{addressText(current) || 'No street address'}</span>
      <small className={current.mappable ? 'map-ok' : 'map-missing'}>{current.mappable ? 'On the map' : 'Not on the map — complete the address in Locations'}</small></div>
    {writable && <button type="button" onClick={() => setOpen(true)}>Change</button>}
  </div>;

  // Enter inside this nested form must not submit the shipment form around it.
  if (creating) return <fieldset className="facility-new" onKeyDown={event => { if (event.key === 'Enter') event.preventDefault(); }}><legend>New facility</legend>
    {error && <p role="alert" className="error-banner">{error}</p>}
    <div className="form-grid">
      <label className="wide">Facility name<input value={form.name} maxLength={200} placeholder="e.g. Acme DC Lombard" onChange={event => set({ name: event.target.value })} /></label>
      <label className="wide">Street address<input value={form.address_line} maxLength={200} autoComplete="address-line1" onChange={event => set({ address_line: event.target.value })} /></label>
      <label>Suite / dock<input value={form.address_line2} maxLength={100} autoComplete="address-line2" onChange={event => set({ address_line2: event.target.value })} /></label>
      <label>City<input value={form.city} maxLength={100} onChange={event => set({ city: event.target.value })} /></label>
      <label>State<select value={form.state} onChange={event => set({ state: event.target.value })}><option value="">—</option>{US_STATES.map(code => <option key={code} value={code}>{code}</option>)}</select></label>
      <label>ZIP<input value={form.postal_code} maxLength={10} inputMode="numeric" onChange={event => set({ postal_code: event.target.value })} /></label>
      <label>Time zone<input value={form.timezone} list="shipment-zones" onChange={event => set({ timezone: event.target.value })} /></label>
    </div>
    {SPLIT_TIMEZONE_STATES.has(form.state) && <p className="field-help">{form.state} spans two time zones — check it.</p>}
    <div className="row-actions"><button type="button" className="primary" disabled={busy} onClick={save}>{busy ? 'Saving…' : 'Save facility'}</button><button type="button" onClick={() => setCreating(false)}>Back to search</button></div>
  </fieldset>;

  return <div className="facility-search">
    <input aria-label="Find facility" onKeyDown={event => { if (event.key === 'Enter') event.preventDefault(); }} placeholder="Search facility by name, street, city or ZIP" value={query} onChange={event => setQuery(event.target.value)} disabled={!writable} />
    <ul className="facility-results">{results.map(item => <li key={item.id}><button type="button" onClick={() => { onPick(item); setOpen(false); }}>
      <strong>{item.name}</strong><span>{addressText(item) || `${item.kind === 'CITY' ? 'City only' : 'No address'}`}</span></button></li>)}
      {results.length === 0 && <li className="field-help">No facility found.</li>}</ul>
    {writable && <div className="row-actions"><button type="button" onClick={() => { setCreating(true); set({ name: query }); }}>+ New facility</button>{current && <button type="button" onClick={() => setOpen(false)}>Cancel</button>}</div>}
  </div>;
}
