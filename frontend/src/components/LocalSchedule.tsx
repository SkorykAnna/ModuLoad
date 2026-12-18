import { useEffect, useRef, useState, type FormEvent } from 'react';
import { actionHeaders, errorMessage, request, type Identity } from '../api/client';
import { navigate, type Route } from '../app/navigation';
import { canWrite } from '../app/permissions';
import { addDays, formatIn, fromZonedInput, nowIn, toZonedInput, useDisplayZone, zoneLabel } from '../app/timeZone';
import { SearchSelect, useRecords } from './SearchSelect';
import { useUnsavedChanges } from '../app/unsaved';

type Leg = { id: string; shipment_id: string; cargo_line_id: string; origin_id: string; destination_id: string; expected_quantity: string; unit_id?: string | null; picked_quantity: string; pending_quantity: string };
type StockUnit = { id: string; label: string; cargo_line_id: string; available: string; quantity_unit: string };
type Task = { id: string; title: string; task_type: string; state: string; planned_start: string; planned_end: string; timezone: string | null; driver_id: string | null; vehicle_id: string | null; notes: string | null; version: number; legs: Leg[]; events: { id: string; kind: string; occurred_at: string; quantity: string | null; notes: string | null }[] };
type Cargo = { id: string; commodity: string | null; quantity: string | null; quantity_unit: string; pickup_stop_id: string; delivery_stop_id: string };
type Shipment = { id: string; cargo_lines: Cargo[]; stops: { id: string; location_id: string | null }[] };

