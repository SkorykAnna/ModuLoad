import { describe, expect, it } from 'vitest';
import { blankShipment, blankCargo, blankStop, moveStop, removeStop, shipmentPayload } from '../src/components/shipmentModel';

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
