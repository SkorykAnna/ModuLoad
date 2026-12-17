import { useEffect, useRef, useState, type FormEvent } from 'react';
import { actionHeaders, errorMessage, request, type Identity } from '../api/client';
import { formatIn, useDisplayZone } from '../app/timeZone';
import { SearchSelect, useRecords } from './SearchSelect';

type PlanStop = { id: string; position: number; location_id: string; location_name: string; city: string | null; state: string | null; timezone: string | null; locked: boolean };
type PlanAllocation = { id: string; shipment_id: string; shipment_ref: string | null; cargo_line_id: string; commodity: string | null; quantity_unit: string; unit_id: string | null; unit_label: string | null; source: string; pickup_stop: number; delivery_stop: number; quantity: string; weight_lb: string | null; spots: string | null };
type Segment = { from_stop: number; to_stop: number; allocations: number; weight_lb: string; payload_lb: string | null; spots: string; spot_capacity: string | null; status: 'OK' | 'OVER' | 'UNKNOWN' };
export type Plan = { trip_id: string; status: string; version: number; plan_state: string; plan_revision: number; cargo_unit: string | null; stops: PlanStop[]; allocations: PlanAllocation[]; segments: Segment[]; blockers: string[]; warnings: string[]; revisions: { revision: number; published_at: string }[] };
type DraftStop = { id?: string; location_id: string; locked: boolean };
type DraftAllocation = { id?: string; shipment_id: string; cargo_line_id: string; unit_id: string | null; pickup_stop: number; delivery_stop: number; quantity: string; label: string };
type Unit = { id: string; label: string; shipment_id: string; shipment_ref: string | null; cargo_line_id: string; available: string; quantity_unit: string };
type Cargo = { id: string; commodity: string | null; quantity: string | null; quantity_unit: string };

const tone = { OK: 'tone-good', OVER: 'tone-bad', UNKNOWN: 'tone-warn' } as const;

/** Moves one stop and keeps every allocation pointing at the same physical stops. */
export function moveStop<T extends { pickup_stop: number; delivery_stop: number }>(stops: DraftStop[], allocations: T[], from: number, to: number) {
  const order = stops.map((_, index) => index);
  const [moved] = order.splice(from, 1);
  order.splice(to, 0, moved);
  const where = (old: number) => order.indexOf(old);
  return { stops: order.map(index => stops[index]), allocations: allocations.map(a => ({ ...a, pickup_stop: where(a.pickup_stop), delivery_stop: where(a.delivery_stop) })) };
}

