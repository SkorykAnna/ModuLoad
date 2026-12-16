// Mapbox in the browser draws the map only. The token is a URL-restricted public token (pk.*).
// Addresses are geocoded on the server (US Census Geocoder, ADR 0012), not through Mapbox.
export const mapboxToken: string = import.meta.env.VITE_MAPBOX_TOKEN ?? '';
const GL_VERSION = '3.8.0';

// Mapbox GL JS from Mapbox's CDN: no bundled dependency, loaded only where a map is shown.
type MapboxGl = { accessToken: string; Map: new (options: Record<string, unknown>) => MapInstance; Marker: new (options?: Record<string, unknown>) => MarkerInstance; LngLatBounds: new () => Bounds };
export type MapInstance = { on: (event: string, handler: () => void) => void; remove: () => void; addSource: (id: string, source: unknown) => void; getSource: (id: string) => { setData: (data: unknown) => void } | undefined; addLayer: (layer: unknown) => void; fitBounds: (bounds: Bounds, options?: unknown) => void; loaded: () => boolean; __theme?: string };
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
