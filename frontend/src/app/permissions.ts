import type { Identity, Kind } from '../api/client';

// Mirrors backend/app/permissions.py; the server enforces the same rules.
type Writable = Kind | 'shipments';
const writeAccess: Record<string, Writable[]> = {
  ADMIN: ['parties', 'locations', 'equipment-profiles', 'drivers', 'vehicles', 'shipments'],
  DISPATCHER: ['parties', 'locations', 'drivers', 'vehicles', 'shipments'],
  READ_ONLY: [],
};
export const roleLabels: Record<string, string> = { ADMIN: 'Admin', DISPATCHER: 'Dispatcher', READ_ONLY: 'Read-only' };

export function canWrite(identity: Pick<Identity, 'roles'>, kind: Writable): boolean {
  return identity.roles.some(role => writeAccess[role]?.includes(kind));
}
export function isAdmin(identity: Pick<Identity, 'roles'>): boolean {
  return identity.roles.includes('ADMIN');
}
export function describeRoles(roles: string[]): string {
  return roles.map(role => roleLabels[role] ?? role).join(', ');
}
