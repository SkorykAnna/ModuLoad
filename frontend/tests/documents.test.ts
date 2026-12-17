import { describe, expect, it } from 'vitest';
import { paperwork, type ShipmentDocument } from '../src/components/ShipmentDocuments';
import type { ShipmentDetail } from '../src/components/shipmentModel';

const stops = [
  { id: 'p1', stop_type: 'PICKUP', sequence: 1 },
  { id: 'd1', stop_type: 'DELIVERY', sequence: 2 },
] as unknown as ShipmentDetail['stops'];
const doc = (kind: string, stop_id: string, active = true) => ({ id: kind + stop_id, kind, stop_id, active }) as ShipmentDocument;

describe('shipment paperwork', () => {
  it('asks for a BOL and a cargo photo at pickups and a POD at deliveries', () => {
    const list = paperwork(stops, [doc('BOL', 'p1'), doc('POD', 'd1', false)]);
    expect(list[0].needs).toEqual([{ kind: 'BOL', done: true }, { kind: 'CARGO_PHOTO', done: false }]);
    expect(list[1].needs).toEqual([{ kind: 'POD', done: false }]);
  });
});
