import { afterEach, describe, expect, it } from 'vitest';
import { navigate, parseRoute } from '../src/app/navigation';

describe('navigation guard (R-T25)', () => {
  afterEach(() => { window.location.hash = ''; });

  it('keeps the page when an editor with unsaved changes cancels the move', () => {
    window.location.hash = '/shipments?id=abc';
    const guard = (event: Event) => event.preventDefault();
    window.addEventListener('moduload:before-navigate', guard);
    expect(navigate('fleet')).toBe(false);
    expect(window.location.hash).toBe('#/shipments?id=abc');
    window.removeEventListener('moduload:before-navigate', guard);
    expect(navigate('fleet', { tab: 'drivers' })).toBe(true);
    expect(window.location.hash).toBe('#/fleet?tab=drivers');
  });

  it('parses directory routes with their filters', () => {
    const route = parseRoute('#/warehouses?ownership=COMPANY&id=w1');
    expect(route.page).toBe('warehouses');
    expect(route.id).toBe('w1');
    expect(route.params.ownership).toBe('COMPANY');
  });
});
