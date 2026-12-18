// Time zones (ADR 0021). Facility times (appointments, pickups, deliveries, receipts) are shown
// in the facility's own zone. Everything else follows the zone picked in the header clock,
// remembered per browser.
import { useSyncExternalStore } from 'react';

const KEY = 'moduload.timeZone';
const EVENT = 'moduload:timezone';

export const browserZone = (): string => {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'; } catch { return 'UTC'; }
};

export const ZONES: [string, string][] = [
  ['America/New_York', 'Eastern'],
  ['America/Chicago', 'Central'],
  ['America/Denver', 'Mountain'],
  ['America/Phoenix', 'Arizona'],
  ['America/Los_Angeles', 'Pacific'],
  ['America/Anchorage', 'Alaska'],
  ['Pacific/Honolulu', 'Hawaii'],
  ['UTC', 'UTC'],
  ['Europe/London', 'London'],
  ['Europe/Paris', 'Paris'],
  ['Europe/Kyiv', 'Kyiv'],
];

export function validZone(zone: string | null | undefined): zone is string {
  if (!zone) return false;
  try { new Intl.DateTimeFormat('en-US', { timeZone: zone }); return true; } catch { return false; }
}

export function displayZone(): string {
  try {
    const saved = window.localStorage.getItem(KEY);
    if (validZone(saved)) return saved;
  } catch { /* storage may be unavailable */ }
  return browserZone();
}

export function setDisplayZone(zone: string) {
  if (!validZone(zone)) return;
  try { window.localStorage.setItem(KEY, zone); } catch { /* storage may be unavailable */ }
  window.dispatchEvent(new CustomEvent(EVENT, { detail: zone }));
}

const subscribe = (notify: () => void) => {
  const onStorage = (event: StorageEvent) => { if (event.key === KEY) notify(); };
  window.addEventListener(EVENT, notify);
  window.addEventListener('storage', onStorage);
  return () => { window.removeEventListener(EVENT, notify); window.removeEventListener('storage', onStorage); };
};

/** The zone chosen in the header clock; re-renders when it changes (also in other tabs). */
export function useDisplayZone(): string {
  return useSyncExternalStore(subscribe, displayZone, () => 'UTC');
}

/** "CST", "EDT", or "GMT+1" for a zone at a moment. */
export function zoneAbbr(zone: string, at: Date = new Date()): string {
  try {
    const part = new Intl.DateTimeFormat('en-US', { timeZone: zone, timeZoneName: 'short' }).formatToParts(at).find(p => p.type === 'timeZoneName');
    return part?.value ?? zone;
  } catch { return zone; }
}

export function zoneLabel(zone: string): string {
  const named = ZONES.find(([value]) => value === zone)?.[1];
  const city = zone.split('/').pop()?.replace(/_/g, ' ') ?? zone;
  return named ? `${named} (${zoneAbbr(zone)})` : `${city} (${zoneAbbr(zone)})`;
}

/** US zones read the clock in 12 hours with AM / PM; elsewhere 24 hours. */
export function twelveHour(zone: string): boolean {
  return zone.startsWith('America/') || zone.startsWith('US/') || zone === 'Pacific/Honolulu';
}

function clockFormat(zone: string): Intl.DateTimeFormatOptions {
  return twelveHour(zone) ? { hour: 'numeric', minute: '2-digit', hour12: true } : { hour: '2-digit', minute: '2-digit', hour12: false };
}

const FORMATS: Record<'datetime' | 'date' | 'time', (zone: string) => Intl.DateTimeFormatOptions> = {
  datetime: zone => ({ month: 'short', day: 'numeric', ...clockFormat(zone) }),
  date: () => ({ year: 'numeric', month: 'short', day: 'numeric' }),
  time: zone => clockFormat(zone),
};

/** An instant shown in a zone, with the zone's short name: "Jan 14, 08:00 CST". */
export function formatIn(iso: string | null | undefined, zone: string, style: keyof typeof FORMATS = 'datetime', withZone = true): string {
  if (!iso) return '—';
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return '—';
  const shown = validZone(zone) ? zone : 'UTC';
  const text = new Intl.DateTimeFormat('en-US', { ...FORMATS[style](shown), timeZone: shown }).format(at);
  return withZone && style !== 'date' ? `${text} ${zoneAbbr(zone, at)}` : text;
}

function parts(at: Date, zone: string) {
  const values = Object.fromEntries(new Intl.DateTimeFormat('en-US', {
    timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
  }).formatToParts(at).filter(p => p.type !== 'literal').map(p => [p.type, Number(p.value)]));
  return values as Record<'year' | 'month' | 'day' | 'hour' | 'minute' | 'second', number>;
}

/** Offset of a zone from UTC at an instant, in minutes (Chicago in winter: -360). */
export function offsetMinutes(zone: string, at: Date): number {
  const p = parts(at, zone);
  return Math.round((Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - at.getTime()) / 60000);
}

const pad = (n: number) => String(n).padStart(2, '0');

/** A datetime-local value ("2027-01-14T08:00") for an instant, as the clock reads in a zone. */
export function toZonedInput(iso: string | Date | null | undefined, zone: string): string {
  if (!iso) return '';
  const at = iso instanceof Date ? iso : new Date(iso);
  if (Number.isNaN(at.getTime())) return '';
  const p = parts(at, zone);
  return `${p.year}-${pad(p.month)}-${pad(p.day)}T${pad(p.hour)}:${pad(p.minute)}`;
}

/** "Now" as a datetime-local value in a zone. */
export const nowIn = (zone: string) => toZonedInput(new Date(), zone);

/**
 * The instant (ISO, UTC) a wall-clock reading in a zone stands for. A time skipped by a clock
 * change moves forward by the gap; a repeated hour takes its first occurrence.
 */
export function fromZonedInput(value: string, zone: string): string | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(value);
  if (!match) return null;
  const [year, month, day, hour, minute] = match.slice(1).map(Number);
  const wall = Date.UTC(year, month - 1, day, hour, minute);
  const oneDay = 86400000;
  const candidates = [...new Set([wall - oneDay, wall + oneDay].map(t => wall - offsetMinutes(zone, new Date(t)) * 60000))];
  const fits = candidates.filter(t => toZonedInput(new Date(t), zone) === value.slice(0, 16)).sort((a, b) => a - b);
  return new Date(fits.length ? fits[0] : Math.max(...candidates)).toISOString();
}

/** A calendar date ("2027-01-14") moved by whole days, independent of any zone. */
export function addDays(date: string, days: number): string {
  const at = new Date(`${date}T12:00:00Z`);
  at.setUTCDate(at.getUTCDate() + days);
  return at.toISOString().slice(0, 10);
}
