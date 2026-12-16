import { useEffect, useState, type FormEvent } from 'react';
import { actionHeaders, errorMessage, request, type Identity } from '../api/client';
import { navigate } from '../app/navigation';
import { when, words, type FeatureDefinition } from './directoryModel';
import type { ShipmentDetail } from './shipmentModel';

type Requirements = { exists: boolean; version: number | null; required_features: string[]; min_straps: number | null; min_blankets: number | null;
  tracking: string; team: string; hazmat: string; twic: string; ppe: string; notes: string | null };
type Assignment = { id: string; mode: string; carrier_party_id: string | null; carrier: string | null; vehicle_id: string | null; vehicle: string | null;
  driver_id: string | null; driver: string | null; second_driver_id: string | null; second_driver: string | null; state: string; revision: number;
  notes: string | null; source: string; created_at: string | null; resources_pending: boolean };
type Check = { code: string; label: string; result: 'SATISFIED' | 'UNSATISFIED' | 'UNKNOWN'; message: string; blocks_approval: boolean };
type Report = { as_of: string; overall: string; checks: Check[]; can_accept: boolean };
type Option = { id: string; name: string };
type Draft = { mode: 'COMPANY_FLEET' | 'EXTERNAL_CARRIER'; carrier_party_id: string; vehicle_id: string; driver_id: string; second_driver_id: string; state: 'PROPOSED' | 'PENDING'; notes: string };

const LIVE = ['PROPOSED', 'PENDING', 'ACCEPTED'];
const REQ_FIELDS: [keyof Requirements, string][] = [['tracking', 'Tracking'], ['team', 'True team'], ['hazmat', 'Hazmat'], ['twic', 'TWIC'], ['ppe', 'PPE']];
const RESULT: Record<string, [string, string]> = { SATISFIED: ['good', 'OK'], UNSATISFIED: ['bad', 'Fails'], UNKNOWN: ['warn', 'Unknown'] };

