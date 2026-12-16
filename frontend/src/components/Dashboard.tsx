import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { errorMessage, request } from '../api/client';
import { navigate } from '../app/navigation';
import {
  compact, count, dayLabel, delta, deltaLabel, miles, money, niceScale, num, payLabel, rate,
  type Dashboard as Data, type Period,
} from './dashboardModel';

const loadsLabel = (n: number) => `${count(n)} load${n === 1 ? '' : 's'}`;
type Unit = 'usd' | 'mi' | 'rpm';
type Point = { label: string; date: string; value: number | null; detail?: string };

function useWidth<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(560);
  useLayoutEffect(() => {
    const node = ref.current;
    if (!node) return;
    setWidth(node.clientWidth || 560);
    const observer = new ResizeObserver(entries => setWidth(Math.max(260, entries[0].contentRect.width)));
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  return [ref, width];
}

const format = (value: number | null, unit: Unit) => unit === 'usd' ? money(value) : unit === 'mi' ? miles(value) : rate(value);

/** One series per chart: bars for amounts, a line for RPM. Hover shows the exact value. */
function Chart({ points, unit, kind, period }: { points: Point[]; unit: Unit; kind: 'bar' | 'line'; period: Period }) {
  const [box, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const height = 210; const left = 52; const right = 12; const top = 14; const bottom = 30;
  const plotW = width - left - right; const plotH = height - top - bottom;
  const max = Math.max(0, ...points.map(p => p.value ?? 0));
  const { top: axisTop, ticks } = niceScale(max);
  const slot = plotW / points.length;
  const barW = Math.max(3, Math.min(28, slot - 2));
  const x = (i: number) => left + slot * i + slot / 2;
  const y = (v: number) => top + plotH - (v / axisTop) * plotH;
  const every = period === 'week' ? 1 : Math.ceil(points.length / Math.max(2, Math.floor(plotW / 64)));
  const segments: string[] = [];
  let current = '';
  points.forEach((p, i) => {
    if (p.value === null) { if (current) segments.push(current); current = ''; return; }
    current += `${current ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`;
  });
  if (current) segments.push(current);
  const shown = hover !== null ? points[hover] : null;
  const empty = points.every(p => !p.value);
  return <div className="chart-box" ref={box} onMouseLeave={() => setHover(null)}>
    <svg width={width} height={height} role="img" aria-label={`${kind === 'bar' ? 'Bar' : 'Line'} chart by day`}>
      {ticks.map(t => <g key={t}>
        <line x1={left} x2={width - right} y1={y(t)} y2={y(t)} className={t === 0 ? 'chart-baseline' : 'chart-grid'} />
        <text x={left - 8} y={y(t) + 4} textAnchor="end" className="chart-tick">{compact(t, unit)}</text>
      </g>)}
      {points.map((p, i) => i % every === 0 && <text key={p.date} x={x(i)} y={height - 10} textAnchor="middle" className="chart-tick">{p.label}</text>)}
      {hover !== null && <rect x={left + slot * hover} y={top} width={slot} height={plotH} className="chart-hover-band" />}
      {kind === 'bar' && points.map((p, i) => {
        if (!p.value) return null;
        const h = Math.max(2, (p.value / axisTop) * plotH); const r = Math.min(4, barW / 2, h);
        const x0 = x(i) - barW / 2; const y0 = top + plotH - h; const base = top + plotH;
        return <path key={p.date} className="chart-bar" d={`M${x0},${base}V${y0 + r}Q${x0},${y0} ${x0 + r},${y0}H${x0 + barW - r}Q${x0 + barW},${y0} ${x0 + barW},${y0 + r}V${base}Z`} />;
      })}
      {kind === 'line' && segments.map(d => <path key={d} d={d} className="chart-line" />)}
      {kind === 'line' && points.map((p, i) => p.value !== null && <circle key={p.date} cx={x(i)} cy={y(p.value)} r={hover === i ? 5 : 4} className="chart-dot" />)}
      {points.map((p, i) => <rect key={p.date} x={left + slot * i} y={top} width={slot} height={plotH} fill="transparent" onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} tabIndex={-1} />)}
    </svg>
    {empty && <p className="chart-empty">No data in this period yet.</p>}
    {shown && <div className="chart-tooltip" style={{ left: Math.min(width - 150, Math.max(0, x(hover!) - 75)), top: 0 }}>
      <span>{shown.label}</span><strong>{shown.value === null ? 'no miles recorded' : format(shown.value, unit)}</strong>{shown.detail && <small>{shown.detail}</small>}
    </div>}
  </div>;
}

function ChartCard({ title, note, children, table }: { title: string; note: string; children: ReactNode; table: ReactNode }) {
  const [view, setView] = useState<'chart' | 'table'>('chart');
  return <section className="dash-card">
    <header><div><h3>{title}</h3><p>{note}</p></div>
      <div className="segmented small" role="group" aria-label={`${title} view`}>
        <button aria-pressed={view === 'chart'} onClick={() => setView('chart')}>Chart</button>
        <button aria-pressed={view === 'table'} onClick={() => setView('table')}>Table</button>
      </div></header>
    {view === 'chart' ? children : <div className="dash-table-scroll">{table}</div>}
  </section>;
}

function Kpi({ label, value, change, hint, goodWhenUp = true }: { label: string; value: string; change: number | null; hint?: string; goodWhenUp?: boolean }) {
  const direction = change === null || Math.abs(change) < 0.005 ? 'flat' : change > 0 ? 'up' : 'down';
  const tone = direction === 'flat' ? 'neutral' : (direction === 'up') === goodWhenUp ? 'good' : 'bad';
  return <div className="kpi">
    <span className="kpi-label">{label}</span>
    <strong className="kpi-value">{value}</strong>
    <span className={`kpi-delta ${tone}`}><span aria-hidden="true">{direction === 'up' ? '▲' : direction === 'down' ? '▼' : '•'}</span> {deltaLabel(change)}</span>
    {hint && <small className="kpi-hint">{hint}</small>}
  </div>;
}

function Meter({ value, max }: { value: number | null; max: number }) {
  return <span className="meter" aria-hidden="true"><span style={{ width: `${max > 0 && value ? Math.max(2, (value / max) * 100) : 0}%` }} /></span>;
}

export function Dashboard() {
  const [period, setPeriod] = useState<Period>('week');
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    request<Data>(`/dashboard?period=${period}`, { signal: controller.signal }).then(next => { setData(next); setError(''); }).catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [period]);

  const c = data?.current; const p = data?.previous;
  const points = (pick: (d: Data['series'][number]) => number | null, detail?: (d: Data['series'][number]) => string) =>
    (data?.series ?? []).map(d => ({ date: d.date, label: dayLabel(d.date, period), value: pick(d), detail: detail?.(d) }));
  const revenue = points(d => num(d.revenue), d => loadsLabel(d.loads));
  const loaded = points(d => num(d.loaded_miles), d => loadsLabel(d.loads));
  const rpm = points(d => num(d.rpm), d => `${money(d.revenue)} over ${miles(d.loaded_miles)}`);
  const dayTable = (rows: Point[], unit: Unit) => <table className="dash-table"><thead><tr><th>Day</th><th className="num">Value</th></tr></thead>
    <tbody>{rows.map(r => <tr key={r.date}><td>{r.label}</td><td className="num">{format(r.value, unit)}</td></tr>)}</tbody></table>;
  const maxDispatch = Math.max(0, ...(data?.dispatchers ?? []).map(d => num(d.revenue) ?? 0));
  const maxDriver = Math.max(0, ...(data?.drivers ?? []).map(d => num(d.miles) ?? 0));
  const maxWarehouse = Math.max(0, ...(data?.warehouse ?? []).map(w => num(w.warehouse_cost) ?? 0));
  const coverage = c ? `${c.miles_coverage.with_miles} of ${c.miles_coverage.total} loads have miles` : '';

  return <section className="dashboard" aria-busy={!data && !error}>
    <div className="dash-head">
      <div><p className="eyebrow">Operations</p><h1>Performance</h1>
        <p className="intro">{data ? `${dayLabel(data.start, 'month')} – ${dayLabel(data.end, 'month')}, compared with the ${period} before.` : 'Loading your numbers...'}</p></div>
      <div className="segmented" role="group" aria-label="Period">
        <button aria-pressed={period === 'week'} onClick={() => setPeriod('week')}>Week</button>
        <button aria-pressed={period === 'month'} onClick={() => setPeriod('month')}>Month</button>
      </div>
    </div>
    {error && <p role="alert" className="error-banner">{error}</p>}
    {c && p && <>
      <div className="kpi-grid">
        <Kpi label="Revenue" value={money(c.revenue)} change={delta(c.revenue, p.revenue)} hint="Linehaul, accessorials and TONU" />
        <Kpi label="Loaded miles" value={miles(c.loaded_miles)} change={delta(c.loaded_miles, p.loaded_miles)} hint={coverage} />
        <Kpi label="RPM" value={rate(c.rpm)} change={delta(c.rpm, p.rpm)} hint="Revenue per loaded mile" />
        <Kpi label="Loads" value={count(c.loads)} change={delta(c.loads, p.loads)} hint={c.tonu ? `+ ${count(c.tonu)} TONU` : 'Booked to closed'} />
        <Kpi label="Driver pay" value={money(c.driver_pay ?? null)} change={null} goodWhenUp={false} hint={c.driver_pay_unknown ? `${c.driver_pay_unknown} driver(s) without pay terms` : 'From driver pay terms'} />
        <Kpi label="Warehouse costs" value={money(c.warehouse_cost)} change={delta(c.warehouse_cost, p.warehouse_cost)} goodWhenUp={false} hint={c.warehouse_cost_per_load ? `${money(c.warehouse_cost_per_load)} per load with storage` : 'No warehouse costs'} />
      </div>

      <div className="dash-charts">
        <ChartCard title="Revenue per day" note="By first pickup date" table={dayTable(revenue, 'usd')}><Chart points={revenue} unit="usd" kind="bar" period={period} /></ChartCard>
        <ChartCard title="Loaded miles per day" note={coverage} table={dayTable(loaded, 'mi')}><Chart points={loaded} unit="mi" kind="bar" period={period} /></ChartCard>
        <ChartCard title="RPM per day" note="Days without miles are left as gaps" table={dayTable(rpm, 'rpm')}><Chart points={rpm} unit="rpm" kind="line" period={period} /></ChartCard>
      </div>

      <div className="dash-tables">
        <section className="dash-card"><header><div><h3>Dispatchers</h3><p>Who booked the load</p></div></header>
          {data!.dispatchers.length ? <div className="dash-table-scroll"><table className="dash-table"><thead><tr><th>Dispatcher</th><th className="num">Loads</th><th>Revenue</th><th className="num">Miles</th><th className="num">RPM</th></tr></thead>
            <tbody>{data!.dispatchers.map(d => <tr key={d.dispatcher}><td>{d.dispatcher}</td><td className="num">{count(d.loads)}</td>
              <td><span className="bar-cell"><Meter value={num(d.revenue)} max={maxDispatch} /><span className="num">{money(d.revenue)}</span></span></td>
              <td className="num">{miles(d.loaded_miles)}</td><td className="num">{rate(d.rpm)}</td></tr>)}</tbody></table></div>
            : <p className="dash-empty">No loads booked in this period.</p>}
        </section>

        <section className="dash-card"><header><div><h3>Drivers</h3><p>Confirmed loads on their trips</p></div></header>
          {data!.drivers.length ? <div className="dash-table-scroll"><table className="dash-table"><thead><tr><th>Driver</th><th>Miles</th><th className="num">Loads</th><th className="num">Revenue</th><th className="num">Earnings</th></tr></thead>
            <tbody>{data!.drivers.map(d => <tr key={d.driver}><td>{d.driver}<small className="cell-sub">{d.ownership === 'CONTRACTED' ? 'Contracted' : 'Company'} · {payLabel(d.pay_type)}</small></td>
              <td><span className="bar-cell"><Meter value={num(d.miles)} max={maxDriver} /><span className="num">{miles(d.miles)}{d.miles_estimated ? '*' : ''}</span></span></td>
              <td className="num">{count(d.loads)}</td><td className="num">{money(d.revenue)}</td>
              <td className="num">{d.earnings ? money(d.earnings) : <button className="link-button" onClick={() => navigate('drivers')}>Set pay</button>}</td></tr>)}</tbody></table>
            {data!.drivers.some(d => d.miles_estimated) && <p className="dash-foot">* Trip miles not entered; summed from the loads' miles.</p>}</div>
            : <p className="dash-empty">No drivers assigned to trips in this period.</p>}
        </section>

        <section className="dash-card"><header><div><h3>Warehouse costs by load</h3><p>Storage and handling we pay</p></div></header>
          {data!.warehouse.length ? <div className="dash-table-scroll"><table className="dash-table"><thead><tr><th>Load</th><th>Cost</th><th className="num">Share of revenue</th></tr></thead>
            <tbody>{data!.warehouse.map(w => { const share = num(w.revenue) ? (num(w.warehouse_cost)! / num(w.revenue)!) : null;
              return <tr key={w.shipment_id}><td><button className="link-button" onClick={() => navigate('shipments', { id: w.shipment_id })}>{w.internal_ref}</button></td>
                <td><span className="bar-cell"><Meter value={num(w.warehouse_cost)} max={maxWarehouse} /><span className="num">{money(w.warehouse_cost)}</span></span></td>
                <td className="num">{share === null ? '—' : `${Math.round(share * 100)}%`}</td></tr>; })}</tbody></table></div>
            : <p className="dash-empty">No warehouse costs recorded. Add them on a shipment's dispatch panel.</p>}
        </section>
      </div>
      <details className="dash-defs"><summary>How these numbers are counted</summary>
        <p>A load's date is its first pickup appointment. Loads count booked, active, delivered and closed shipments; cancelled ones appear only as TONU. RPM divides revenue by loaded miles and uses only loads with miles. Driver earnings follow each driver's pay terms; drivers without terms show “Set pay” instead of $0.</p>
      </details>
    </>}
  </section>;
}
