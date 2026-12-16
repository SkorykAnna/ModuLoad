import { useSyncExternalStore } from 'react';
import type { Kind } from '../api/client';

export const labels: Record<Kind, string> = { parties: 'Parties', locations: 'Locations', 'equipment-profiles': 'Equipment Profiles', drivers: 'Drivers', vehicles: 'Vehicles' };
export type Page = 'overview' | 'users' | 'account' | 'shipments' | 'trips' | Kind;
export type Route = { page: Page; q: string; inactive: boolean; status: string; offset: number; id: string | null };
function subscribe(listener: () => void) {
  window.addEventListener('hashchange', listener);
  return () => window.removeEventListener('hashchange', listener);
}
export function useRoute(): Route {
  const hash = useSyncExternalStore(subscribe, () => window.location.hash);
  const [path, query = ''] = hash.replace(/^#\/?/, '').split('?');
  const params = new URLSearchParams(query);
  const page: Page = path in labels ? path as Kind : path === 'users' || path === 'account' || path === 'shipments' || path === 'trips' ? path : 'overview';
  return { page, q: params.get('q') ?? '',
    inactive: params.get('inactive') === '1', status: params.get('status') ?? '', offset: Math.max(0, Number(params.get('offset')) || 0), id: params.get('id') };
}
export function navigate(page: Route['page'], params: Record<string, string> = {}) {
  if (!window.dispatchEvent(new Event('moduload:before-navigate', { cancelable: true }))) return false;
  const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value));
  window.location.hash = `/${page}${query.size ? `?${query}` : ''}`;
  return true;
}
