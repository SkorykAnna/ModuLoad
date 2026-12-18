import { useEffect, useState, type FormEvent } from 'react';
import { useUnsavedChanges } from '../app/unsaved';
import { actionHeaders, ApprovalRequested, errorMessage, request, type Identity } from '../api/client';
import { words, type Contact, type ContactList, type ContactMethod } from './directoryModel';

const PURPOSES = ['GENERAL', 'DISPATCH', 'AFTER_HOURS', 'SHIPPING', 'RECEIVING', 'APPOINTMENTS', 'SECURITY', 'ACCOUNTING', 'SELF'];
const KINDS = ['PHONE', 'EMAIL', 'TELEGRAM', 'WHATSAPP', 'OTHER'];
type Draft = { contact_id?: string; version?: number; display_name: string; title: string; preferred_channel: string; notes: string;
  purpose: string; primary_for_purpose: boolean; is_designated_poc: boolean; methods: ContactMethod[] };
const blankMethod = (label = 'PRIMARY'): ContactMethod => ({ kind: 'PHONE', value: '', extension: null, label, priority: 100, hours: null, timezone: null, notes: null, active: true });

/**
 * Contacts of one broker / carrier / site / driver. Copy is a local action; nothing here
 * calls, texts or emails anyone. Read-only users see names only (values are not sent).
 */
