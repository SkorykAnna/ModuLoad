import { describe, expect, it } from 'vitest';
import { compact, dayLabel, delta, deltaLabel, miles, money, niceScale, payLabel, rate } from '../src/components/dashboardModel';

describe('dashboard model', () => {
  it('formats money, miles and RPM, keeping unknown as a dash', () => {
    expect(money('1450.00')).toBe('$1,450');
    expect(rate('4.83')).toBe('$4.83');
    expect(miles('1245.0')).toBe('1,245 mi');
    expect(money(null)).toBe('—');
    expect(rate(null)).toBe('—');
  });
  it('compares with the previous period only when there is one', () => {
    expect(delta('1200', '1000')).toBeCloseTo(0.2);
    expect(delta('500', '0')).toBeNull();
    expect(delta(null, '10')).toBeNull();
    expect(deltaLabel(0.2)).toBe('+20% vs previous');
    expect(deltaLabel(null)).toBe('no prior data');
  });
  it('builds a rounded axis', () => {
    expect(niceScale(1450)).toEqual({ top: 1500, ticks: [0, 500, 1000, 1500] });
    expect(niceScale(4.83).top).toBe(6);
    expect(niceScale(0)).toEqual({ top: 1, ticks: [0, 1] });
    expect(compact(2000, 'usd')).toBe('$2k');
    expect(compact(2.5, 'rpm')).toBe('$2.50');
  });
  it('labels days and pay types', () => {
    expect(dayLabel('2027-01-12', 'week')).toBe('Tue 12');
    expect(dayLabel('2027-01-12', 'month')).toBe('Jan 12');
    expect(payLabel('PER_MILE')).toBe('per mile');
    expect(payLabel(null)).toBe('not set');
  });
});