/** Load requirements, who carries it (own fleet or external carrier) and the explained fit check (plan R4/R5). */
export function ShipmentFitPanel({ shipment, identity, writable }: { shipment: ShipmentDetail; identity: Identity; writable: boolean }) {
  const base = `/shipments/${shipment.id}`;
  const [requirements, setRequirements] = useState<Requirements | null>(null);
  const [reqDraft, setReqDraft] = useState<Requirements | null>(null);
  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [report, setReport] = useState<Report | null>(null);
  const [features, setFeatures] = useState<FeatureDefinition[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [carriers, setCarriers] = useState<Option[]>([]);
  const [trucks, setTrucks] = useState<Option[]>([]);
  const [drivers, setDrivers] = useState<Option[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [tick, setTick] = useState(0);
  const finished = ['DELIVERED', 'CLOSED', 'CANCELLED'].includes(shipment.status);
  const current = assignments.find(a => LIVE.includes(a.state)) ?? null;

  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;
    Promise.all([request<Requirements>(`${base}/requirements`, { signal }), request<Assignment[]>(`${base}/carrier-assignments`, { signal }), request<Report>(`${base}/resource-check`, { signal })])
      .then(([req, list, fit]) => { setRequirements(req); setAssignments(list); setReport(fit); setError(''); })
      .catch(problem => { if (!signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [base, tick, shipment.version]);

  useEffect(() => { request<FeatureDefinition[]>('/feature-definitions?scope=VEHICLE').then(setFeatures).catch(() => setFeatures([])); }, []);

  useEffect(() => {
    if (!draft) return;
    const controller = new AbortController();
    const signal = controller.signal;
    if (draft.mode === 'EXTERNAL_CARRIER' && !carriers.length) request<{ items: Option[] }>('/directory/parties?role=CARRIER&limit=100', { signal }).then(p => setCarriers(p.items)).catch(() => undefined);
    const owner = draft.mode === 'COMPANY_FLEET' ? 'ownership=COMPANY' : draft.carrier_party_id ? `ownership=CONTRACTED&carrier_id=${draft.carrier_party_id}` : '';
    if (!owner) { setTrucks([]); setDrivers([]); return () => controller.abort(); }
    request<{ items: (Option & { category: string })[] }>(`/directory/trucks?${owner}&limit=100`, { signal }).then(p => setTrucks(p.items.filter(t => t.category !== 'TRAILER'))).catch(() => setTrucks([]));
    request<{ items: Option[] }>(`/directory/drivers?${owner}&limit=100`, { signal }).then(p => setDrivers(p.items)).catch(() => setDrivers([]));
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft?.mode, draft?.carrier_party_id]);

  async function act(run: () => Promise<unknown>) {
    setBusy(true); setError('');
    try { await run(); setTick(n => n + 1); }
    catch (problem) { setError(errorMessage(problem)); setTick(n => n + 1); }
    finally { setBusy(false); }
  }
  function saveRequirements(event: FormEvent) {
    event.preventDefault(); if (!reqDraft) return;
    const body: Partial<Requirements> = { ...reqDraft };
    delete body.exists;
    void act(async () => { await request(`${base}/requirements`, { method: 'PUT', headers: actionHeaders(identity), body: JSON.stringify({ ...body, notes: body.notes || null, version: requirements?.version ?? null }) }); setReqDraft(null); });
  }
  function saveAssignment(event: FormEvent) {
    event.preventDefault(); if (!draft) return;
    const orNull = (v: string) => v || null;
    void act(async () => {
      setAssignments(await request<Assignment[]>(`${base}/carrier-assignments`, { method: 'POST', headers: actionHeaders(identity), body: JSON.stringify({
        mode: draft.mode, carrier_party_id: draft.mode === 'EXTERNAL_CARRIER' ? orNull(draft.carrier_party_id) : null, vehicle_id: orNull(draft.vehicle_id),
        driver_id: orNull(draft.driver_id), second_driver_id: orNull(draft.second_driver_id), state: draft.state, notes: orNull(draft.notes) }) }));
      setDraft(null);
    });
  }
  const decide = (assignment: Assignment, action: 'accept' | 'cancel') => act(() => request(`${base}/carrier-assignments/${assignment.id}/${action}`, { method: 'POST', headers: actionHeaders(identity) }));
  const startDraft = () => setDraft(current ? { mode: current.mode as Draft['mode'], carrier_party_id: current.carrier_party_id ?? '', vehicle_id: current.vehicle_id ?? '', driver_id: current.driver_id ?? '', second_driver_id: current.second_driver_id ?? '', state: 'PROPOSED', notes: '' }
    : { mode: 'COMPANY_FLEET', carrier_party_id: '', vehicle_id: '', driver_id: '', second_driver_id: '', state: 'PROPOSED', notes: '' });
  const label = (code: string) => features.find(f => f.code === code)?.label ?? words(code);
  const select = (name: string, value: string, options: Option[], onChange: (v: string) => void, empty: string) =>
    <label>{name}<select value={value} onChange={event => onChange(event.target.value)}><option value="">{empty}</option>{options.map(o => <option key={o.id} value={o.id}>{o.name}</option>)}</select></label>;

  return <section className="panel fit-panel" aria-label="Requirements and fit">
    <div className="panel-heading"><div><h2>Requirements &amp; resource fit</h2><p className="field-help">Who carries this load and whether the truck, driver and sites fit. Unknown never counts as a pass; a blocked check stops acceptance.</p></div>
      {report && <span className={`status-badge tone-${RESULT[report.overall]?.[0] ?? 'muted'}`}>Fit: {RESULT[report.overall]?.[1] ?? report.overall}</span>}</div>
    <div className="record-form">
      {error && <p role="alert" className="error-banner">{error}</p>}
      {!requirements ? <p role="status">Loading…</p> : <>
        <div className="fit-grid">
          <div>
            <h3>Load requirements</h3>
            {!reqDraft && <>
              <p className="chips">{requirements.required_features.map(code => <span key={code} className="chip">{label(code)}</span>)}
                {requirements.min_straps !== null && <span className="chip">Straps ≥ {requirements.min_straps}</span>}
                {requirements.min_blankets !== null && <span className="chip">Blankets ≥ {requirements.min_blankets}</span>}
                {REQ_FIELDS.filter(([key]) => requirements[key] === 'REQUIRED').map(([key, text]) => <span key={key} className="chip">{text} required</span>)}
                {!requirements.exists && <span className="muted">Nothing recorded — site rules still apply.</span>}</p>
              {requirements.notes && <p className="field-help">{requirements.notes}</p>}
              {writable && !finished && <button type="button" onClick={() => setReqDraft(requirements)}>Edit requirements</button>}
            </>}
            {reqDraft && <form className="inline-form" onSubmit={saveRequirements}>
              <fieldset><legend>Truck must have</legend><div className="row-actions">{features.filter(f => f.value_type !== 'CHOICE').map(f => <label key={f.code} className="check-label">
                <input type="checkbox" checked={reqDraft.required_features.includes(f.code)} onChange={event => setReqDraft({ ...reqDraft, required_features: event.target.checked ? [...reqDraft.required_features, f.code] : reqDraft.required_features.filter(c => c !== f.code) })} />{f.label}</label>)}</div></fieldset>
              <div className="form-grid">
                <label>Minimum straps<input type="number" min={0} max={200} value={reqDraft.min_straps ?? ''} placeholder="Not required" onChange={event => setReqDraft({ ...reqDraft, min_straps: event.target.value === '' ? null : Number(event.target.value) })} /></label>
                <label>Minimum blankets<input type="number" min={0} max={200} value={reqDraft.min_blankets ?? ''} placeholder="Not required" onChange={event => setReqDraft({ ...reqDraft, min_blankets: event.target.value === '' ? null : Number(event.target.value) })} /></label>
                {REQ_FIELDS.map(([key, text]) => <label key={key}>{text}<select value={String(reqDraft[key])} onChange={event => setReqDraft({ ...reqDraft, [key]: event.target.value })}><option value="UNKNOWN">Unknown</option><option value="REQUIRED">Required</option><option value="NOT_REQUIRED">Not required</option></select></label>)}
                <label className="wide">Notes<input maxLength={2000} value={reqDraft.notes ?? ''} onChange={event => setReqDraft({ ...reqDraft, notes: event.target.value })} /></label>
              </div>
              <div className="row-actions"><button className="primary" disabled={busy}>Save requirements</button><button type="button" onClick={() => setReqDraft(null)}>Cancel</button></div>
            </form>}
          </div>
          <div>
            <h3>Carried by</h3>
            {current ? <div className="crew-card">
              <p><strong>{current.mode === 'COMPANY_FLEET' ? 'Company fleet' : current.carrier ?? 'External carrier'}</strong> <span className={`status-badge tone-${current.state === 'ACCEPTED' ? 'good' : 'muted'}`}>{words(current.state)}</span> <small>rev. {current.revision}{current.source === 'DEMO_SYNTHETIC' ? ' · demo' : ''}</small></p>
              <p>{current.vehicle ? <button type="button" className="link-button" onClick={() => navigate('fleet', { tab: 'trucks', ownership: current.mode === 'COMPANY_FLEET' ? 'COMPANY' : 'CONTRACTED', id: current.vehicle_id ?? '' })}>{current.vehicle}</button> : 'Truck not named'}
                {' · '}{current.driver ?? 'driver not named'}{current.second_driver ? ` + ${current.second_driver}` : ''}</p>
              {current.resources_pending && <p className="field-help">The carrier has not named a truck or driver yet; fit stays unknown.</p>}
              {current.notes && <p className="field-help">{current.notes}</p>}
              {writable && !finished && <div className="row-actions">
                {current.state !== 'ACCEPTED' && <button type="button" className="primary" disabled={busy || !report?.can_accept} title={report?.can_accept ? undefined : 'Resolve the blocked checks first'} onClick={() => decide(current, 'accept')}>Accept assignment</button>}
                <button type="button" disabled={busy} onClick={startDraft}>Replace</button>
                <button type="button" disabled={busy} onClick={() => { if (window.confirm('Cancel this assignment? It stays in the history.')) void decide(current, 'cancel'); }}>Cancel assignment</button></div>}
            </div> : <p className="muted">Nobody assigned yet.</p>}
            {!current && writable && !finished && !draft && <button type="button" onClick={startDraft}>Assign carrier or truck</button>}
            {draft && <form className="inline-form" onSubmit={saveAssignment}>
              <div className="segmented small" role="group" aria-label="Who carries it">
                <button type="button" aria-pressed={draft.mode === 'COMPANY_FLEET'} onClick={() => setDraft({ ...draft, mode: 'COMPANY_FLEET', carrier_party_id: '', vehicle_id: '', driver_id: '', second_driver_id: '' })}>Our fleet</button>
                <button type="button" aria-pressed={draft.mode === 'EXTERNAL_CARRIER'} onClick={() => setDraft({ ...draft, mode: 'EXTERNAL_CARRIER', vehicle_id: '', driver_id: '', second_driver_id: '' })}>External carrier</button></div>
              <div className="form-grid">
                {draft.mode === 'EXTERNAL_CARRIER' && select('Carrier', draft.carrier_party_id, carriers, v => setDraft({ ...draft, carrier_party_id: v, vehicle_id: '', driver_id: '', second_driver_id: '' }), 'Choose a carrier')}
                {select('Truck', draft.vehicle_id, trucks, v => setDraft({ ...draft, vehicle_id: v }), draft.mode === 'EXTERNAL_CARRIER' ? 'Not named yet' : 'Choose a truck')}
                {select('Driver', draft.driver_id, drivers, v => setDraft({ ...draft, driver_id: v }), 'Not named yet')}
                {draft.driver_id && select('Second driver (true team)', draft.second_driver_id, drivers.filter(d => d.id !== draft.driver_id), v => setDraft({ ...draft, second_driver_id: v }), 'None (solo)')}
                <label>State<select value={draft.state} onChange={event => setDraft({ ...draft, state: event.target.value as Draft['state'] })}><option value="PROPOSED">Proposed</option><option value="PENDING">Waiting for the carrier</option></select></label>
                <label className="wide">Notes<input maxLength={2000} value={draft.notes} onChange={event => setDraft({ ...draft, notes: event.target.value })} /></label>
              </div>
              <p className="field-help">Only trucks and drivers of the chosen operator are listed. {current ? 'The current assignment is kept in the history as replaced.' : ''} Nothing is sent to the carrier.</p>
              <div className="row-actions"><button className="primary" disabled={busy || (draft.mode === 'EXTERNAL_CARRIER' && !draft.carrier_party_id)}>Save assignment</button><button type="button" onClick={() => setDraft(null)}>Cancel</button></div>
            </form>}
          </div>
        </div>
        {report && <>
          <h3>Fit check <small className="muted">as of {when(report.as_of)}</small></h3>
          {report.checks.length === 0 ? <p className="field-help">Assign a truck to see the fit.</p> : <ul className="check-list">{report.checks.map((c, index) => <li key={`${c.code}-${index}`} className={`check-${c.result.toLowerCase()}`}>
            <span className={`status-badge tone-${RESULT[c.result][0]}`}>{RESULT[c.result][1]}</span><strong>{c.label}</strong><span>{c.message}</span>{c.blocks_approval && <span className="chip chip-warn">Blocks acceptance</span>}</li>)}</ul>}
          <p className="field-help">Truck fit uses usable cargo space, door opening and payload. Transit time, route areas and hours of service stay unknown without a road route and real ELD data.</p>
        </>}
        {assignments.length > 1 && <details><summary>Assignment history ({assignments.length})</summary><table className="history-table"><thead><tr><th>Rev.</th><th>Carried by</th><th>Truck</th><th>Driver</th><th>State</th></tr></thead>
          <tbody>{assignments.map(a => <tr key={a.id}><td>{a.revision}</td><td>{a.mode === 'COMPANY_FLEET' ? 'Company fleet' : a.carrier}</td><td>{a.vehicle ?? '—'}</td><td>{a.driver ?? '—'}{a.second_driver ? ` + ${a.second_driver}` : ''}</td><td>{words(a.state)}</td></tr>)}</tbody></table></details>}
      </>}
    </div>
  </section>;
}
