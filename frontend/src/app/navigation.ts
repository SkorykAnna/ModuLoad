import { useSyncExternalStore } from 'react';
import type { Kind } from '../api/client';

export const labels: Record<Kind, string> = { parties: 'Parties', locations: 'Locations', 'equipment-profiles': 'Equipment Profiles', drivers: 'Drivers', vehicles: 'Vehicles' };
export type DirectoryView = 'fleet' | 'brokers' | 'carriers' | 'facilities' | 'warehouses';
export const directoryLabels: Record<DirectoryView, string> = { fleet: 'Company Fleet', brokers: 'Brokers', carriers: 'Carriers', facilities: 'Facilities', warehouses: 'Warehouses & Cross-docks' };
export type Page = 'overview' | 'users' | 'account' | 'shipments' | 'trips' | DirectoryView | Kind;
export type Route = { page: Page; q: string; inactive: boolean; status: string; offset: number; id: string | null; params: Record<string, string> };
function subscribe(listener: () => void) {
  window.addEventListener('hashchange', listener);
  return () => window.removeEventListener('hashchange', listener);
}
export function useRoute(): Route {
  return parseRoute(useSyncExternalStore(subscribe, () => window.location.hash));
}
export function parseRoute(hash: string): Route {
  const [path, query = ''] = hash.replace(/^#\/?/, '').split('?');
  const params = new URLSearchParams(query);
  const page: Page = path in labels ? path as Kind : path in directoryLabels ? path as DirectoryView : path === 'users' || path === 'account' || path === 'shipments' || path === 'trips' ? path : 'overview';
  return { page, q: params.get('q') ?? '',
    inactive: params.get('inactive') === '1', status: params.get('status') ?? '', offset: Math.max(0, Number(params.get('offset')) || 0), id: params.get('id'), params: Object.fromEntries(params.entries()) };
}
export function navigate(page: Route['page'], params: Record<string, string> = {}) {
  if (!window.dispatchEvent(new Event('moduload:before-navigate', { cancelable: true }))) return false;
  const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value));
  window.location.hash = `/${page}${query.size ? `?${query}` : ''}`;
  return true;
}
