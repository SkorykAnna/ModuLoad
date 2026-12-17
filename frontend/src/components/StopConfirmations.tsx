import { useState, type FormEvent } from 'react';
import { actionHeaders, errorMessage, request, type Identity, type RecordData } from '../api/client';
import { zoneAbbr, zoneLabel } from '../app/timeZone';
import type { ShipmentDetail } from './shipmentModel';

type Stop = ShipmentDetail['stops'][number];
const CAN_CONFIRM: Record<string, Record<'PICKUP' | 'DELIVERY', boolean>> = {
  BOOKED: { PICKUP: true, DELIVERY: false },
  ACTIVE: { PICKUP: true, DELIVERY: true },
  DELIVERED: { PICKUP: false, DELIVERY: true },
};
const nowLocal = (timezone: string | null) => {
  try {
    const parts = new Intl.DateTimeFormat('sv-SE', { timeZone: timezone ?? undefined, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date());
    return parts.replace(' ', 'T');
  } catch { return ''; }
};

/**
 * What actually happened at each stop. Status buttons above stay locked until these are
 * entered: picked up → Active, every delivery → Delivered, POD on every delivery → Closed.
 */
export function StopConfirmations({ shipment, identity, writable, blocked, names, onChanged }: {
  shipment: ShipmentDetail; identity: Identity; writable: boolean; blocked: boolean;
  names: Map<string, RecordData>; onChanged: (next: ShipmentDetail) => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const [form, setForm] = useState({ local_time: '', pod_reference: '', notes: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  function start(stop: Stop) {
    const existing = stop.confirmations?.[0];
    setForm({ local_time: existing?.local_time ?? nowLocal(stop.timezone ?? stop.appointment?.timezone ?? null), pod_reference: existing?.pod_reference ?? '', notes: existing?.notes ?? '' });
    setOpen(stop.id); setError('');
  }
  async function save(event: FormEvent, stop: Stop) {
    event.preventDefault(); setBusy(true); setError('');
    try {
      const next = await request<ShipmentDetail>(`/shipments/${shipment.id}/stops/${stop.id}/confirmations`, {
        method: 'POST', headers: actionHeaders(identity, crypto.randomUUID()),
        body: JSON.stringify({
          event: stop.stop_type === 'PICKUP' ? 'PICKED_UP' : 'DELIVERED', local_time: form.local_time, version: shipment.version,
          pod_reference: stop.stop_type === 'DELIVERY' ? form.pod_reference || null : null, notes: form.notes || null,
        }),
      });
      onChanged(next); setOpen(null);
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }

  const place = (stop: Stop) => (stop.location_id ? names.get(stop.location_id)?.name : null) ?? stop.unresolved_location ?? `Stop ${stop.sequence}`;
  const next = shipment.status === 'BOOKED' ? 'Upload the BOL and a cargo photo, then confirm a pickup to mark the shipment active.'
    : shipment.status === 'ACTIVE' ? 'Confirm every delivery to mark it delivered.'
    : 'Upload the POD of every delivery (Documents below) to close it.';
  return <section className="panel" aria-labelledby="confirm-title">
    <div className="panel-heading"><div><p className="eyebrow">What actually happened</p><h2 id="confirm-title">Stop confirmations</h2></div></div>
    <div className="record-form">
      <p className="field-help">{next} Plans and tracking pings never count as a confirmation.</p>
      {blocked && <p className="field-help">Save your shipment changes first.</p>}
      {error && <p role="alert" className="error-banner">{error}</p>}
      <table className="history-table confirm-table"><thead><tr><th>Stop</th><th>Actual time (facility)</th><th>POD</th><th /></tr></thead>
        <tbody>{shipment.stops.map(stop => {
          const done = stop.confirmations?.[0];
          const allowed = writable && !blocked && CAN_CONFIRM[shipment.status]?.[stop.stop_type];
          return [<tr key={stop.id}>
            <td><strong>{stop.sequence}. {stop.stop_type === 'PICKUP' ? 'Pickup' : 'Delivery'}</strong><small>{place(stop)}</small></td>
            <td>{done ? <span className="confirmed">✓ {done.event === 'PICKED_UP' ? 'Picked up' : 'Delivered'} {done.local_time.replace('T', ' ')} <small>{zoneAbbr(done.timezone, new Date(done.occurred_at))}</small></span> : <span className="muted">Not confirmed</span>}</td>
            <td>{stop.stop_type === 'DELIVERY' ? (done?.pod_reference ?? <span className="muted">—</span>) : ''}</td>
            <td>{allowed && open !== stop.id && <button type="button" onClick={() => start(stop)}>{done ? 'Edit' : stop.stop_type === 'PICKUP' ? 'Confirm pickup' : 'Confirm delivery'}</button>}</td>
          </tr>,
          open === stop.id && <tr key={`${stop.id}-form`}><td colSpan={4}>
            <form className="form-grid" onSubmit={event => save(event, stop)}>
              <label>{stop.stop_type === 'PICKUP' ? 'Picked up at' : 'Delivered at'} ({stop.timezone ?? stop.appointment?.timezone ? zoneLabel(String(stop.timezone ?? stop.appointment?.timezone)) : 'facility time'})<input type="datetime-local" required value={form.local_time} onChange={event => setForm({ ...form, local_time: event.target.value })} /></label>
              {stop.stop_type === 'DELIVERY' && <label>POD reference (optional)<input maxLength={100} value={form.pod_reference} placeholder="e.g. POD number" onChange={event => setForm({ ...form, pod_reference: event.target.value })} /></label>}
              <label className="wide">Notes<input maxLength={2000} value={form.notes} placeholder="Who confirmed, OS&D, seal #" onChange={event => setForm({ ...form, notes: event.target.value })} /></label>
              <div className="align-end row-actions"><button className="primary" disabled={busy}>Save confirmation</button><button type="button" onClick={() => setOpen(null)}>Cancel</button></div>
            </form></td></tr>];
        })}</tbody></table>
    </div>
  </section>;
}
