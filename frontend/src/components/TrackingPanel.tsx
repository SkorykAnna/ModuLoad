import { useEffect, useRef, useState } from 'react';
import { actionHeaders, errorMessage, request, type Identity, type Page, type RecordData } from '../api/client';
import { loadMapbox, mapboxToken, type MapInstance, type MarkerInstance } from '../app/mapbox';
import { RoadRoutePanel } from './RoadRoutePanel';
import { cssColor, useAppliedTheme } from '../app/theme';

type RouteStop = { stop_id: string; sequence: number; stop_type: string; name: string | null; latitude: string | null; longitude: string | null };
type TrackingSession = { id: string; provider: string; label: string; status: string; external_id: string; simulated: boolean; progress: number; steps_total: number; started_at: string };
type TrackingEventRow = { id: string; session_id: string; event_type: string; occurred_at: string; latitude: string; longitude: string; stop_id: string | null; eta_utc: string | null };
export type TrackingOverview = { route: RouteStop[]; route_mappable: boolean; providers: { code: string; label: string }[]; sessions: TrackingSession[]; events: TrackingEventRow[] };

/** Tracking (MacroPoint / Trucker Tools / ELD simulators) is parked by the owner; the map stays. */
const TRACKING_ENABLED = false;

const fmt = (iso: string | null) => (iso ? new Date(iso).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'UTC', timeZoneName: 'short' }) : '—');
const point = (lat: string, lon: string): [number, number] => [Number(lon), Number(lat)];

/** GeoJSON for the planned straight-line route and the latest session's breadcrumb. */
export function mapData(overview: TrackingOverview, tracking = TRACKING_ENABLED) {
  const stops = overview.route.filter(stop => stop.latitude && stop.longitude);
  const current = overview.sessions[0];
  const trail = current && tracking ? overview.events.filter(event => event.session_id === current.id) : [];
  return {
    planned: { type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: stops.map(stop => point(stop.latitude!, stop.longitude!)) } },
    trail: { type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: trail.map(event => point(event.latitude, event.longitude)) } },
    last: trail.at(-1) ?? null,
    stops,
  };
}

