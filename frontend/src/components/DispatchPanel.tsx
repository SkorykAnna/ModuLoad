import { useEffect, useState, type FormEvent } from 'react';
import { actionHeaders, errorMessage, request, type Identity } from '../api/client';
import { navigate } from '../app/navigation';
import { CHARGE_KIND, COMMITMENT, MILES_SOURCE, money, TRIP_STATUS, type Dispatch, type Trip } from './tripModel';
import { DriverChangeForm, LoadBars } from './TripsPage';
import type { ShipmentDetail } from './shipmentModel';

type OpenTrip = { id: string; trip_number: string; status: string; vehicle: { name: string } | null; references: string[] };

/** Everything a dispatcher does to a booked load: trip, confirmed vs planned, driver swap, rate lines, TONU. */
export function DispatchPanel({ shipment, identity, writable, onChanged }: { shipment: ShipmentDetail; identity: Identity; writable: boolean; onChanged: () => void }) {
  const [data, setData] = useState<Dispatch | null>(null);
  const [trips, setTrips] = useState<OpenTrip[]>([]);
  const [target, setTarget] = useState('');
  const [commitment, setCommitment] = useState<'CONFIRMED' | 'TENTATIVE'>('CONFIRMED');
  const [charge, setCharge] = useState({ kind: 'ACCESSORIAL', label: '', amount: '' });
  const [tonu, setTonu] = useState({ open: false, amount: '', notes: '' });
  const [swap, setSwap] = useState(false);
  const [milesDraft, setMilesDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    request<Dispatch>(`/shipments/${shipment.id}/dispatch`, { signal: controller.signal }).then(setData)
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    if (writable) request<{ items: OpenTrip[] }>('/trips?limit=50', { signal: controller.signal })
      .then(page => setTrips(page.items.filter(trip => ['PLANNED', 'DISPATCHED', 'IN_PROGRESS'].includes(trip.status)))).catch(() => { /* optional */ });
    return () => controller.abort();
  }, [shipment.id, shipment.version, writable]);

  async function call<T>(path: string, method: string, body?: unknown): Promise<T | null> {
    setBusy(true); setError('');
    try { return await request<T>(path, { method, headers: actionHeaders(identity), ...(body === undefined ? {} : { body: JSON.stringify(body) }) }); }
    catch (problem) { setError(errorMessage(problem)); return null; }
    finally { setBusy(false); }
  }
  useEffect(() => {
    const refresh = (event: Event) => {
      if ((event as CustomEvent<string>).detail !== shipment.id) return;
      request<Dispatch>(`/shipments/${shipment.id}/dispatch`).then(setData).catch(() => { /* panel keeps last data */ });
    };
    window.addEventListener('moduload:miles-changed', refresh);
    return () => window.removeEventListener('moduload:miles-changed', refresh);
  }, [shipment.id]);
  const reload = async () => { const next = await call<Dispatch>(`/shipments/${shipment.id}/dispatch`, 'GET'); if (next) setData(next); };

  async function saveMiles(event: FormEvent) {
    event.preventDefault();
    const value = milesDraft?.trim() ?? '';
    const next = await call<Dispatch>(`/shipments/${shipment.id}/miles`, 'PUT', { miles: value === '' ? null : Number(value).toFixed(1), source: 'MANUAL' });
    if (next) { setData(next); setMilesDraft(null); }
  }

  async function addToTrip() {
    const result = target === 'new'
      ? await call<Trip>('/trips', 'POST', { shipments: [{ shipment_id: shipment.id, commitment }] })
      : await call<Trip>(`/trips/${target}/shipments`, 'POST', { shipment_id: shipment.id, commitment });
    if (result) await reload();
  }
  async function addCharge(event: FormEvent) {
    event.preventDefault();
    const result = await call<Dispatch>(`/shipments/${shipment.id}/charges`, 'POST', { kind: charge.kind, label: charge.label || null, amount: Number(charge.amount).toFixed(2) });
    if (result) { setData(result); setCharge({ kind: 'ACCESSORIAL', label: '', amount: '' }); }
  }
  async function recordTonu(event: FormEvent) {
    event.preventDefault();
    if (!window.confirm(`Cancel ${shipment.internal_ref} as TONU and record ${money(tonu.amount || 0)} from the broker?`)) return;
    const result = await call<Dispatch>(`/shipments/${shipment.id}/tonu`, 'POST', { version: shipment.version, amount: Number(tonu.amount).toFixed(2), notes: tonu.notes || null });
    if (result) { setData(result); setTonu({ open: false, amount: '', notes: '' }); onChanged(); }
  }

  if (!data) return error ? <p role="alert" className="error-banner">{error}</p> : null;
  const trip = data.trip;
  const canTonu = writable && ['BOOKED', 'ACTIVE'].includes(shipment.status);
  return <section className="panel dispatch-panel" aria-labelledby="dispatch-title">
    <div className="panel-heading"><div><p className="eyebrow">Dispatch</p><h2 id="dispatch-title">Truck, rate and changes</h2></div></div>
    <div className="record-form">
      {error && <p role="alert" className="error-banner">{error}</p>}
      {trip ? <div className="dispatch-trip">
        <div><button className="link-button" onClick={() => navigate('trips', { id: trip.id })}>{trip.trip_number}</button> · {TRIP_STATUS[trip.status]}
          <br /><strong>{trip.vehicle?.name ?? 'No truck yet'}</strong> · {trip.driver?.name ?? 'no driver yet'}</div>
        {writable && <label className="inline">On the truck<select value={data.commitment ?? 'CONFIRMED'} disabled={busy} onChange={async event => { if (await call(`/trips/${trip.id}/shipments/${shipment.id}`, 'PATCH', { commitment: event.target.value })) await reload(); }}>{Object.entries(COMMITMENT).map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select></label>}
        {data.commitment === 'TENTATIVE' && <p className="field-help warn-text">Planned partial: it reserves space on {trip.trip_number}, but may not go.</p>}
        <LoadBars trip={trip} />
        {writable && <div className="row-actions">
          {trip.status !== 'PLANNED' && <button type="button" onClick={() => setSwap(!swap)}>{swap ? 'Close' : 'Change driver / recovery'}</button>}
          <button type="button" disabled={busy} onClick={async () => { if (await call(`/trips/${trip.id}/shipments/${shipment.id}`, 'DELETE')) await reload(); }}>Take off this trip</button>
        </div>}
        {swap && <DriverChangeForm trip={trip} identity={identity} onDone={async () => { setSwap(false); await reload(); }} />}
      </div> : writable && ['DRAFT', 'BOOKED', 'ACTIVE'].includes(shipment.status) ? <div className="form-grid">
        <label>Put on a trip<select value={target} onChange={event => setTarget(event.target.value)}><option value="">Choose…</option><option value="new">New trip</option>{trips.map(t => <option key={t.id} value={t.id}>{t.trip_number} · {t.vehicle?.name ?? 'no truck'} · {t.references.join(', ') || 'empty'}</option>)}</select></label>
        <label>On the truck<select value={commitment} onChange={event => setCommitment(event.target.value as 'CONFIRMED')}>{Object.entries(COMMITMENT).map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select></label>
        <div className="align-end"><button type="button" className="primary" disabled={busy || !target} onClick={addToTrip}>Add to trip</button></div>
      </div> : <p className="field-help">Not on a trip.</p>}

      <h3>Miles and RPM</h3>
      <form className="miles-row" onSubmit={saveMiles}>
        <div><span className="field-help">Loaded miles</span><strong>{data.loaded_miles ? `${Number(data.loaded_miles).toLocaleString('en-US')} mi` : 'not recorded'}</strong>{data.miles_source && <small>{MILES_SOURCE[data.miles_source]}</small>}</div>
        <div><span className="field-help">RPM</span><strong>{data.rpm ? `$${data.rpm}` : '—'}</strong><small>revenue ÷ loaded miles</small></div>
        {writable && (milesDraft === null
          ? <div className="align-end"><button type="button" onClick={() => setMilesDraft(data.loaded_miles ? String(Number(data.loaded_miles)) : '')}>{data.loaded_miles ? 'Edit miles' : 'Enter miles'}</button></div>
          : <><label>Loaded miles<input autoFocus type="number" min={0} max={20000} step="0.1" value={milesDraft} onChange={event => setMilesDraft(event.target.value)} /></label>
            <div className="align-end row-actions"><button className="primary" disabled={busy}>Save</button><button type="button" onClick={() => setMilesDraft(null)}>Cancel</button></div></>)}
      </form>
      <p className="field-help">Tip: build the truck route on the map below and save its miles here in one click.</p>

      <h3>Rate and charges</h3>
      <table className="history-table"><thead><tr><th>Kind</th><th>Description</th><th>Amount</th><th>Source</th><th /></tr></thead>
        <tbody>{data.charges.length === 0 ? <tr><td colSpan={5}>No rate recorded yet.</td></tr> : data.charges.map(item => <tr key={item.id} className={item.kind === 'TONU' ? 'tonu-row' : item.direction === 'PAYABLE' ? 'cost-row' : ''}>
          <td>{CHARGE_KIND[item.kind]}{item.direction === 'PAYABLE' && <small>we pay</small>}</td><td>{item.label ?? ''}{item.notes ? <small>{item.notes}</small> : null}</td>
          <td>{item.direction === 'PAYABLE' ? `−${money(item.amount)}` : money(item.amount)}</td><td>{item.source === 'RATECON' ? 'Rate con' : 'Manual'}</td>
          <td>{writable && item.kind !== 'TONU' && shipment.status !== 'CLOSED' && <button disabled={busy} onClick={async () => { const next = await call<Dispatch>(`/shipments/${shipment.id}/charges/${item.id}`, 'DELETE'); if (next) setData(next); }}>Remove</button>}</td>
        </tr>)}</tbody>
        <tfoot><tr><td colSpan={2}><strong>Revenue</strong></td><td><strong>{money(data.charges_total)}</strong></td><td colSpan={2} /></tr>
          {Number(data.costs_total) > 0 && <tr><td colSpan={2}>Costs (warehouse, other)</td><td>−{money(data.costs_total)}</td><td colSpan={2} /></tr>}</tfoot></table>
      {writable && shipment.status !== 'CLOSED' && <form className="form-grid" onSubmit={addCharge}>
        <label>Kind<select value={charge.kind} onChange={event => setCharge({ ...charge, kind: event.target.value })}><optgroup label="Revenue (broker pays us)"><option value="LINEHAUL">Linehaul</option><option value="ACCESSORIAL">Accessorial</option></optgroup><optgroup label="Cost (we pay)"><option value="WAREHOUSE">Warehouse cost</option><option value="OTHER_COST">Other cost</option></optgroup></select></label>
        <label>Description<input maxLength={100} value={charge.label} placeholder={charge.kind === 'WAREHOUSE' ? 'e.g. Storage 3 days, cross-dock' : 'e.g. Detention, Lumper'} onChange={event => setCharge({ ...charge, label: event.target.value })} /></label>
        <label>Amount ($)<input required type="number" min={0} step="0.01" value={charge.amount} onChange={event => setCharge({ ...charge, amount: event.target.value })} /></label>
        <div className="align-end"><button disabled={busy}>Add charge</button></div>
      </form>}

      {canTonu && (tonu.open ? <form className="tonu-form" onSubmit={recordTonu}>
        <h3>Truck ordered, not used (TONU)</h3>
        <p className="field-help">The broker cancelled after the truck was dispatched. The shipment becomes cancelled and the TONU is recorded as revenue from the broker.</p>
        <div className="form-grid">
          <label>TONU amount ($)<input required type="number" min={0} step="0.01" value={tonu.amount} onChange={event => setTonu({ ...tonu, amount: event.target.value })} /></label>
          <label className="wide">Notes<input maxLength={500} value={tonu.notes} placeholder="Who cancelled, when, confirmation #" onChange={event => setTonu({ ...tonu, notes: event.target.value })} /></label>
        </div>
        <div className="row-actions"><button className="primary" disabled={busy}>Cancel with TONU</button><button type="button" onClick={() => setTonu({ ...tonu, open: false })}>Back</button></div>
      </form> : <div className="row-actions"><button type="button" onClick={() => setTonu({ ...tonu, open: true })}>TONU…</button></div>)}
      <p className="field-help">Appointment changes and new weights go in the stops and cargo below: each appointment change keeps its history with the reason.</p>
    </div>
  </section>;
}
