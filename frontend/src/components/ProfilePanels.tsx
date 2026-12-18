import { useEffect, useState, type FormEvent } from 'react';
import { actionHeaders, ApprovalRequested, errorMessage, request, type Identity } from '../api/client';
import { useUnsavedChanges } from '../app/unsaved';
import { isAdmin } from '../app/permissions';
import { words, type PartyProfile, type SiteProfile } from './directoryModel';

const REQ = [['UNKNOWN', 'Unknown'], ['REQUIRED', 'Required'], ['NOT_REQUIRED', 'Not required']] as const;
const TRI = [['UNKNOWN', 'Unknown'], ['YES', 'Yes'], ['NO', 'No']] as const;
const CAPS = [['SHIPPER', 'Shipper'], ['RECEIVER', 'Receiver'], ['WAREHOUSE', 'Warehouse (storage)'], ['CROSS_DOCK', 'Cross-dock']] as const;

function Choice({ label, value, options, onChange, disabled }: { label: string; value: string; options: readonly (readonly [string, string])[]; onChange: (v: string) => void; disabled: boolean }) {
  return <label>{label}<select value={value} disabled={disabled} onChange={event => onChange(event.target.value)}>{options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>;
}

/** Site roles, rules and warehouse ownership / fees. Registering a warehouse creates no stock. */
export function SiteProfilePanel({ locationId, identity, writable, onSaved }: { locationId: string; identity: Identity; writable: boolean; onSaved?: () => void }) {
  const [profile, setProfile] = useState<SiteProfile | null>(null);
  const [form, setForm] = useState<SiteProfile | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [edited, setEdited] = useState(false);
  useUnsavedChanges('the site profile', edited);
  useEffect(() => {
    const controller = new AbortController();
    request<SiteProfile>(`/locations/${locationId}/site-profile`, { signal: controller.signal })
      .then(p => { setProfile(p); setForm({ ...p, capabilities: p.capabilities ?? ['SHIPPER'] }); })
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [locationId]);
  if (!form) return <section className="panel detail-section">{error ? <p role="alert" className="error-banner">{error}</p> : <p className="pad" role="status">Loading site profile…</p>}</section>;
  const set = (patch: Partial<SiteProfile>) => { setForm({ ...form, ...patch }); setNotice(''); setEdited(true); };
  const caps = form.capabilities ?? [];
  const storage = caps.includes('WAREHOUSE') || caps.includes('CROSS_DOCK');
  async function save(event: FormEvent) {
    event.preventDefault(); if (!form) return;
    setBusy(true); setError('');
    const body = {
      capabilities: caps, shipping_hours: form.shipping_hours || null, receiving_hours: form.receiving_hours || null,
      appointment_instructions: form.appointment_instructions || null, access_instructions: form.access_instructions || null,
      long_loading: form.long_loading ?? 'UNKNOWN', long_unloading: form.long_unloading ?? 'UNKNOWN',
      typical_load_minutes: form.typical_load_minutes ?? null, typical_unload_minutes: form.typical_unload_minutes ?? null,
      dock_high_only: form.dock_high_only ?? 'UNKNOWN', liftgate_required: form.liftgate_required ?? 'UNKNOWN', strict_appointment: form.strict_appointment ?? 'UNKNOWN',
      poc_only: form.poc_only ?? 'UNKNOWN', airport: form.airport ?? 'UNKNOWN', escort_required: form.escort_required ?? 'UNKNOWN',
      ...(storage ? { ownership: form.ownership ?? 'UNKNOWN', fee_mode: form.fee_mode ?? 'UNKNOWN', fee_rate: form.fee_rate || null, fee_unit: form.fee_unit || null,
        cost_assessment: form.cost_assessment ?? 'UNKNOWN', handling_speed: form.handling_speed ?? 'UNKNOWN' } : {}),
      ...(profile?.version ? { version: profile.version } : {}),
    };
    try {
      const saved = await request<SiteProfile>(`/locations/${locationId}/site-profile`, { method: 'PUT', headers: actionHeaders(identity), body: JSON.stringify(body) });
      setProfile(saved); setForm(saved); setNotice('Saved.'); setEdited(false); onSaved?.();
    } catch (problem) {
      // A change sent for approval is not applied: the form shows the saved values again.
      if (problem instanceof ApprovalRequested && profile) { setForm(profile); setEdited(false); }
      setError(errorMessage(problem));
    }
    finally { setBusy(false); }
  }
  const minutes = (value: string) => value === '' ? null : Number(value);
  return <section className="panel detail-section" aria-label="Site profile">
    <div className="panel-heading"><div><h3>Site roles and rules</h3><p className="field-help">One site keeps one identity whatever it does. Rules here are copied into planning checks; they never erase a shipment's own stop instructions.</p></div></div>
    <form className="record-form" onSubmit={save}><fieldset className="plain-fieldset" disabled={!writable}>
      {error && <p role="alert" className="error-banner">{error}</p>}
      {notice && <p role="status" className="success-banner">{notice}</p>}
      {!profile?.exists && <p className="notice">No site profile yet: choose what this facility does and save.</p>}
      <fieldset><legend>This site is a</legend><div className="row-actions">{CAPS.map(([value, label]) => <label key={value} className="check-label"><input type="checkbox" checked={caps.includes(value)}
        onChange={event => set({ capabilities: event.target.checked ? [...caps, value] : caps.filter(c => c !== value) })} />{label}</label>)}</div></fieldset>
      <div className="form-grid">
        <Choice label="Dock high only" value={form.dock_high_only ?? 'UNKNOWN'} options={REQ} disabled={!writable} onChange={v => set({ dock_high_only: v })} />
        <Choice label="Liftgate always required" value={form.liftgate_required ?? 'UNKNOWN'} options={REQ} disabled={!writable} onChange={v => set({ liftgate_required: v })} />
        <Choice label="Strict appointment" value={form.strict_appointment ?? 'UNKNOWN'} options={REQ} disabled={!writable} onChange={v => set({ strict_appointment: v })} />
        <Choice label="Point of contact only (POC)" value={form.poc_only ?? 'UNKNOWN'} options={REQ} disabled={!writable} onChange={v => set({ poc_only: v })} />
        <Choice label="Escort required" value={form.escort_required ?? 'UNKNOWN'} options={REQ} disabled={!writable} onChange={v => set({ escort_required: v })} />
        <Choice label="Airport site" value={form.airport ?? 'UNKNOWN'} options={TRI} disabled={!writable} onChange={v => set({ airport: v })} />
        <Choice label="Long loading" value={form.long_loading ?? 'UNKNOWN'} options={TRI} disabled={!writable} onChange={v => set({ long_loading: v })} />
        <label>Typical loading (min)<input type="number" min={0} value={form.typical_load_minutes ?? ''} placeholder="Unknown" onChange={event => set({ typical_load_minutes: minutes(event.target.value) })} /></label>
        <Choice label="Long unloading" value={form.long_unloading ?? 'UNKNOWN'} options={TRI} disabled={!writable} onChange={v => set({ long_unloading: v })} />
        <label>Typical unloading (min)<input type="number" min={0} value={form.typical_unload_minutes ?? ''} placeholder="Unknown" onChange={event => set({ typical_unload_minutes: minutes(event.target.value) })} /></label>
        <label>Shipping hours<input maxLength={200} value={form.shipping_hours ?? ''} placeholder="Unknown (not 24/7)" onChange={event => set({ shipping_hours: event.target.value })} /></label>
        <label>Receiving hours<input maxLength={200} value={form.receiving_hours ?? ''} placeholder="Unknown (not 24/7)" onChange={event => set({ receiving_hours: event.target.value })} /></label>
        <label className="wide">Appointment instructions<input maxLength={2000} value={form.appointment_instructions ?? ''} onChange={event => set({ appointment_instructions: event.target.value })} /></label>
        <label className="wide">Gate / access instructions<input maxLength={2000} value={form.access_instructions ?? ''} onChange={event => set({ access_instructions: event.target.value })} /></label>
      </div>
      {storage && <fieldset><legend>Warehouse / cross-dock</legend><div className="form-grid">
        <Choice label="Ownership" value={form.ownership ?? 'UNKNOWN'} options={[['UNKNOWN', 'Unknown'], ['COMPANY', 'Ours (company)'], ['EXTERNAL', 'External']]} disabled={!writable} onChange={v => set({ ownership: v })} />
        <Choice label="Fees" value={form.fee_mode ?? 'UNKNOWN'} options={[['UNKNOWN', 'Unknown'], ['FREE', 'Free'], ['PAID', 'Paid'], ['MIXED', 'Mixed']]} disabled={!writable} onChange={v => set({ fee_mode: v })} />
        {(form.fee_mode === 'PAID' || form.fee_mode === 'MIXED') && <><label>Rate (optional)<input type="number" min={0} step="0.01" value={form.fee_rate ?? ''} placeholder="Unknown" onChange={event => set({ fee_rate: event.target.value })} /></label>
          <label>Per (unit)<input maxLength={40} value={form.fee_unit ?? ''} placeholder="e.g. pallet / day" onChange={event => set({ fee_unit: event.target.value })} /></label></>}
        <Choice label="Cost (relative)" value={form.cost_assessment ?? 'UNKNOWN'} options={[['UNKNOWN', 'Unknown'], ['LOW', 'Cheap'], ['HIGH', 'Expensive']]} disabled={!writable} onChange={v => set({ cost_assessment: v })} />
        <Choice label="Handling speed" value={form.handling_speed ?? 'UNKNOWN'} options={[['UNKNOWN', 'Unknown'], ['FAST', 'Fast'], ['SLOW', 'Slow']]} disabled={!writable} onChange={v => set({ handling_speed: v })} />
      </div><p className="field-help">Ours is not automatically free, and external is not automatically paid. A rate creates no finance entry. Loss / damage concerns are review tags below.</p></fieldset>}
      {writable && <div className="form-actions"><span /><button className="primary" disabled={busy || caps.length === 0}>{busy ? 'Saving…' : 'Save site profile'}</button></div>}
    </fieldset></form>
  </section>;
}

const CHANNELS = ['EMAIL', 'PHONE', 'TELEGRAM', 'WHATSAPP', 'OTHER'];

/** Broker / carrier approval, communication channels and service notes. */
export function PartyProfilePanel({ partyId, identity, writable, carrier }: { partyId: string; identity: Identity; writable: boolean; carrier: boolean }) {
  const [profile, setProfile] = useState<PartyProfile | null>(null);
  const [form, setForm] = useState<PartyProfile | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [edited, setEdited] = useState(false);
  useUnsavedChanges('the company profile', edited);
  const admin = isAdmin(identity);
  useEffect(() => {
    const controller = new AbortController();
    request<PartyProfile>(`/parties/${partyId}/profile`, { signal: controller.signal }).then(p => { setProfile(p); setForm(p); })
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [partyId]);
  if (!form) return <section className="panel detail-section">{error ? <p role="alert" className="error-banner">{error}</p> : <p className="pad" role="status">Loading profile…</p>}</section>;
  const set = (patch: Partial<PartyProfile>) => { setForm({ ...form, ...patch }); setNotice(''); setEdited(true); };
  const channels = form.allowed_channels ?? [];
  async function save(event: FormEvent) {
    event.preventDefault(); if (!form) return;
    setBusy(true); setError('');
    try {
      const saved = await request<PartyProfile>(`/parties/${partyId}/profile`, { method: 'PUT', headers: actionHeaders(identity), body: JSON.stringify({
        approval_status: form.approval_status, do_not_use: form.do_not_use, do_not_use_reason: form.do_not_use ? form.do_not_use_reason : null,
        allowed_channels: channels.length ? channels : null, channel_policy: channels.length ? form.channel_policy : 'ANY',
        service_areas: form.service_areas || null, service_notes: form.service_notes || null, account_reference: form.account_reference || null,
        ...(profile?.version ? { version: profile.version } : {}),
      }) });
      setProfile(saved); setForm(saved); setNotice('Saved.'); setEdited(false);
    } catch (problem) {
      // A change sent for approval is not applied: the form shows the saved values again.
      if (problem instanceof ApprovalRequested && profile) { setForm(profile); setEdited(false); }
      setError(errorMessage(problem));
    }
    finally { setBusy(false); }
  }
  return <section className="panel detail-section" aria-label="Working profile">
    <div className="panel-heading"><div><h3>Working profile</h3><p className="field-help">{carrier ? 'Approval and how to reach the carrier.' : 'Approval and how this broker wants to communicate.'} Tags are internal, dated assessments — not statements about a real company.</p></div>
      <div className="row-actions">{form.do_not_use && <span className="status-badge tone-bad">Do not use</span>}<span className={`status-badge tone-${form.approval_status === 'APPROVED' ? 'good' : form.approval_status === 'NOT_APPROVED' ? 'bad' : 'muted'}`}>{words(form.approval_status)}</span>{profile?.channel_label && <span className="chip">{profile.channel_label}</span>}</div></div>
    <form className="record-form" onSubmit={save}><fieldset className="plain-fieldset" disabled={!writable}>
      {error && <p role="alert" className="error-banner">{error}</p>}
      {notice && <p role="status" className="success-banner">{notice}</p>}
      <div className="form-grid">
        <label>Approval{!admin && ' (administrator decides)'}<select value={form.approval_status} disabled={!admin} onChange={event => set({ approval_status: event.target.value })}>
          {['UNKNOWN', 'PENDING', 'APPROVED', 'NOT_APPROVED'].map(v => <option key={v} value={v}>{words(v)}</option>)}</select></label>
        <label>Channel rule<select value={channels.length ? form.channel_policy : 'ANY'} onChange={event => set({ channel_policy: event.target.value })}><option value="ANY">Any channel</option><option value="PREFERRED">Prefers the channels below</option><option value="ONLY">Only the channels below</option></select></label>
      </div>
      <fieldset><legend>Channels</legend><div className="row-actions">{CHANNELS.map(c => <label key={c} className="check-label"><input type="checkbox" checked={channels.includes(c)}
        onChange={event => set({ allowed_channels: event.target.checked ? [...channels, c] : channels.filter(x => x !== c) })} />{c === 'PHONE' ? 'Calls' : words(c)}</label>)}</div>
        <p className="field-help">One channel set, so “Email only” and “Calls only” can never both be on. Nothing is sent automatically.</p></fieldset>
      {admin ? <div className="form-grid">
        <label className="check-label"><input type="checkbox" checked={form.do_not_use} onChange={event => set({ do_not_use: event.target.checked })} />Do not use (blocks new approvals)</label>
        {form.do_not_use && <label className="wide">Reason (required)<input required maxLength={2000} value={form.do_not_use_reason ?? ''} onChange={event => set({ do_not_use_reason: event.target.value })} /></label>}
      </div> : form.do_not_use && <p className="notice warning-notice">Marked Do not use{form.do_not_use_reason ? `: ${form.do_not_use_reason}` : ''}. Only an administrator can change it.</p>}
      <div className="form-grid">
        <label>Account / reference (internal)<input maxLength={100} value={form.account_reference ?? ''} onChange={event => set({ account_reference: event.target.value })} /></label>
        {carrier && <label className="wide">Service areas<input maxLength={2000} value={form.service_areas ?? ''} placeholder="e.g. IL, IN, WI lanes" onChange={event => set({ service_areas: event.target.value })} /></label>}
        <label className="wide">Service notes<textarea rows={2} maxLength={4000} value={form.service_notes ?? ''} onChange={event => set({ service_notes: event.target.value })} /></label>
      </div>
      {writable && <div className="form-actions"><span /><button className="primary" disabled={busy}>{busy ? 'Saving…' : 'Save profile'}</button></div>}
    </fieldset></form>
  </section>;
}
