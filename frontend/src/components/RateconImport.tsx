import { useState } from 'react';
import { actionHeaders, errorMessage, request, type Identity, type Page, type RecordData } from '../api/client';
import { navigate } from '../app/navigation';
import { addressComplete, locationPayload, reviewFrom, sameAddress, shipmentDraftFrom, type ParsedRatecon, type Review, type ReviewStop } from './rateconModel';
import { shipmentPayload, type ShipmentDetail } from './shipmentModel';

const ISSUE: Record<string, string> = {
  ADDRESS_NOT_FOUND: 'No “City, ST ZIP” line found', STREET_NOT_FOUND: 'Street line not found', DATE_NOT_FOUND: 'No date found',
  YEAR_MISSING: 'Date has no year', TIME_NOT_FOUND: 'No time or window found', TIMEZONE_CHECK_SPLIT_STATE: 'State spans two time zones — check',
  NO_PICKUP_FOUND: 'No pickup found', NO_DELIVERY_FOUND: 'No delivery found', RATE_NOT_FOUND: 'No rate found', HAZMAT_MENTIONED: 'Mentions hazmat — check the load',
};
const label = (code: string) => ISSUE[code] ?? code.replaceAll('_', ' ').toLowerCase();

export function RateconImport({ identity, onClose }: { identity: Identity; onClose: () => void }) {
  const [review, setReview] = useState<Review | null>(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');

  async function upload(file: File | undefined) {
    if (!file) return;
    setError(''); setReview(null);
    if (file.type && file.type !== 'application/pdf') { setError('Choose a PDF file.'); return; }
    setBusy('Reading the PDF…');
    try {
      const result = await request<{ draft: ParsedRatecon }>('/ratecons/parse', {
        method: 'POST', headers: { ...actionHeaders(identity), 'Content-Type': 'application/pdf' }, body: file, signal: AbortSignal.timeout(30000),
      });
      setReview(reviewFrom(result.draft));
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(''); }
  }

  const set = <K extends keyof Review>(field: K, value: Review[K]) => setReview(current => current && { ...current, [field]: value });
  const setStop = (index: number, patch: Partial<ReviewStop>) => setReview(current => current && { ...current, stops: current.stops.map((stop, i) => i === index ? { ...stop, ...patch } : stop) });

  async function create() {
    if (!review) return;
    const incomplete = review.stops.findIndex(stop => !addressComplete(stop));
    if (incomplete >= 0) { setError(`Stop ${incomplete + 1}: street, city, state and ZIP are required.`); return; }
    setError('');
    try {
      const ids: string[] = [];
      const made = new Map<string, string>();
      for (const [index, stop] of review.stops.entries()) {
        setBusy(`Finding or creating the location for stop ${index + 1}…`);
        const key = `${stop.address_line}|${stop.postal_code}`.toUpperCase();
        const known = made.get(key);
        if (known) { ids.push(known); continue; }
        const found = await request<Page>(`/references/locations?q=${encodeURIComponent(stop.address_line.trim())}&limit=25`);
        const match = found.items.find((item: RecordData) => item.kind === 'FACILITY' && sameAddress(stop, item));
        const location = match ?? await request<RecordData>('/references/locations', {
          method: 'POST', headers: actionHeaders(identity, crypto.randomUUID()), body: JSON.stringify(locationPayload(stop)),
        });
        made.set(key, location.id); ids.push(location.id);
      }
      setBusy('Creating the draft shipment…');
      const shipment = await request<ShipmentDetail>('/shipments', {
        method: 'POST', headers: actionHeaders(identity, crypto.randomUUID()), body: JSON.stringify(shipmentPayload(shipmentDraftFrom(review, ids))),
      });
      onClose();
      navigate('shipments', { id: shipment.id });
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(''); }
  }

  const text = (field: keyof Review, title: string, wide = false) =>
    <label className={wide ? 'wide' : undefined}>{title}<input value={String(review?.[field] ?? '')} onChange={event => set(field, event.target.value as never)} /></label>;

  return <section className="panel ratecon" aria-labelledby="ratecon-title">
    <div className="panel-heading"><div><p className="eyebrow">Rate confirmation</p><h2 id="ratecon-title">Import from PDF</h2></div>
      <button aria-label="Close import" onClick={onClose}>×</button></div>
    <div className="record-form">
      <p className="field-help">Text PDFs from a broker or TMS. Scans are not supported yet. The PDF is read once and not stored; nothing is saved until you create the draft. Check every field against the document.</p>
      <label>PDF file<input type="file" accept="application/pdf,.pdf" onChange={event => upload(event.target.files?.[0])} disabled={Boolean(busy)} /></label>
      {busy && <p role="status">{busy}</p>}
      {error && <p role="alert" className="error-banner">{error}</p>}
      {review && <>
        {review.issues.length > 0 && <ul className="compliance">{review.issues.map(code => <li key={code} className="level-warn">{label(code)}</li>)}</ul>}
        <div className="form-grid">
          {text('load_number', 'Load / order #')}{text('po', 'PO #')}{text('pickup_number', 'Pickup #')}{text('delivery_number', 'Delivery #')}{text('bol', 'BOL #')}
          {text('commodity', 'Commodity')}{text('units', 'Units')}
          <label>Unit<select value={review.unit} onChange={event => set('unit', event.target.value)}>{['PALLET', 'PIECE', 'CARTON', 'CRATE', 'OTHER'].map(unit => <option key={unit} value={unit}>{unit.toLowerCase()}</option>)}</select></label>
          {text('weight_lb', 'Weight (lb)')}{text('dims', 'Dimensions', true)}{text('equipment', 'Equipment')}
          {text('total', 'Total rate ($)')}{text('linehaul', 'Linehaul ($)')}{text('accessorials', 'Accessorials', true)}
        </div>
        <h3>Stops ({review.stops.length})</h3>
        {review.stops.length === 0 && <p className="field-help">No stops with a “City, ST ZIP” line were found. Create the shipment by hand instead.</p>}
        {review.stops.map((stop, index) => <fieldset key={index} className={`ratecon-stop ${addressComplete(stop) ? '' : 'incomplete'}`}>
          <legend>{index + 1}. <select value={stop.stop_type} onChange={event => setStop(index, { stop_type: event.target.value as ReviewStop['stop_type'] })}><option value="PICKUP">Pickup</option><option value="DELIVERY">Delivery</option></select></legend>
          <div className="form-grid">
            <label className="wide">Company<input value={stop.company} onChange={event => setStop(index, { company: event.target.value })} /></label>
            <label className="wide">Street address<input required value={stop.address_line} onChange={event => setStop(index, { address_line: event.target.value })} /></label>
            <label>Suite / dock<input value={stop.address_line2} onChange={event => setStop(index, { address_line2: event.target.value })} /></label>
            <label>City<input required value={stop.city} onChange={event => setStop(index, { city: event.target.value })} /></label>
            <label>State<input required maxLength={2} value={stop.state} onChange={event => setStop(index, { state: event.target.value.toUpperCase() })} /></label>
            <label>ZIP<input required value={stop.postal_code} onChange={event => setStop(index, { postal_code: event.target.value })} /></label>
            <label>Date<input type="date" value={stop.date} onChange={event => setStop(index, { date: event.target.value })} /></label>
            <label>Appointment<select value={stop.kind} onChange={event => setStop(index, { kind: event.target.value })}>{['UNKNOWN', 'EXACT', 'WINDOW', 'BY', 'FCFS'].map(kind => <option key={kind} value={kind}>{kind.toLowerCase()}</option>)}</select></label>
            <label>From<input type="time" value={stop.start} onChange={event => setStop(index, { start: event.target.value })} /></label>
            <label>To / by<input type="time" value={stop.end} onChange={event => setStop(index, { end: event.target.value })} /></label>
            <label>Time zone<input value={stop.timezone} list="timezones" onChange={event => setStop(index, { timezone: event.target.value })} /></label>
          </div>
          {stop.raw && <p className="field-help">From the PDF: “{stop.raw}”</p>}
          {stop.issues.length > 0 && <p className="field-help">{stop.issues.map(label).join(' · ')}</p>}
        </fieldset>)}
        <div className="row-actions"><button className="primary" onClick={create} disabled={Boolean(busy) || review.stops.length < 2}>Create draft shipment</button><button onClick={onClose} disabled={Boolean(busy)}>Cancel</button></div>
      </>}
    </div>
  </section>;
}
