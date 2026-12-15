// Mapbox access from the browser. The token is a URL-restricted public token (pk.*).
// Only synthetic demo addresses are sent for geocoding (owner decision, ADR 0009).
export const mapboxToken: string = import.meta.env.VITE_MAPBOX_TOKEN ?? '';
const GL_VERSION = '3.8.0';

export type GeocodeResult = { latitude: string; longitude: string; label: string };

export async function geocode(query: string): Promise<GeocodeResult | null> {
  if (!mapboxToken) throw new Error('Mapbox is not configured for this deployment.');
  const params = new URLSearchParams({ q: query, country: 'us', limit: '1', access_token: mapboxToken });
  const response = await fetch(`https://api.mapbox.com/search/geocode/v6/forward?${params}`, { signal: AbortSignal.timeout(8000) });
  if (!response.ok) throw new Error(`Address search failed (${response.status}).`);
  const body = await response.json() as { features?: { geometry: { coordinates: [number, number] }; properties?: { full_address?: string; name?: string } }[] };
  const feature = body.features?.[0];
  if (!feature) return null;
  const [longitude, latitude] = feature.geometry.coordinates;
  return { latitude: latitude.toFixed(6), longitude: longitude.toFixed(6), label: feature.properties?.full_address ?? feature.properties?.name ?? query };
}

// Mapbox GL JS from Mapbox's CDN: no bundled dependency, loaded only where a map is shown.
type MapboxGl = { accessToken: string; Map: new (options: Record<string, unknown>) => MapInstance; Marker: new (options?: Record<string, unknown>) => MarkerInstance; LngLatBounds: new () => Bounds };
export type MapInstance = { on: (event: string, handler: () => void) => void; remove: () => void; addSource: (id: string, source: unknown) => void; getSource: (id: string) => { setData: (data: unknown) => void } | undefined; addLayer: (layer: unknown) => void; fitBounds: (bounds: Bounds, options?: unknown) => void; loaded: () => boolean };
export type MarkerInstance = { setLngLat: (point: [number, number]) => MarkerInstance; setPopup: (popup: unknown) => MarkerInstance; addTo: (map: MapInstance) => MarkerInstance; remove: () => void };
type Bounds = { extend: (point: [number, number]) => Bounds; isEmpty: () => boolean };
let loading: Promise<MapboxGl> | null = null;

export function loadMapbox(): Promise<MapboxGl> {
  const existing = (window as unknown as { mapboxgl?: MapboxGl }).mapboxgl;
  if (existing) return Promise.resolve(existing);
  loading ??= new Promise((resolve, reject) => {
    const css = document.createElement('link');
    css.rel = 'stylesheet'; css.href = `https://api.mapbox.com/mapbox-gl-js/v${GL_VERSION}/mapbox-gl.css`;
    document.head.appendChild(css);
    const script = document.createElement('script');
    script.src = `https://api.mapbox.com/mapbox-gl-js/v${GL_VERSION}/mapbox-gl.js`;
    script.onload = () => { const gl = (window as unknown as { mapboxgl: MapboxGl }).mapboxgl; gl.accessToken = mapboxToken; resolve(gl); };
    script.onerror = () => { loading = null; reject(new Error('The map library could not be loaded.')); };
    document.head.appendChild(script);
  });
  return loading;
}
