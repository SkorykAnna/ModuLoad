import { useEffect, useState, type FormEvent } from 'react';
import { useUnsavedChanges } from '../app/unsaved';
import { actionHeaders, ApprovalRequested, errorMessage, request, type Identity } from '../api/client';
import { words, type Area, type Credentials } from './directoryModel';

const DOCUMENT = ['NOT_RECORDED', 'PENDING_REVIEW', 'VERIFIED', 'EXPIRED', 'NOT_HELD'];
const WORK = ['UNKNOWN', 'US_CITIZEN', 'PERMANENT_RESIDENT', 'WORK_AUTHORIZED', 'NOT_AUTHORIZED'];
const LABELS: Record<string, string> = { HAZMAT: 'Hazmat credential', TWIC: 'TWIC card', WORK_AUTHORIZATION: 'Work authorization record' };

/** Driver credentials (restricted by role on the server) and operating areas. */
export function CredentialsPanel({ driverId, identity, writable }: { driverId: string; identity: Identity; writable: boolean }) {
  const [data, setData] = useState<Credentials | null>(null);
  const [areas, setAreas] = useState<Area[] | null>(null);
  const [editing, setEditing] = useState<{ type: string; status: string; evidence_status: string; expires_on: string; notes: string } | null>(null);
  const [areaDraft, setAreaDraft] = useState<Area[] | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [openedAs, setOpenedAs] = useState({ credential: '', areas: '' });
  useUnsavedChanges('the driver documents', (editing !== null && JSON.stringify(editing) !== openedAs.credential)
    || (areaDraft !== null && JSON.stringify(areaDraft) !== openedAs.areas));
  const openCredential = (value: NonNullable<typeof editing>) => { setEditing(value); setOpenedAs(o => ({ ...o, credential: JSON.stringify(value) })); };
  const openAreas = (value: Area[]) => { setAreaDraft(value); setOpenedAs(o => ({ ...o, areas: JSON.stringify(value) })); };
  useEffect(() => {
    const controller = new AbortController();
    Promise.all([request<Credentials>(`/drivers/${driverId}/credentials`, { signal: controller.signal }), request<Area[]>(`/drivers/${driverId}/areas`, { signal: controller.signal })])
      .then(([credentials, list]) => { setData(credentials); setAreas(list); })
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [driverId]);

  async function saveCredential(event: FormEvent) {
    event.preventDefault(); if (!editing) return;
    setBusy(true); setError('');
    try {
      setData(await request<Credentials>(`/drivers/${driverId}/credentials/${editing.type}`, { method: 'PUT', headers: actionHeaders(identity),
        body: JSON.stringify({ status: editing.status, evidence_status: editing.evidence_status, expires_on: editing.expires_on || null, notes: editing.notes || null }) }));
      setEditing(null);
    } catch (problem) {
      if (problem instanceof ApprovalRequested) setEditing(null); // sent for approval, not applied
      setError(errorMessage(problem));
    }
    finally { setBusy(false); }
  }
  async function saveAreas(event: FormEvent) {
    event.preventDefault(); if (!areaDraft) return;
    setBusy(true); setError('');
    try {
      setAreas(await request<Area[]>(`/drivers/${driverId}/areas`, { method: 'PUT', headers: actionHeaders(identity),
        body: JSON.stringify({ areas: areaDraft.map(a => ({ ...a, city: a.region_kind === 'CITY' ? a.city : null, notes: a.notes || null })) }) }));
      setAreaDraft(null);
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  const byType = new Map((data?.items ?? []).map(item => [item.credential_type, item]));
  const setArea = (index: number, patch: Partial<Area>) => areaDraft && setAreaDraft(areaDraft.map((a, i) => i === index ? { ...a, ...patch } : a));

  return <section className="panel detail-section" aria-label="Credentials and areas">
    <div className="panel-heading"><div><h3>Credentials and operating areas</h3><p className="field-help">Labels only — no document numbers or scans. A credential is not an approval for a specific load.</p></div></div>
    <div className="record-form">
      {error && <p role="alert" className="error-banner">{error}</p>}
      {data && data.visible_types.length === 0 && <p className="notice">Credentials are hidden for your role.</p>}
      {data?.restricted && data.visible_types.length > 0 && <p className="field-help">Work authorization is visible to administrators only.</p>}
      {data && data.visible_types.length > 0 && <table className="history-table"><thead><tr><th>Credential</th><th>Status</th><th>Evidence</th><th>Expires</th><th /></tr></thead>
        <tbody>{data.visible_types.map(type => { const item = byType.get(type); return <tr key={type}>
          <td>{LABELS[type]}</td><td>{item ? words(item.status) : 'Not recorded'}{item?.expired_by_date && <span className="chip chip-warn">Expired by date</span>}{item?.source === 'DEMO_SYNTHETIC' && <span className="chip">Demo</span>}</td>
          <td>{item ? words(item.evidence_status) : '—'}</td><td>{item?.expires_on ?? '—'}</td>
          <td>{writable && <button type="button" onClick={() => openCredential({ type, status: item?.status ?? (type === 'WORK_AUTHORIZATION' ? 'UNKNOWN' : 'NOT_RECORDED'), evidence_status: item?.evidence_status ?? 'UNVERIFIED', expires_on: item?.expires_on ?? '', notes: item?.notes ?? '' })}>Edit</button>}</td>
        </tr>; })}</tbody></table>}
      {editing && <form className="inline-form" onSubmit={saveCredential}><div className="form-grid">
        <label>{LABELS[editing.type]}<select value={editing.status} onChange={event => setEditing({ ...editing, status: event.target.value })}>{(editing.type === 'WORK_AUTHORIZATION' ? WORK : DOCUMENT).map(s => <option key={s} value={s}>{words(s)}</option>)}</select></label>
        <label>Evidence<select value={editing.evidence_status} onChange={event => setEditing({ ...editing, evidence_status: event.target.value })}><option value="UNVERIFIED">Unverified (as entered)</option><option value="REVIEWED">Reviewed</option></select></label>
        {editing.type !== 'WORK_AUTHORIZATION' && <label>Expires on<input type="date" value={editing.expires_on} onChange={event => setEditing({ ...editing, expires_on: event.target.value })} /></label>}
        <label className="wide">Notes (no document numbers)<input maxLength={1000} value={editing.notes} onChange={event => setEditing({ ...editing, notes: event.target.value })} /></label>
      </div><div className="row-actions"><button className="primary" disabled={busy}>Save</button><button type="button" onClick={() => setEditing(null)}>Cancel</button></div>
        <p className="field-help">Never inferred from language, address or tags. Not a legal or compliance check.</p></form>}

      <h4>Operating areas</h4>
      {areas && areas.length === 0 && !areaDraft && <p className="field-help">No area rules.</p>}
      {areas && !areaDraft && <ul className="area-list">{areas.map(a => <li key={`${a.region_kind}${a.city}${a.state}`}><span className={`chip ${a.mode === 'AVOID' ? 'chip-warn' : ''}`}>{words(a.mode)}</span> {a.city ? `${a.city}, ${a.state}` : a.state}{a.reason === 'BORDER_AREA' && <small> · no border areas</small>}{a.notes && <small> · {a.notes}</small>}</li>)}</ul>}
      {writable && !areaDraft && <button type="button" onClick={() => openAreas(areas ?? [])}>Edit areas</button>}
      {areaDraft && <form className="inline-form" onSubmit={saveAreas}>
        {areaDraft.map((area, index) => <div className="method-row" key={index}>
          <select aria-label="Rule" value={area.mode} onChange={event => setArea(index, { mode: event.target.value as 'AVOID' })}><option value="AVOID">Avoid</option><option value="PREFER">Prefer</option><option value="ALLOW">Allow</option></select>
          <select aria-label="Region" value={area.region_kind} onChange={event => setArea(index, { region_kind: event.target.value as 'CITY' })}><option value="CITY">City</option><option value="STATE">Whole state</option></select>
          {area.region_kind === 'CITY' && <input aria-label="City" required value={area.city ?? ''} placeholder="e.g. Laredo" onChange={event => setArea(index, { city: event.target.value })} />}
          <input aria-label="State" className="short" required maxLength={2} value={area.state} placeholder="TX" onChange={event => setArea(index, { state: event.target.value.toUpperCase() })} />
          <label className="check-label"><input type="checkbox" checked={area.reason === 'BORDER_AREA'} onChange={event => setArea(index, { reason: event.target.checked ? 'BORDER_AREA' : 'OTHER' })} />Border area</label>
          <button type="button" aria-label="Remove area" onClick={() => setAreaDraft(areaDraft.filter((_, i) => i !== index))}>×</button>
        </div>)}
        <div className="row-actions"><button type="button" onClick={() => setAreaDraft([...areaDraft, { region_kind: 'CITY', city: '', state: '', mode: 'AVOID', reason: 'BORDER_AREA', notes: null }])}>Add city / state</button>
          <button type="button" onClick={() => setAreaDraft([...areaDraft, { region_kind: 'CITY', city: 'El Paso', state: 'TX', mode: 'AVOID', reason: 'BORDER_AREA', notes: null }, { region_kind: 'CITY', city: 'Laredo', state: 'TX', mode: 'AVOID', reason: 'BORDER_AREA', notes: null }])}>Add El Paso + Laredo</button></div>
        <p className="field-help">“No border areas” means listed near-border cities, not the whole of Texas. Whether a route passes through them stays unknown without a road route.</p>
        <div className="row-actions"><button className="primary" disabled={busy}>Save areas</button><button type="button" onClick={() => setAreaDraft(null)}>Cancel</button></div>
      </form>}
    </div>
  </section>;
}