export function LocalSchedule({ identity, route }: { identity: Identity; route: Route }) {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [total, setTotal] = useState(0);
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [task, setTask] = useState<Task | null>(null);
  const [title, setTitle] = useState('');
  const [type, setType] = useState('PICKUP');
  const clock = useDisplayZone();
  const [start, setStart] = useState(() => nowIn(clock));
  const [end, setEnd] = useState(() => toZonedInput(new Date(Date.now() + 3600000), clock));
  const [driver, setDriver] = useState('');
  const [vehicle, setVehicle] = useState('');
  const [query, setQuery] = useState('');
  const [matches, setMatches] = useState<{ id: string; internal_ref: string }[]>([]);
  const [shipment, setShipment] = useState<Shipment | null>(null);
  const [cargo, setCargo] = useState('');
  const [origin, setOrigin] = useState('');
  const [destination, setDestination] = useState('');
  const [expected, setExpected] = useState('');
  // Freight leaving one of our warehouses comes from a handling unit (ADR 0025).
  const [units, setUnits] = useState<StockUnit[]>([]);
  const [unit, setUnit] = useState('');
  const [legs, setLegs] = useState<Omit<Leg, 'id' | 'picked_quantity' | 'pending_quantity'>[]>([]);
  const [kind, setKind] = useState('ARRIVAL');
  const [legId, setLegId] = useState('');
  const [quantity, setQuantity] = useState('');
  const [occurred, setOccurred] = useState('');
  const [notes, setNotes] = useState('');
  const command = useRef({ payload: '', key: crypto.randomUUID() });
  const creating = route.id === 'new' && (title !== '' || legs.length > 0 || driver !== '' || vehicle !== '');
  const recording = Boolean(route.id && route.id !== 'new' && (quantity || notes || occurred));
  const markClean = useUnsavedChanges('the local task', creating || recording);
  const writer = canWrite(identity, 'shipments');
  const names = useRecords('drivers', tasks.map(t => t.driver_id ?? ''));
  useRecords('vehicles', tasks.map(t => t.vehicle_id ?? ''));
  const sites = useRecords('locations', legs.map(l => l.origin_id));
  // A task's times are in the zone of its first pickup site; without one, the header clock's zone.
  const planZone = (legs[0] && sites.get(legs[0].origin_id)?.timezone) || clock;
  const taskZone = (t: Task | null) => t?.timezone || clock;
  const openZone = task?.timezone || clock;
  // Until edited, the actual time is "now" at the task's site.
  const occurredValue = occurred || nowIn(openZone);
  const day = route.params.day ?? '';
  const span = route.params.span ?? 'day';
  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({ offset: String(route.offset), limit: '50' });
    if (day) {
      params.set('start', fromZonedInput(`${day}T00:00`, clock) ?? '');
      params.set('end', fromZonedInput(`${addDays(day, span === 'week' ? 7 : 1)}T00:00`, clock) ?? '');
    }
    request<{ items: Task[]; total: number }>(`/local-tasks?${params}`, { signal: controller.signal }).then(data => { setTasks(data.items); setTotal(data.total); }).catch(e => { if (!controller.signal.aborted) setError(errorMessage(e)); });
    return () => controller.abort();
  }, [day, span, route.offset, revision, clock]);
  useEffect(() => {
    const controller = new AbortController();
    if (route.id && route.id !== 'new') request<Task>(`/local-tasks/${route.id}`, { signal: controller.signal }).then(setTask).catch(e => { if (!controller.signal.aborted) setError(errorMessage(e)); });
    return () => controller.abort();
  }, [route.id, revision]);
  useEffect(() => {
    if (!shipment || !cargo || !origin) return;
    const controller = new AbortController();
    request<{ items: StockUnit[] }>(`/warehouse/inventory?facility_id=${origin}&shipment_id=${shipment.id}`, { signal: controller.signal })
      .then(data => setUnits(data.items.filter(item => item.cargo_line_id === cargo && Number(item.available) > 0)))
      .catch(() => { if (!controller.signal.aborted) setUnits([]); }); // not a warehouse: freight comes from the shipper
    return () => controller.abort();
  }, [shipment, cargo, origin]);
  async function send(path: string, data: object) {
    setBusy(true); setError('');
    const body = JSON.stringify(data);
    const fingerprint = path + body;
    if (command.current.payload !== fingerprint) command.current = { payload: fingerprint, key: crypto.randomUUID() };
    try {
      const saved = await request<Task>(path, { method: 'POST', headers: actionHeaders(identity, command.current.key), body });
      if (path === '/local-tasks') { setTitle(''); setLegs([]); setDriver(''); setVehicle(''); }
      setQuantity(''); setNotes(''); setOccurred('');
      markClean();
      setTask(saved); setRevision(v => v + 1); navigate('local-schedule', { ...route.params, id: saved.id });
      return saved;
    } catch (e) { setError(errorMessage(e)); return null; }
    finally { setBusy(false); }
  }
  async function search(event: FormEvent) {
    event.preventDefault();
    try { setMatches((await request<{ items: { id: string; internal_ref: string }[] }>(`/shipments?q=${encodeURIComponent(query)}&limit=20`)).items); }
    catch (e) { setError(errorMessage(e)); }
  }
  async function pickShipment(id: string) {
    try { const data = await request<Shipment>(`/shipments/${id}`); setShipment(data); setCargo(''); }
    catch (e) { setError(errorMessage(e)); }
  }
  function pickCargo(id: string) {
    setCargo(id);
    const line = shipment?.cargo_lines.find(c => c.id === id);
    setExpected(line?.quantity ?? '');
    setOrigin(shipment?.stops.find(s => s.id === line?.pickup_stop_id)?.location_id ?? '');
    setDestination(shipment?.stops.find(s => s.id === line?.delivery_stop_id)?.location_id ?? '');
  }
  const active = task && ['DISPATCHED', 'IN_PROGRESS'].includes(task.state);
  return <><p className="eyebrow">Operations</p><h1>Local Schedule</h1>
    <p>Planned assignments and actual events are separate. Planned and actual times are in the local time of the task's first pickup site; tasks without a site use the header clock's zone ({zoneLabel(clock)}). A pickup does not create warehouse inventory or confirm delivery.</p>
    {error && <p role="alert" className="error-banner">{error}</p>}
    <div className="search-row"><label>Starting day ({zoneLabel(clock)})<input type="date" value={day} onChange={e => navigate('local-schedule', { day: e.target.value, span })} /></label><label>View<select value={span} onChange={e => navigate('local-schedule', { day, span: e.target.value })}><option value="day">Day</option><option value="week">Week</option></select></label>{writer && <button onClick={() => { setTask(null); navigate('local-schedule', { day, span, id: 'new' }); }}>New local task</button>}</div>
    <div className="table-scroll panel"><table><thead><tr><th>Task</th><th>Plan (site time)</th><th>Driver / vehicle</th><th>State</th></tr></thead><tbody>{tasks.map(t => <tr key={t.id}><td><button className="link-button" onClick={() => navigate('local-schedule', { day, span, id: t.id })}>{t.title}</button><br />{t.task_type}</td><td>{formatIn(t.planned_start, taskZone(t))}<br />{formatIn(t.planned_end, taskZone(t))}</td><td>{names.get(t.driver_id ?? '')?.name ?? 'Unassigned'}<br />{names.get(t.vehicle_id ?? '')?.name ?? 'Unassigned'}</td><td>{t.state}</td></tr>)}</tbody></table>{!tasks.length && <p>No tasks in this period.</p>}</div>
    <div className="pager"><button disabled={!route.offset} onClick={() => navigate('local-schedule', { day, span, offset: String(Math.max(0, route.offset - 50)) })}>Previous</button><span>{total} tasks</span><button disabled={route.offset + 50 >= total} onClick={() => navigate('local-schedule', { day, span, offset: String(route.offset + 50) })}>Next</button></div>
    {route.id === 'new' && writer && <section className="panel"><h2>New local task</h2><label>Task title<input value={title} onChange={e => setTitle(e.target.value)} maxLength={200} /></label><label>Task type<select value={type} onChange={e => { setType(e.target.value); setLegs([]); }}>{['PICKUP', 'DELIVERY', 'TRANSFER', 'MAINTENANCE', 'TRAILER_MOVE'].map(t => <option key={t}>{t}</option>)}</select></label>
      <label>Planned start ({zoneLabel(planZone)})<input type="datetime-local" value={start} onChange={e => setStart(e.target.value)} /></label><label>Planned end ({zoneLabel(planZone)})<input type="datetime-local" value={end} onChange={e => setEnd(e.target.value)} /></label>
      <SearchSelect kind="drivers" value={driver} onChange={setDriver} label="Task driver" emptyLabel="Unassigned" /><SearchSelect kind="vehicles" value={vehicle} onChange={setVehicle} label="Task vehicle" emptyLabel="Unassigned" />
      {!['MAINTENANCE', 'TRAILER_MOVE'].includes(type) && <><h3>Cargo legs</h3><form onSubmit={search}><label>Find shipment<input value={query} onChange={e => setQuery(e.target.value)} /></label><button>Search shipments</button></form><div>{matches.map(m => <button key={m.id} onClick={() => void pickShipment(m.id)}>{m.internal_ref}</button>)}</div>
        {shipment && <><label>Cargo line<select value={cargo} onChange={e => pickCargo(e.target.value)}><option value="">Choose cargo</option>{shipment.cargo_lines.map(c => <option key={c.id} value={c.id}>{c.commodity ?? 'Cargo'} · {c.quantity ?? 'Unknown'} {c.quantity_unit}</option>)}</select></label><SearchSelect kind="locations" value={origin} onChange={setOrigin} label="Leg origin" emptyLabel="Choose origin" /><SearchSelect kind="locations" value={destination} onChange={setDestination} label="Leg destination" emptyLabel="Choose destination" /><label>Expected quantity<input type="number" min="0.01" step="0.01" value={expected} onChange={e => setExpected(e.target.value)} /></label>{units.length > 0 && <label>From handling unit<select value={unit} onChange={e => setUnit(e.target.value)}><option value="">Choose unit</option>{units.map(u => <option key={u.id} value={u.id}>{u.label} · {u.available} {u.quantity_unit} available</option>)}</select><span className="field-help">Freight leaving a warehouse is taken from one of its units.</span></label>}<button disabled={!cargo || !origin || !destination || !expected || legs.some(l => l.cargo_line_id === cargo)} onClick={() => { setLegs([...legs, { shipment_id: shipment.id, cargo_line_id: cargo, origin_id: origin, destination_id: destination, expected_quantity: expected, unit_id: unit || null }]); setUnit(''); }}}>Add cargo leg</button></>}
        <ul>{legs.map((l, index) => <li key={l.cargo_line_id}>Leg {index + 1}: {l.expected_quantity} units <button onClick={() => setLegs(legs.filter(x => x !== l))}>Remove leg {index + 1}</button></li>)}</ul></>}
      <button className="primary" disabled={busy || !title || !start || !end} onClick={() => void send('/local-tasks', { title, task_type: type, planned_start: fromZonedInput(start, planZone), planned_end: fromZonedInput(end, planZone), driver_id: driver || null, vehicle_id: vehicle || null, legs })}>Save local task</button></section>}
    {route.id && route.id !== 'new' && task && <section className="panel"><h2>{task.title}</h2><p>{task.state} · Revision {task.version}</p>{task.notes && <p>{task.notes}</p>}
      {writer && ['DRAFT', 'ASSIGNED'].includes(task.state) && <><SearchSelect kind="drivers" value={driver} onChange={setDriver} label="Assign driver" emptyLabel="Choose driver" /><SearchSelect kind="vehicles" value={vehicle} onChange={setVehicle} label="Assign vehicle" emptyLabel="Choose vehicle" /><button disabled={busy || !driver || !vehicle} onClick={() => void send(`/local-tasks/${task.id}/actions`, { action: 'ASSIGN', version: task.version, driver_id: driver, vehicle_id: vehicle })}>Assign resources</button><button disabled={busy || task.state !== 'ASSIGNED'} onClick={() => void send(`/local-tasks/${task.id}/actions`, { action: 'DISPATCH', version: task.version })}>Dispatch local task</button><label>Cancellation reason<input value={notes} onChange={e => setNotes(e.target.value)} /></label><button disabled={busy || !notes} onClick={() => void send(`/local-tasks/${task.id}/actions`, { action: 'CANCEL', version: task.version, reason: notes })}>Cancel local task</button></>}
      <h3>Expected and actual pickup</h3><ul>{task.legs.map((l, i) => <li key={l.id}>Leg {i + 1}: expected {l.expected_quantity}, picked {l.picked_quantity}, pending {l.pending_quantity}</li>)}</ul>
      {writer && active && <form onSubmit={e => { e.preventDefault(); void send(`/local-tasks/${task.id}/events`, { version: task.version, kind, occurred_at: fromZonedInput(occurredValue, taskZone(task)), leg_id: kind === 'PICKUP' ? legId || null : null, quantity: kind === 'PICKUP' ? quantity || null : null, notes: notes || null }); }}><h3>Record actual event</h3><label>Event<select value={kind} onChange={e => setKind(e.target.value)}>{['ARRIVAL', 'PICKUP', 'DEPARTURE', 'COMPLETE', 'FAIL'].map(k => <option key={k}>{k}</option>)}</select></label><label>Actual time ({zoneLabel(taskZone(task))})<input type="datetime-local" required value={occurredValue} onChange={e => setOccurred(e.target.value)} /></label>{kind === 'PICKUP' && <><label>Pickup leg<select value={legId} required onChange={e => setLegId(e.target.value)}><option value="">Choose leg</option>{task.legs.map((l, i) => <option key={l.id} value={l.id}>Leg {i + 1}: {l.pending_quantity} pending</option>)}</select></label><label>Picked quantity<input type="number" step="0.01" min="0.01" required value={quantity} onChange={e => setQuantity(e.target.value)} /></label></>}<label>Event notes / failure reason<textarea value={notes} required={kind === 'FAIL'} onChange={e => setNotes(e.target.value)} /></label><button disabled={busy}>Confirm actual event</button></form>}
      <h3>Actual event history</h3><ol>{task.events.map(e => <li key={e.id}>{formatIn(e.occurred_at, taskZone(task))} · {e.kind}{e.quantity && ` · ${e.quantity} units`}{e.notes && ` · ${e.notes}`}</li>)}</ol></section>}
  </>;
}
