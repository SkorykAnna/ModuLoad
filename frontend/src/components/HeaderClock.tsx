import { useEffect, useState } from 'react';
import { browserZone, setDisplayZone, twelveHour, useDisplayZone, ZONES, zoneAbbr, zoneLabel } from '../app/timeZone';

/** The current time in the chosen zone; the choice applies to every time not tied to a facility. */
export function HeaderClock() {
  const zone = useDisplayZone();
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const local = browserZone();
  const values = [...new Set([local, ...ZONES.map(([value]) => value), zone])];
  const label = (value: string) => `${zoneLabel(value)}${value === local ? ' · this device' : ''}`;
  const time = new Intl.DateTimeFormat('en-US', { timeZone: zone, ...(twelveHour(zone) ? { hour: 'numeric', hour12: true } : { hour: '2-digit', hour12: false }), minute: '2-digit' }).format(now);
  const day = new Intl.DateTimeFormat('en-US', { timeZone: zone, weekday: 'short', month: 'short', day: 'numeric' }).format(now);
  // The visible chip is short; the native select over it keeps the full zone names and keyboard use.
  return <div className="header-clock" title={`${day} · ${label(zone)}. Pickup and delivery times always show the facility's own zone.`}>
    <time dateTime={now.toISOString()} aria-hidden="true"><strong>{time}</strong> <span>{zoneAbbr(zone, now)}</span></time>
    <svg className="clock-chevron" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m7 10 5 5 5-5" /></svg>
    <select aria-label={`Clock ${time} ${zoneAbbr(zone, now)}, ${day}. Time zone for times not tied to a facility`} value={zone} onChange={event => setDisplayZone(event.target.value)}>
      {values.map(value => <option key={value} value={value}>{label(value)}</option>)}
    </select>
  </div>;
}
