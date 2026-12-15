import type { Identity, Kind } from '../api/client';

// Mirrors backend/app/permissions.py; the server enforces the same rules.
const writeAccess: Record<string, Kind[]> = {
  ADMIN: ['parties', 'locations', 'equipment-profiles', 'drivers', 'vehicles'],
  DISPATCHER: ['parties', 'locations', 'drivers', 'vehicles'],
  READ_ONLY: [],
};
export const roleLabels: Record<string, string> = { ADMIN: 'Admin', DISPATCHER: 'Dispatcher', READ_ONLY: 'Read-only' };

export function canWrite(identity: Pick<Identity, 'roles'>, kind: Kind): boolean {
  return identity.roles.some(role => writeAccess[role]?.includes(kind));
}
export function isAdmin(identity: Pick<Identity, 'roles'>): boolean {
  return identity.roles.includes('ADMIN');
}
export function describeRoles(roles: string[]): string {
  return roles.map(role => roleLabels[role] ?? role).join(', ');
}