export function TripPlanPanel({ tripId, identity, writable, onChanged }: { tripId: string; identity: Identity; writable: boolean; onChanged: () => void }) {
  const [plan, setPlan] = useState<Plan | null>(null);
  const clock = useDisplayZone();
  const [stops, setStops] = useState<DraftStop[]>([]);
  const [allocations, setAllocations] = useState<DraftAllocation[]>([]);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [newStop, setNewStop] = useState('');
  const dirtyRef = useRef(false);
  const names = useRecords('locations', stops.map(s => s.location_id));
  const editable = writable && plan?.status === 'PLANNED';

  function adopt(next: Plan) {
    setPlan(next);
    setStops(next.stops.map(s => ({ id: s.id, location_id: s.location_id, locked: s.locked })));
    setAllocations(next.allocations.map(a => ({ id: a.id, shipment_id: a.shipment_id, cargo_line_id: a.cargo_line_id, unit_id: a.unit_id, pickup_stop: a.pickup_stop, delivery_stop: a.delivery_stop, quantity: a.quantity, label: `${a.shipment_ref ?? 'Shipment'} · ${a.commodity ?? 'Cargo'}${a.unit_label ? ` · ${a.unit_label}` : ''}` })));
    setDirty(false); dirtyRef.current = false;
  }
  function change(nextStops: DraftStop[], nextAllocations: DraftAllocation[]) {
    setStops(nextStops); setAllocations(nextAllocations); setDirty(true); dirtyRef.current = true;
  }
  useEffect(() => {
    const controller = new AbortController();
    request<Plan>(`/trips/${tripId}/plan`, { signal: controller.signal }).then(adopt).catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [tripId]);
  useEffect(() => {
    const guard = (event: Event) => { if (dirtyRef.current && !window.confirm('The load plan has unsaved changes. Leave and discard them?')) event.preventDefault(); };
    window.addEventListener('moduload:before-navigate', guard);
    return () => window.removeEventListener('moduload:before-navigate', guard);
  }, []);

  async function send(path: string, method: string, body: object) {
    setBusy(true); setError('');
    try { adopt(await request<Plan>(path, { method, headers: actionHeaders(identity), body: JSON.stringify(body) })); onChanged(); }
    catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  const save = () => send(`/trips/${tripId}/plan`, 'PUT', { version: plan?.version, stops, allocations: allocations.map(a => ({ id: a.id, shipment_id: a.shipment_id, cargo_line_id: a.cargo_line_id, unit_id: a.unit_id, pickup_stop: a.pickup_stop, delivery_stop: a.delivery_stop, quantity: a.quantity })) });
  const stopName = (index: number) => { const stop = stops[index]; return stop ? `${index + 1}. ${names.get(stop.location_id)?.name ?? plan?.stops.find(s => s.location_id === stop.location_id)?.location_name ?? 'Stop'}` : '—'; };
  const used = (index: number) => allocations.some(a => a.pickup_stop === index || a.delivery_stop === index);

  if (!plan) return <section className="panel"><h2>Load plan</h2>{error ? <p role="alert" className="error-banner">{error}</p> : <p>Loading…</p>}</section>;
  return <section className="panel" aria-label="Load plan">
    <div className="panel-heading"><div><h2>Load plan</h2><p className="field-hint">{plan.plan_state === 'PUBLISHED' ? `Published revision ${plan.plan_revision}` : plan.plan_state === 'DRAFT' ? 'Draft — publish before dispatch' : 'No plan yet'}{plan.cargo_unit ? ` · capacity of ${plan.cargo_unit}` : ''}</p></div>
      {editable && <div className="form-actions"><button disabled={busy || !dirty} onClick={() => void save()}>Save draft</button><button className="primary" disabled={busy || dirty || plan.plan_state !== 'DRAFT' || plan.blockers.length > 0} onClick={() => void send(`/trips/${tripId}/plan/publish`, 'POST', { version: plan.version })}>Publish plan</button></div>}</div>
    {error && <p role="alert" className="error-banner">{error}</p>}
    {dirty && <p className="field-hint">Unsaved changes: capacity below reflects the last saved plan.</p>}

    <h3>Stops</h3>
    {!stops.length && <p className="field-hint">Add the pickup and delivery sites in driving order.</p>}
    <ol className="plain-list">{stops.map((stop, index) => <li key={stop.id ?? `new-${index}`}>
      <strong>{stopName(index)}</strong>{stop.locked && <span className="status-badge tone-neutral"> locked</span>}
      {editable && <> <button aria-label={`Move stop ${index + 1} up`} disabled={!index || stop.locked} onClick={() => { const next = moveStop(stops, allocations, index, index - 1); change(next.stops, next.allocations); }}>↑</button>
        <button aria-label={`Move stop ${index + 1} down`} disabled={index === stops.length - 1 || stop.locked} onClick={() => { const next = moveStop(stops, allocations, index, index + 1); change(next.stops, next.allocations); }}>↓</button>
        <label className="inline-check"><input type="checkbox" checked={stop.locked} onChange={e => change(stops.map((s, i) => i === index ? { ...s, locked: e.target.checked } : s), allocations)} /> Lock</label>
        <button disabled={stop.locked || used(index)} title={used(index) ? 'Remove its freight first' : undefined} onClick={() => change(stops.filter((_, i) => i !== index), allocations.map(a => ({ ...a, pickup_stop: a.pickup_stop > index ? a.pickup_stop - 1 : a.pickup_stop, delivery_stop: a.delivery_stop > index ? a.delivery_stop - 1 : a.delivery_stop })))}>Remove stop {index + 1}</button></>}
    </li>)}</ol>
    {editable && <div className="search-row"><SearchSelect kind="locations" value={newStop} onChange={setNewStop} label="Stop location" emptyLabel="Choose a site" /><button disabled={!newStop} onClick={() => { change([...stops, { location_id: newStop, locked: false }], allocations); setNewStop(''); }}>Add stop</button></div>}

    <h3>Freight</h3>
    {!allocations.length ? <p className="field-hint">No freight allocated.</p> : <div className="table-scroll"><table><thead><tr><th>Freight</th><th>Source</th><th>Pick up at</th><th>Deliver at</th><th>Quantity</th>{editable && <th><span className="visually-hidden">Action</span></th>}</tr></thead>
      <tbody>{allocations.map((a, index) => <tr key={a.id ?? `new-${index}`}><td>{a.label}</td><td>{a.unit_id ? 'Warehouse stock' : 'En-route pickup'}</td><td>{stopName(a.pickup_stop)}</td><td>{stopName(a.delivery_stop)}</td><td>{a.quantity}</td>
        {editable && <td><button onClick={() => change(stops, allocations.filter((_, i) => i !== index))}>Remove {a.label}</button></td>}</tr>)}</tbody></table></div>}
    {editable && stops.length >= 2 && <AllocationForm stops={stops} stopName={stopName} onAdd={item => change(stops, [...allocations, item])} />}

    <h3>Capacity by segment</h3>
    {!plan.segments.length ? <p className="field-hint">Save at least two stops to see segment loads.</p> : <div className="table-scroll"><table><thead><tr><th>Segment</th><th>Freight on board</th><th>Weight (lb)</th><th>Floor spots</th><th>Status</th></tr></thead>
      <tbody>{plan.segments.map(s => <tr key={s.from_stop}><td>{plan.stops[s.from_stop]?.location_name} → {plan.stops[s.to_stop]?.location_name}</td><td>{s.allocations}</td><td>{s.weight_lb}{s.payload_lb ? ` / ${s.payload_lb}` : ' / unknown'}</td><td>{s.spots}{s.spot_capacity ? ` / ${s.spot_capacity}` : ''}</td><td><span className={`status-badge ${tone[s.status]}`}>{s.status === 'OK' ? 'Fits' : s.status === 'OVER' ? 'Over capacity' : 'Unknown'}</span></td></tr>)}</tbody></table></div>}
    {plan.blockers.length > 0 && <><h3>Must be resolved before publishing</h3><ul className="plain-list">{plan.blockers.map(b => <li key={b} className="error-text">{b}</li>)}</ul></>}
    {plan.warnings.length > 0 && <><h3>Notes</h3><ul className="plain-list">{plan.warnings.map(w => <li key={w}>{w}</li>)}</ul></>}
    {plan.revisions.length > 0 && <p className="field-hint">Published revisions: {plan.revisions.map(r => `#${r.revision} (${formatIn(r.published_at, clock)})`).join(', ')}</p>}
  </section>;
}

function AllocationForm({ stops, stopName, onAdd }: { stops: DraftStop[]; stopName: (index: number) => string; onAdd: (item: DraftAllocation) => void }) {
  const [source, setSource] = useState<'warehouse' | 'en-route'>('en-route');
  const [pickup, setPickup] = useState(0);
  const [delivery, setDelivery] = useState(Math.min(1, stops.length - 1));
  const [quantity, setQuantity] = useState('');
  const [units, setUnits] = useState<Unit[] | null>(null);
  const [unit, setUnit] = useState('');
  const [query, setQuery] = useState('');
  const [matches, setMatches] = useState<{ id: string; internal_ref: string }[]>([]);
  const [shipment, setShipment] = useState<{ id: string; internal_ref: string; cargo_lines: Cargo[] } | null>(null);
  const [line, setLine] = useState('');
  const [error, setError] = useState('');
  const site = stops[pickup]?.location_id ?? '';
  useEffect(() => {
    if (source !== 'warehouse' || !site) return;
    const controller = new AbortController();
    request<{ items: Unit[] }>(`/warehouse/inventory?facility_id=${site}&limit=100`, { signal: controller.signal })
      .then(data => { setUnits(data.items.filter(u => Number(u.available) > 0)); setError(''); })
      .catch(problem => { if (!controller.signal.aborted) { setUnits([]); setError(errorMessage(problem)); } });
    return () => controller.abort();
  }, [source, site]);
  async function find(event: FormEvent) {
    event.preventDefault();
    try { setMatches((await request<{ items: { id: string; internal_ref: string }[] }>(`/shipments?q=${encodeURIComponent(query)}&limit=10`)).items); }
    catch (problem) { setError(errorMessage(problem)); }
  }
  function add() {
    const chosen = units?.find(u => u.id === unit);
    const cargo = shipment?.cargo_lines.find(c => c.id === line);
    if (source === 'warehouse' && chosen) onAdd({ shipment_id: chosen.shipment_id, cargo_line_id: chosen.cargo_line_id, unit_id: chosen.id, pickup_stop: pickup, delivery_stop: delivery, quantity, label: `${chosen.shipment_ref ?? 'Shipment'} · ${chosen.label}` });
    else if (source === 'en-route' && shipment && cargo) onAdd({ shipment_id: shipment.id, cargo_line_id: cargo.id, unit_id: null, pickup_stop: pickup, delivery_stop: delivery, quantity, label: `${shipment.internal_ref} · ${cargo.commodity ?? 'Cargo'}` });
    setQuantity(''); setUnit(''); setLine('');
  }
  const stopOptions = stops.map((_, index) => <option key={index} value={index}>{stopName(index)}</option>);
  const ready = quantity && pickup < delivery && (source === 'warehouse' ? unit : line);
  return <fieldset className="record-form"><legend>Add freight</legend>
    {error && <p role="alert" className="error-banner">{error}</p>}
    <label>Source<select value={source} onChange={e => setSource(e.target.value as 'warehouse')}><option value="en-route">En-route pickup from the shipper</option><option value="warehouse">Warehouse stock at the pickup stop</option></select></label>
    <label>Pick up at<select value={pickup} onChange={e => setPickup(Number(e.target.value))}>{stopOptions}</select></label>
    <label>Deliver at<select value={delivery} onChange={e => setDelivery(Number(e.target.value))}>{stopOptions}</select></label>
    {source === 'warehouse' ? <label>Handling unit<select value={unit} onChange={e => { setUnit(e.target.value); setQuantity(units?.find(u => u.id === e.target.value)?.available ?? ''); }}><option value="">{units === null ? 'Loading…' : units.length ? 'Choose stock' : 'No available stock at this stop'}</option>{units?.map(u => <option key={u.id} value={u.id}>{u.label} · {u.shipment_ref} · {u.available} {u.quantity_unit} available</option>)}</select></label>
      : <><form onSubmit={find} className="search-row"><label>Find shipment<input value={query} onChange={e => setQuery(e.target.value)} /></label><button>Search</button></form>
        {matches.length > 0 && <div>{matches.map(m => <button key={m.id} type="button" onClick={() => void request<{ id: string; internal_ref: string; cargo_lines: Cargo[] }>(`/shipments/${m.id}`).then(s => { setShipment(s); setMatches([]); }).catch(problem => setError(errorMessage(problem)))}>{m.internal_ref}</button>)}</div>}
        {shipment && <label>Cargo of {shipment.internal_ref}<select value={line} onChange={e => { setLine(e.target.value); setQuantity(shipment.cargo_lines.find(c => c.id === e.target.value)?.quantity ?? ''); }}><option value="">Choose cargo</option>{shipment.cargo_lines.map(c => <option key={c.id} value={c.id}>{c.commodity ?? 'Cargo'} · {c.quantity ?? '?'} {c.quantity_unit}</option>)}</select></label>}</>}
    <label>Quantity<input type="number" min="0.01" step="0.01" value={quantity} onChange={e => setQuantity(e.target.value)} /></label>
    {pickup >= delivery && <p className="field-hint">The delivery stop must come after the pickup stop.</p>}
    <button type="button" disabled={!ready} onClick={add}>Add to plan</button>
  </fieldset>;
}
