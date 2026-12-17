import { useSyncExternalStore } from 'react';
import type { Kind } from '../api/client';

export const labels: Record<Kind, string> = { parties: 'Parties', locations: 'Locations', 'equipment-profiles': 'Equipment Profiles', drivers: 'Drivers', vehicles: 'Vehicles' };
export type DirectoryView = 'fleet' | 'brokers' | 'carriers' | 'facilities' | 'warehouses';
export const directoryLabels: Record<DirectoryView, string> = { fleet: 'Company Fleet', brokers: 'Brokers', carriers: 'Carriers', facilities: 'Facilities', warehouses: 'Warehouses & Cross-docks' };
export type Page = 'overview' | 'users' | 'account' | 'shipments' | 'trips' | DirectoryView | Kind;
export type Route = { page: Page; q: string; inactive: boolean; status: string; offset: number; id: string | null; params: Record<string, string> };
/*
 * Route store with a leave guard (R-T25).
 *
 * Every change of the hash, whether it comes from navigate(), the browser Back / Forward buttons
 * or a typed URL, first asks the open editor through the cancelable 'moduload:before-navigate'
 * event. Each history entry carries its position (`moduloadIndex`), so a refused Back / Forward
 * is undone with history.go() and the history list stays intact.
 */
type Entry = { moduloadIndex?: number };
const listeners = new Set<() => void>();
let accepted = '';
let position = 0;
let internal = false;
let restoring = false;

function entryIndex(): number | undefined {
  const value = (window.history.state as Entry | null)?.moduloadIndex;
  return typeof value === 'number' ? value : undefined;
}
function stamp(index: number) {
  position = index;
  window.history.replaceState({ ...(window.history.state as object | null), moduloadIndex: index }, '');
}
function accept() {
  accepted = window.location.hash;
  const index = entryIndex();
  if (index === undefined) stamp(position + 1); else position = index;
  listeners.forEach(listener => listener());
}
function onHashChange() {
  if (restoring) { restoring = false; return; }
  if (internal) { internal = false; accept(); return; }
  if (window.location.hash === accepted) return;
  if (window.dispatchEvent(new Event('moduload:before-navigate', { cancelable: true }))) { accept(); return; }
  const target = entryIndex();
  const steps = target === undefined ? -1 : position - target;
  if (steps === 0) { window.history.replaceState(window.history.state, '', accepted || '#'); return; }
  restoring = true;
  window.history.go(steps);
}
if (typeof window !== 'undefined') {
  accepted = window.location.hash;
  stamp(entryIndex() ?? 0);
  window.addEventListener('hashchange', onHashChange);
}
function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}
export function useRoute(): Route {
  return parseRoute(useSyncExternalStore(subscribe, () => accepted));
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
  const hash = `#/${page}${query.size ? `?${query}` : ''}`;
  if (hash === window.location.hash) return true;
  internal = true;
  window.location.hash = hash;
  return true;
  return true;
}
