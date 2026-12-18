import { useEffect, useRef, useState, type FormEvent } from 'react';
import { actionHeaders, errorMessage, request, type Identity } from '../api/client';
import { navigate, type Route } from '../app/navigation';
import { canWrite } from '../app/permissions';
import { displayZone, formatIn, fromZonedInput, nowIn, useDisplayZone, zoneLabel } from '../app/timeZone';
import { useUnsavedChanges } from '../app/unsaved';

type Facility = { id: string; name: string; city: string | null; state: string | null; timezone: string | null; capabilities: string[] };
type Expected = { leg_id: string | null; allocation_id: string | null; task_id: string; task_title: string; task_state: string; shipment_id: string; shipment_ref: string; cargo_line_id: string; commodity: string | null; quantity_unit: string; expected: string; picked: string; received: string; ready_to_receive: string; not_picked_up: string };
type Balance = { on_hand: string; hold: string; reserved: string; available: string };
type Unit = Balance & { id: string; label: string; facility_name: string | null; shipment_id: string; shipment_ref: string | null; quantity_unit: string; bin: string | null; version: number; created_at: string };
type Movement = { id: string; kind: string; quantity: string | null; bin: string | null; reason: string | null; occurred_at: string };
type Reservation = { id: string; quantity: string; purpose: string; state: string; created_at: string; release_reason: string | null };
type UnitDetail = Unit & { receipt: { quantity: string; damaged_quantity: string; received_at: string; notes: string | null }; movements: Movement[]; reservations: Reservation[] };

/** A date-time input value for "now" as the clock reads in a zone (default: the header clock's). */
export function localNow(zone: string = displayZone()): string {
  return nowIn(zone);
}
/** Date-time input read in a zone → ISO instant, as the API requires. */
export function withOffset(value: string, zone: string = displayZone()): string {
  return fromZonedInput(value, zone) ?? new Date(value).toISOString();
}
const when = (value: string, zone: string) => formatIn(value, zone);
const kindLabels: Record<string, string> = { RECEIVE: 'Received', ADJUST_IN: 'Adjusted up', ADJUST_OUT: 'Adjusted down', HOLD: 'Put on hold', RELEASE_HOLD: 'Hold released', MOVE: 'Moved', LOAD: 'Loaded on a trip' };

function useCommand(identity: Identity) {
  const last = useRef({ fingerprint: '', key: crypto.randomUUID() });
  return async function send<T>(path: string, body: object): Promise<T> {
    const text = JSON.stringify(body);
    // A retry of the same request reuses its key, so it is applied only once.
    if (last.current.fingerprint !== path + text) last.current = { fingerprint: path + text, key: crypto.randomUUID() };
    return request<T>(path, { method: 'POST', headers: actionHeaders(identity, last.current.key), body: text });
  };
}

