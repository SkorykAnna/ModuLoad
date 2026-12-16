import { describe, expect, it } from 'vitest';
import { duration, feetInches, money, shortest, type RoadRouteResult } from '../src/components/RoadRoutePanel';

const route = (mode: 'short' | 'fast', miles: number, minutes: number): RoadRouteResult => ({
  mode, miles, drive_minutes: minutes, legs: [], notices: [], coordinates: [],
  tolls: { count: 0, total: null, currency: null },
});

describe('truck route helpers', () => {
  it('prefers the fewest miles and breaks ties by time', () => {
    expect(shortest([route('fast', 310.4, 300), route('short', 298.2, 340)])?.mode).toBe('short');
    expect(shortest([route('short', 300, 340), route('fast', 300, 320)])?.mode).toBe('fast');
    expect(shortest([])).toBeNull();
  });
  it('formats heights, drive time and tolls for dispatchers', () => {
    expect(feetInches(162)).toBe(`13'6"`);
    expect(feetInches(108)).toBe(`9'`);
    expect(duration(125)).toBe('2 h 05 min');
    expect(money({ count: 2, total: 14.5, currency: 'USD' })).toBe('$14.50');
    expect(money({ count: 0, total: null, currency: null })).toBe('none found');
    expect(money({ count: 1, total: null, currency: null })).toBe('unknown');
  });
});
