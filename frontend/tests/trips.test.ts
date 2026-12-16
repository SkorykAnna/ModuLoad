import { describe, expect, it } from 'vitest';
import { money, share } from '../src/components/tripModel';

describe('trip load', () => {
  it('shows a share of capacity only when capacity is known', () => {
    expect(share('13', '26')).toBe(50);
    expect(share('30', '26')).toBe(115);
    expect(share('13', null)).toBeNull();
    expect(share('13', '0')).toBeNull();
  });
  it('formats money as dollars', () => {
    expect(money('1450')).toBe('$1,450.00');
    expect(money(75.5)).toBe('$75.50');
  });
});
