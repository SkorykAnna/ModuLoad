import { describe, expect, it } from 'vitest';
import { addressComplete, chargesFrom, locationPayload, reviewFrom, sameAddress, shipmentDraftFrom, type ParsedRatecon } from '../src/components/rateconModel';
import { shipmentPayload } from '../src/components/shipmentModel';

const stop = (stop_type: 'PICKUP' | 'DELIVERY', extra = {}) => ({
  stop_type, company: 'Zebra Test Foods', address_line: '121 N LaSalle St', address_line2: null, city: 'Chicago', state: 'IL',
  postal_code: '60602', date: '2027-01-12', timezone: 'America/Chicago', appointment: { kind: 'RANGE', start: '08:00', end: '12:00', raw: '01/12/2027 08:00 - 12:00' },
  source: [], issues: [], ...extra,
});
const parsed: ParsedRatecon = {
  references: { load_number: { value: 'AF-55120', source: '' }, po: { value: '5531-A', source: '' } },
  rate: { total: '1735.00', linehaul: '1450.00', accessorials: [{ label: 'Lumper', amount: '75.00' }], currency: 'USD', source: null },
  equipment: 'TRACTOR', commodity: 'Packaged food', weight_lb: '18500', handling_units: { count: 12, unit: 'PALLET' },
  dimensions: [{ length: '48', width: '40', height: '60', unit: 'IN' }],
  stops: [stop('PICKUP'), stop('DELIVERY', { address_line: '2 Woodward Ave', city: 'Detroit', state: 'MI', postal_code: '48226', date: '2027-01-13', timezone: 'America/Detroit', appointment: { kind: 'BY', start: null, end: '10:00', raw: 'by 10:00' } })],
  issues: [],
};

describe('rate con import', () => {
  it('turns a parsed rate con into a draft shipment payload', () => {
    const review = reviewFrom(parsed);
    const draft = shipmentDraftFrom(review, ['loc-a', 'loc-b']);
    const payload = shipmentPayload(draft) as { references: unknown[]; stops: { location_id: string; appointment: Record<string, unknown> }[]; cargo_lines: Record<string, unknown>[]; notes: string };
    expect(payload.references).toEqual([{ ref_type: 'BROKER_LOAD', raw_value: 'AF-55120', issuer_party_id: null }, { ref_type: 'PO', raw_value: '5531-A', issuer_party_id: null }]);
    expect(payload.stops[0]).toMatchObject({ location_id: 'loc-a', appointment: { kind: 'WINDOW', local_start: '2027-01-12T08:00', local_end: '2027-01-12T12:00', timezone: 'America/Chicago' } });
    expect(payload.stops[1].appointment).toMatchObject({ kind: 'BY', local_start: null, local_end: '2027-01-13T10:00' });
    expect(payload.cargo_lines[0]).toMatchObject({ pickup_stop: 0, delivery_stop: 1, quantity: '12', pallets: '12', weight_lb: '18500', notes: 'Dimensions: 48x40x60 in' });
    expect(payload.notes).toContain('Equipment: TRACTOR.');
    expect(chargesFrom(review)).toEqual([
      { kind: 'LINEHAUL', label: 'Linehaul', amount: '1450.00' },
      { kind: 'ACCESSORIAL', label: 'Lumper', amount: '75.00' },
    ]);
    expect(chargesFrom({ ...review, linehaul: '', total: '1735' })).toEqual([{ kind: 'LINEHAUL', label: 'All-in rate (rate con total)', amount: '1735.00' }]);
  });
  it('keeps unknown times unknown instead of inventing them', () => {
    const review = reviewFrom({ ...parsed, stops: [stop('PICKUP', { date: null }), stop('DELIVERY', { appointment: null })] });
    const draft = shipmentDraftFrom(review, ['a', 'b']);
    expect(draft.stops.map(s => s.appointment.kind)).toEqual(['UNKNOWN', 'UNKNOWN']);
  });
  it('requires a full address and matches existing facilities by street and ZIP', () => {
    const [first] = reviewFrom(parsed).stops;
    expect(addressComplete(first)).toBe(true);
    expect(addressComplete({ ...first, postal_code: '606' })).toBe(false);
    expect(sameAddress(first, { address_line: '125 N LaSalle St', postal_code: '60602' })).toBe(false);
    expect(sameAddress(first, { address_line: '121 N LaSalle St.', postal_code: '60602-1234' })).toBe(true);
    expect(locationPayload(first)).toMatchObject({ kind: 'FACILITY', name: 'Zebra Test Foods', postal_code: '60602', timezone: 'America/Chicago' });
  });
});
