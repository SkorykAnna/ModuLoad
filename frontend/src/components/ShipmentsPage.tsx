import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { actionHeaders, errorMessage, request, type Identity, type RecordData } from '../api/client';
import { navigate, type Route } from '../app/navigation';
import { canWrite } from '../app/permissions';
import { displayZone, formatIn, zoneLabel } from '../app/timeZone';
import { TrackingPanel } from './TrackingPanel';
import { RateconImport } from './RateconImport';
import { FacilityPicker } from './FacilityPicker';
import { DispatchPanel } from './DispatchPanel';
import { rememberRecord, SearchSelect, useRecords } from './SearchSelect';
import { StopConfirmations } from './StopConfirmations';
import { ShipmentDocuments } from './ShipmentDocuments';
import { ShipmentFitPanel } from './ShipmentFitPanel';
import {
  blankCargo, blankShipment, blankStop, draftFrom, evidenceMissing, moveStop, removeStop, shipmentPayload,
  type AppointmentDraft, type ShipmentDetail, type ShipmentDraft,
} from './shipmentModel';

type ListItem = {
  id: string; internal_ref: string; status: string; service_type: string; booking_party: string | null; references: string[];
  pickups: number; deliveries: number; origin: string | null; destination: string | null; first_appointment_utc: string | null; first_appointment_timezone: string | null;
};
const statuses = ['DRAFT', 'BOOKED', 'ACTIVE', 'DELIVERED', 'CLOSED', 'CANCELLED'];
const transitions: Record<string, string[]> = { DRAFT: ['BOOKED', 'CANCELLED'], BOOKED: ['ACTIVE', 'CANCELLED'], ACTIVE: ['DELIVERED'], DELIVERED: ['CLOSED'] };
const services: Record<string, string> = { UNKNOWN: 'Not set', STANDARD: 'Standard load', DIRECT_PARTIAL: 'Direct partial', WAREHOUSE_CONSOLIDATION: 'Warehouse consolidation' };
const refTypes: Record<string, string> = { BROKER_LOAD: 'Broker load #', CUSTOMER: 'Customer ref', PO: 'PO', BOL: 'BOL', PICKUP: 'Pickup #', DELIVERY: 'Delivery #', OTHER: 'Other' };
const kinds: Record<string, string> = { UNKNOWN: 'Not set', EXACT: 'Exact time', WINDOW: 'Window', BY: 'By (deadline)', FCFS: 'FCFS hours' };
const units = ['PALLET', 'PIECE', 'CARTON', 'CRATE', 'OTHER'];
const title = (value: string) => value.charAt(0) + value.slice(1).toLowerCase().replaceAll('_', ' ');
/** A facility appointment in the facility's own zone. */
const when = (iso: string | null, zone: string | null) => formatIn(iso, zone ?? displayZone());

export function ShipmentsPage({ route, identity }: { route: Route; identity: Identity }) {
  return route.id ? <ShipmentEditor id={route.id} identity={identity} /> : <ShipmentList route={route} identity={identity} />;
}

