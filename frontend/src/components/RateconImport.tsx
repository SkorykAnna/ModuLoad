import { useState } from 'react';
import { actionHeaders, errorMessage, request, type Identity, type Page, type RecordData } from '../api/client';
import { navigate } from '../app/navigation';
import { uploadDocument } from './ShipmentDocuments';
import { addressComplete, chargesFrom, locationPayload, reviewFrom, sameAddress, shipmentDraftFrom, type ParsedRatecon, type Review, type ReviewStop } from './rateconModel';
import { shipmentPayload, type ShipmentDetail } from './shipmentModel';

const ISSUE: Record<string, string> = {
  ADDRESS_NOT_FOUND: 'No “City, ST ZIP” line found', STREET_NOT_FOUND: 'Street line not found', DATE_NOT_FOUND: 'No date found',
  YEAR_MISSING: 'Date has no year', TIME_NOT_FOUND: 'No time or window found', TIMEZONE_CHECK_SPLIT_STATE: 'State spans two time zones — check',
  NO_PICKUP_FOUND: 'No pickup found', NO_DELIVERY_FOUND: 'No delivery found', RATE_NOT_FOUND: 'No rate found', HAZMAT_MENTIONED: 'Mentions hazmat — check the load',
};
const label = (code: string) => ISSUE[code] ?? code.replaceAll('_', ' ').toLowerCase();
type Item = { file: string; pdf: File; review: Review; commitment: 'CONFIRMED' | 'TENTATIVE' };

