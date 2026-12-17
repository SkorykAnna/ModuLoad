import { useEffect, useState, type FormEvent } from 'react';
import { actionHeaders, errorMessage, request, type Identity } from '../api/client';
import { STATUS_TONE, STATUS_VALUES, localInput, toIso, when, words, type Crew, type DriverState, type StatusValue, type VehicleState } from './directoryModel';
import { useDisplayZone, zoneAbbr } from '../app/timeZone';

type Option = { id: string; name: string; crew?: string; vehicle?: string | null; availability?: string; category?: string };

export function StatusBadge({ value, label }: { value: string; label?: string }) {
  return <span className={`status-badge tone-${STATUS_TONE[value] ?? 'muted'}`}>{label ? `${label}: ` : ''}{words(value)}</span>;
}

function StatusLine({ label, status }: { label: string; status: StatusValue }) {
  return <div className="status-line"><span className="field-label">{label}</span><StatusBadge value={status.value} />
    <small>{status.effective_at ? `since ${when(status.effective_at)}${status.source === 'DEMO_SYNTHETIC' ? ' · demo' : ''}` : 'never recorded'}
      {status.available_from ? ` · available from ${when(status.available_from)}` : ''}{status.reason ? ` · ${status.reason}` : ''}</small></div>;
}

function CrewCard({ crew, writable, busy, onAction, showVehicle }: { crew: Crew; writable: boolean; busy: boolean; showVehicle?: boolean;
  onAction: (crew: Crew, action: 'end' | 'activate' | 'cancel' | 'reassign') => void }) {
  return <div className={`crew-card state-${crew.state.toLowerCase()}`}>
    <div className="crew-head"><strong>{crew.kind === 'TRUE_TEAM' ? 'True team' : 'Solo'}</strong>{showVehicle && crew.vehicle && <span> · {crew.vehicle}</span>}<span className="chip">{words(crew.state)}</span>{crew.source === 'DEMO_SYNTHETIC' && <span className="chip">Demo</span>}</div>
    <ul className="crew-members">{crew.members.map(m => <li key={m.driver_id}>{m.name} <small>{m.slot === 'PRIMARY' ? 'primary slot' : 'secondary slot'}</small></li>)}</ul>
    {crew.blockers.length > 0 && <p className="field-help warn-text">{crew.blockers.join(' ')}</p>}
    <small>{crew.actual_start ? `From ${when(crew.actual_start)}` : crew.planned_start ? `Planned from ${when(crew.planned_start)}` : 'Draft'}
      {crew.actual_end ? ` to ${when(crew.actual_end)}` : crew.planned_end ? ` · planned end ${when(crew.planned_end)}` : ''}{crew.end_reason ? ` · ${crew.end_reason}` : ''}</small>
    {writable && <div className="row-actions">
      {crew.state === 'ACTIVE' && <><button type="button" disabled={busy} onClick={() => onAction(crew, 'reassign')}>Change crew…</button><button type="button" disabled={busy} onClick={() => onAction(crew, 'end')}>End assignment</button></>}
      {(crew.state === 'PLANNED' || crew.state === 'DRAFT') && <><button type="button" className="primary" disabled={busy || crew.blockers.length > 0} onClick={() => onAction(crew, 'activate')}>Activate…</button><button type="button" disabled={busy} onClick={() => onAction(crew, 'cancel')}>Cancel</button></>}
    </div>}
  </div>;
}

