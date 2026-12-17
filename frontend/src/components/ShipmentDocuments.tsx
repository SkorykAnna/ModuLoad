import { useEffect, useRef, useState, type FormEvent } from 'react';
import { actionHeaders, errorMessage, request, type Identity } from '../api/client';
import { formatIn, useDisplayZone } from '../app/timeZone';
import type { ShipmentDetail } from './shipmentModel';

export type ShipmentDocument = { id: string; stop_id: string | null; kind: string; filename: string; content_type: string; size_bytes: number; notes: string | null; uploaded_at: string; active: boolean; removal_reason: string | null };
type Stop = ShipmentDetail['stops'][number];

export const kindLabels: Record<string, string> = { RATE_CON: 'Rate confirmation', BOL: 'BOL', CARGO_PHOTO: 'Cargo photo', POD: 'POD', OTHER: 'Other' };
const stopKind: Record<string, string> = { BOL: 'PICKUP', CARGO_PHOTO: 'PICKUP', POD: 'DELIVERY' };
const accepts: Record<string, string> = { RATE_CON: 'application/pdf', CARGO_PHOTO: 'image/jpeg,image/png,image/webp' };
export const MAX_BYTES = 4 * 1024 * 1024;

/** What each stop still needs: BOL and a cargo photo before pickup, a POD before closing. */
export function paperwork(stops: Stop[], documents: ShipmentDocument[]) {
  const has = (stopId: string, kind: string) => documents.some(d => d.active && d.stop_id === stopId && d.kind === kind);
  return stops.map(stop => ({
    stop,
    needs: (stop.stop_type === 'PICKUP' ? ['BOL', 'CARGO_PHOTO'] : ['POD']).map(kind => ({ kind, done: has(stop.id, kind) })),
  }));
}

/** Upload one file as a shipment document. The server reads the real type from the bytes. */
export function uploadDocument(identity: Identity, shipmentId: string, file: File, kind: string, stopId: string | null, key: string, notes = '') {
  const params = new URLSearchParams({ kind, filename: file.name });
  if (stopId) params.set('stop_id', stopId);
  if (notes) params.set('notes', notes);
  return request<ShipmentDocument>(`/shipments/${shipmentId}/documents?${params}`, {
    method: 'POST', headers: { ...actionHeaders(identity, key), 'Content-Type': file.type || 'application/octet-stream' }, body: file, signal: AbortSignal.timeout(60000),
  });
}

