import { useEffect, useRef, useState } from 'react';
import { loadMapbox, mapboxToken, type MapInstance, type MarkerInstance } from '../app/mapbox';
import { cssColor, useAppliedTheme } from '../app/theme';

export type MapSite = { id: string; name: string; city: string | null; state: string | null; latitude: string | null; longitude: string | null;
  capabilities: string[]; coordinate_precision: string | null; geocode_status: string };

/** Sites on one map. Demo points are approximate city points, labelled as such in the popup. */
export function SitesMap({ sites, onOpen }: { sites: MapSite[]; onOpen: (id: string) => void }) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<MapInstance | null>(null);
  const markers = useRef<MarkerInstance[]>([]);
  const [error, setError] = useState('');
  const theme = useAppliedTheme();
  const placed = sites.filter(site => site.latitude && site.longitude);
  const key = placed.map(site => site.id).join(',');
  const latest = useRef({ placed, onOpen });
  useEffect(() => { latest.current = { placed, onOpen }; });

  useEffect(() => {
    const { placed, onOpen } = latest.current;
    if (!mapboxToken || !container.current || !placed.length) return;
    let cancelled = false;
    loadMapbox().then(gl => {
      if (cancelled || !container.current) return;
      if (map.current && map.current.__theme !== theme) { map.current.remove(); map.current = null; }
      if (!map.current) {
        map.current = new gl.Map({ container: container.current, style: theme === 'dark' ? 'mapbox://styles/mapbox/dark-v11' : 'mapbox://styles/mapbox/light-v11', center: [Number(placed[0].longitude), Number(placed[0].latitude)], zoom: 4 });
        map.current.__theme = theme;
      }
      const instance = map.current;
      const Popup = (gl as unknown as { Popup: new (options?: Record<string, unknown>) => { setDOMContent: (node: Node) => unknown } }).Popup;
      markers.current.forEach(marker => marker.remove());
      const bounds = new gl.LngLatBounds();
      markers.current = placed.map(site => {
        const storage = site.capabilities.includes('WAREHOUSE') || site.capabilities.includes('CROSS_DOCK');
        const node = document.createElement('div');
        const title = document.createElement('strong'); title.textContent = site.name;
        const where = document.createElement('div'); where.textContent = [site.city, site.state].filter(Boolean).join(', ');
        const precision = document.createElement('small');
        precision.textContent = site.geocode_status === 'DEMO_POINT' ? 'Approximate demo point — address not verified' : 'Matched from the full address';
        const open = document.createElement('button'); open.textContent = 'Open'; open.className = 'link-button';
        open.onclick = () => onOpen(site.id);
        node.append(title, where, precision, open);
        const point: [number, number] = [Number(site.longitude), Number(site.latitude)];
        bounds.extend(point);
        return new gl.Marker({ color: storage ? cssColor('--ml-accent', '#E4A33B') : cssColor('--ml-map-pickup', '#007D78') })
          .setLngLat(point).setPopup(new Popup({ offset: 24 }).setDOMContent(node)).addTo(instance);
      });
      const fit = () => { if (!bounds.isEmpty()) instance.fitBounds(bounds, { padding: 50, maxZoom: 9, duration: 0 }); };
      if (instance.loaded()) fit(); else instance.on('load', fit);
    }).catch(problem => setError(problem instanceof Error ? problem.message : 'Map failed to load.'));
    return () => { cancelled = true; };
  }, [key, theme]);

  useEffect(() => () => { map.current?.remove(); map.current = null; }, []);

  if (!placed.length) return <p className="field-help">No sites with map positions in this list.</p>;
  if (!mapboxToken || error) return <div className="notice"><strong>Map not available{error ? `: ${error}` : ' (no Mapbox token in this deployment)'}.</strong>
    <ul className="plain-list">{placed.map(site => <li key={site.id}>{site.name} — {site.latitude}, {site.longitude} ({site.geocode_status === 'DEMO_POINT' ? 'approximate demo point' : 'geocoded'})</li>)}</ul></div>;
  return <div className="sites-map-wrap"><div ref={container} className="sites-map" aria-label="Map of sites" role="region" />
    <p className="legend"><span className="dot load-confirmed" /> Shipper / receiver <span className="dot dot-amber" /> Warehouse / cross-dock · demo points are approximate city points</p></div>;
}