/** One or more rate confirmations → one shipment each; two or more go on one trip. */
export function RateconImport({ identity }: { identity: Identity }) {
  const [items, setItems] = useState<Item[]>([]);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');

  async function upload(files: FileList | null) {
    if (!files?.length) return;
    setError('');
    const added: Item[] = [];
    for (const file of Array.from(files).slice(0, 10)) {
      if (file.type && file.type !== 'application/pdf') { setError(`${file.name}: choose PDF files only.`); continue; }
      setBusy(`Reading ${file.name}…`);
      try {
        const result = await request<{ draft: ParsedRatecon }>('/ratecons/parse', {
          method: 'POST', headers: { ...actionHeaders(identity), 'Content-Type': 'application/pdf' }, body: file, signal: AbortSignal.timeout(30000),
        });
        added.push({ file: file.name, pdf: file, review: reviewFrom(result.draft), commitment: 'CONFIRMED' });
      } catch (problem) { setError(`${file.name}: ${errorMessage(problem)}`); }
    }
    setItems(current => [...current, ...added]);
    setBusy('');
  }

  const patch = (index: number, change: Partial<Review>) => setItems(current => current.map((item, i) => i === index ? { ...item, review: { ...item.review, ...change } } : item));
  const setStop = (index: number, stop: number, change: Partial<ReviewStop>) => setItems(current => current.map((item, i) => i === index ? { ...item, review: { ...item.review, stops: item.review.stops.map((s, j) => j === stop ? { ...s, ...change } : s) } } : item));

  async function facility(stop: ReviewStop, made: Map<string, string>): Promise<string> {
    const key = `${stop.address_line}|${stop.postal_code}`.toUpperCase();
    const known = made.get(key);
    if (known) return known;
    const found = await request<Page>(`/references/locations?q=${encodeURIComponent(stop.address_line.trim())}&limit=25`);
    const match = found.items.find((item: RecordData) => item.kind === 'FACILITY' && sameAddress(stop, item));
    const location = match ?? await request<RecordData>('/references/locations', {
      method: 'POST', headers: actionHeaders(identity, crypto.randomUUID()), body: JSON.stringify(locationPayload(stop)),
    });
    made.set(key, location.id);
    return location.id;
  }

  async function create() {
    for (const [index, item] of items.entries()) {
      const bad = item.review.stops.findIndex(stop => !addressComplete(stop));
      if (item.review.stops.length < 2) { setError(`${item.file}: a shipment needs at least a pickup and a delivery.`); return; }
      if (bad >= 0) { setError(`${item.file}, stop ${bad + 1}: name the facility with street, city, state and ZIP.`); return; }
      if (index > 9) break;
    }
    setError('');
    const made = new Map<string, string>();
    const created: ShipmentDetail[] = [];
    try {
      for (const item of items) {
        setBusy(`Facilities for ${item.file}…`);
        const ids: string[] = [];
        for (const stop of item.review.stops) ids.push(await facility(stop, made));
        setBusy(`Creating the shipment for ${item.file}…`);
        const shipment = await request<ShipmentDetail>('/shipments', {
          method: 'POST', headers: actionHeaders(identity, crypto.randomUUID()), body: JSON.stringify(shipmentPayload(shipmentDraftFrom(item.review, ids))),
        });
        created.push(shipment);
        for (const charge of chargesFrom(item.review)) {
          await request(`/shipments/${shipment.id}/charges`, { method: 'POST', headers: actionHeaders(identity), body: JSON.stringify({ ...charge, source: 'RATECON' }) });
        }
        // The rate confirmation itself is kept on the new shipment.
        await uploadDocument(identity, shipment.id, item.pdf, 'RATE_CON', null, crypto.randomUUID());
        const miles = Number(item.review.miles.replace(/,/g, ''));
        if (item.review.miles.trim() && Number.isFinite(miles) && miles >= 0) {
          await request(`/shipments/${shipment.id}/miles`, { method: 'PUT', headers: actionHeaders(identity), body: JSON.stringify({ miles: miles.toFixed(1), source: 'RATECON' }) });
        }
      }
      if (created.length > 1) {
        setBusy('Putting the shipments on one trip…');
        const trip = await request<{ id: string }>('/trips', {
          method: 'POST', headers: actionHeaders(identity),
          body: JSON.stringify({ shipments: created.map((shipment, i) => ({ shipment_id: shipment.id, commitment: items[i].commitment })) }),
        });
        navigate('trips', { id: trip.id });
      } else navigate('shipments', { id: created[0].id });
    } catch (problem) {
      setError(`${errorMessage(problem)}${created.length ? ` Already created: ${created.map(s => s.internal_ref).join(', ')}.` : ''}`);
    } finally { setBusy(''); }
  }

  return <section className="panel ratecon" aria-labelledby="ratecon-title">
    <div className="panel-heading"><div><p className="eyebrow">Fastest start</p><h2 id="ratecon-title">From rate confirmation PDF</h2></div></div>
    <div className="record-form">
      <p className="field-help">Add one or several text PDFs (a partial or consolidation can have several). Each becomes its own shipment with its own references and rate; two or more go on one trip. PDFs are read once and not stored. Scans are not supported yet.</p>
      <label>Rate confirmation PDF(s)<input type="file" multiple accept="application/pdf,.pdf" onChange={event => { void upload(event.target.files); event.target.value = ''; }} disabled={Boolean(busy)} /></label>
      {busy && <p role="status">{busy}</p>}
      {error && <p role="alert" className="error-banner">{error}</p>}
      {items.map((item, index) => {
        const review = item.review;
        const text = (field: keyof Review, title: string, wide = false) =>
          <label className={wide ? 'wide' : undefined}>{title}<input value={String(review[field] ?? '')} onChange={event => patch(index, { [field]: event.target.value } as Partial<Review>)} /></label>;
        return <details key={`${item.file}-${index}`} className="ratecon-item" open={items.length === 1 || index === items.length - 1}>
          <summary><strong>{item.file}</strong> · {review.load_number || 'no load #'} · {review.stops.length} stops{review.total ? ` · $${review.total}` : ''}</summary>
          <div className="row-actions">
            {items.length > 1 && <label className="inline">On the truck<select value={item.commitment} onChange={event => setItems(current => current.map((x, i) => i === index ? { ...x, commitment: event.target.value as Item['commitment'] } : x))}><option value="CONFIRMED">Confirmed</option><option value="TENTATIVE">Planned (may not go)</option></select></label>}
            <button type="button" onClick={() => setItems(current => current.filter((_, i) => i !== index))}>Remove</button>
          </div>
          {review.issues.length > 0 && <ul className="compliance">{review.issues.map(code => <li key={code} className="level-warn">{label(code)}</li>)}</ul>}
          <div className="form-grid">
            {text('load_number', 'Load / order #')}{text('po', 'PO #')}{text('pickup_number', 'Pickup #')}{text('delivery_number', 'Delivery #')}{text('bol', 'BOL #')}
            {text('commodity', 'Commodity')}{text('units', 'Units')}
            <label>Unit<select value={review.unit} onChange={event => patch(index, { unit: event.target.value })}>{['PALLET', 'PIECE', 'CARTON', 'CRATE', 'OTHER'].map(unit => <option key={unit} value={unit}>{unit.toLowerCase()}</option>)}</select></label>
            {text('weight_lb', 'Weight (lb)')}{text('miles', 'Loaded miles')}{text('dims', 'Dimensions', true)}{text('equipment', 'Equipment')}
            {text('linehaul', 'Linehaul ($)')}{text('accessorials', 'Accessorials (label $amount; …)', true)}{text('total', 'Total rate ($)')}
          </div>
          {review.stops.map((stop, s) => <fieldset key={s} className={`ratecon-stop ${addressComplete(stop) ? '' : 'incomplete'}`}>
            <legend>{s + 1}. <select value={stop.stop_type} onChange={event => setStop(index, s, { stop_type: event.target.value as ReviewStop['stop_type'] })}><option value="PICKUP">Pickup</option><option value="DELIVERY">Delivery</option></select></legend>
            <div className="form-grid">
              <label className="wide">Facility name<input value={stop.company} onChange={event => setStop(index, s, { company: event.target.value })} /></label>
              <label className="wide">Street address<input value={stop.address_line} onChange={event => setStop(index, s, { address_line: event.target.value })} /></label>
              <label>Suite / dock<input value={stop.address_line2} onChange={event => setStop(index, s, { address_line2: event.target.value })} /></label>
              <label>City<input value={stop.city} onChange={event => setStop(index, s, { city: event.target.value })} /></label>
              <label>State<input maxLength={2} value={stop.state} onChange={event => setStop(index, s, { state: event.target.value.toUpperCase() })} /></label>
              <label>ZIP<input value={stop.postal_code} onChange={event => setStop(index, s, { postal_code: event.target.value })} /></label>
              <label>Date<input type="date" value={stop.date} onChange={event => setStop(index, s, { date: event.target.value })} /></label>
              <label>Appointment<select value={stop.kind} onChange={event => setStop(index, s, { kind: event.target.value })}>{['UNKNOWN', 'EXACT', 'WINDOW', 'BY', 'FCFS'].map(kind => <option key={kind} value={kind}>{kind.toLowerCase()}</option>)}</select></label>
              <label>From<input type="time" value={stop.start} onChange={event => setStop(index, s, { start: event.target.value })} /></label>
              <label>To / by<input type="time" value={stop.end} onChange={event => setStop(index, s, { end: event.target.value })} /></label>
              <label>Time zone<input value={stop.timezone} list="shipment-zones" onChange={event => setStop(index, s, { timezone: event.target.value })} /></label>
            </div>
            {stop.raw && <p className="field-help">From the PDF: “{stop.raw}”</p>}
            {stop.issues.length > 0 && <p className="field-help">{stop.issues.map(label).join(' · ')}</p>}
          </fieldset>)}
        </details>;
      })}
      {items.length > 0 && <div className="row-actions"><button type="button" className="primary" onClick={create} disabled={Boolean(busy)}>
        {items.length > 1 ? `Create ${items.length} shipments on one trip` : 'Create draft shipment'}</button></div>}
    </div>
  </section>;
}
