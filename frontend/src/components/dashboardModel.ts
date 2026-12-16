export type Period = 'week' | 'month';
export type Totals = {
  loads: number; tonu: number; revenue: string; costs: string; loaded_miles: string; rpm: string | null;
  miles_coverage: { with_miles: number; total: number };
  warehouse_cost: string; warehouse_cost_per_load: string | null; loads_with_warehouse_cost: number;
  driver_pay?: string; driver_pay_unknown?: number;
};
export type DayPoint = { date: string; loads: number; revenue: string; loaded_miles: string; rpm: string | null };
export type DispatcherRow = { dispatcher: string; loads: number; revenue: string; loaded_miles: string; rpm: string | null };
export type DriverRow = {
  driver: string; ownership: string | null; pay_type: string | null; trips: number; loads: number;
  miles: string; miles_estimated: boolean; revenue: string; earnings: string | null;
};
export type WarehouseRow = { shipment_id: string; internal_ref: string; warehouse_cost: string; revenue: string };
export type Dashboard = {
  period: Period; start: string; end: string; current: Totals; previous: Totals;
  series: DayPoint[]; dispatchers: DispatcherRow[]; drivers: DriverRow[]; warehouse: WarehouseRow[];
};

const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 });
const usdCents = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 2 });
const whole = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 });

export const num = (value: string | number | null | undefined): number | null => {
  if (value === null || value === undefined || value === '') return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
};
export const money = (value: string | number | null | undefined) => { const n = num(value); return n === null ? '—' : usd.format(n); };
export const rate = (value: string | number | null | undefined) => { const n = num(value); return n === null ? '—' : usdCents.format(n); };
export const miles = (value: string | number | null | undefined) => { const n = num(value); return n === null ? '—' : `${whole.format(n)} mi`; };
export const count = (value: number) => whole.format(value);

/** Change against the previous period; null when there is nothing to compare with. */
export function delta(current: string | number | null, previous: string | number | null): number | null {
  const c = num(current); const p = num(previous);
  if (c === null || p === null || p === 0) return null;
  return (c - p) / Math.abs(p);
}
export const deltaLabel = (change: number | null) => change === null ? 'no prior data' : `${change > 0 ? '+' : ''}${Math.round(change * 100)}% vs previous`;

/** A rounded axis maximum with 4 even steps (e.g. 0, 500, 1000, 1500, 2000). */
export function niceScale(max: number): { top: number; ticks: number[] } {
  if (!(max > 0)) return { top: 1, ticks: [0, 1] };
  const rough = max / 4;
  const magnitude = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map(m => m * magnitude).find(s => s >= rough) ?? 10 * magnitude;
  const top = step * Math.ceil(max / step);
  return { top, ticks: Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step) };
}

export function compact(value: number, unit: 'usd' | 'mi' | 'rpm'): string {
  if (unit === 'rpm') return `$${value.toFixed(value < 10 ? 2 : 1)}`;
  const text = value >= 1000 ? `${(value / 1000).toFixed(value % 1000 === 0 ? 0 : 1)}k` : `${value}`;
  return unit === 'usd' ? `$${text}` : text;
}

export function dayLabel(iso: string, period: Period): string {
  const date = new Date(`${iso}T00:00:00Z`);
  const day = date.getUTCDate();
  return period === 'week'
    ? `${['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][date.getUTCDay()]} ${day}`
    : `${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][date.getUTCMonth()]} ${day}`;
}

export const payLabel = (type: string | null) => ({ PER_MILE: 'per mile', PERCENT: '% of revenue', FLAT_PER_LOAD: 'flat per load' } as Record<string, string>)[type ?? ''] ?? 'not set';
