import { useEffect, useState } from 'react';
import { actionHeaders, errorMessage, request, type Identity } from '../api/client';
import { isAdmin } from '../app/permissions';
import { displayZone, formatIn } from '../app/timeZone';

export type ChangeRequest = {
  id: string; area: string; entity_type: string; entity_id: string | null; summary: string;
  method: string; path: string; body: Record<string, unknown>; state: string;
  requested_by: string | null; requested_at: string; decided_by: string | null; decided_at: string | null; decision_note: string | null;
};
const KINDS: Record<string, string> = { driver: 'drivers', truck: 'vehicles', warehouse_site: 'locations' };

/** Field-by-field view of what a request changes; the current value when the record exists. */
export function changedFields(body: Record<string, unknown>, current: Record<string, unknown> | null): { field: string; from: string; to: string }[] {
  const show = (value: unknown) => value === null || value === undefined || value === '' ? '—' : typeof value === 'object' ? JSON.stringify(value) : String(value);
  return Object.entries(body).filter(([field]) => field !== 'version')
    .filter(([field, value]) => !current || show(current[field]) !== show(value))
    .map(([field, value]) => ({ field: field.replace(/_/g, ' '), from: current ? show(current[field]) : '', to: show(value) }));
}

export function ApprovalsPage({ identity, onCount }: { identity: Identity; onCount: (pending: number) => void }) {
  const admin = isAdmin(identity);
  const [state, setState] = useState('PENDING');
  const [items, setItems] = useState<ChangeRequest[] | null>(null);
  const [current, setCurrent] = useState<Record<string, Record<string, unknown>>>({});
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState('');
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    request<{ items: ChangeRequest[]; pending: number }>(`/approvals?state=${state}`, { signal: controller.signal })
      .then(async data => {
        setItems(data.items); onCount(data.pending);
        const records: Record<string, Record<string, unknown>> = {};
        for (const item of data.items.filter(i => i.state === 'PENDING' && i.method === 'PATCH' && i.entity_id && KINDS[i.entity_type])) {
          try { records[item.id] = await request(`/references/${KINDS[item.entity_type]}/${item.entity_id}`, { signal: controller.signal }); } catch { /* shown without current values */ }
        }
        setCurrent(records);
      })
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [state, reload, onCount]);

  async function approve(item: ChangeRequest) {
    setBusy(item.id); setError(''); setNotice('');
    try {
      await request(item.path.replace(/^\/api\/v1/, ''), {
        method: item.method, body: JSON.stringify(item.body),
        headers: { ...actionHeaders(identity, crypto.randomUUID()), 'X-Change-Request': item.id },
      });
      setNotice(`Approved: ${item.summary}`); setReload(n => n + 1);
    } catch (problem) { setError(`${errorMessage(problem)} If the record changed since the request, reject it and ask for a new one.`); }
    finally { setBusy(''); }
  }
  async function decide(item: ChangeRequest, action: 'reject' | 'cancel') {
    const note = action === 'reject' ? window.prompt(`Why is "${item.summary}" rejected? ${item.requested_by ?? 'The requester'} will see this.`) : '';
    if (action === 'reject' && !note?.trim()) return;
    setBusy(item.id); setError(''); setNotice('');
    try {
      await request(`/approvals/${item.id}/${action}`, { method: 'POST', headers: actionHeaders(identity), body: JSON.stringify(action === 'reject' ? { note } : {}) });
      setNotice(action === 'reject' ? `Rejected: ${item.summary}` : `Withdrawn: ${item.summary}`); setReload(n => n + 1);
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(''); }
  }

  const zone = displayZone();
  return <>
    <p className="eyebrow">Administration</p><h1>{admin ? 'Approvals' : 'My change requests'}</h1>
    <p className="intro">{admin
      ? 'Dispatchers ask before they change driver and truck records, driver documents and contacts, crews and warehouse sites. Approving applies the change exactly as asked, under your name; if the record changed meanwhile, reject it.'
      : 'Changes to drivers, trucks, crews and warehouse sites wait here until an admin approves them. Notes and traits such as PPE save at once.'}</p>
    {error && <p role="alert" className="error-banner">{error}</p>}
    {notice && <p role="status" className="notice">{notice}</p>}
    <div className="search-row"><label>Show<select value={state} onChange={event => setState(event.target.value)}>{['PENDING', 'APPROVED', 'REJECTED', 'CANCELLED', 'ALL'].map(value => <option key={value} value={value}>{value === 'ALL' ? 'All' : value[0] + value.slice(1).toLowerCase()}</option>)}</select></label></div>
    {items && !items.length && <p className="field-hint">Nothing here.</p>}
    {items?.map(item => <section key={item.id} className="panel approval-item" aria-label={item.summary}>
      <div className="panel-heading"><div><p className="eyebrow">{item.state.toLowerCase()} · {item.requested_by} · {formatIn(item.requested_at, zone)}</p><h2>{item.summary}</h2></div>
        <div className="row-actions">{item.state === 'PENDING' && admin && <><button className="primary" disabled={!!busy} onClick={() => void approve(item)}>Approve</button><button disabled={!!busy} onClick={() => void decide(item, 'reject')}>Reject</button></>}
          {item.state === 'PENDING' && !admin && <button disabled={!!busy} onClick={() => void decide(item, 'cancel')}>Withdraw</button>}</div></div>
      <table className="history-table"><thead><tr><th>Field</th>{current[item.id] && <th>Now</th>}<th>Requested</th></tr></thead>
        <tbody>{changedFields(item.body, current[item.id] ?? null).map(row => <tr key={row.field}><td>{row.field}</td>{current[item.id] && <td>{row.from}</td>}<td><strong>{row.to}</strong></td></tr>)}</tbody></table>
      {item.decided_at && <p className="field-hint">{item.state.toLowerCase()} by {item.decided_by} · {formatIn(item.decided_at, zone)}{item.decision_note ? ` · ${item.decision_note}` : ''}</p>}
    </section>)}
  </>;
}
