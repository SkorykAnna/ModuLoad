import { describe, expect, it } from 'vitest';
import { blank, buildPayload, mapStatus } from '../src/components/ReferencePage';

describe('reference payloads', () => {
  it('sends a contracted driver with its carrier and no dimensions', () => {
    const payload = buildPayload('drivers', { ...blank, name: 'Synthetic Driver', ownership: 'CONTRACTED', carrier_party_id: 'carrier-1' });
    expect(payload).toEqual({ name: 'Synthetic Driver', notes: null, active: true, ownership: 'CONTRACTED', carrier_party_id: 'carrier-1', pay_type: null, pay_rate: null });
    expect(payload).not.toHaveProperty('internal_length_in');
  });

  it('sends driver pay terms only as a pair', () => {
    expect(buildPayload('drivers', { ...blank, name: 'D', pay_type: 'PER_MILE', pay_rate: '0.62' })).toMatchObject({ pay_type: 'PER_MILE', pay_rate: '0.62' });
    expect(buildPayload('drivers', { ...blank, name: 'D', pay_type: '', pay_rate: '0.62' })).toMatchObject({ pay_type: null, pay_rate: null });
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

describe('location addresses', () => {
  it('never sends coordinates; the server geocodes the full address', () => {
    const payload = buildPayload('locations', { ...blank, name: 'Dock A', kind: 'FACILITY', address_line: ' 100 Main St ', address_line2: 'Dock 4', city: 'Lombard', state: 'IL', postal_code: '60148', latitude: '41.5', longitude: '-87.9' });
    expect(payload).toMatchObject({ address_line: '100 Main St', address_line2: 'Dock 4', postal_code: '60148' });
    expect(payload).not.toHaveProperty('latitude');
    expect(payload).not.toHaveProperty('geocode_status');
  });
  it('explains map placement from the address state', () => {
    const facility = { ...blank, kind: 'FACILITY', address_line: '100 Main St', city: 'Lombard', state: 'IL', postal_code: '60148' };
    expect(mapStatus({ ...facility, postal_code: '' })).toMatch(/street, city, state and ZIP/);
    expect(mapStatus({ ...facility, geocode_status: 'GEOCODED', geocode_source: 'US Census Geocoder: 100 MAIN ST' })).toMatch(/On the map. Matched: 100 MAIN ST/);
    expect(mapStatus({ ...facility, geocode_status: 'NOT_FOUND' })).toMatch(/Address not found/);
    expect(mapStatus({ ...blank, kind: 'CITY', city: 'Gary', state: 'IN' })).toMatch(/Not on the map/);
  });
});
