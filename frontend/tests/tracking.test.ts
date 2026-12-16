import { describe, expect, it } from 'vitest';
import { mapData, type TrackingOverview } from '../src/components/TrackingPanel';

describe('tracking map data', () => {
  it('draws planned stops and only the latest session trail in lon/lat order', () => {
    const overview: TrackingOverview = {
      route_mappable: true, providers: [],
      route: [
        { stop_id: 'a', sequence: 1, stop_type: 'PICKUP', name: 'A', latitude: '41.8', longitude: '-87.6' },
        { stop_id: 'b', sequence: 2, stop_type: 'DELIVERY', name: 'B', latitude: '42.3', longitude: '-83.0' },
      ],
      sessions: [{ id: 'new', provider: 'ELD_SIM', label: '', status: 'ACTIVE', external_id: '', simulated: true, progress: 1, steps_total: 4, started_at: '' }],
      events: [
        { id: '1', session_id: 'old', event_type: 'PING', occurred_at: '', latitude: '1', longitude: '1', stop_id: null, eta_utc: null },
        { id: '2', session_id: 'new', event_type: 'PING', occurred_at: '', latitude: '42.0', longitude: '-85.0', stop_id: null, eta_utc: null },
      ],
    };
    const data = mapData(overview, true);
    expect(data.planned.geometry.coordinates).toEqual([[-87.6, 41.8], [-83, 42.3]]);
    expect(data.trail.geometry.coordinates).toEqual([[-85, 42]]);
    expect(data.last?.id).toBe('2');
    const parked = mapData(overview, false);
    expect(parked.trail.geometry.coordinates).toEqual([]);
    expect(parked.last).toBeNull();
  });
});