function ShipmentList({ route, identity }: { route: Route; identity: Identity }) {
  const [page, setPage] = useState<{ items: ListItem[]; total: number } | null>(null);
  const [error, setError] = useState('');
  const [query, setQuery] = useState(route.q);
  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({ q: route.q, offset: String(route.offset), limit: '25', ...(route.status ? { status: route.status } : {}) });
    request<{ items: ListItem[]; total: number }>(`/shipments?${params}`, { signal: controller.signal })
      .then(result => { setPage(result); setError(''); })
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [route.q, route.offset, route.status]);
  const search = (event: FormEvent) => { event.preventDefault(); navigate('shipments', { q: query, status: route.status }); };
  return <>
    <p className="eyebrow">Operations</p><h1>Shipments</h1>
    <p className="intro">One record per customer load: several pickups and deliveries stay stops of the same shipment. Search by our number or any reference.</p>
    <form className="search-row" onSubmit={search} role="search">
      <input aria-label="Search shipments" placeholder="ML-000123, broker load, PO, BOL…" value={query} onChange={event => setQuery(event.target.value)} />
      <select aria-label="Status" value={route.status} onChange={event => navigate('shipments', { q: route.q, status: event.target.value })}><option value="">All statuses</option>{statuses.map(status => <option key={status} value={status}>{title(status)}</option>)}</select>
      <button>Search</button>
      {canWrite(identity, 'shipments') && <button type="button" className="primary" onClick={() => navigate('shipments', { id: 'new' })}>New shipment</button>}
    </form>

    {error && <p role="alert" className="error-banner">{error}</p>}
    {!page ? <p role="status">Loading shipments…</p> : <div className="panel table-scroll"><table>
      <thead><tr><th>Shipment</th><th>References</th><th>Booked by</th><th>Route</th><th>First appointment</th><th>Status</th></tr></thead>
      <tbody>{page.items.length === 0 ? <tr><td colSpan={6}>No shipments match.</td></tr> : page.items.map(item => <tr key={item.id} className="clickable" onClick={() => navigate('shipments', { id: item.id })}>
        <td><button className="link-button" onClick={() => navigate('shipments', { id: item.id })}>{item.internal_ref}</button><br /><small>{services[item.service_type]}</small></td>
        <td>{item.references.join(', ') || '—'}</td><td>{item.booking_party ?? 'Not set'}</td>
        <td>{item.origin ?? '?'} → {item.destination ?? '?'}<br /><small>{item.pickups} PU · {item.deliveries} DEL</small></td>
        <td>{when(item.first_appointment_utc, item.first_appointment_timezone)}</td><td><span className={`status-pill status-${item.status.toLowerCase()}`}>{title(item.status)}</span></td>
      </tr>)}</tbody>
    </table></div>}
    {page && page.total > 25 && <div className="pager"><button disabled={route.offset === 0} onClick={() => navigate('shipments', { q: route.q, status: route.status, offset: String(Math.max(0, route.offset - 25)) })}>Previous</button><span>{route.offset + 1}–{Math.min(route.offset + 25, page.total)} of {page.total}</span><button disabled={route.offset + 25 >= page.total} onClick={() => navigate('shipments', { q: route.q, status: route.status, offset: String(route.offset + 25) })}>Next</button></div>}
  </>;
}

