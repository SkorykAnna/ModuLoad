import { afterEach, describe, expect, it, vi } from 'vitest';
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

  it('asks the editor before Back / Forward and undoes a refused move', () => {
    navigate('shipments', { id: 'abc' });
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    const go = vi.spyOn(window.history, 'go').mockImplementation(() => undefined);
    const asked: string[] = [];
    const guard = (event: Event) => { asked.push(window.location.hash); event.preventDefault(); };
    window.addEventListener('moduload:before-navigate', guard);
    // The browser moved to another entry (Back) without going through navigate().
    window.location.hash = '/fleet';
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    expect(asked).toEqual(['#/fleet']);
    expect(go).toHaveBeenCalledWith(-1);
    window.removeEventListener('moduload:before-navigate', guard);
    go.mockRestore();
  });

  it('lets Back / Forward through when nothing is unsaved', () => {
    const go = vi.spyOn(window.history, 'go');
    window.location.hash = '/brokers';
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    expect(go).not.toHaveBeenCalled();
    go.mockRestore();
  });

  it('parses directory routes with their filters', () => {
    const route = parseRoute('#/warehouses?ownership=COMPANY&id=w1');
    expect(route.page).toBe('warehouses');
    expect(route.id).toBe('w1');
    expect(route.params.ownership).toBe('COMPANY');
  });
});
