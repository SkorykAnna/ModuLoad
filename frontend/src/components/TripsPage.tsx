import { useEffect, useState, type FormEvent } from 'react';
import { actionHeaders, errorMessage, request, type Identity, type Page, type RecordData } from '../api/client';
import { navigate, type Route } from '../app/navigation';
import { TripExecutionPanel } from './TripExecutionPanel';
import { TripPlanPanel } from './TripPlanPanel';
import { canWrite } from '../app/permissions';
import { displayZone, formatIn } from '../app/timeZone';
import { COMMITMENT, number, REASONS, share, TRIP_NEXT, TRIP_STATUS, type Trip } from './tripModel';

type ListItem = Pick<Trip, 'id' | 'trip_number' | 'status' | 'vehicle' | 'driver' | 'load'> & { confirmed: number; tentative: number; references: string[] };
/** A stop's appointment in the facility's own zone. */
const when = (iso: string | null, zone: string | null) => (iso ? formatIn(iso, zone ?? displayZone()) : 'No time');

export function useFleet() {
  const [drivers, setDrivers] = useState<RecordData[]>([]);
  const [vehicles, setVehicles] = useState<RecordData[]>([]);
  useEffect(() => {
    const controller = new AbortController();
    Promise.all([request<Page>('/references/drivers?limit=100', { signal: controller.signal }), request<Page>('/references/vehicles?limit=100', { signal: controller.signal })])
      .then(([d, v]) => { setDrivers(d.items); setVehicles(v.items); }).catch(() => { /* lists stay empty */ });
    return () => controller.abort();
  }, []);
  return { drivers, vehicles };
}

