import { describe, expect, it } from 'vitest';
import { addDays, formatIn, fromZonedInput, offsetMinutes, toZonedInput, zoneAbbr } from '../src/app/timeZone';

describe('facility and display time zones', () => {
  it('reads a wall-clock time in the facility zone', () => {
    expect(fromZonedInput('2027-01-14T08:00', 'America/Chicago')).toBe('2027-01-14T14:00:00.000Z');
    expect(fromZonedInput('2027-07-14T08:00', 'America/Chicago')).toBe('2027-07-14T13:00:00.000Z');
    expect(fromZonedInput('2027-01-14T08:00', 'America/Phoenix')).toBe('2027-01-14T15:00:00.000Z');
    expect(fromZonedInput('2027-01-14T08:00', 'Europe/Paris')).toBe('2027-01-14T07:00:00.000Z');
  });
  it('round-trips through a date-time input', () => {
    const instant = '2027-03-01T22:30:00.000Z';
    for (const zone of ['America/New_York', 'America/Denver', 'Pacific/Honolulu', 'Europe/Kyiv', 'UTC']) {
      expect(fromZonedInput(toZonedInput(instant, zone), zone)).toBe(instant);
    }
  });
  it('handles clock changes: a skipped time moves forward, a repeated hour takes the first', () => {
    expect(fromZonedInput('2027-03-14T02:30', 'America/Chicago')).toBe('2027-03-14T08:30:00.000Z');
    expect(fromZonedInput('2027-11-07T01:30', 'America/Chicago')).toBe('2027-11-07T06:30:00.000Z');
    expect(offsetMinutes('America/Chicago', new Date('2027-01-14T12:00:00Z'))).toBe(-360);
  });
  it('shows times with the zone short name', () => {
    expect(formatIn('2027-01-14T14:00:00Z', 'America/Chicago')).toBe('Jan 14, 8:00 AM CST');
    expect(formatIn('2027-01-14T21:30:00Z', 'America/Chicago', 'time')).toBe('3:30 PM CST');
    expect(formatIn('2027-01-14T14:00:00Z', 'Europe/Kyiv')).toBe('Jan 14, 16:00 GMT+2');
    expect(zoneAbbr('America/New_York', new Date('2027-07-01T12:00:00Z'))).toBe('EDT');
    expect(formatIn(null, 'UTC')).toBe('—');
    expect(addDays('2027-03-13', 1)).toBe('2027-03-14');
  });
});
