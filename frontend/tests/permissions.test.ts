import { describe, expect, it } from 'vitest';
import { canWrite, describeRoles, isAdmin } from '../src/app/permissions';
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
