import { useEffect, useState } from 'react';
import { browserZone, setDisplayZone, useDisplayZone, ZONES, zoneAbbr, zoneLabel } from '../app/timeZone';

/** The current time in the chosen zone; the choice applies to every time not tied to a facility. */
export function HeaderClock() {
  const zone = useDisplayZone();
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const local = browserZone();
  const values = [...new Set([local, zone, ...ZONES.map(([value]) => value)])];
  const label = (value: string) => `${zoneLabel(value)}${value === local ? ' · this device' : ''}`;
  const time = new Intl.DateTimeFormat('en-US', { timeZone: zone, hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false }).format(now);
  const day = new Intl.DateTimeFormat('en-US', { timeZone: zone, weekday: 'short', month: 'short', day: 'numeric' }).format(now);
  return <div className="header-clock">
    <time dateTime={now.toISOString()} aria-live="off"><strong>{time}</strong> <span>{zoneAbbr(zone, now)} · {day}</span></time>
    <label className="visually-hidden" htmlFor="display-zone">Time zone for times not tied to a facility</label>
    <select id="display-zone" value={zone} onChange={event => setDisplayZone(event.target.value)} title="Time zone for the clock and for times not tied to a facility. Pickup and delivery times always show the facility's own zone.">
      {values.map(value => <option key={value} value={value}>{label(value)}</option>)}
    </select>
  </div>;
}
