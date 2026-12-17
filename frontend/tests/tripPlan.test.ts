import { describe, expect, it } from 'vitest';
import { moveStop } from '../src/components/TripPlanPanel';

describe('trip plan editor', () => {
  it('keeps allocations on the same physical stops when a stop moves', () => {
    const stops = [{ location_id: 'a', locked: false }, { location_id: 'b', locked: false }, { location_id: 'c', locked: false }];
    const allocations = [{ pickup_stop: 0, delivery_stop: 2 }, { pickup_stop: 1, delivery_stop: 2 }];
    const moved = moveStop(stops, allocations, 2, 1);
    expect(moved.stops.map(s => s.location_id)).toEqual(['a', 'c', 'b']);
    expect(moved.allocations).toEqual([{ pickup_stop: 0, delivery_stop: 1 }, { pickup_stop: 2, delivery_stop: 1 }]);
  });
});
