import { describe, expect, it } from 'vitest';
import { actionsFor } from '../src/components/TripExecutionPanel';

const progress = { planned: '6.00', loaded: '0.00', to_load: '6.00', on_board: '0.00', delivered: '0.00', short: '0.00', damaged: '0.00', refused: '0.00', returned: '0.00' };

describe('trip execution actions', () => {
  it('loads warehouse stock and picks up en-route freight', () => {
    expect(actionsFor({ source: 'WAREHOUSE', progress }, false)).toEqual(['LOAD']);
    expect(actionsFor({ source: 'EN_ROUTE', progress }, false)).toEqual(['PICKUP']);
  });
  it('offers delivery outcomes only after dispatch and only for freight on board', () => {
    const aboard = { ...progress, to_load: '0.00', loaded: '6.00', on_board: '6.00' };
    expect(actionsFor({ source: 'WAREHOUSE', progress: aboard }, false)).toEqual([]);
    expect(actionsFor({ source: 'WAREHOUSE', progress: aboard }, true)).toEqual(['DELIVER', 'SHORT', 'DAMAGE', 'REFUSE', 'RETURN']);
  });
});
