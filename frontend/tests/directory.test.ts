import { describe, expect, it } from 'vitest';
import { blankTrait, cargoSpace, traitChip, traitDraft, traitPayload, words, type FeatureDefinition, type Trait } from '../src/components/directoryModel';

const def = (value_type: string, extra: Partial<FeatureDefinition> = {}): FeatureDefinition =>
  ({ code: 'X', scope: 'VEHICLE', label: 'X', value_type, allowed_values: null, number_label: null, supports_strength: false, requires_note: false, help_text: null, ...extra } as unknown as FeatureDefinition);

describe('directory model', () => {
  it('keeps unknown cargo space unknown, never zero', () => {
    expect(cargoSpace(null, null, null)).toBe('Unknown');
    expect(cargoSpace('288.00', null, '96')).toBe('288 × ? × 96 in');
  });

  it('clears a trait that is not set instead of sending No', () => {
    expect(traitPayload(def('PRESENCE'), blankTrait('LIFTGATE'))).toEqual({ code: 'LIFTGATE', clear: true });
  });

  it('sends a count only when the answer is Yes', () => {
    const draft = { ...blankTrait('STRAPS'), set: true, presence: 'YES', quantity: '12' };
    expect(traitPayload(def('PRESENCE_COUNT'), draft)).toMatchObject({ presence: 'YES', quantity: 12 });
    expect(traitPayload(def('PRESENCE_COUNT'), { ...draft, presence: 'UNKNOWN' })).toMatchObject({ presence: 'UNKNOWN', quantity: null });
  });

  it('sends a choice with strength only where the feature supports it', () => {
    const draft = { ...blankTrait('OPERATING_SCOPE'), set: true, choice: 'LOCAL', strength: 'REQUIRED' };
    expect(traitPayload(def('CHOICE', { supports_strength: true }), draft)).toMatchObject({ choice: 'LOCAL', strength: 'REQUIRED' });
    expect(traitPayload(def('CHOICE'), draft)).toMatchObject({ choice: 'LOCAL', strength: null });
  });

  it('round-trips a stored trait into an editable draft', () => {
    const stored = { code: 'RAMPS', presence: 'YES', quantity: 2, items: null, choice: null, strength: null, number_value: '1500.00', note: null, reviewed_on: null } as unknown as Trait;
    expect(traitDraft(stored)).toMatchObject({ presence: 'YES', quantity: '2', number_value: '1500', set: true });
  });

  it('labels chips readably', () => {
    expect(traitChip({ code: 'STRAPS', label: 'Straps', quantity: 12, choice: null })).toBe('Straps ×12');
    expect(traitChip({ code: 'BODY_SIDES', label: 'Body sides', quantity: null, choice: 'SOFT' })).toBe('Body sides: soft');
    expect(words('OUT_OF_SERVICE')).toBe('Out of service');
  });
});
