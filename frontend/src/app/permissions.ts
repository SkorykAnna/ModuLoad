import type { Identity, Kind } from '../api/client';

// Mirrors backend/app/permissions.py (ADR 0022); the server enforces the same rules.
type Writable = Kind | 'shipments' | 'warehouse';
type Area = 'shipments' | 'warehouse' | 'money' | 'documents';
const references: Writable[] = ['parties', 'locations', 'equipment-profiles', 'drivers', 'vehicles'];
const writeAccess: Record<string, Writable[]> = {
  OWNER: [...references, 'shipments', 'warehouse'],
  ADMIN: [...references, 'shipments', 'warehouse'],
  DISPATCHER: ['parties', 'locations', 'drivers', 'vehicles', 'shipments', 'warehouse'],
  ACCOUNTING: [],
  HR: ['drivers', 'vehicles'],
  SAFETY: ['drivers', 'vehicles'],
  WAREHOUSE: ['warehouse'],
  READ_ONLY: [],
};
const readAccess: Record<string, Area[]> = {
  OWNER: ['shipments', 'warehouse', 'money'],
  ADMIN: ['shipments', 'warehouse', 'money'],
  DISPATCHER: ['shipments', 'warehouse', 'money'],
  ACCOUNTING: ['shipments', 'warehouse', 'money', 'documents'],
  HR: [],
  SAFETY: [],
  WAREHOUSE: ['shipments', 'warehouse'],
  READ_ONLY: ['shipments', 'warehouse', 'money'],
};
export const roleLabels: Record<string, string> = {
  OWNER: 'Owner', ADMIN: 'Admin', DISPATCHER: 'Dispatcher', ACCOUNTING: 'Accounting',
  HR: 'HR', SAFETY: 'Safety', WAREHOUSE: 'Warehouse manager', READ_ONLY: 'Read-only',
};
export const roleHelp: Record<string, string> = {
  ADMIN: 'Everything operational; approves dispatcher requests; resets passwords and switches accounts off.',
  DISPATCHER: 'Shipments, trips, rates and paperwork. Driver, truck, crew and warehouse changes wait for an admin.',
  ACCOUNTING: 'Sees shipments, rates, costs, documents and drivers; changes nothing outside finance.',
  HR: 'Adds and updates drivers and the fleet, with their documents. No freight or trips.',
  SAFETY: 'Trucks, repairs, compliance documents. No freight or trips.',
  WAREHOUSE: 'Receiving, stock and reservations at the chosen warehouses; sees inbound and outbound trips.',
  READ_ONLY: 'Browses everything except files and contact details; changes nothing.',
};
/** Roles the owner can give in the user form; ownership moves only by transfer. */
export const assignableRoles = Object.keys(roleLabels).filter(role => role !== 'OWNER');

export function canWrite(identity: Pick<Identity, 'roles'>, kind: Writable): boolean {
  return identity.roles.some(role => writeAccess[role]?.includes(kind));
}
export function canRead(identity: Pick<Identity, 'roles'>, area: Area): boolean {
  return identity.roles.some(role => readAccess[role]?.includes(area));
}
export function isAdmin(identity: Pick<Identity, 'roles'>): boolean {
  return identity.roles.includes('OWNER') || identity.roles.includes('ADMIN');
}
export function isOwner(identity: Pick<Identity, 'roles'>): boolean {
  return identity.roles.includes('OWNER');
}
/** True when this person's driver / truck / crew changes go to an admin first. */
export function changesNeedApproval(identity: Pick<Identity, 'roles'>): boolean {
  const direct = ['OWNER', 'ADMIN', 'HR', 'SAFETY'];
  return identity.roles.includes('DISPATCHER') && !identity.roles.some(role => direct.includes(role));
}
export function describeRoles(roles: string[]): string {
  return roles.map(role => roleLabels[role] ?? role).join(', ');
}
