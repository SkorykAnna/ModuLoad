import { useEffect, useRef, useState } from 'react';
import { request, type Page, type RecordData } from '../api/client';

/** Records already looked up in this tab, so a chosen value keeps its name. */
const names = new Map<string, RecordData>();
export const rememberRecord = (record: RecordData) => { names.set(record.id, record); };

/** Load the records a form already points at (inactive ones included), by ID. */
export function useRecords(kind: 'parties' | 'locations' | 'drivers' | 'vehicles', ids: string[]): Map<string, RecordData> {
  const [, setVersion] = useState(0);
  const wanted = [...new Set(ids.filter(Boolean))].sort().join(',');
  useEffect(() => {
    const missing = wanted ? wanted.split(',').filter(id => !names.has(id)) : [];
    if (!missing.length) return;
    const controller = new AbortController();
    Promise.all(missing.map(id => request<RecordData>(`/references/${kind}/${id}`, { signal: controller.signal }).then(rememberRecord).catch(() => undefined)))
      .then(() => { if (!controller.signal.aborted) setVersion(v => v + 1); });
    return () => controller.abort();
  }, [kind, wanted]);
  return names;
}

/**
 * A select that searches the whole directory on the server instead of listing the first
 * page only. The current value is loaded by ID, so an inactive record still shows its name.
 */
export function SearchSelect({ kind, value, onChange, emptyLabel, label, disabled }: {
  kind: 'parties' | 'locations' | 'drivers' | 'vehicles'; value: string; onChange: (id: string) => void;
  emptyLabel: string; label: string; disabled?: boolean;
}) {
  useRecords(kind, [value]);
  const current = value ? names.get(value) : undefined;
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<RecordData[]>([]);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      request<Page>(`/references/${kind}?limit=10&q=${encodeURIComponent(query.trim())}`, { signal: controller.signal })
        .then(page => { page.items.forEach(rememberRecord); setResults(page.items); }).catch(() => { /* keep typing */ });
    }, 200);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [open, query, kind]);

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => { if (!box.current?.contains(event.target as Node)) setOpen(false); };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [open]);

  const choose = (id: string) => { onChange(id); setOpen(false); setQuery(''); };
  const shown = value ? (current ? `${current.name}${current.active ? '' : ' (inactive)'}` : 'Loading…') : emptyLabel;
  return <div className="search-select" ref={box}>
    <button type="button" className="search-select-value" aria-label={`${label}: ${shown}`} aria-expanded={open} disabled={disabled} onClick={() => setOpen(!open)}>
      <span>{shown}</span><span aria-hidden="true">▾</span>
    </button>
    {open && <div className="search-select-menu">
      <input autoFocus type="search" placeholder={`Search ${kind === 'parties' ? 'parties' : 'locations'}…`} aria-label={`Search ${label}`} value={query}
        onChange={event => setQuery(event.target.value)} onKeyDown={event => { if (event.key === 'Escape') setOpen(false); }} />
      <ul role="listbox" aria-label={label}>
        <li><button type="button" onClick={() => choose('')}>{emptyLabel}</button></li>
        {results.filter(item => item.active).map(item => <li key={item.id}><button type="button" aria-selected={item.id === value} onClick={() => choose(item.id)}>
          {item.name}{item.city ? <small> · {[item.city, item.state].filter(Boolean).join(', ')}</small> : null}</button></li>)}
        {results.length === 0 && <li className="search-select-empty">No matches</li>}
      </ul>
    </div>}
  </div>;
}