/** Statuses, crew and coupling of one truck or driver. Nothing here creates shipment events. */
export function ResourceStatePanel({ kind, id, ownership, carrierId, category, identity, writable, asOf }: {
  kind: 'vehicle' | 'driver'; id: string; ownership: string; carrierId: string | null; category?: string;
  identity: Identity; writable: boolean; asOf: string | null;
}) {
  const [state, setState] = useState<VehicleState | DriverState | null>(null);
  const clock = useDisplayZone();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [statusForm, setStatusForm] = useState<{ axis: string; value: string; effective: string; available: string; reason: string } | null>(null);
  const [crewForm, setCrewForm] = useState<{ mode: 'new' | 'reassign'; crew?: Crew; kind: 'SOLO' | 'TRUE_TEAM'; primary: string; secondary: string; vehicle: string;
    when: 'NOW' | 'PLANNED'; start: string; end: string; reason: string } | null>(null);
  const [actionForm, setActionForm] = useState<{ crew: Crew; action: 'end' | 'activate' | 'cancel'; at: string; reason: string } | null>(null);
  const [options, setOptions] = useState<Option[]>([]);
  const [reload, setReload] = useState(0);
  const query = asOf ? `?as_of=${encodeURIComponent(asOf)}` : '';

  useEffect(() => {
    const controller = new AbortController();
    request<VehicleState | DriverState>(`/resources/${kind}s/${id}/state${query}`, { signal: controller.signal }).then(next => { setState(next); setError(''); })
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [kind, id, query, reload]);

  useEffect(() => {
    if (!crewForm && kind !== 'vehicle') return;
    const params = new URLSearchParams({ ownership, limit: '100', ...(carrierId ? { carrier_id: carrierId } : {}), ...(asOf ? { as_of: asOf } : {}) });
    const path = kind === 'vehicle' || crewForm?.mode === 'reassign' ? `/directory/drivers?${params}` : `/directory/trucks?${params}`;
    request<{ items: Option[] }>(path).then(page => setOptions(page.items)).catch(() => setOptions([]));
  }, [crewForm, kind, ownership, carrierId, asOf]);

  async function call(path: string, body: unknown, key = false) {
    setBusy(true); setError('');
    try {
      await request(path, { method: 'POST', headers: actionHeaders(identity, key ? crypto.randomUUID() : undefined), body: JSON.stringify(body) });
      setStatusForm(null); setCrewForm(null); setActionForm(null); setReload(n => n + 1);
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }

  function submitStatus(event: FormEvent) {
    event.preventDefault(); if (!statusForm) return;
    call('/resources/status-events', { target: `${kind}:${id}`, axis: statusForm.axis, value: statusForm.value, effective_at: toIso(statusForm.effective) ?? new Date().toISOString(),
      available_from: toIso(statusForm.available), reason: statusForm.reason || null }, true);
  }
  function submitCrew(event: FormEvent) {
    event.preventDefault(); if (!crewForm) return;
    const members = [{ driver_id: kind === 'driver' && crewForm.mode === 'new' ? id : crewForm.primary, slot: 'PRIMARY' },
      ...(crewForm.kind === 'TRUE_TEAM' && crewForm.secondary ? [{ driver_id: crewForm.secondary, slot: 'SECONDARY' }] : [])].filter(m => m.driver_id);
    if (crewForm.mode === 'reassign' && crewForm.crew) {
      call(`/resources/crew-assignments/${crewForm.crew.id}/reassign`, { kind: crewForm.kind, members, reason: crewForm.reason, version: crewForm.crew.version, effective_at: toIso(crewForm.start) }, true);
      return;
    }
    call('/resources/crew-assignments', {
      vehicle_id: kind === 'vehicle' ? id : crewForm.vehicle, kind: crewForm.kind, members, reason: crewForm.reason || null,
      state: crewForm.when === 'NOW' ? 'ACTIVE' : 'PLANNED', effective_at: crewForm.when === 'NOW' ? toIso(crewForm.start) : null,
      planned_start: crewForm.when === 'PLANNED' ? toIso(crewForm.start) : null, planned_end: toIso(crewForm.end),
    }, true);
  }
  function onAction(crew: Crew, action: 'end' | 'activate' | 'cancel' | 'reassign') {
    if (action === 'reassign') {
      setCrewForm({ mode: 'reassign', crew, kind: crew.kind, primary: crew.members.find(m => m.slot === 'PRIMARY')?.driver_id ?? '', secondary: crew.members.find(m => m.slot === 'SECONDARY')?.driver_id ?? '', vehicle: crew.vehicle_id, when: 'NOW', start: localInput(new Date().toISOString()), end: '', reason: '' });
    } else setActionForm({ crew, action, at: localInput(new Date().toISOString()), reason: '' });
  }
  function submitAction(event: FormEvent) {
    event.preventDefault(); if (!actionForm) return;
    const { crew, action } = actionForm;
    call(`/resources/crew-assignments/${crew.id}/${action}`, { version: crew.version, effective_at: toIso(actionForm.at), ...(action !== 'activate' ? { reason: actionForm.reason || null } : {}) });
  }

  if (error && !state) return <section className="panel detail-section"><p role="alert" className="error-banner">{error}</p></section>;
  if (!state) return <section className="panel detail-section"><p role="status" className="pad">Loading status…</p></section>;
  const vehicle = kind === 'vehicle' ? state as VehicleState : null;
  const driver = kind === 'driver' ? state as DriverState : null;
  const axes = kind === 'vehicle' ? ['SERVICE', 'MOVEMENT'] : ['DUTY', 'AVAILABILITY'];
  const current = vehicle ? vehicle.crew : driver?.current ?? null;
  const trailer = category === 'TRAILER';

  return <section className="panel detail-section" aria-label="Status and assignments">
    <div className="panel-heading"><div><h3>Status and {trailer ? 'coupling' : 'assignment'}</h3>
      <p className="field-help">{asOf ? `Demo as of ${when(state.as_of)}` : `As of ${when(state.as_of)}`}. Statuses are independent: “active” does not mean “free”. Manual or demo statuses never mark a pickup or delivery.</p></div>
      {writable && <button disabled={busy} onClick={() => setStatusForm({ axis: axes[0], value: STATUS_VALUES[axes[0]][0], effective: localInput(new Date().toISOString()), available: '', reason: '' })}>Update status</button>}</div>
    <div className="record-form">
      {error && <p role="alert" className="error-banner">{error}</p>}
      {vehicle?.warnings.map(w => <p key={w} className="notice warning-notice">{w}</p>)}
      <div className="status-grid">
        {vehicle && <><StatusLine label="Service" status={vehicle.service} /><StatusLine label="Movement" status={vehicle.movement} /></>}
        {driver && <><StatusLine label="Duty" status={driver.duty} /><StatusLine label="Availability" status={driver.availability} /></>}
      </div>
      {statusForm && <form className="inline-form" onSubmit={submitStatus}><div className="form-grid">
        <label>Status<select value={statusForm.axis} onChange={event => setStatusForm({ ...statusForm, axis: event.target.value, value: STATUS_VALUES[event.target.value][0] })}>{axes.map(a => <option key={a} value={a}>{words(a)}</option>)}</select></label>
        <label>Value<select value={statusForm.value} onChange={event => setStatusForm({ ...statusForm, value: event.target.value })}>{STATUS_VALUES[statusForm.axis].map(v => <option key={v} value={v}>{words(v)}</option>)}</select></label>
        <label>Effective ({zoneAbbr(clock)})<input type="datetime-local" required value={statusForm.effective} onChange={event => setStatusForm({ ...statusForm, effective: event.target.value })} /></label>
        <label>Available from, {zoneAbbr(clock)} (optional)<input type="datetime-local" value={statusForm.available} onChange={event => setStatusForm({ ...statusForm, available: event.target.value })} /></label>
        <label className="wide">Reason<input maxLength={1000} value={statusForm.reason} placeholder="e.g. Brake repair at the shop" onChange={event => setStatusForm({ ...statusForm, reason: event.target.value })} /></label>
      </div><div className="row-actions"><button className="primary" disabled={busy}>Record status</button><button type="button" onClick={() => setStatusForm(null)}>Cancel</button></div>
        <p className="field-help">Source: manual. Resting does not prove an HOS reset; no legal clocks are computed.</p></form>}

      {vehicle?.coupling && <p className="notice">{vehicle.cargo_space_from === 'TRAILER' ? `Pulling ${vehicle.coupling.trailer}: cargo space comes from that trailer.` : `Coupled to ${vehicle.coupling.tractor}.`}</p>}
      {vehicle && category === 'TRACTOR' && !vehicle.coupling && <p className="field-help">No trailer coupled: a tractor has no cargo space of its own.</p>}

      {!trailer && <>
        <h4>Current {kind === 'vehicle' ? 'crew' : 'truck'}</h4>
        {current ? <CrewCard crew={current} writable={writable} busy={busy} onAction={onAction} showVehicle={kind === 'driver'} />
          : <p className="field-help">Unassigned{kind === 'driver' ? ' — a driver without a truck is a normal record.' : ' — no driver on this truck now.'}</p>}
        {writable && !crewForm && <button type="button" disabled={busy} onClick={() => setCrewForm({ mode: 'new', kind: 'SOLO', primary: '', secondary: '', vehicle: '', when: 'NOW', start: localInput(new Date().toISOString()), end: '', reason: '' })}>{kind === 'vehicle' ? 'Assign crew…' : 'Assign to a truck…'}</button>}
        {state.future.length > 0 && <><h4>Planned</h4>{state.future.map(c => <CrewCard key={c.id} crew={c} writable={writable} busy={busy} onAction={onAction} showVehicle={kind === 'driver'} />)}</>}
      </>}

      {crewForm && <form className="inline-form crew-form" onSubmit={submitCrew}>
        <h4>{crewForm.mode === 'reassign' ? 'Change crew (ends the current one, starts the new one)' : 'New assignment'}</h4>
        <div className="form-grid">
          {kind === 'driver' && crewForm.mode === 'new' && <label>Truck<select required value={crewForm.vehicle} onChange={event => setCrewForm({ ...crewForm, vehicle: event.target.value })}><option value="">Choose…</option>
            {options.filter(o => o.category !== 'TRAILER').map(o => <option key={o.id} value={o.id}>{o.name}{o.crew && o.crew !== 'UNASSIGNED' ? ` · ${words(o.crew)} now` : ''}</option>)}</select></label>}
          <label>Crew<select value={crewForm.kind} onChange={event => setCrewForm({ ...crewForm, kind: event.target.value as 'SOLO' })}><option value="SOLO">Solo (one driver)</option><option value="TRUE_TEAM">True team (two drivers)</option></select></label>
          {(kind === 'vehicle' || crewForm.mode === 'reassign') && <label>Primary driver<select required value={crewForm.primary} onChange={event => setCrewForm({ ...crewForm, primary: event.target.value })}><option value="">Choose…</option>
            {options.map(o => <option key={o.id} value={o.id}>{o.name} · {words(o.availability ?? 'UNKNOWN')}{o.vehicle ? ` · on ${o.vehicle}` : ''}</option>)}</select></label>}
          {crewForm.kind === 'TRUE_TEAM' && <label>Second driver<select required value={crewForm.secondary} onChange={event => setCrewForm({ ...crewForm, secondary: event.target.value })}><option value="">Choose…</option>
            {(kind === 'driver' && crewForm.mode === 'new' ? options : options).filter(o => o.id !== crewForm.primary && o.id !== (kind === 'driver' ? id : '')).map(o => <option key={o.id} value={o.id}>{o.name}{o.vehicle ? ` · on ${o.vehicle}` : ''}</option>)}</select></label>}
          {crewForm.mode === 'new' && <label>Starts<select value={crewForm.when} onChange={event => setCrewForm({ ...crewForm, when: event.target.value as 'NOW' })}><option value="NOW">Now (activate)</option><option value="PLANNED">Later (planned)</option></select></label>}
          <label>{crewForm.when === 'NOW' ? 'Effective' : 'Planned start'}<input type="datetime-local" required value={crewForm.start} onChange={event => setCrewForm({ ...crewForm, start: event.target.value })} /></label>
          {crewForm.mode === 'new' && <label>Planned end, {zoneAbbr(clock)} (optional)<input type="datetime-local" value={crewForm.end} onChange={event => setCrewForm({ ...crewForm, end: event.target.value })} /></label>}
          <label className="wide">Reason{crewForm.mode === 'reassign' ? ' (required)' : ''}<input required={crewForm.mode === 'reassign'} maxLength={1000} value={crewForm.reason} placeholder="e.g. Home time, breakdown recovery" onChange={event => setCrewForm({ ...crewForm, reason: event.target.value })} /></label>
        </div>
        <p className="field-help">One driver cannot be on two trucks at the same time, and a truck has one crew at a time; the database refuses overlaps. A crew is not a load assignment.</p>
        <div className="row-actions"><button className="primary" disabled={busy}>{crewForm.mode === 'reassign' ? 'Change crew' : 'Save assignment'}</button><button type="button" onClick={() => setCrewForm(null)}>Cancel</button></div>
      </form>}
      {actionForm && <form className="inline-form" onSubmit={submitAction}><div className="form-grid">
        <label>{actionForm.action === 'activate' ? 'Activate at' : actionForm.action === 'end' ? 'Ends at' : 'Cancel'}<input type="datetime-local" required={actionForm.action !== 'cancel'} disabled={actionForm.action === 'cancel'} value={actionForm.at} onChange={event => setActionForm({ ...actionForm, at: event.target.value })} /></label>
        {actionForm.action !== 'activate' && <label className="wide">Reason<input maxLength={1000} value={actionForm.reason} onChange={event => setActionForm({ ...actionForm, reason: event.target.value })} /></label>}
      </div><div className="row-actions"><button className="primary" disabled={busy}>Confirm {actionForm.action}</button><button type="button" onClick={() => setActionForm(null)}>Back</button></div></form>}

      {state.history.length > 0 && <details className="history-block"><summary>Assignment history ({state.history.length})</summary>
        <table className="history-table"><thead><tr><th>Crew</th><th>{kind === 'driver' ? 'Truck' : 'Drivers'}</th><th>State</th><th>From</th><th>To</th><th>Reason</th></tr></thead>
          <tbody>{state.history.map(c => <tr key={c.id}><td>{c.kind === 'TRUE_TEAM' ? 'Team' : 'Solo'}</td><td>{kind === 'driver' ? c.vehicle : c.members.map(m => m.name).join(', ')}</td><td>{words(c.state)}</td>
            <td>{when(c.actual_start ?? c.planned_start)}</td><td>{when(c.actual_end ?? c.planned_end)}</td><td>{c.end_reason ?? c.reason ?? ''}</td></tr>)}</tbody></table></details>}
      {state.status_history.length > 0 && <details className="history-block"><summary>Status history ({state.status_history.length})</summary>
        <table className="history-table"><thead><tr><th>Status</th><th>Value</th><th>Effective</th><th>Source</th><th>Reason</th></tr></thead>
          <tbody>{state.status_history.map(e => <tr key={e.id}><td>{words(e.axis)}</td><td>{words(e.value)}</td><td>{when(e.effective_at)}</td><td>{e.source === 'DEMO_SYNTHETIC' ? 'Demo' : 'Manual'}</td><td>{e.reason ?? ''}</td></tr>)}</tbody></table></details>}
    </div>
  </section>;
}
