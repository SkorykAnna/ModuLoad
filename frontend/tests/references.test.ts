import { describe, expect, it } from 'vitest';
import { blank, buildPayload } from '../src/components/ReferencePage';

describe('reference payloads', () => {
  it('sends a contracted driver with its carrier and no dimensions', () => {
    const payload = buildPayload('drivers', { ...blank, name: 'Synthetic Driver', ownership: 'CONTRACTED', carrier_party_id: 'carrier-1' });
    expect(payload).toEqual({ name: 'Synthetic Driver', notes: null, active: true, ownership: 'CONTRACTED', carrier_party_id: 'carrier-1' });
    expect(payload).not.toHaveProperty('internal_length_in');
  });

  it('keeps nominal and usable length separate and unknown values null for a vehicle', () => {
    const payload = buildPayload('vehicles', { ...blank, name: 'Box 26', category: 'STRAIGHT_TRUCK', nominal_length_in: '312', internal_length_in: '311' });
    expect(payload).toMatchObject({ category: 'STRAIGHT_TRUCK', nominal_length_in: '312', internal_length_in: '311', payload_lb: null, profile_id: null, carrier_party_id: null, ownership: 'COMPANY', measurement_status: 'UNVERIFIED' });
  });

  it('does not send ownership fields for equipment profiles', () => {
    const payload = buildPayload('equipment-profiles', { ...blank, name: 'Sprinter template', category: 'SPRINTER' });
    expect(payload).not.toHaveProperty('ownership');
    expect(payload).not.toHaveProperty('profile_id');
  });
});