export function TrackingPanel({ shipmentId, status, identity, writable }: { shipmentId: string; status: string; identity: Identity; writable: boolean }) {
  const [overview, setOverview] = useState<TrackingOverview | null>(null);
  const [vehicles, setVehicles] = useState<RecordData[]>([]);
  const [provider, setProvider] = useState('MACROPOINT_SIM');
  const [vehicle, setVehicle] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [mapError, setMapError] = useState('');
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<MapInstance | null>(null);
  const markers = useRef<MarkerInstance[]>([]);
  const [road, setRoad] = useState<[number, number][] | null>(null);
  const roadRef = useRef<[number, number][] | null>(null);
  const theme = useAppliedTheme();

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      request<TrackingOverview>(`/shipments/${shipmentId}/tracking`, { signal: controller.signal }),
      request<Page>('/references/vehicles?limit=100', { signal: controller.signal }),
    ]).then(([loaded, vehiclePage]) => { setOverview(loaded); setVehicles(vehiclePage.items); })
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [shipmentId]);

  useEffect(() => {
    if (!overview || !overview.route_mappable || !mapboxToken || !container.current) return;
    let cancelled = false;
    const data = mapData(overview);
    loadMapbox().then(gl => {
      if (cancelled || !container.current) return;
      if (map.current && map.current.__theme !== theme) { map.current.remove(); map.current = null; }
      if (!map.current) {
        map.current = new gl.Map({ container: container.current, style: theme === 'dark' ? 'mapbox://styles/mapbox/dark-v11' : 'mapbox://styles/mapbox/light-v11', center: point(data.stops[0].latitude!, data.stops[0].longitude!), zoom: 5 });
        map.current.__theme = theme;
        map.current.on('load', () => draw());
      } else if (map.current.loaded()) draw();
      function draw() {
        const instance = map.current; if (!instance) return;
        const muted = cssColor('--ml-muted', '#4E6474'), route = cssColor('--ml-map-route', '#007D78');
        for (const [id, feature, color, dash] of [['planned', data.planned, muted, [2, 2]], ['trail', data.trail, route, [1, 0]]] as const) {
          const source = instance.getSource(id);
          if (source) source.setData(feature);
          else { instance.addSource(id, { type: 'geojson', data: feature }); instance.addLayer({ id, type: 'line', source: id, paint: { 'line-color': color, 'line-width': id === 'trail' ? 4 : 2, 'line-dasharray': dash } }); }
        }
        markers.current.forEach(marker => marker.remove());
        markers.current = data.stops.map(stop => new gl.Marker({ color: stop.stop_type === 'PICKUP' ? cssColor('--ml-map-pickup', '#007D78') : cssColor('--ml-map-delivery', '#142C3D') }).setLngLat(point(stop.latitude!, stop.longitude!)).addTo(instance));
        if (data.last) markers.current.push(new gl.Marker({ color: cssColor('--ml-info', '#2563A8'), scale: 0.8 }).setLngLat(point(data.last.latitude, data.last.longitude)).addTo(instance));
        const bounds = new gl.LngLatBounds();
        data.stops.forEach(stop => bounds.extend(point(stop.latitude!, stop.longitude!)));
        if (!bounds.isEmpty()) instance.fitBounds(bounds, { padding: 50, maxZoom: 9, duration: 0 });
        drawRoad(instance);
      }
    }).catch(problem => setMapError(problem instanceof Error ? problem.message : 'Map failed to load.'));
    return () => { cancelled = true; };
  }, [overview, theme]);

  function drawRoad(instance: MapInstance) {
    const feature = { type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: roadRef.current ?? [] } };
    const source = instance.getSource('road');
    if (source) source.setData(feature);
    else { instance.addSource('road', { type: 'geojson', data: feature }); instance.addLayer({ id: 'road', type: 'line', source: 'road', paint: { 'line-color': cssColor('--ml-map-route', '#007D78'), 'line-width': 5 } }); }
  }

  useEffect(() => {
    roadRef.current = road;
    const instance = map.current;
    if (!instance) return;
    if (instance.loaded()) drawRoad(instance); else instance.on('load', () => drawRoad(instance));
    // drawRoad reads refs only; re-run on route changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [road]);

  useEffect(() => () => { map.current?.remove(); map.current = null; }, []);

  async function act(path: string, body?: unknown) {
    setBusy(true); setError('');
    try { setOverview(await request<TrackingOverview>(`/shipments/${shipmentId}/tracking${path}`, { method: 'POST', headers: actionHeaders(identity), body: body ? JSON.stringify(body) : undefined })); }
    catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }

  if (!overview) return <section className="panel"><div className="panel-heading"><h2>Map &amp; tracking</h2></div>{error ? <p role="alert" className="error-banner pad">{error}</p> : <p className="pad" role="status">Loading…</p>}</section>;
  const active = overview.sessions.find(item => item.status === 'ACTIVE');
  const stopName = (id: string | null) => overview.route.find(stop => stop.stop_id === id)?.name ?? '';
  return <section className="panel tracking-panel" aria-labelledby="tracking-title">
    <div className="panel-heading"><div><p className="eyebrow">{TRACKING_ENABLED ? 'Simulated providers' : 'Route'}</p><h2 id="tracking-title">{TRACKING_ENABLED ? <>Map &amp; tracking</> : 'Map'}</h2></div></div>
    <div className="record-form">
      {TRACKING_ENABLED && <p className="notice">MacroPoint, Trucker Tools and ELD here are <strong>simulators</strong> that produce provider-shaped updates along straight lines between stops. They are not real GPS, road routing, or HOS data.</p>}
      {error && <p role="alert" className="error-banner">{error}</p>}
      {!overview.route_mappable ? <p className="field-help">Every stop needs a facility with a full street address (street, city, state, ZIP) found by the address lookup. Open Locations, complete the address and save.</p>
        : !mapboxToken ? <p className="field-help">Mapbox is not configured for this deployment (VITE_MAPBOX_TOKEN).</p>
        : <div ref={container} className="map-box" role="img" aria-label={`Route map: ${overview.route.map(stop => stop.name).join(' to ')}`} />}
      {mapError && <p role="alert" className="error-banner">{mapError}</p>}
      <p className="field-help legend"><span className="dot pickup" /> Pickup <span className="dot delivery" /> Delivery {TRACKING_ENABLED ? <><span className="dot truck" /> Last reported position · dashed: planned straight line, solid: reported trail</> : <>· dashed: straight line between stops{road ? ' · solid: selected truck route' : ''}</>}</p>
      <RoadRoutePanel shipmentId={shipmentId} identity={identity} writable={writable} mappable={overview.route_mappable} onRoute={setRoad} />
      {TRACKING_ENABLED && writable && (active ? <div className="row-actions">
        <span className="field-help">{active.label} · {active.external_id} · step {active.progress} of {active.steps_total + 1}</span>
        <button className="primary" onClick={() => act(`/${active.id}/advance`, { expected_progress: active.progress })} disabled={busy || active.progress > active.steps_total}>Receive next update</button>
        <button onClick={() => act(`/${active.id}/stop`)} disabled={busy}>Stop tracking</button>
      </div> : <div className="form-grid">
        <label>Provider<select value={provider} onChange={event => setProvider(event.target.value)}>{overview.providers.map(item => <option key={item.code} value={item.code}>{item.label}</option>)}</select></label>
        <label>Vehicle (optional)<select value={vehicle} onChange={event => setVehicle(event.target.value)}><option value="">Not assigned</option>{vehicles.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
        <div className="align-end"><button className="primary" onClick={() => act('', { provider, ...(vehicle ? { vehicle_id: vehicle } : {}) })} disabled={busy || !overview.route_mappable || !['BOOKED', 'ACTIVE'].includes(status)}>Start tracking</button></div>
        {!['BOOKED', 'ACTIVE'].includes(status) && <p className="field-help">Tracking starts once the shipment is booked.</p>}
      </div>)}
      {TRACKING_ENABLED && overview.events.length > 0 && <div className="table-scroll"><table><thead><tr><th>Time (UTC)</th><th>Event</th><th>Position</th><th>Stop</th><th>ETA next stop</th></tr></thead>
        <tbody>{[...overview.events].reverse().slice(0, 12).map(event => <tr key={event.id}><td>{fmt(event.occurred_at)}</td><td>{event.event_type}</td><td>{Number(event.latitude).toFixed(3)}, {Number(event.longitude).toFixed(3)}</td><td>{stopName(event.stop_id)}</td><td>{fmt(event.eta_utc)}</td></tr>)}</tbody></table></div>}
    </div>
  </section>;
}