export function ShipmentDocuments({ shipment, identity, writable, names }: { shipment: ShipmentDetail; identity: Identity; writable: boolean; names: Map<string, { name: string }> }) {
  const [documents, setDocuments] = useState<ShipmentDocument[] | null>(null);
  const clock = useDisplayZone();
  const [kind, setKind] = useState('BOL');
  const [stopId, setStopId] = useState('');
  const [notes, setNotes] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [showRemoved, setShowRemoved] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const load = () => request<{ items: ShipmentDocument[] }>(`/shipments/${shipment.id}/documents`).then(data => setDocuments(data.items)).catch(problem => setError(errorMessage(problem)));
  useEffect(() => { void load(); }, [shipment.id, shipment.version]); // eslint-disable-line react-hooks/exhaustive-deps
  const place = (stop: Stop) => `${stop.stop_type === 'PICKUP' ? 'Pickup' : 'Delivery'} ${stop.sequence} · ${(stop.location_id ? names.get(stop.location_id)?.name : null) ?? stop.unresolved_location ?? ''}`;
  const choices = shipment.stops.filter(stop => !stopKind[kind] || stop.stop_type === stopKind[kind]);
  const chosenStop = stopKind[kind] ? (choices.length === 1 ? choices[0].id : stopId) : '';

  async function submit(event: FormEvent) {
    event.preventDefault();
    const files = Array.from(input.current?.files ?? []);
    if (!files.length) { setError('Choose a file.'); return; }
    const large = files.find(file => file.size > MAX_BYTES);
    if (large) { setError(`${large.name} is larger than 4 MB.`); return; }
    if (stopKind[kind] && !chosenStop) { setError('Choose the stop.'); return; }
    setBusy(true); setError('');
    try {
      for (const file of files.slice(0, 10)) await uploadDocument(identity, shipment.id, file, kind, chosenStop || null, crypto.randomUUID(), notes);
      if (input.current) input.current.value = '';
      setNotes('');
      await load();
    } catch (problem) { setError(errorMessage(problem)); await load(); }
    finally { setBusy(false); }
  }
  async function remove(document: ShipmentDocument) {
    const reason = window.prompt(`Why remove ${document.filename}? The file stays in the history.`);
    if (!reason?.trim()) return;
    try {
      await request(`/shipments/${shipment.id}/documents/${document.id}/remove`, { method: 'POST', headers: actionHeaders(identity), body: JSON.stringify({ reason }) });
      await load();
    } catch (problem) { setError(errorMessage(problem)); }
  }
  const shown = (documents ?? []).filter(d => showRemoved || d.active);
  const checklist = paperwork(shipment.stops, documents ?? []);
  return <section className="panel" aria-label="Documents">
    <div className="panel-heading"><div><p className="eyebrow">Paperwork</p><h2>Documents</h2></div></div>
    <p className="field-hint">A pickup is confirmed once its BOL and a cargo photo are uploaded; the shipment closes once every delivery has its POD. PDF, JPEG, PNG or WebP, up to 4 MB.</p>
    {error && <p role="alert" className="error-banner">{error}</p>}
    <ul className="plain-list" aria-label="Paperwork by stop">{checklist.map(({ stop, needs }) => <li key={stop.id}>{place(stop)}: {needs.map(n => <span key={n.kind} className={`status-badge ${n.done ? 'tone-good' : 'tone-warn'}`}>{n.done ? '✓' : '✗'} {kindLabels[n.kind]}</span>)}</li>)}</ul>
    {documents && !shown.length && <p className="field-hint">No documents yet.</p>}
    {shown.length > 0 && <div className="table-scroll"><table><thead><tr><th>Document</th><th>Type</th><th>Stop</th><th>Uploaded</th>{writable && <th><span className="visually-hidden">Action</span></th>}</tr></thead>
      <tbody>{shown.map(d => { const stop = shipment.stops.find(s => s.id === d.stop_id); return <tr key={d.id} className={d.active ? '' : 'muted'}>
        <td>{writable && d.active ? <a href={`/api/v1/shipments/${shipment.id}/documents/${d.id}/file`} target="_blank" rel="noopener noreferrer">{d.filename}</a> : d.filename}{d.notes ? <><br /><span className="field-hint">{d.notes}</span></> : null}{!d.active && <><br /><span className="field-hint">Removed: {d.removal_reason}</span></>}</td>
        <td>{kindLabels[d.kind] ?? d.kind}</td><td>{stop ? place(stop) : 'Whole shipment'}</td><td>{formatIn(d.uploaded_at, clock)} · {Math.ceil(d.size_bytes / 1024)} KB</td>
        {writable && <td>{d.active && <button onClick={() => void remove(d)}>Remove {d.filename}</button>}</td>}</tr>; })}</tbody></table></div>}
    {(documents ?? []).some(d => !d.active) && <label className="inline-check"><input type="checkbox" checked={showRemoved} onChange={e => setShowRemoved(e.target.checked)} /> Show removed documents</label>}
    {writable && <form className="record-form" onSubmit={submit} aria-label="Upload documents">
      <label>Type<select value={kind} onChange={e => { setKind(e.target.value); setStopId(''); }}>{Object.entries(kindLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      {stopKind[kind] && choices.length > 1 && <label>Stop<select required value={stopId} onChange={e => setStopId(e.target.value)}><option value="">Choose the stop</option>{choices.map(stop => <option key={stop.id} value={stop.id}>{place(stop)}</option>)}</select></label>}
      <label>File{kind === 'CARGO_PHOTO' ? 's' : ''}<input ref={input} type="file" multiple={kind === 'CARGO_PHOTO'} accept={accepts[kind] ?? 'application/pdf,image/jpeg,image/png,image/webp'} capture={kind === 'CARGO_PHOTO' ? 'environment' : undefined} /></label>
      <label>Notes<input maxLength={2000} value={notes} onChange={e => setNotes(e.target.value)} /></label>
      <button className="primary" disabled={busy}>{busy ? 'Uploading…' : 'Upload'}</button>
    </form>}
  </section>;
}