function ShipmentEditor({ id, identity }: { id: string; identity: Identity }) {
  const [detail, setDetail] = useState<ShipmentDetail | null>(null);
  const [draft, setDraft] = useState<ShipmentDraft>(blankShipment);
  const [loading, setLoading] = useState(id !== 'new');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState('');
  const [history, setHistory] = useState<{ stop: number; rows: Record<string, string | number | boolean | null>[] } | null>(null);
  const key = useRef(crypto.randomUUID());
  const writer = canWrite(identity, 'shipments');
  const editable = writer && (!detail || ['DRAFT', 'BOOKED', 'ACTIVE'].includes(detail.status));

  useEffect(() => {
    const controller = new AbortController();
    (id === 'new' ? Promise.resolve(null) : request<ShipmentDetail>(`/shipments/${id}`, { signal: controller.signal })).then(loaded => {
      if (loaded) { setDetail(loaded); setDraft(draftFrom(loaded)); }
    }).catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [id]);

  // Unsaved changes: compare with what the server last returned.
  const baseline = useMemo(() => JSON.stringify(detail ? draftFrom(detail) : blankShipment()), [detail]);
  const dirty = JSON.stringify(draft) !== baseline;
  const dirtyRef = useRef(false);
  useEffect(() => { dirtyRef.current = dirty; }, [dirty]);
  useEffect(() => {
    const guard = (event: Event) => { if (dirtyRef.current && !window.confirm('This shipment has unsaved changes. Leave and discard them?')) event.preventDefault(); };
    const unload = (event: BeforeUnloadEvent) => { if (dirtyRef.current) { event.preventDefault(); event.returnValue = ''; } };
    window.addEventListener('moduload:before-navigate', guard);
    window.addEventListener('beforeunload', unload);
    return () => { window.removeEventListener('moduload:before-navigate', guard); window.removeEventListener('beforeunload', unload); };
  }, []);
  const known = useRecords('locations', draft.stops.map(stop => stop.location_id));
  useRecords('parties', [draft.booking_party_id, ...draft.references.map(ref => ref.issuer_party_id)]);
  const knownLocations = draft.stops.map(stop => known.get(stop.location_id)).filter((item): item is RecordData => Boolean(item));

  const update = (next: ShipmentDraft) => { setDraft(next); setSaved(''); key.current = crypto.randomUUID(); };
  /** Reload from the server; typed-in changes are kept, never overwritten. */
  async function refresh() {
    if (!detail) return;
    try { const loaded = await request<ShipmentDetail>(`/shipments/${detail.id}`); setDetail(loaded); if (!dirtyRef.current) setDraft(draftFrom(loaded)); }
    catch (problem) { setError(errorMessage(problem)); }
  }
  function adopt(result: ShipmentDetail) { setDetail(result); if (!dirtyRef.current) setDraft(draftFrom(result)); }
  function discard() { if (detail && window.confirm('Discard your unsaved changes?')) { setDraft(draftFrom(detail)); setSaved(''); } }
  const setStop = (position: number, patch: Partial<ShipmentDraft['stops'][number]>) => update({ ...draft, stops: draft.stops.map((stop, index) => index === position ? { ...stop, ...patch } : stop) });
  const setAppointment = (position: number, patch: Partial<AppointmentDraft>) => setStop(position, { appointment: { ...draft.stops[position].appointment, ...patch } });
  const locationName = (locationId: string) => known.get(locationId)?.name;

  function pickFacility(position: number, location: RecordData) {
    const appointment = draft.stops[position].appointment;
    setStop(position, { location_id: location.id, unresolved_location: '', appointment: { ...appointment, timezone: location.timezone || appointment.timezone || '' } });
  }

  async function submit(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError(''); setSaved('');
    try {
      const result = await request<ShipmentDetail>(id === 'new' ? '/shipments' : `/shipments/${id}`, {
        method: id === 'new' ? 'POST' : 'PUT', headers: actionHeaders(identity, key.current),
        body: JSON.stringify(shipmentPayload(draft, detail?.version)),
      });
      setDetail(result); setDraft(draftFrom(result)); setSaved(`Saved ${result.internal_ref}.`); key.current = crypto.randomUUID();
      if (id === 'new') { dirtyRef.current = false; navigate('shipments', { id: result.id }); }
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  async function transition(status: string) {
    if (!detail) return;
    if (dirty) { setError('Save or discard your changes before changing the status.'); return; }
    if (status === 'CANCELLED' && !window.confirm(`Cancel ${detail.internal_ref}? This cannot be undone.`)) return;
    setBusy(true); setError('');
    try {
      const result = await request<ShipmentDetail>(`/shipments/${detail.id}/status`, { method: 'POST', headers: actionHeaders(identity, crypto.randomUUID()), body: JSON.stringify({ status, version: detail.version }) });
      setDetail(result); setDraft(draftFrom(result)); setSaved(`${result.internal_ref} is now ${title(result.status).toLowerCase()}.`);
      window.scrollTo({ top: 0 });
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  async function cloneShipment() {
    if (!detail) return;
    setBusy(true); setError('');
    try {
      const result = await request<ShipmentDetail>(`/shipments/${detail.id}/clone`, { method: 'POST', headers: actionHeaders(identity, crypto.randomUUID()) });
      navigate('shipments', { id: result.id });
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  async function showHistory(position: number) {
    const stopId = draft.stops[position].id;
    if (!detail || !stopId) return;
    try { setHistory({ stop: position, rows: await request(`/shipments/${detail.id}/stops/${stopId}/appointments`) }); }
    catch (problem) { setError(errorMessage(problem)); }
  }

  if (loading) return <p role="status">Loading shipment…</p>;
  const stopLabel = (position: number) => { const stop = draft.stops[position]; return `${position + 1}. ${stop.stop_type === 'PICKUP' ? 'PU' : 'DEL'} ${locationName(stop.location_id) ?? (stop.unresolved_location || '?')}`; };
  return <>
    <button className="link-button" onClick={() => navigate('shipments')}>&larr; All shipments</button>
    <div className="page-heading"><div><p className="eyebrow">{detail ? title(detail.status) : 'New shipment'}</p><h1>{detail?.internal_ref ?? 'New shipment'}</h1></div>
      {detail && writer && <div className="row-actions">{(transitions[detail.status] ?? []).map(status => <button key={status} className={status === 'CANCELLED' ? '' : 'primary'} title={dirty ? 'Save or discard your changes first' : evidenceMissing(detail, status) ?? undefined} disabled={busy || dirty || (status === 'BOOKED' && detail.readiness.length > 0) || Boolean(evidenceMissing(detail, status))} onClick={() => transition(status)}>{status === 'CANCELLED' ? 'Cancel shipment' : `Mark ${title(status).toLowerCase()}`}</button>)}<button onClick={cloneShipment} disabled={busy}>Clone</button></div>}
    </div>
    {error && <p role="alert" className="error-banner">{error}</p>}
    {saved && <p role="status" className="success-banner">{saved}</p>}
    {dirty && detail && <p role="status" className="notice unsaved-notice">You have unsaved changes. Save them before changing the status or leaving this page.</p>}
    {detail && ['BOOKED', 'ACTIVE', 'DELIVERED'].includes(detail.status) && <StopConfirmations shipment={detail} identity={identity} writable={writer} blocked={dirty} names={known} onChanged={adopt} />}
    {detail && <ShipmentDocuments shipment={detail} identity={identity} writable={writer} names={known} />}
    {detail && detail.readiness.length > 0 && <div className="notice"><strong>Not ready to book yet</strong><ul>{detail.readiness.map(issue => <li key={issue}>{issue}</li>)}</ul></div>}
    {detail && detail.possible_duplicates.length > 0 && <div className="notice warning-notice"><strong>Possible duplicate — please review</strong><p>The same reference exists on: {detail.possible_duplicates.map(dupe => <button key={dupe.shipment_id + dupe.raw_value} className="link-button" onClick={() => navigate('shipments', { id: dupe.shipment_id })}>{dupe.internal_ref} ({refTypes[dupe.ref_type]} {dupe.raw_value})</button>)}</p></div>}
    {detail && <ShipmentFitPanel key={`fit:${detail.id}`} shipment={detail} identity={identity} writable={writer} />}
    {detail && <DispatchPanel shipment={detail} identity={identity} writable={editable || detail.status === 'BOOKED' || detail.status === 'ACTIVE'} onChanged={refresh} />}
    {detail && <TrackingPanel key={`${detail.id}:${detail.version}`} shipmentId={detail.id} status={detail.status} identity={identity} writable={canWrite(identity, 'shipments')} />}
    {!detail && canWrite(identity, 'shipments') && <RateconImport identity={identity} />}
    {!detail && canWrite(identity, 'shipments') && <p className="or-divider"><span>or enter the shipment by hand</span></p>}
    <form className="shipment-form" onSubmit={submit}><fieldset disabled={!editable || busy} className="plain-fieldset">
      <section className="panel"><div className="panel-heading"><h2>Commercial</h2></div><div className="record-form">
        <div className="form-grid">
          <label>Service type<select value={draft.service_type} onChange={event => update({ ...draft, service_type: event.target.value })}>{Object.entries(services).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          <div className="field-block"><span className="field-label">Booked by</span><SearchSelect kind="parties" label="Booked by" emptyLabel="Not set" value={draft.booking_party_id} disabled={!editable || busy} onChange={party => update({ ...draft, booking_party_id: party })} /></div>
          <label>Consolidation allowed<select value={draft.consolidation_permission} onChange={event => update({ ...draft, consolidation_permission: event.target.value as '' })}><option value="">Unknown</option><option value="yes">Yes</option><option value="no">No</option></select></label>
          <label>Booked as<select value={draft.booking_label ?? 'UNKNOWN'} onChange={event => update({ ...draft, booking_label: event.target.value })}><option value="UNKNOWN">Unknown</option><option value="FTL">FTL</option><option value="LTL">LTL</option><option value="PARTIAL">Partial</option></select></label>
          <label>Planned distance (mi)<input type="number" min={0} max={10000} step="0.1" value={draft.planned_distance_mi ?? ''} placeholder="Unknown" onChange={event => update({ ...draft, planned_distance_mi: event.target.value })} />{detail?.distance_source && <small className="field-help">{detail.distance_source === 'DEMO_SYNTHETIC' ? 'Synthetic demo estimate' : detail.distance_source === 'ROUTING_PROVIDER' ? 'From road routing' : 'Manual estimate'}</small>}</label>
          <label>Split allowed<select value={draft.split_permission} onChange={event => update({ ...draft, split_permission: event.target.value as '' })}><option value="">Unknown</option><option value="yes">Yes</option><option value="no">No</option></select></label>
        </div>
        <fieldset><legend>References</legend>
          {draft.references.map((ref, index) => <div className="form-row" key={index}>
            <select aria-label="Reference type" value={ref.ref_type} onChange={event => update({ ...draft, references: draft.references.map((item, i) => i === index ? { ...item, ref_type: event.target.value } : item) })}>{Object.entries(refTypes).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
            <input aria-label="Reference value" required maxLength={100} value={ref.raw_value} onChange={event => update({ ...draft, references: draft.references.map((item, i) => i === index ? { ...item, raw_value: event.target.value } : item) })} />
            <SearchSelect kind="parties" label="Issued by" emptyLabel="Issuer unknown" value={ref.issuer_party_id} disabled={!editable || busy} onChange={party => update({ ...draft, references: draft.references.map((item, i) => i === index ? { ...item, issuer_party_id: party } : item) })} />
            <button type="button" onClick={() => update({ ...draft, references: draft.references.filter((_, i) => i !== index) })}>Remove</button>
          </div>)}
          <button type="button" onClick={() => update({ ...draft, references: [...draft.references, { ref_type: 'BROKER_LOAD', raw_value: '', issuer_party_id: draft.booking_party_id }] })}>Add reference</button>
          <p className="field-help">The same number can exist for different brokers; matching ones are flagged for review, never merged silently.</p>
        </fieldset>
        <label>Notes<textarea maxLength={4000} value={draft.notes} onChange={event => update({ ...draft, notes: event.target.value })} /></label>
      </div></section>

      <section className="panel"><div className="panel-heading"><h2>Stops</h2><div className="row-actions"><button type="button" onClick={() => update({ ...draft, stops: [...draft.stops, blankStop('PICKUP')] })}>Add pickup</button><button type="button" onClick={() => update({ ...draft, stops: [...draft.stops, blankStop('DELIVERY')] })}>Add delivery</button></div></div>
        <ol className="stop-list">{draft.stops.map((stop, position) => <li key={stop.id ?? `new-${position}`} className="stop-card">
          <div className="stop-head"><strong>{stopLabel(position)}</strong><div className="row-actions">
            <button type="button" aria-label="Move up" onClick={() => update(moveStop(draft, position, -1))} disabled={position === 0}>↑</button>
            <button type="button" aria-label="Move down" onClick={() => update(moveStop(draft, position, 1))} disabled={position === draft.stops.length - 1}>↓</button>
            <button type="button" onClick={() => update(removeStop(draft, position))} disabled={draft.stops.length <= 1}>Remove</button></div></div>
          <div className="stop-main">
            <label className="stop-type">Type<select value={stop.stop_type} onChange={event => setStop(position, { stop_type: event.target.value as 'PICKUP' })}><option value="PICKUP">Pickup</option><option value="DELIVERY">Delivery</option></select></label>
            <div className="stop-facility"><span className="field-label">Facility</span>
              <FacilityPicker key={stop.location_id || `empty-${position}`} value={stop.location_id} known={knownLocations} identity={identity} writable={editable}
                onPick={location => { rememberRecord(location); pickFacility(position, location); }} />
              {!stop.location_id && stop.unresolved_location && <p className="field-help">Written on the order: “{stop.unresolved_location}”. Pick or create the facility to save its full address.</p>}
            </div>
          </div>
          <div className="form-grid appointment-grid">
            <label>Appointment<select value={stop.appointment.kind} onChange={event => setAppointment(position, { kind: event.target.value })}>{Object.entries(kinds).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
            {['EXACT', 'WINDOW', 'FCFS'].includes(stop.appointment.kind) && <label>{stop.appointment.kind === 'EXACT' ? 'Time' : 'From'}<input type="datetime-local" required value={stop.appointment.local_start} onChange={event => setAppointment(position, { local_start: event.target.value })} /></label>}
            {['WINDOW', 'FCFS', 'BY'].includes(stop.appointment.kind) && <label>{stop.appointment.kind === 'BY' ? 'By' : 'To'}<input type="datetime-local" required value={stop.appointment.local_end} onChange={event => setAppointment(position, { local_end: event.target.value })} /></label>}
            {stop.appointment.kind !== 'UNKNOWN' && (known.get(stop.location_id)?.timezone
              ? <p className="zone-note">Facility time zone<br /><strong>{zoneLabel(String(known.get(stop.location_id)?.timezone))}</strong>{known.get(stop.location_id)?.timezone_source === 'MAP' ? ' · from the map' : ''}</p>
              : <label>Facility time zone<input required list="shipment-zones" value={stop.appointment.timezone} onChange={event => setAppointment(position, { timezone: event.target.value })} /></label>)}
            <label>As written<input maxLength={200} value={stop.appointment.raw} placeholder="e.g. by 1pm, 12-15" onChange={event => setAppointment(position, { raw: event.target.value })} /></label>
            {stop.id && <label>Reason for change<input maxLength={300} value={stop.appointment.reason} placeholder="Only if you change it" onChange={event => setAppointment(position, { reason: event.target.value })} /></label>}
          </div>
          {stop.id && (stop.revisions ?? 0) > 1 && <button type="button" className="link-button" onClick={() => showHistory(position)}>Appointment history ({stop.revisions} revisions)</button>}
          {history?.stop === position && <table className="history-table"><thead><tr><th>Rev.</th><th>Kind</th><th>From</th><th>To</th><th>Zone</th><th>Reason</th><th>Current</th></tr></thead><tbody>{history.rows.map(row => <tr key={String(row.revision)}><td>{row.revision}</td><td>{kinds[String(row.kind)]}</td><td>{row.local_start ?? '—'}</td><td>{row.local_end ?? '—'}</td><td>{row.timezone ?? '—'}</td><td>{row.reason ?? ''}</td><td>{row.active ? 'Yes' : ''}</td></tr>)}</tbody></table>}
          <details className="stop-more"><summary>More stop details</summary><div className="form-grid">
            {!stop.location_id && <label>Place as written (if the facility is unknown)<input maxLength={300} value={stop.unresolved_location} placeholder="e.g. Chicago area warehouse TBD" onChange={event => setStop(position, { unresolved_location: event.target.value })} /></label>}
            <label>Expected time on site (min)<input type="number" min={0} max={1440} value={stop.service_duration_min} placeholder="Unknown" onChange={event => setStop(position, { service_duration_min: event.target.value })} /></label>
          </div><label>Instructions<textarea maxLength={2000} value={stop.instructions} onChange={event => setStop(position, { instructions: event.target.value })} /></label></details>
        </li>)}</ol>
        <datalist id="shipment-zones"><option value="America/Chicago" /><option value="America/New_York" /><option value="America/Detroit" /><option value="America/Denver" /><option value="America/Los_Angeles" /></datalist>
      </section>

      <section className="panel"><div className="panel-heading"><h2>Cargo</h2><button type="button" onClick={() => update({ ...draft, cargo_lines: [...draft.cargo_lines, blankCargo(Math.max(0, draft.stops.findIndex(stop => stop.stop_type === 'PICKUP')), Math.max(0, draft.stops.map(stop => stop.stop_type).lastIndexOf('DELIVERY')))] })}>Add cargo line</button></div>
        <div className="record-form">{draft.cargo_lines.length === 0 && <p className="field-help">No cargo lines yet.</p>}
          {draft.cargo_lines.map((line, index) => { const set = (patch: Partial<typeof line>) => update({ ...draft, cargo_lines: draft.cargo_lines.map((item, i) => i === index ? { ...item, ...patch } : item) }); return <fieldset key={index}><legend>Line {index + 1}</legend><div className="form-grid">
            <label>From pickup<select value={line.pickup_stop} onChange={event => set({ pickup_stop: Number(event.target.value) })}>{draft.stops.map((stop, position) => stop.stop_type === 'PICKUP' && <option key={position} value={position}>{stopLabel(position)}</option>)}</select></label>
            <label>To delivery<select value={line.delivery_stop} onChange={event => set({ delivery_stop: Number(event.target.value) })}>{draft.stops.map((stop, position) => stop.stop_type === 'DELIVERY' && <option key={position} value={position}>{stopLabel(position)}</option>)}</select></label>
            <label>Commodity<input maxLength={200} value={line.commodity} onChange={event => set({ commodity: event.target.value })} /></label>
            <label>Quantity<input type="number" min={0} step="0.01" value={line.quantity} placeholder="Unknown" onChange={event => set({ quantity: event.target.value })} /></label>
            <label>Unit<select value={line.quantity_unit} onChange={event => set({ quantity_unit: event.target.value })}>{units.map(unit => <option key={unit} value={unit}>{title(unit)}</option>)}</select></label>
            <label>Pallets<input type="number" min={0} step="0.01" value={line.pallets} placeholder="Unknown" onChange={event => set({ pallets: event.target.value })} /></label>
            <label>Floor spots<input type="number" min={0} step="0.01" value={line.floor_spots} placeholder="Unknown" onChange={event => set({ floor_spots: event.target.value })} /></label>
            <label>Linear in<input type="number" min={0} step="0.01" value={line.linear_in} placeholder="Unknown" onChange={event => set({ linear_in: event.target.value })} /></label>
            <label>Weight (lb)<input type="number" min={0} step="0.01" value={line.weight_lb} placeholder="Unknown" onChange={event => set({ weight_lb: event.target.value })} /></label>
            <label>Piece L × W × H (in)<span className="dims-row"><input aria-label="Piece length (in)" type="number" min={0} step="0.1" value={line.piece_length_in ?? ''} placeholder="L" onChange={event => set({ piece_length_in: event.target.value })} /><input aria-label="Piece width (in)" type="number" min={0} step="0.1" value={line.piece_width_in ?? ''} placeholder="W" onChange={event => set({ piece_width_in: event.target.value })} /><input aria-label="Piece height (in)" type="number" min={0} step="0.1" value={line.piece_height_in ?? ''} placeholder="H" onChange={event => set({ piece_height_in: event.target.value })} /></span></label>
            <label>Stackable<select value={line.stackable} onChange={event => set({ stackable: event.target.value as '' })}><option value="">Unknown</option><option value="yes">Yes</option><option value="no">No</option></select></label>
            <label>As written<input maxLength={200} value={line.raw_quantity} placeholder="e.g. 4 plts 40ft" onChange={event => set({ raw_quantity: event.target.value })} /></label>
          </div><button type="button" onClick={() => update({ ...draft, cargo_lines: draft.cargo_lines.filter((_, i) => i !== index) })}>Remove line</button></fieldset>; })}
          <p className="field-help">Blank means unknown. Quantities are never summed or guessed across pickups.</p>
        </div>
      </section>
      {editable && <div className="form-actions sticky-actions"><span>{detail ? `Version ${detail.version}` : 'Not saved yet'}</span>{detail && dirty && <button type="button" onClick={discard} disabled={busy}>Discard changes</button>}<button className="primary" disabled={busy || (Boolean(detail) && !dirty)}>{busy ? 'Saving…' : detail ? (dirty ? 'Save changes' : 'Saved') : 'Create shipment'}</button></div>}
    </fieldset></form>
  </>;
}
