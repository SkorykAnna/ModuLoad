import { describe, expect, it } from 'vitest';
import { blankShipment, blankCargo, blankStop, draftFrom, evidenceMissing, moveStop, removeStop, shipmentPayload } from '../src/components/shipmentModel';

describe('shipment editor model', () => {
  it('keeps cargo pointing at the same stops when stops move or are removed', () => {
    const draft = { ...blankShipment(), stops: [blankStop('PICKUP'), blankStop('PICKUP'), blankStop('DELIVERY')], cargo_lines: [blankCargo(0, 2), blankCargo(1, 2)] };
    const moved = moveStop(draft, 0, 1);
    expect(moved.cargo_lines.map(line => [line.pickup_stop, line.delivery_stop])).toEqual([[1, 2], [0, 2]]);
    const removed = removeStop(draft, 0);
    expect(removed.stops).toHaveLength(2);
    expect(removed.cargo_lines.map(line => [line.pickup_stop, line.delivery_stop])).toEqual([[0, 1]]);
  });

  it('sends only the times an appointment kind uses and keeps unknowns null', () => {
    const draft = blankShipment();
    draft.stops[1].appointment = { kind: 'BY', local_start: '2027-01-01T08:00', local_end: '2027-01-01T13:00', timezone: 'America/Chicago', raw: 'by 1pm', reason: '' };
    draft.references = [{ ref_type: 'PO', raw_value: '  ', issuer_party_id: '' }];
    const payload = shipmentPayload(draft) as { stops: { appointment: Record<string, unknown> }[]; references: unknown[]; cargo_lines: Record<string, unknown>[] };
    expect(payload.stops[1].appointment).toEqual({ kind: 'BY', local_start: null, local_end: '2027-01-01T13:00', timezone: 'America/Chicago', raw: 'by 1pm', reason: null });
    expect(payload.references).toEqual([]);
    expect(payload.cargo_lines[0].pallets).toBeNull();
  });
});

describe('review fixes', () => {
  const detail = {
    id: 's1', internal_ref: 'ML-1', status: 'ACTIVE', service_type: 'STANDARD', booking_party_id: null,
    consolidation_permission: null, split_permission: null, notes: null, origin: 'MANUAL', version: 3,
    references: [{ id: 'r1', ref_type: 'PO', raw_value: '55', issuer_party_id: null }],
    stops: [
      { id: 'a', sequence: 1, stop_type: 'PICKUP' as const, location_id: 'l1', unresolved_location: null, instructions: null, service_duration_min: null, appointment: null,
        confirmations: [{ event: 'PICKED_UP' as const, local_time: '2026-12-01T09:00', timezone: 'America/Chicago', occurred_at: '', pod_reference: null, notes: null }] },
      { id: 'b', sequence: 2, stop_type: 'DELIVERY' as const, location_id: 'l2', unresolved_location: null, instructions: null, service_duration_min: null, appointment: null, confirmations: [] },
    ],
    cargo_lines: [{ id: 'c1', pickup_stop_id: 'a', delivery_stop_id: 'b', commodity: 'Food', quantity: '4', quantity_unit: 'PALLET', pallets: '4', floor_spots: null, linear_in: null, weight_lb: null, stackable: null, raw_quantity: null, notes: null }],
    readiness: [], possible_duplicates: [],
  };
  it('keeps reference and cargo line ids when saving', () => {
    const payload = shipmentPayload(draftFrom(detail), 3) as { references: { id?: string }[]; cargo_lines: { id?: string }[] };
    expect(payload.references[0].id).toBe('r1');
    expect(payload.cargo_lines[0].id).toBe('c1');
  });
  it('locks status buttons until the stop is confirmed', () => {
    expect(evidenceMissing(detail, 'ACTIVE')).toBeNull();
    expect(evidenceMissing(detail, 'DELIVERED')).toMatch(/delivery/);
    expect(evidenceMissing(detail, 'BOOKED')).toBeNull();
  });
});
