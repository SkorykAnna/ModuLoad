import { describe, expect, it } from 'vitest';
import { localNow, withOffset } from '../src/components/WarehousePage';
import { parseRoute } from '../src/app/navigation';

describe('warehouse page helpers', () => {
  it('sends the local receiving time with an offset (UTC)', () => {
    const local = localNow();
    expect(local).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/);
    const sent = withOffset(local);
    expect(sent.endsWith('Z')).toBe(true);
    expect(Math.abs(Date.parse(sent) - Date.now())).toBeLessThan(120000);
  });
  it('routes to the warehouse with facility and unit', () => {
    const route = parseRoute('#/warehouse?facility=w1&tab=stock&unit=u1');
    expect(route.page).toBe('warehouse');
    expect(route.params).toMatchObject({ facility: 'w1', tab: 'stock', unit: 'u1' });
  });
});