export function WarehousePage({ identity, route }: { identity: Identity; route: Route }) {
  const writer = canWrite(identity, 'shipments');
  const [facilities, setFacilities] = useState<Facility[] | null>(null);
  const [error, setError] = useState('');
  const facility = route.params.facility ?? facilities?.[0]?.id ?? '';
  const clockZone = useDisplayZone();
  const zone = facilities?.find(f => f.id === facility)?.timezone ?? clockZone;
  const tab = route.params.tab === 'stock' ? 'stock' : 'inbound';
  const go = (params: Record<string, string>) => navigate('warehouse', { facility, tab, ...params });
  useEffect(() => {
    const controller = new AbortController();
    request<{ items: Facility[] }>('/warehouse/facilities', { signal: controller.signal }).then(data => setFacilities(data.items))
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, []);
  if (facilities && !facilities.length) return <><p className="eyebrow">Operations</p><h1>Warehouse</h1>
    <p className="empty-state">No warehouse or cross-dock is available to your account. Facility scope is set by an administrator.</p></>;
  return <><p className="eyebrow">Operations</p><h1>Warehouse</h1>
    <p className="page-intro">Receiving records what physically arrived. Stock on hold or reserved is never offered for planning, and every change stays in the unit history.</p>
    {error && <p role="alert" className="error-banner">{error}</p>}
    <div className="search-row"><label>Warehouse or cross-dock<select value={facility} onChange={e => navigate('warehouse', { facility: e.target.value, tab })}>{facilities?.map(f => <option key={f.id} value={f.id}>{f.name}{f.city ? ` · ${f.city}, ${f.state}` : ''}</option>)}</select></label></div>
    <div className="tabs" role="tablist"><button role="tab" aria-selected={tab === 'inbound'} className={tab === 'inbound' ? 'tab active' : 'tab'} onClick={() => go({ tab: 'inbound', unit: '' })}>Expected inbound</button><button role="tab" aria-selected={tab === 'stock'} className={tab === 'stock' ? 'tab active' : 'tab'} onClick={() => go({ tab: 'stock' })}>On hand</button></div>
    {facility && tab === 'inbound' && <Inbound key={facility} facility={facility} zone={zone} identity={identity} writer={writer} onReceived={unit => go({ tab: 'stock', unit })} />}
    {facility && tab === 'stock' && <Stock key={facility} facility={facility} zone={zone} identity={identity} writer={writer} unitId={route.params.unit ?? ''} onOpen={unit => go({ tab: 'stock', unit })} />}
  </>;
}

function Inbound({ facility, zone, identity, writer, onReceived }: { facility: string; zone: string; identity: Identity; writer: boolean; onReceived: (unit: string) => void }) {
  const [items, setItems] = useState<Expected[] | null>(null);
  const [error, setError] = useState('');
  const [open, setOpen] = useState<Expected | null>(null);
  const [form, setForm] = useState({ quantity: '', damaged: '0', bin: '', time: localNow(zone), notes: '' });
  const [startedAs, setStartedAs] = useState('');
  const markClean = useUnsavedChanges('the receipt form', open !== null && JSON.stringify(form) !== startedAs);
  const [busy, setBusy] = useState(false);
  const send = useCommand(identity);
  useEffect(() => {
    const controller = new AbortController();
    request<{ items: Expected[] }>(`/warehouse/expected?facility_id=${facility}`, { signal: controller.signal }).then(data => setItems(data.items))
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [facility]);
  function start(item: Expected) {
    setOpen(item); setError('');
    const fresh = { quantity: item.ready_to_receive, damaged: '0', bin: '', time: localNow(zone), notes: '' };
    setForm(fresh); setStartedAs(JSON.stringify(fresh));
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!open) return;
    setBusy(true); setError('');
    try {
      const unit = await send<Unit>('/warehouse/receipts', { facility_id: facility, shipment_id: open.shipment_id, cargo_line_id: open.cargo_line_id, leg_id: open.leg_id, allocation_id: open.allocation_id, quantity: form.quantity, damaged_quantity: form.damaged || '0', bin: form.bin || null, received_at: withOffset(form.time, zone), notes: form.notes || null });
      setOpen(null); markClean();
      onReceived(unit.id);
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  return <section className="panel">
    <h2>Expected inbound</h2>
    <p className="field-hint">Freight on local legs and trips bound for this site. Only quantity actually picked up (or delivered here by a trip) can be received.</p>
    {error && <p role="alert" className="error-banner">{error}</p>}
    {items && !items.length && <p className="empty-state">Nothing is on its way to this site.</p>}
    {!!items?.length && <div className="table-scroll"><table><thead><tr><th>Shipment</th><th>Cargo</th><th>Local task or trip</th><th>Picked up</th><th>Received</th><th>Ready to receive</th><th>Not picked up</th>{writer && <th><span className="visually-hidden">Action</span></th>}</tr></thead>
      <tbody>{items.map(item => <tr key={item.leg_id ?? item.allocation_id ?? item.task_id}><td>{item.shipment_ref}</td><td>{item.commodity ?? 'Cargo'} · {item.quantity_unit}</td><td>{item.task_title}<br /><span className="field-hint">{item.task_state}</span></td><td>{item.picked}</td><td>{item.received}</td><td><strong>{item.ready_to_receive}</strong></td><td>{item.not_picked_up}</td>
        {writer && <td><button disabled={Number(item.ready_to_receive) <= 0} onClick={() => start(item)}>Receive {item.shipment_ref}</button></td>}</tr>)}</tbody></table></div>}
    {open && writer && <form className="record-form" onSubmit={submit} aria-label="Receive freight"><h3>Receive {open.shipment_ref} · {open.commodity ?? 'Cargo'}</h3>
      <label>Received quantity ({open.quantity_unit})<input type="number" min="0.01" step="0.01" max={open.ready_to_receive} required value={form.quantity} onChange={e => setForm({ ...form, quantity: e.target.value })} /></label>
      <label>Of which damaged<input type="number" min="0" step="0.01" value={form.damaged} onChange={e => setForm({ ...form, damaged: e.target.value })} /><span className="field-hint">Damaged freight is put on hold at once.</span></label>
      <label>Bin<input value={form.bin} maxLength={40} placeholder="e.g. 1-A" onChange={e => setForm({ ...form, bin: e.target.value })} /></label>
      <label>Received at ({zoneLabel(zone)}, facility time)<input type="datetime-local" required value={form.time} onChange={e => setForm({ ...form, time: e.target.value })} /></label>
      <label>Notes<textarea value={form.notes} maxLength={2000} onChange={e => setForm({ ...form, notes: e.target.value })} /></label>
      <div className="form-actions"><button className="primary" disabled={busy}>Confirm receipt</button><button type="button" onClick={() => setOpen(null)}>Cancel</button></div></form>}
  </section>;
}

function Stock({ facility, zone, identity, writer, unitId, onOpen }: { facility: string; zone: string; identity: Identity; writer: boolean; unitId: string; onOpen: (unit: string) => void }) {
  const [page, setPage] = useState<{ items: Unit[]; totals: Balance } | null>(null);
  const [detail, setDetail] = useState<UnitDetail | null>(null);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    request<{ items: Unit[]; totals: Balance }>(`/warehouse/inventory?facility_id=${facility}&limit=100`, { signal: controller.signal }).then(setPage)
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [facility, revision]);
  useEffect(() => {
    if (!unitId) return;
    const controller = new AbortController();
    request<UnitDetail>(`/warehouse/units/${unitId}`, { signal: controller.signal }).then(setDetail)
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [unitId]);
  const shown = detail && detail.id === unitId ? detail : null;
  return <>
    <section className="panel"><h2>On hand</h2>
      {error && <p role="alert" className="error-banner">{error}</p>}
      {page && <p className="field-hint">On hand {page.totals.on_hand} · on hold {page.totals.hold} · reserved {page.totals.reserved} · <strong>available {page.totals.available}</strong></p>}
      {page && !page.items.length && <p className="empty-state">No freight is stored here.</p>}
      {!!page?.items.length && <div className="table-scroll"><table><thead><tr><th>Unit</th><th>Shipment</th><th>Bin</th><th>On hand</th><th>On hold</th><th>Reserved</th><th>Available</th></tr></thead>
        <tbody>{page.items.map(unit => <tr key={unit.id} className={unit.id === unitId ? 'row-selected' : ''}><td><button className="link-button" onClick={() => onOpen(unit.id)}>{unit.label}</button></td><td>{unit.shipment_ref}</td><td>{unit.bin ?? '—'}</td><td>{unit.on_hand} {unit.quantity_unit}</td><td>{unit.hold}</td><td>{unit.reserved}</td><td><strong>{unit.available}</strong></td></tr>)}</tbody></table></div>}
    </section>
    {shown && <UnitPanel unit={shown} zone={zone} identity={identity} writer={writer} onChanged={next => { setDetail(next); setRevision(r => r + 1); }} />}
  </>;
}

function UnitPanel({ unit, zone, identity, writer, onChanged }: { unit: UnitDetail; zone: string; identity: Identity; writer: boolean; onChanged: (unit: UnitDetail) => void }) {
  const [kind, setKind] = useState('MOVE');
  const [quantity, setQuantity] = useState('');
  const [bin, setBin] = useState('');
  const [reason, setReason] = useState('');
  const [purpose, setPurpose] = useState('');
  const [reserveQty, setReserveQty] = useState('');
  const [releaseReason, setReleaseReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const send = useCommand(identity);
  async function run(path: string, body: object) {
    setBusy(true); setError('');
    try { onChanged(await send<UnitDetail>(path, body)); setQuantity(''); setReason(''); setBin(''); setReserveQty(''); setPurpose(''); setReleaseReason(''); }
    catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  const active = unit.reservations.filter(r => r.state === 'ACTIVE');
  return <section className="panel" aria-label={`Handling unit ${unit.label}`}>
    <div className="panel-heading"><div><p className="eyebrow">Handling unit</p><h2>{unit.label} · {unit.shipment_ref}</h2></div></div>
    <p>Bin {unit.bin ?? 'not set'} · on hand {unit.on_hand} {unit.quantity_unit} · on hold {unit.hold} · reserved {unit.reserved} · <strong>available {unit.available}</strong></p>
    <p className="field-hint">Received {unit.receipt.quantity} on {when(unit.receipt.received_at, zone)}{Number(unit.receipt.damaged_quantity) > 0 ? `, ${unit.receipt.damaged_quantity} damaged` : ''}.{unit.receipt.notes ? ` ${unit.receipt.notes}` : ''}</p>
    {error && <p role="alert" className="error-banner">{error}</p>}
    {writer && <div className="two-column">
      <form className="record-form" aria-label="Record a stock change" onSubmit={e => { e.preventDefault(); void run(`/warehouse/units/${unit.id}/movements`, kind === 'MOVE' ? { version: unit.version, kind, bin } : { version: unit.version, kind, quantity, reason }); }}>
        <h3>Stock change</h3>
        <label>Change<select value={kind} onChange={e => setKind(e.target.value)}><option value="MOVE">Move to another bin</option><option value="HOLD">Put on hold</option><option value="RELEASE_HOLD">Release hold</option><option value="ADJUST_OUT">Adjust down (count)</option><option value="ADJUST_IN">Adjust up (found)</option></select></label>
        {kind === 'MOVE' ? <label>New bin<input required maxLength={40} value={bin} onChange={e => setBin(e.target.value)} /></label>
          : <><label>Quantity<input type="number" min="0.01" step="0.01" required value={quantity} onChange={e => setQuantity(e.target.value)} /></label><label>Reason<input required maxLength={2000} value={reason} onChange={e => setReason(e.target.value)} /></label></>}
        <button className="primary" disabled={busy}>Save change</button></form>
      <form className="record-form" aria-label="Reserve stock" onSubmit={e => { e.preventDefault(); void run(`/warehouse/units/${unit.id}/reservations`, { quantity: reserveQty, purpose }); }}>
        <h3>Reserve</h3><p className="field-hint">A reservation keeps freight for a plan; it stays in this bin until loaded.</p>
        <label>Quantity<input type="number" min="0.01" step="0.01" max={unit.available} required value={reserveQty} onChange={e => setReserveQty(e.target.value)} /></label>
        <label>For<input required maxLength={200} placeholder="Trip or customer request" value={purpose} onChange={e => setPurpose(e.target.value)} /></label>
        <button disabled={busy || Number(unit.available) <= 0}>Reserve</button></form>
    </div>}
    <h3>Reservations</h3>
    {!unit.reservations.length ? <p className="field-hint">None.</p> : <ul className="plain-list">{unit.reservations.map(r => <li key={r.id}>{r.quantity} for {r.purpose} · {r.state === 'ACTIVE' ? 'active' : `released: ${r.release_reason}`}
      {writer && r.state === 'ACTIVE' && <> <button disabled={busy || !releaseReason} onClick={() => void run(`/warehouse/reservations/${r.id}/release`, { reason: releaseReason })}>Release {r.quantity}</button></>}</li>)}</ul>}
    {writer && !!active.length && <label>Release reason<input value={releaseReason} maxLength={2000} onChange={e => setReleaseReason(e.target.value)} /></label>}
    <h3>History</h3>
    <ol className="plain-list">{unit.movements.map(m => <li key={m.id}>{when(m.occurred_at, zone)} · {kindLabels[m.kind] ?? m.kind}{m.quantity ? ` ${m.quantity}` : ''}{m.bin ? ` → ${m.bin}` : ''}{m.reason ? ` · ${m.reason}` : ''}</li>)}</ol>
  </section>;
}