export function ContactsPanel({ owner, identity, writable, defaultPurpose = 'GENERAL', title = 'Contacts' }: {
  owner: string; identity: Identity; writable: boolean; defaultPurpose?: string; title?: string;
}) {
  const [data, setData] = useState<ContactList | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState('');
  const [opened, setOpened] = useState('');
  useUnsavedChanges('the contact form', draft !== null && JSON.stringify(draft) !== opened);

  useEffect(() => {
    const controller = new AbortController();
    request<ContactList>(`/contacts?owner=${encodeURIComponent(owner)}`, { signal: controller.signal }).then(setData)
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [owner]);

  function edit(contact?: Contact) {
    setError('');
    const next: Draft = contact ? {
      contact_id: contact.contact_id, version: contact.version, display_name: contact.display_name, title: contact.title ?? '',
      preferred_channel: contact.preferred_channel ?? '', notes: contact.notes ?? '', purpose: contact.purpose,
      primary_for_purpose: contact.primary_for_purpose, is_designated_poc: contact.is_designated_poc,
      methods: (contact.methods ?? []).filter(m => m.active).map(m => ({ ...m })),
    } : { display_name: '', title: '', preferred_channel: '', notes: '', purpose: defaultPurpose, primary_for_purpose: true, is_designated_poc: false, methods: [blankMethod()] };
    setDraft(next); setOpened(JSON.stringify(next));
  }
  const setMethod = (index: number, patch: Partial<ContactMethod>) => draft && setDraft({ ...draft, methods: draft.methods.map((m, i) => i === index ? { ...m, ...patch } : m) });

  async function save(event: FormEvent) {
    event.preventDefault(); if (!draft) return;
    setBusy(true); setError('');
    const methods = draft.methods.filter(m => m.value.trim()).map(m => ({
      ...(m.id ? { id: m.id } : {}), kind: m.kind, value: m.value.trim(), extension: m.kind === 'PHONE' ? m.extension || null : null,
      label: m.label, priority: m.priority, hours: m.hours || null, timezone: m.timezone || null, notes: m.notes || null, active: true,
    }));
    const person = { display_name: draft.display_name.trim(), title: draft.title || null, preferred_channel: draft.preferred_channel || null, notes: draft.notes || null, methods };
    try {
      let result: ContactList;
      if (draft.contact_id) {
        result = await request<ContactList>(`/contacts/${draft.contact_id}?owner=${encodeURIComponent(owner)}`, { method: 'PATCH', headers: actionHeaders(identity), body: JSON.stringify({ ...person, version: draft.version }) });
        const link = result.items.find(item => item.contact_id === draft.contact_id);
        if (link && (link.purpose !== draft.purpose || link.primary_for_purpose !== draft.primary_for_purpose || link.is_designated_poc !== draft.is_designated_poc)) {
          result = { ...await request<ContactList>(`/contact-links/${link.link_id}`, { method: 'PATCH', headers: actionHeaders(identity), body: JSON.stringify({ purpose: draft.purpose, primary_for_purpose: draft.primary_for_purpose, is_designated_poc: draft.is_designated_poc, active: true }) }), duplicates: result.duplicates };
        }
      } else {
        result = await request<ContactList>('/contacts', { method: 'POST', headers: actionHeaders(identity, crypto.randomUUID()), body: JSON.stringify({ ...person, owner, link: { purpose: draft.purpose, primary_for_purpose: draft.primary_for_purpose, is_designated_poc: draft.is_designated_poc } }) });
      }
      setData(result); setDraft(null);
    } catch (problem) {
      if (problem instanceof ApprovalRequested) setDraft(null); // sent for approval, not applied
      setError(errorMessage(problem));
    }
    finally { setBusy(false); }
  }
  async function archive(contact: Contact) {
    if (!window.confirm(`Remove ${contact.display_name} from this record? The contact and its history are kept.`)) return;
    try { setData(await request<ContactList>(`/contact-links/${contact.link_id}`, { method: 'PATCH', headers: actionHeaders(identity), body: JSON.stringify({ purpose: contact.purpose, primary_for_purpose: false, is_designated_poc: false, active: false }) })); }
    catch (problem) { setError(errorMessage(problem)); }
  }
  async function copy(value: string) {
    try { await navigator.clipboard.writeText(value); setCopied(value); window.setTimeout(() => setCopied(''), 1500); } catch { /* clipboard unavailable */ }
  }

  const active = data?.items.filter(c => c.link_active) ?? [];
  const archived = data?.items.filter(c => !c.link_active) ?? [];
  return <section className="panel detail-section" aria-label={title}>
    <div className="panel-heading"><div><h3>{title}</h3><p className="field-help">People and desks with their phones / emails. Copying a value never sends anything.</p></div>
      {writable && !draft && <button onClick={() => edit()}>Add contact</button>}</div>
    <div className="record-form">
      {error && <p role="alert" className="error-banner">{error}</p>}
      {data?.hidden && <p className="notice">Contact details are hidden for your role.</p>}
      {data?.duplicates && data.duplicates.length > 0 && <p className="notice warning-notice">Same number or email also on: {data.duplicates.map(d => d.display_name).join(', ')}. Check it is the same desk; nothing was merged.</p>}
      {!data ? <p role="status">Loading contacts…</p> : active.length === 0 ? <p className="field-help">No contacts yet.</p> :
        <ul className="contact-list">{active.map(contact => <li key={contact.link_id} className="contact-card">
          <div className="contact-head"><strong>{contact.display_name}</strong>{contact.title && <span> · {contact.title}</span>}
            <span className="chip">{words(contact.purpose)}</span>{contact.primary_for_purpose && <span className="chip chip-primary">Primary</span>}
            {contact.is_designated_poc && <span className="chip chip-poc">Designated POC</span>}{!contact.active && <span className="chip chip-warn">Inactive</span>}
            {contact.origin === 'DEMO_SYNTHETIC' && <span className="chip">Demo contact</span>}</div>
          {contact.methods && <ul className="method-list">{contact.methods.filter(m => m.active).map(method => <li key={method.id}>
            <span className="method-kind">{words(method.kind)}{method.label !== 'OTHER' && <em> · {words(method.label)}</em>}</span>
            <span className="method-value">{method.value}{method.extension ? ` ext. ${method.extension}` : ''}</span>
            <button type="button" className="link-button" onClick={() => copy(method.value)}>{copied === method.value ? 'Copied' : 'Copy'}</button>
          </li>)}</ul>}
          {contact.notes && <p className="field-help">{contact.notes}</p>}
          {writable && <div className="row-actions"><button type="button" onClick={() => edit(contact)}>Edit</button><button type="button" onClick={() => archive(contact)}>Remove</button></div>}
        </li>)}</ul>}
      {archived.length > 0 && <p className="field-help">{archived.length} removed contact link(s) kept in history.</p>}
      {draft && <form className="contact-form" onSubmit={save}>
        <div className="form-grid">
          <label>Name or desk<input required maxLength={200} value={draft.display_name} placeholder="e.g. Dispatch desk" onChange={event => setDraft({ ...draft, display_name: event.target.value })} /></label>
          <label>Title<input maxLength={100} value={draft.title} onChange={event => setDraft({ ...draft, title: event.target.value })} /></label>
          <label>Purpose<select value={draft.purpose} onChange={event => setDraft({ ...draft, purpose: event.target.value })}>{PURPOSES.map(p => <option key={p} value={p}>{words(p)}</option>)}</select></label>
          <label>Preferred channel<select value={draft.preferred_channel} onChange={event => setDraft({ ...draft, preferred_channel: event.target.value })}><option value="">Not set</option>{KINDS.map(k => <option key={k} value={k}>{words(k)}</option>)}</select></label>
        </div>
        <div className="row-actions">
          <label className="check-label"><input type="checkbox" checked={draft.primary_for_purpose} onChange={event => setDraft({ ...draft, primary_for_purpose: event.target.checked })} />Primary for this purpose</label>
          <label className="check-label"><input type="checkbox" checked={draft.is_designated_poc} onChange={event => setDraft({ ...draft, is_designated_poc: event.target.checked })} />Designated point of contact (POC)</label>
        </div>
        <fieldset><legend>Phones / emails</legend>
          {draft.methods.map((method, index) => <div className="method-row" key={method.id ?? `new-${index}`}>
            <select aria-label="Channel" value={method.kind} onChange={event => setMethod(index, { kind: event.target.value })}>{KINDS.map(k => <option key={k} value={k}>{words(k)}</option>)}</select>
            <input aria-label="Value" value={method.value} maxLength={200} placeholder={method.kind === 'EMAIL' ? 'name@example.test' : '+1 202 555 0100'} onChange={event => setMethod(index, { value: event.target.value })} />
            {method.kind === 'PHONE' && <input aria-label="Extension" className="short" value={method.extension ?? ''} maxLength={20} placeholder="ext." onChange={event => setMethod(index, { extension: event.target.value })} />}
            <select aria-label="Label" value={method.label} onChange={event => setMethod(index, { label: event.target.value })}><option value="PRIMARY">Primary</option><option value="BACKUP">Backup</option><option value="OTHER">Other</option></select>
            <button type="button" aria-label="Remove method" onClick={() => setDraft({ ...draft, methods: draft.methods.filter((_, i) => i !== index) })}>×</button>
          </div>)}
          <button type="button" onClick={() => setDraft({ ...draft, methods: [...draft.methods, blankMethod(draft.methods.length ? 'BACKUP' : 'PRIMARY')] })}>Add phone / email</button>
          <p className="field-help">Removed methods stay in history as inactive. One primary per channel.</p>
        </fieldset>
        <label>Notes<textarea rows={2} maxLength={2000} value={draft.notes} onChange={event => setDraft({ ...draft, notes: event.target.value })} /></label>
        <div className="row-actions"><button className="primary" disabled={busy}>{busy ? 'Saving…' : 'Save contact'}</button><button type="button" onClick={() => setDraft(null)}>Cancel</button></div>
      </form>}
    </div>
  </section>;
}