/** Recovery / reassignment after dispatch: who takes the load, why, where. */
export function DriverChangeForm({ trip, identity, onDone }: { trip: Trip; identity: Identity; onDone: (trip: Trip) => void }) {
  const { drivers, vehicles } = useFleet();
  const [form, setForm] = useState({ to_driver_id: '', to_vehicle_id: '', reason: 'BREAKDOWN', location_text: '', notes: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError('');
    try {
      onDone(await request<Trip>(`/trips/${trip.id}/driver-changes`, {
        method: 'POST', headers: actionHeaders(identity),
        body: JSON.stringify({ reason: form.reason, to_driver_id: form.to_driver_id || null, to_vehicle_id: form.to_vehicle_id || null, location_text: form.location_text || null, notes: form.notes || null }),
      }));
      setForm({ ...form, to_driver_id: '', to_vehicle_id: '', location_text: '', notes: '' });
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  return <form className="driver-change" onSubmit={submit}>
    <h3>Change driver or truck</h3>
    {error && <p role="alert" className="error-banner">{error}</p>}
    <div className="form-grid">
      <label>Reason<select value={form.reason} onChange={event => setForm({ ...form, reason: event.target.value })}>{Object.entries(REASONS).map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select></label>
      <label>New driver<select value={form.to_driver_id} onChange={event => setForm({ ...form, to_driver_id: event.target.value })}><option value="">Keep {trip.driver?.name ?? 'none'}</option>{drivers.filter(d => d.id !== trip.driver?.id).map(d => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label>
      <label>New truck<select value={form.to_vehicle_id} onChange={event => setForm({ ...form, to_vehicle_id: event.target.value })}><option value="">Keep {trip.vehicle?.name ?? 'none'}</option>{vehicles.filter(v => v.id !== trip.vehicle?.id).map(v => <option key={v.id} value={v.id}>{v.name}</option>)}</select></label>
      <label>Where the handover happens<input maxLength={300} value={form.location_text} placeholder="e.g. I-94 MM 210, Kalamazoo MI" onChange={event => setForm({ ...form, location_text: event.target.value })} /></label>
    </div>
    <label>Notes<textarea maxLength={2000} value={form.notes} onChange={event => setForm({ ...form, notes: event.target.value })} /></label>
    <div className="row-actions"><button className="primary" disabled={busy || (!form.to_driver_id && !form.to_vehicle_id)}>{busy ? 'Saving…' : 'Record the change'}</button></div>
  </form>;
}

export function LoadBars({ trip }: { trip: Trip }) {
  const { load } = trip;
  const rows: [string, keyof Trip['load']['confirmed'], string | null, string][] = [
    ['Floor spots', 'floor_spots', load.capacity.floor_spots, ''], ['Weight', 'weight_lb', load.capacity.payload_lb, ' lb'], ['Pallets', 'pallets', null, ''],
  ];
  return <div className="load-bars">
    {rows.map(([label, key, capacity, unit]) => {
      const confirmed = share(load.confirmed[key], capacity), planned = share(load.with_tentative[key], capacity);
      return <div key={key} className="load-row">
        <span className="load-label">{label}</span>
        <div className="load-track" aria-hidden="true">{confirmed !== null && <span className="load-confirmed" style={{ width: `${Math.min(confirmed, 100)}%` }} />}{planned !== null && confirmed !== null && planned > confirmed && <span className="load-planned" style={{ width: `${Math.min(planned, 100) - Math.min(confirmed, 100)}%` }} />}</div>
        <span className="load-value">{number(load.confirmed[key])}{unit} confirmed · {number(load.with_tentative[key])}{unit} with planned{capacity ? ` / ${number(capacity)}${unit}` : ' · capacity unknown'}</span>
      </div>;
    })}
    {(load.over_capacity_confirmed.length > 0 || load.over_capacity_with_tentative.length > 0) && <p role="alert" className="error-banner">{load.over_capacity_confirmed.length ? `Confirmed loads exceed the truck: ${load.over_capacity_confirmed.join(', ').toLowerCase()}.` : `Only fits without the planned loads (${load.over_capacity_with_tentative.join(', ').toLowerCase()}).`}</p>}
    {load.shipments_with_unknown_quantities > 0 && <p className="field-help">Some shipments have unknown pallets, spots or weight — totals count only what is known.</p>}
  </div>;
}

export function TripsPage({ route, identity }: { route: Route; identity: Identity }) {
  return route.id ? <TripDetail id={route.id} identity={identity} /> : <TripList identity={identity} />;
}

function TripList({ identity }: { identity: Identity }) {
  const [items, setItems] = useState<ListItem[] | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    request<{ items: ListItem[] }>('/trips?limit=50', { signal: controller.signal }).then(page => setItems(page.items))
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, []);
  async function create() {
    try { const trip = await request<Trip>('/trips', { method: 'POST', headers: actionHeaders(identity), body: '{}' }); navigate('trips', { id: trip.id }); }
    catch (problem) { setError(errorMessage(problem)); }
  }
  return <>
    <div className="page-heading"><div><p className="eyebrow">Operations</p><h1>Trips</h1></div>
      {canWrite(identity, 'shipments') && <button className="primary" onClick={create}>New trip</button>}</div>
    <p className="intro">A trip is one truck run. Each rate confirmation stays its own shipment; partials and consolidations ride together here, confirmed or planned.</p>
    {error && <p role="alert" className="error-banner">{error}</p>}
    {!items ? <p role="status">Loading trips…</p> : <div className="panel table-scroll"><table>
      <thead><tr><th>Trip</th><th>Truck / driver</th><th>Shipments</th><th>Spots</th><th>Weight</th><th>Status</th></tr></thead>
      <tbody>{items.length === 0 ? <tr><td colSpan={6}>No trips yet. Create one, or import several rate cons on “New shipment”.</td></tr> : items.map(item => <tr key={item.id} className="clickable" onClick={() => navigate('trips', { id: item.id })}>
        <td><button className="link-button" onClick={() => navigate('trips', { id: item.id })}>{item.trip_number}</button></td>
        <td>{item.vehicle?.name ?? 'No truck'}<br /><small>{item.driver?.name ?? 'No driver'}</small></td>
        <td>{item.references.join(', ') || '—'}<br /><small>{item.confirmed} confirmed{item.tentative ? ` · ${item.tentative} planned` : ''}</small></td>
        <td>{number(item.load.confirmed.floor_spots)}{item.load.capacity.floor_spots ? ` / ${number(item.load.capacity.floor_spots)}` : ''}</td>
        <td>{number(item.load.confirmed.weight_lb)} lb</td>
        <td><span className={`status-pill trip-${item.status.toLowerCase()}`}>{TRIP_STATUS[item.status]}</span></td>
      </tr>)}</tbody></table></div>}
  </>;
}

function TripDetail({ id, identity }: { id: string; identity: Identity }) {
  const [trip, setTrip] = useState<Trip | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [search, setSearch] = useState('');
  const [found, setFound] = useState<{ id: string; internal_ref: string; references: string[]; status: string }[]>([]);
  const [commitment, setCommitment] = useState<'CONFIRMED' | 'TENTATIVE'>('CONFIRMED');
  const { drivers, vehicles } = useFleet();
  const writable = canWrite(identity, 'shipments');

  useEffect(() => {
    const controller = new AbortController();
    request<Trip>(`/trips/${id}`, { signal: controller.signal }).then(setTrip).catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [id]);

  async function act(path: string, method: string, body?: unknown) {
    setBusy(true); setError('');
    try { setTrip(await request<Trip>(path, { method, headers: actionHeaders(identity), ...(body === undefined ? {} : { body: JSON.stringify(body) }) })); }
    catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  async function find(event: FormEvent) {
    event.preventDefault();
    try { setFound((await request<{ items: typeof found }>(`/shipments?limit=10&q=${encodeURIComponent(search)}`)).items.filter(item => ['DRAFT', 'BOOKED', 'ACTIVE'].includes(item.status))); }
    catch (problem) { setError(errorMessage(problem)); }
  }

  if (!trip) return error ? <p role="alert" className="error-banner">{error}</p> : <p role="status">Loading trip…</p>;
  const open = ['PLANNED', 'DISPATCHED', 'IN_PROGRESS'].includes(trip.status);
  return <>
    <button className="link-button" onClick={() => navigate('trips')}>&larr; All trips</button>
    <div className="page-heading"><div><p className="eyebrow">{TRIP_STATUS[trip.status]}</p><h1>{trip.trip_number}</h1></div>
      {writable && <div className="row-actions">{(TRIP_NEXT[trip.status] ?? []).map(status => <button key={status} className={status === 'CANCELLED' || status === 'PLANNED' ? '' : 'primary'} disabled={busy}
        onClick={() => (status !== 'CANCELLED' || window.confirm(`Cancel ${trip.trip_number}? Shipments stay as they are.`)) && act(`/trips/${trip.id}`, 'PATCH', { version: trip.version, status })}>
        {status === 'PLANNED' ? 'Back to planned' : status === 'CANCELLED' ? 'Cancel trip' : status === 'DISPATCHED' ? 'Dispatch' : status === 'IN_PROGRESS' ? 'Start' : 'Complete'}</button>)}</div>}
    </div>
    {error && <p role="alert" className="error-banner">{error}</p>}

    <section className="panel"><div className="panel-heading"><h2>Truck and driver</h2></div><div className="record-form">
      {trip.status === 'PLANNED' && writable ? <div className="form-grid">
        <label>Truck<select value={trip.vehicle?.id ?? ''} disabled={busy} onChange={event => act(`/trips/${trip.id}`, 'PATCH', { version: trip.version, vehicle_id: event.target.value || null })}><option value="">Not assigned</option>{vehicles.map(v => <option key={v.id} value={v.id}>{v.name} · {String(v.category ?? '').toLowerCase().replaceAll('_', ' ')}</option>)}</select></label>
        <label>Driver<select value={trip.driver?.id ?? ''} disabled={busy} onChange={event => act(`/trips/${trip.id}`, 'PATCH', { version: trip.version, driver_id: event.target.value || null })}><option value="">Not assigned</option>{drivers.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label>
      </div> : <p><strong>{trip.vehicle?.name ?? 'No truck'}</strong> · {trip.driver?.name ?? 'No driver'}</p>}
      <TripMiles trip={trip} writable={writable && trip.status !== 'CANCELLED'} busy={busy} onSave={miles => act(`/trips/${trip.id}`, 'PATCH', { version: trip.version, miles })} />
      {trip.status !== 'PLANNED' && open && writable && <DriverChangeForm trip={trip} identity={identity} onDone={setTrip} />}
      {trip.driver_changes.length > 0 && <><h3>Driver and truck changes</h3><table className="history-table"><thead><tr><th>When</th><th>Reason</th><th>From</th><th>To</th><th>Where</th><th>Notes</th></tr></thead>
        <tbody>{trip.driver_changes.map(change => <tr key={change.occurred_at + change.reason}><td>{formatIn(change.occurred_at, displayZone())}</td><td>{REASONS[change.reason]}</td><td>{change.from_driver ?? '—'}</td><td>{change.to_driver ?? '—'}</td><td>{change.location_text ?? ''}</td><td>{change.notes ?? ''}</td></tr>)}</tbody></table></>}
    </div></section>

    <section className="panel"><div className="panel-heading"><h2>Load on the truck</h2></div><div className="record-form"><LoadBars trip={trip} />
      <p className="legend"><span className="dot load-confirmed" /> Confirmed <span className="dot load-planned" /> Planned (may not go)</p></div></section>

    <section className="panel"><div className="panel-heading"><h2>Shipments ({trip.shipments.length})</h2></div>
      <div className="table-scroll"><table><thead><tr><th>Shipment</th><th>References</th><th>Pallets</th><th>Spots</th><th>Weight</th><th>On the truck</th><th /></tr></thead>
        <tbody>{trip.shipments.length === 0 ? <tr><td colSpan={7}>No shipments yet.</td></tr> : trip.shipments.map(row => <tr key={row.shipment_id} className={row.commitment === 'TENTATIVE' ? 'tentative-row' : ''}>
          <td><button className="link-button" onClick={() => navigate('shipments', { id: row.shipment_id })}>{row.internal_ref}</button><br /><small>{row.status.toLowerCase()}</small></td>
          <td>{row.references.join(', ') || '—'}</td><td>{number(row.load.pallets)}</td><td>{number(row.load.floor_spots)}</td><td>{number(row.load.weight_lb)} lb</td>
          <td>{writable && open ? <select aria-label={`Commitment of ${row.internal_ref}`} value={row.commitment} disabled={busy} onChange={event => act(`/trips/${trip.id}/shipments/${row.shipment_id}`, 'PATCH', { commitment: event.target.value })}>{Object.entries(COMMITMENT).map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select> : COMMITMENT[row.commitment]}</td>
          <td>{writable && open && <button disabled={busy} onClick={() => act(`/trips/${trip.id}/shipments/${row.shipment_id}`, 'DELETE')}>Remove</button>}</td>
        </tr>)}</tbody></table></div>
      {writable && open && <form className="record-form" onSubmit={find}><div className="search-row">
        <input aria-label="Find shipment to add" placeholder="Find a shipment to add: ML-…, load #, PO" value={search} onChange={event => setSearch(event.target.value)} />
        <select aria-label="Commitment" value={commitment} onChange={event => setCommitment(event.target.value as 'CONFIRMED')}>{Object.entries(COMMITMENT).map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select>
        <button>Find</button></div>
        {found.length > 0 && <ul className="facility-results">{found.map(item => <li key={item.id}><button type="button" disabled={busy} onClick={() => { void act(`/trips/${trip.id}/shipments`, 'POST', { shipment_id: item.id, commitment }); setFound([]); setSearch(''); }}>
          <strong>{item.internal_ref}</strong><span>{item.references.join(', ')} · {item.status.toLowerCase()}</span></button></li>)}</ul>}
      </form>}
    </section>

    <TripPlanPanel key={`${trip.id}:${trip.status}`} tripId={trip.id} identity={identity} writable={writable} onChanged={() => { request<Trip>(`/trips/${id}`).then(setTrip).catch(problem => setError(errorMessage(problem))); }} />
    <TripExecutionPanel tripId={trip.id} identity={identity} writable={writable} revision={trip.version} onChanged={() => { request<Trip>(`/trips/${id}`).then(setTrip).catch(problem => setError(errorMessage(problem))); }} />

    <section className="panel"><div className="panel-heading"><h2>Shipment stops in time order</h2></div>
      <ol className="trip-stops">{trip.stops.map((stop, index) => <li key={index} className={stop.commitment === 'TENTATIVE' ? 'tentative-row' : ''}>
        <span className={`stop-badge ${stop.stop_type === 'PICKUP' ? 'pu' : 'del'}`}>{stop.stop_type === 'PICKUP' ? 'PU' : 'DEL'}</span>
        <span><strong>{stop.place ?? 'Unknown place'}</strong>{stop.city ? ` · ${stop.city}` : ''}<br /><small>{stop.shipment_ref} · {when(stop.appointment_utc, stop.timezone)}{stop.commitment === 'TENTATIVE' ? ' · planned' : ''}</small></span>
      </li>)}</ol>
    </section>
  </>;
}

/** Total truck miles of the run (deadhead included) — per-mile driver pay uses this. */
function TripMiles({ trip, writable, busy, onSave }: { trip: Trip; writable: boolean; busy: boolean; onSave: (miles: string | null) => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  const shown = trip.miles ? `${Number(trip.miles).toLocaleString('en-US')} mi` : 'not entered — driver pay uses the loads\' miles';
  if (draft === null) return <p className="trip-miles">Trip miles: <strong>{shown}</strong>{writable && <button type="button" className="link-button" onClick={() => setDraft(trip.miles ? String(Number(trip.miles)) : '')}>{trip.miles ? 'Edit' : 'Enter'}</button>}</p>;
  return <form className="form-grid" onSubmit={event => { event.preventDefault(); onSave(draft.trim() === '' ? null : Number(draft).toFixed(1)); setDraft(null); }}>
    <label>Trip miles (all driven)<input autoFocus type="number" min={0} max={20000} step="0.1" value={draft} onChange={event => setDraft(event.target.value)} /></label>
    <div className="align-end row-actions"><button className="primary" disabled={busy}>Save</button><button type="button" onClick={() => setDraft(null)}>Cancel</button></div>
  </form>;
}
