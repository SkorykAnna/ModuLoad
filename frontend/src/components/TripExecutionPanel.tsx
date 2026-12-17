import { useEffect, useRef, useState, type FormEvent } from 'react';
import { actionHeaders, errorMessage, request, type Identity } from '../api/client';
import type { Plan } from './TripPlanPanel';
import { MAX_BYTES, uploadDocument } from './ShipmentDocuments';
import type { ShipmentDetail } from './shipmentModel';
import { formatIn, nowIn, useDisplayZone, zoneLabel } from '../app/timeZone';
import { localNow, withOffset } from './WarehousePage';

type Progress = { planned: string; loaded: string; to_load: string; on_board: string; delivered: string; short: string; damaged: string; refused: string; returned: string };
type Execution = Omit<Plan, 'allocations'> & {
  allocations: (Plan['allocations'][number] & { progress: Progress })[];
  events: { id: string; allocation_id: string; kind: string; quantity: string; occurred_at: string; notes: string | null }[];
  manifest: { plan_revision: number; created_at: string; dispatched_at: string } | null;
  pods: { id: string; shipment_id: string; received_at: string; document_reference: string; notes: string | null; document_id?: string }[];
  on_board: string;
};
type Facility = { id: string; name: string };

const labels: Record<string, string> = { LOAD: 'Loaded from stock', PICKUP: 'Picked up', DELIVER: 'Delivered', SHORT: 'Short', DAMAGE: 'Delivered damaged', REFUSE: 'Refused', RETURN: 'Returned to warehouse' };

/** Which confirmations make sense for a line of freight right now. */
export function actionsFor(row: { source: string; progress: Progress }, dispatched: boolean): string[] {
  const actions: string[] = [];
  if (Number(row.progress.to_load) > 0) actions.push(row.source === 'WAREHOUSE' ? 'LOAD' : 'PICKUP');
  if (dispatched && Number(row.progress.on_board) > 0) actions.push('DELIVER', 'SHORT', 'DAMAGE', 'REFUSE', 'RETURN');
  return actions;
}

