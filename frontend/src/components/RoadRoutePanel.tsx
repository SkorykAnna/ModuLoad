import { useEffect, useState } from 'react';
import { actionHeaders, errorMessage, request, type Identity, type Page, type RecordData } from '../api/client';

export type RoadRouteResult = {
  mode: 'short' | 'fast';
  miles: number;
  drive_minutes: number;
  legs: { miles: number; minutes: number }[];
  tolls: { count: number; total: number | null; currency: string | null };
  notices: { code: string; title: string; severity: string }[];
  coordinates: [number, number][];
};
export type RoadRouteResponse = {
  provider: string;
  vehicle: { class: string; label: string; height_in: number; width_in: number; length_in: number; axles: number; gross_weight_lb: number; gross_weight_source: string };
  hazmat_class: string | null;
  states: string[];
  routes: RoadRouteResult[];
  compliance: { level: 'BLOCK' | 'WARN' | 'INFO'; code: string; message: string }[];
};
type Options = { vehicle_classes: { code: string; label: string; height_in: number; gross_weight_lb: number }[]; hazmat_classes: string[] };

const CARGO = [
  ['ALCOHOL', 'Alcohol'],
  ['CANNABIS_MEDICAL', 'Cannabis — state-licensed medical'],
  ['CANNABIS_ADULT_USE', 'Cannabis — adult use'],
  ['HEMP', 'Hemp'],
] as const;
export const MODE_LABEL = { short: 'Shortest miles', fast: 'Fastest (practical)' } as const;

export const feetInches = (inches: number) => `${Math.floor(inches / 12)}'${inches % 12 ? `${inches % 12}"` : ''}`;
export const duration = (minutes: number) => `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, '0')} min`;
export const money = (tolls: RoadRouteResult['tolls']) =>
  tolls.total === null ? (tolls.count ? 'unknown' : 'none found') : `${tolls.currency === 'USD' || !tolls.currency ? '$' : `${tolls.currency} `}${tolls.total.toFixed(2)}`;

/** Pick the shortest route by miles; ties go to the faster one. */
export function shortest(routes: RoadRouteResult[]): RoadRouteResult | null {
  return [...routes].sort((a, b) => a.miles - b.miles || a.drive_minutes - b.drive_minutes)[0] ?? null;
}

