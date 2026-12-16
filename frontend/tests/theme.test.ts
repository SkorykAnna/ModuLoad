import { describe, expect, it } from 'vitest';
import { resolveTheme } from '../src/app/theme';

describe('appearance', () => {
  it('follows the device only in System mode', () => {
    expect(resolveTheme('SYSTEM', true)).toBe('dark');
    expect(resolveTheme('SYSTEM', false)).toBe('light');
    expect(resolveTheme('LIGHT', true)).toBe('light');
    expect(resolveTheme('DARK', false)).toBe('dark');
  });
});