export function TripExecutionPanel({ tripId, identity, writable, revision, onChanged }: { tripId: string; identity: Identity; writable: boolean; revision: number; onChanged: () => void }) {
  const [view, setView] = useState<Execution | null>(null);
  const clock = useDisplayZone();
  /** Loading and pickups happen at the pickup stop, everything else at the delivery stop. */
  const eventZone = (a: { pickup_stop: number; delivery_stop: number } | undefined, kind: string) =>
    (a && view?.stops[['LOAD', 'PICKUP'].includes(kind) ? a.pickup_stop : a.delivery_stop]?.timezone) || clock;
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({ allocation: '', kind: '', quantity: '', time: localNow(), notes: '', returnTo: '' });
  const [pod, setPod] = useState({ shipment: '' });
  const podFile = useRef<HTMLInputElement>(null);
  const [storage, setStorage] = useState<Facility[]>([]);
  const last = useRef({ fingerprint: '', key: crypto.randomUUID() });
  useEffect(() => {
    const controller = new AbortController();
    request<Execution>(`/trips/${tripId}/execution`, { signal: controller.signal }).then(setView).catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    request<{ items: Facility[] }>('/warehouse/facilities', { signal: controller.signal }).then(data => setStorage(data.items)).catch(() => undefined);
    return () => controller.abort();
  }, [tripId, revision]);
  async function send<T>(path: string, body: object): Promise<T | null> {
    const text = JSON.stringify(body);
    if (last.current.fingerprint !== path + text) last.current = { fingerprint: path + text, key: crypto.randomUUID() };
    setBusy(true); setError('');
    try { return await request<T>(path, { method: 'POST', headers: actionHeaders(identity, last.current.key), body: text }); }
    catch (problem) { setError(errorMessage(problem)); return null; }
    finally { setBusy(false); }
  }
  async function record(event: FormEvent) {
    event.preventDefault();
    const next = await send<Execution>(`/trips/${tripId}/execution/events`, { allocation_id: form.allocation, kind: form.kind, quantity: form.quantity, occurred_at: withOffset(form.time, eventZone(view?.allocations.find(a => a.id === form.allocation), form.kind)), notes: form.notes || null, return_to: form.kind === 'RETURN' ? form.returnTo : null });
    if (next) { setView(next); setForm({ ...form, kind: '', quantity: '', notes: '' }); onChanged(); }
  }
  async function savePod(event: FormEvent) {
    event.preventDefault();
    const file = podFile.current?.files?.[0];
    if (!view || !file) { setError('Choose the POD file.'); return; }
    if (file.size > MAX_BYTES) { setError(`${file.name} is larger than 4 MB.`); return; }
    setBusy(true); setError('');
    try {
      // The POD belongs to the shipment's delivery stop where this trip delivers it.
      const detail = await request<ShipmentDetail>(`/shipments/${pod.shipment}`);
      const sites = new Set(view.allocations.filter(a => a.shipment_id === pod.shipment).map(a => view.stops[a.delivery_stop]?.location_id));
      const deliveries = detail.stops.filter(stop => stop.stop_type === 'DELIVERY');
      const stop = deliveries.find(item => item.location_id && sites.has(item.location_id)) ?? (deliveries.length === 1 ? deliveries[0] : null);
      await uploadDocument(identity, pod.shipment, file, 'POD', stop?.id ?? null, crypto.randomUUID());
      if (podFile.current) podFile.current.value = '';
      setView(await request<Execution>(`/trips/${tripId}/execution`));
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  if (!view || view.plan_state !== 'PUBLISHED') return null;
  const dispatched = view.status === 'DISPATCHED' || view.status === 'IN_PROGRESS';
  const open = writable && !['COMPLETED', 'CANCELLED'].includes(view.status);
  const row = view.allocations.find(a => a.id === form.allocation);
  const choices = row ? actionsFor(row, dispatched) : [];
  const shipments = [...new Map(view.allocations.map(a => [a.shipment_id, a.shipment_ref ?? 'Shipment'])).entries()];
  const stopName = (index: number) => view.stops[index]?.location_name ?? '—';
  return <section className="panel" aria-label="Loading and delivery">
    <div className="panel-heading"><div><h2>Loading and delivery</h2><p className="field-hint">Only confirmed actuals count; nothing is recorded from tracking. On board now: {view.on_board}.{view.manifest ? ` Manifest frozen at dispatch ${formatIn(view.manifest.dispatched_at, clock)} (plan revision ${view.manifest.plan_revision}).` : ' The manifest is frozen when the trip is dispatched.'}</p></div></div>
    {error && <p role="alert" className="error-banner">{error}</p>}
    <div className="table-scroll"><table><thead><tr><th>Freight</th><th>Route</th><th>Planned</th><th>On board</th><th>Delivered</th><th>Short / damaged</th><th>Refused / returned</th></tr></thead>
      <tbody>{view.allocations.map(a => <tr key={a.id}><td>{a.shipment_ref} · {a.commodity ?? 'Cargo'}{a.unit_label ? ` · ${a.unit_label}` : ''}</td><td>{stopName(a.pickup_stop)} → {stopName(a.delivery_stop)}</td><td>{a.progress.planned}</td><td><strong>{a.progress.on_board}</strong>{Number(a.progress.to_load) > 0 ? ` (${a.progress.to_load} to load)` : ''}</td><td>{a.progress.delivered}</td><td>{a.progress.short} / {a.progress.damaged}</td><td>{a.progress.refused} / {a.progress.returned}</td></tr>)}</tbody></table></div>
    {open && <form className="record-form" onSubmit={record} aria-label="Confirm freight">
      <h3>Confirm what happened</h3>
      <label>Freight<select required value={form.allocation} onChange={e => setForm({ ...form, allocation: e.target.value, kind: '' })}><option value="">Choose freight</option>{view.allocations.map(a => <option key={a.id} value={a.id}>{a.shipment_ref} · {a.commodity ?? 'Cargo'} ({stopName(a.pickup_stop)} → {stopName(a.delivery_stop)})</option>)}</select></label>
      {row && <label>Event<select required value={form.kind} onChange={e => setForm({ ...form, kind: e.target.value, time: nowIn(eventZone(row, e.target.value)), quantity: e.target.value === 'LOAD' || e.target.value === 'PICKUP' ? row.progress.to_load : row.progress.on_board })}><option value="">{choices.length ? 'Choose' : dispatched ? 'Nothing to confirm' : 'Dispatch before delivery'}</option>{choices.map(k => <option key={k} value={k}>{labels[k]}</option>)}</select></label>}
      {form.kind && <><label>Quantity<input type="number" min="0.01" step="0.01" required value={form.quantity} onChange={e => setForm({ ...form, quantity: e.target.value })} /></label>
        <label>When ({zoneLabel(eventZone(row, form.kind))}, local time at the stop)<input type="datetime-local" required value={form.time} onChange={e => setForm({ ...form, time: e.target.value })} /></label>
        {form.kind === 'RETURN' && <label>Return to<select required value={form.returnTo} onChange={e => setForm({ ...form, returnTo: e.target.value })}><option value="">Choose a warehouse</option>{storage.map(f => <option key={f.id} value={f.id}>{f.name}</option>)}</select></label>}
        <label>Notes{['SHORT', 'DAMAGE', 'REFUSE', 'RETURN'].includes(form.kind) ? ' (required)' : ''}<textarea required={['SHORT', 'DAMAGE', 'REFUSE', 'RETURN'].includes(form.kind)} maxLength={2000} value={form.notes} onChange={e => setForm({ ...form, notes: e.target.value })} /></label>
        <button className="primary" disabled={busy}>Confirm {labels[form.kind].toLowerCase()}</button></>}
    </form>}
    <h3>History</h3>
    {!view.events.length ? <p className="field-hint">Nothing confirmed yet.</p> : <ol className="plain-list">{view.events.map(e => { const a = view.allocations.find(x => x.id === e.allocation_id); return <li key={e.id}>{formatIn(e.occurred_at, eventZone(a, e.kind))} · {labels[e.kind]} {e.quantity} · {a?.shipment_ref}{e.notes ? ` · ${e.notes}` : ''}</li>; })}</ol>}
    <h3>Proof of delivery</h3>
    <p className="field-hint">A POD is recorded separately from the delivery. The file is kept on the shipment (Documents); the shipment closes once every delivery has one.</p>
    {view.pods.length > 0 && <ul className="plain-list">{view.pods.map(p => <li key={p.id}>{shipments.find(([id]) => id === p.shipment_id)?.[1]} · {p.document_id ? <a href={`/api/v1/shipments/${p.shipment_id}/documents/${p.document_id}/file`} target="_blank" rel="noopener noreferrer">{p.document_reference}</a> : p.document_reference} · {formatIn(p.received_at, clock)}</li>)}</ul>}
    {writable && <form className="search-row" onSubmit={savePod} aria-label="Upload proof of delivery"><label>Shipment<select required value={pod.shipment} onChange={e => setPod({ shipment: e.target.value })}><option value="">Choose</option>{shipments.map(([id, ref]) => <option key={id} value={id}>{ref}</option>)}</select></label><label>POD file<input ref={podFile} type="file" required accept="application/pdf,image/jpeg,image/png,image/webp" /></label><button disabled={busy}>Upload POD</button></form>}
  </section>;
}