export function RoadRoutePanel({ shipmentId, identity, writable, mappable, onRoute }: {
  shipmentId: string; identity: Identity; writable: boolean; mappable: boolean;
  onRoute: (coordinates: [number, number][] | null) => void;
}) {
  const [options, setOptions] = useState<Options | null>(null);
  const [vehicles, setVehicles] = useState<RecordData[]>([]);
  const [vehicleClass, setVehicleClass] = useState('TRACTOR');
  const [vehicleId, setVehicleId] = useState('');
  const [hazmat, setHazmat] = useState('');
  const [cargo, setCargo] = useState<string[]>([]);
  const [result, setResult] = useState<RoadRouteResponse | null>(null);
  const [selected, setSelected] = useState<'short' | 'fast'>('short');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [savedMiles, setSavedMiles] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      request<Options>(`/shipments/${shipmentId}/road-route/options`, { signal: controller.signal }),
      request<Page>('/references/vehicles?limit=100', { signal: controller.signal }),
    ]).then(([loaded, page]) => { setOptions(loaded); setVehicles(page.items); })
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [shipmentId]);

  async function calculate() {
    setBusy(true); setError('');
    try {
      const response = await request<RoadRouteResponse>(`/shipments/${shipmentId}/road-route`, {
        method: 'POST', headers: actionHeaders(identity), signal: AbortSignal.timeout(35000),
        body: JSON.stringify({ vehicle_class: vehicleClass, ...(vehicleId ? { vehicle_id: vehicleId } : {}), ...(hazmat ? { hazmat_class: hazmat } : {}), cargo }),
      });
      setResult(response);
      const best = shortest(response.routes);
      setSelected(best?.mode ?? 'short');
      onRoute(best?.coordinates ?? null);
    } catch (problem) { setError(errorMessage(problem)); setResult(null); onRoute(null); }
    finally { setBusy(false); }
  }

  function choose(mode: 'short' | 'fast') {
    setSelected(mode);
    onRoute(result?.routes.find(route => route.mode === mode)?.coordinates ?? null);
  }

  const classVehicles = vehicles.filter(item => !item.category || item.category === vehicleClass);
  const blocked = result?.compliance.some(item => item.level === 'BLOCK');
  const current = result?.routes.find(route => route.mode === selected) ?? null;
  async function saveMiles() {
    if (!current) return;
    setBusy(true); setError(''); setSavedMiles(false);
    try {
      await request(`/shipments/${shipmentId}/miles`, { method: 'PUT', headers: actionHeaders(identity), body: JSON.stringify({ miles: current.miles.toFixed(1), source: 'ROUTE' }) });
      setSavedMiles(true);
      window.dispatchEvent(new CustomEvent('moduload:miles-changed', { detail: shipmentId }));
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  return <div className="road-route">
    <h3>Truck route</h3>
    {!mappable && <p className="field-help">Truck routes need every stop at a full street address found on the map.</p>}
    {error && <p role="alert" className="error-banner">{error}</p>}
    {writable ? <div className="form-grid">
      <label>Vehicle type<select value={vehicleClass} onChange={event => { setVehicleClass(event.target.value); setVehicleId(''); }}>
        {options?.vehicle_classes.map(item => <option key={item.code} value={item.code}>{item.label} · {feetInches(item.height_in)} · {item.gross_weight_lb.toLocaleString('en-US')} lb</option>)}
      </select></label>
      <label>Vehicle (optional)<select value={vehicleId} onChange={event => setVehicleId(event.target.value)}>
        <option value="">Class defaults</option>{classVehicles.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></label>
      <label>Hazmat<select value={hazmat} onChange={event => setHazmat(event.target.value)}>
        <option value="">None</option>{options?.hazmat_classes.map(item => <option key={item} value={item}>Class {item}</option>)}
      </select></label>
      <fieldset className="checks"><legend>Regulated cargo</legend>
        {CARGO.map(([code, label]) => <label key={code} className="check"><input type="checkbox" checked={cargo.includes(code)}
          onChange={event => setCargo(current => event.target.checked ? [...current, code] : current.filter(item => item !== code))} />{label}</label>)}
      </fieldset>
      <div className="align-end"><button className="primary" onClick={calculate} disabled={busy || !mappable || !options}>{busy ? 'Calculating…' : 'Calculate truck route'}</button></div>
    </div> : <p className="field-help">Your role can view the map but cannot calculate routes.</p>}

    {result && <>
      <p className="field-help">{result.vehicle.label}: {feetInches(result.vehicle.height_in)} high, {feetInches(result.vehicle.length_in)} long, {result.vehicle.axles} axles, {result.vehicle.gross_weight_lb.toLocaleString('en-US')} lb ({result.vehicle.gross_weight_source === 'VEHICLE_RECORD' ? 'from vehicle record' : 'class default'}){result.hazmat_class ? ` · hazmat class ${result.hazmat_class}` : ''} · {result.provider}</p>
      <div className="table-scroll"><table><thead><tr><th>Route</th><th>Miles</th><th>Drive time</th><th>Tolls</th><th>Restrictions</th></tr></thead>
        <tbody>{result.routes.map(route => <tr key={route.mode} className={route.mode === selected ? 'selected' : ''} onClick={() => choose(route.mode)} style={{ cursor: 'pointer' }}>
          <td><input type="radio" name="road-route" checked={route.mode === selected} onChange={() => choose(route.mode)} aria-label={MODE_LABEL[route.mode]} /> {MODE_LABEL[route.mode]}</td>
          <td>{route.miles.toLocaleString('en-US')}</td><td>{duration(route.drive_minutes)}</td><td>{money(route.tolls)}</td>
          <td>{route.notices.length ? route.notices.map(notice => notice.title || notice.code).join('; ') : 'none reported'}</td>
        </tr>)}</tbody></table></div>
      <ul className="compliance">{result.compliance.map(item => <li key={item.code} className={`level-${item.level.toLowerCase()}`}><strong>{item.level}</strong> {item.message}</li>)}</ul>
      {blocked && <p role="alert" className="error-banner">This load cannot be dispatched on this lane as entered.</p>}
      {writable && current && <div className="row-actions"><button type="button" disabled={busy} onClick={saveMiles}>Save {current.miles.toLocaleString('en-US')} mi as loaded miles</button>{savedMiles && <span className="field-help" role="status">Saved to the shipment.</span>}</div>}
    </>}
  </div>;
}
