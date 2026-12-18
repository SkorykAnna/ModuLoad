import { useSyncExternalStore } from 'react';
import type { Kind } from '../api/client';

export const labels: Record<Kind, string> = { parties: 'Parties', locations: 'Locations', 'equipment-profiles': 'Equipment Profiles', drivers: 'Drivers', vehicles: 'Vehicles' };
export type DirectoryView = 'fleet' | 'brokers' | 'carriers' | 'facilities' | 'warehouses';
export const directoryLabels: Record<DirectoryView, string> = { fleet: 'Company Fleet', brokers: 'Brokers', carriers: 'Carriers', facilities: 'Facilities', warehouses: 'Warehouses & Cross-docks' };
export type Page = 'overview' | 'users' | 'approvals' | 'account' | 'shipments' | 'trips' | 'local-schedule' | 'warehouse' | DirectoryView | Kind;
export type Route = { page: Page; q: string; inactive: boolean; status: string; offset: number; id: string | null; params: Record<string, string> };
const positionKey = 'moduloadHistoryPosition';
const listeners = new Set<() => void>();
let acceptedHash = '';
let position = 0;
let started = false;
let restoring = false;
function mayLeave() {
  return window.dispatchEvent(new Event('moduload:before-navigate', { cancelable: true }));
}
function publishRoute() {
  acceptedHash = window.location.hash;
  listeners.forEach(listener => listener());
}
function historyChanged() {
  if (restoring) {
    if (window.history.state?.[positionKey] === position) restoring = false;
    return;
  }
  if (window.location.hash === acceptedHash) return;
  const stored: unknown = window.history.state?.[positionKey];
  // A native hash link copies the previous state instead of assigning a new position.
  const target = typeof stored === 'number' && stored !== position ? stored : position + 1;
  if (!mayLeave()) {
    restoring = true;
    // Undo the traversal, retaining both the draft and the forward history.
    window.history.go(position - target);
    return;
  }
  position = target;
  window.history.replaceState({ ...window.history.state, [positionKey]: position }, '');
  publishRoute();
}
function startHistory() {
  if (started) return;
  started = true;
  position = window.history.state?.[positionKey] ?? 0;
  acceptedHash = window.location.hash;
  window.history.replaceState({ ...window.history.state, [positionKey]: position }, '');
  window.addEventListener('popstate', historyChanged);
  window.addEventListener('hashchange', historyChanged);
}
function subscribe(listener: () => void) {
  startHistory();
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}
export function useRoute(): Route {
  startHistory();
  return parseRoute(useSyncExternalStore(subscribe, () => acceptedHash));
}
export function parseRoute(hash: string): Route {
  const [path, query = ''] = hash.replace(/^#\/?/, '').split('?');
  const params = new URLSearchParams(query);
  const page: Page = path in labels ? path as Kind : path in directoryLabels ? path as DirectoryView : path === 'users' || path === 'approvals' || path === 'account' || path === 'shipments' || path === 'trips' || path === 'local-schedule' || path === 'warehouse' ? path : 'overview';
  return { page, q: params.get('q') ?? '',
    inactive: params.get('inactive') === '1', status: params.get('status') ?? '', offset: Math.max(0, Number(params.get('offset')) || 0), id: params.get('id'), params: Object.fromEntries(params.entries()) };
}
export function navigate(page: Route['page'], params: Record<string, string> = {}) {
  startHistory();
  const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value));
  const hash = `#/${page}${query.size ? `?${query}` : ''}`;
  if (restoring) return false;
  if (hash === acceptedHash) return true;
  if (!mayLeave()) return false;
  position += 1;
  window.history.pushState({ [positionKey]: position }, '', hash);
  publishRoute();
  return true;
}
