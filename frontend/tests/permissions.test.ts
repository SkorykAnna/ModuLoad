import { describe, expect, it } from 'vitest';
import { canRead, canWrite, changesNeedApproval, describeRoles, isAdmin, isOwner } from '../src/app/permissions';
import { changedFields } from '../src/components/ApprovalsPage';
import { userPayload } from '../src/components/UsersPage';

describe('role permissions mirror the server', () => {
  it('lets dispatchers edit operational directories but not the equipment catalog', () => {
    const dispatcher = { roles: ['DISPATCHER'] };
    expect(canWrite(dispatcher, 'vehicles')).toBe(true);
    expect(canWrite(dispatcher, 'equipment-profiles')).toBe(false);
    expect(isAdmin(dispatcher)).toBe(false);
    expect(canWrite({ roles: ['READ_ONLY'] }, 'parties')).toBe(false);
    expect(canWrite({ roles: ['ADMIN'] }, 'equipment-profiles')).toBe(true);
    expect(describeRoles(['ADMIN', 'DISPATCHER'])).toBe('Admin, Dispatcher');
  });
  it('keeps HR and Safety out of freight and accounting out of edits', () => {
    expect(canRead({ roles: ['HR'] }, 'shipments')).toBe(false);
    expect(canWrite({ roles: ['HR'] }, 'drivers')).toBe(true);
    expect(canWrite({ roles: ['SAFETY'] }, 'vehicles')).toBe(true);
    expect(canRead({ roles: ['ACCOUNTING'] }, 'documents')).toBe(true);
    expect(canWrite({ roles: ['ACCOUNTING'] }, 'shipments')).toBe(false);
    expect(canWrite({ roles: ['WAREHOUSE'] }, 'warehouse')).toBe(true);
    expect(canWrite({ roles: ['WAREHOUSE'] }, 'shipments')).toBe(false);
  });
  it('sends dispatcher fleet changes to approval, never the owner or HR', () => {
    expect(changesNeedApproval({ roles: ['DISPATCHER'] })).toBe(true);
    expect(changesNeedApproval({ roles: ['DISPATCHER', 'HR'] })).toBe(false);
    expect(changesNeedApproval({ roles: ['OWNER'] })).toBe(false);
    expect(isAdmin({ roles: ['OWNER'] }) && isOwner({ roles: ['OWNER'] })).toBe(true);
    expect(isOwner({ roles: ['ADMIN'] })).toBe(false);
  });
  it('lists only the fields a request changes', () => {
    const rows = changedFields({ name: 'New Name', notes: 'Same', version: 3 }, { name: 'Old Name', notes: 'Same', version: 3 });
    expect(rows).toEqual([{ field: 'name', from: 'Old Name', to: 'New Name' }]);
    expect(changedFields({ name: 'New Hire', pay_rate: null }, null)).toEqual([
      { field: 'name', from: '', to: 'New Hire' }, { field: 'pay rate', from: '', to: '—' },
    ]);
  });
});

describe('user payloads', () => {
  it('normalizes the username and drops facility ids when all facilities are allowed', () => {
    const draft = { username: ' Night.Dispatch ', roles: ['DISPATCHER'], all_facilities: true, facility_ids: ['x'], active: true, password: '' };
    expect(userPayload(draft, false)).toEqual({ username: 'night.dispatch', roles: ['DISPATCHER'], all_facilities: true, facility_ids: [] });
    expect(userPayload({ ...draft, all_facilities: false }, true)).toEqual({ roles: ['DISPATCHER'], all_facilities: false, facility_ids: ['x'], active: true });
  });
  it('sends a first password only when the admin typed one', () => {
    const draft = { username: 'new.user', roles: ['READ_ONLY'], all_facilities: true, facility_ids: [], active: true, password: 'a-long-first-password' };
    expect(userPayload(draft, false)).toMatchObject({ password: 'a-long-first-password' });
    expect(userPayload({ ...draft, password: 'x'.repeat(20) }, true)).not.toHaveProperty('password');
  });
});
