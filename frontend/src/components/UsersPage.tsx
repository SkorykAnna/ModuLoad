import { useEffect, useRef, useState, type FormEvent } from 'react';
import { actionHeaders, errorMessage, request, type Identity, type Page } from '../api/client';
import { assignableRoles, describeRoles, isAdmin, isOwner, roleHelp, roleLabels } from '../app/permissions';
import { confirmDiscard, useUnsavedChanges } from '../app/unsaved';

export type ManagedUser = {
  id: string; username: string; full_name?: string | null; email?: string | null; active: boolean; roles: string[]; all_facilities: boolean;
  facility_ids: string[]; password_change_required: boolean; created_at: string;
};
type Facility = { id: string; name: string };
type Draft = { username: string; roles: string[]; all_facilities: boolean; facility_ids: string[]; active: boolean; password: string; full_name?: string; email?: string };
const emptyDraft: Draft = { username: '', roles: ['DISPATCHER'], all_facilities: true, facility_ids: [], active: true, password: '', full_name: '', email: '' };
export const MIN_PASSWORD = 12;

export function userPayload(draft: Draft, editing: boolean): Record<string, unknown> {
  const scope = { roles: draft.roles, all_facilities: draft.all_facilities, facility_ids: draft.all_facilities ? [] : draft.facility_ids };
  const profile = { ...(draft.full_name?.trim() ? { full_name: draft.full_name } : {}), ...(draft.email?.trim() ? { email: draft.email } : {}) };
  return editing ? { ...scope, active: draft.active } : { ...scope, username: draft.username.trim().toLowerCase(), ...profile, ...(draft.password ? { password: draft.password } : {}) };
}

export function UsersPage({ identity }: { identity: Identity }) {
  const [users, setUsers] = useState<ManagedUser[]>([]);
  const [facilities, setFacilities] = useState<Facility[]>([]);
  const [loading, setLoading] = useState(true);
  const [reload, setReload] = useState(0);
  const [error, setError] = useState('');
  const [editing, setEditing] = useState<ManagedUser | 'new' | null>(null);
  const [draft, setDraft] = useState<Draft>(emptyDraft);
  const [openedAs, setOpenedAs] = useState('');
  const markClean = useUnsavedChanges('the user form', editing !== null && JSON.stringify(draft) !== openedAs);
  const [busy, setBusy] = useState(false);
  const [secret, setSecret] = useState<{ username: string; password: string; chosen: boolean } | null>(null);
  const [resetting, setResetting] = useState<ManagedUser | null>(null);
  const [newPassword, setNewPassword] = useState('');
  const [reveal, setReveal] = useState(false);
  const [copied, setCopied] = useState(false);
  const owner = isOwner(identity);
  /** Admins reset passwords and switch accounts on or off, except for the owner and other admins. */
  const canManage = (user: ManagedUser) => user.username !== identity.username && (owner || !isAdmin(user));
  const secretBox = useRef<HTMLDivElement>(null);
  // The password is shown where the admin is looking, not at the top of a long page.
  useEffect(() => { if (secret) { secretBox.current?.scrollIntoView({ block: 'center', behavior: 'smooth' }); secretBox.current?.focus(); } }, [secret]);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      request<ManagedUser[]>('/admin/users', { signal: controller.signal }),
      request<Page>('/references/locations?limit=100&include_inactive=true', { signal: controller.signal }),
    ]).then(([list, locations]) => {
      setUsers(list);
      setFacilities(locations.items.filter(item => item.kind === 'FACILITY').map(item => ({ id: item.id, name: item.name + (item.active ? '' : ' (inactive)') })));
      setError('');
    }).catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [reload]);

  const facilityName = (id: string) => facilities.find(item => item.id === id)?.name ?? 'Unknown facility';
  function open(target: ManagedUser | 'new') {
    if (!confirmDiscard()) return;
    setSecret(null); setError(''); setEditing(target);
    setResetting(null);
    const opened = target === 'new' ? emptyDraft : { username: target.username, roles: target.roles, all_facilities: target.all_facilities, facility_ids: target.facility_ids, active: target.active, password: '', full_name: target.full_name ?? '', email: target.email ?? '' };
    setDraft(opened); setOpenedAs(JSON.stringify(opened));
  }
  function toggle(list: string[], value: string, on: boolean) { return on ? [...list, value] : list.filter(item => item !== value); }

  async function submit(event: FormEvent) {
    event.preventDefault(); if (!editing) return;
    setBusy(true); setError('');
    try {
      if (editing === 'new') {
        const created = await request<{ user: ManagedUser; temporary_password: string }>('/admin/users', { method: 'POST', headers: actionHeaders(identity), body: JSON.stringify(userPayload(draft, false)) });
        setCopied(false); setSecret({ username: created.user.username, password: created.temporary_password, chosen: Boolean(draft.password) });
      } else {
        if ((draft.full_name ?? '') !== (editing.full_name ?? '') || (draft.email ?? '') !== (editing.email ?? '')) {
          await request<ManagedUser>(`/admin/users/${editing.id}/profile`, { method: 'PUT', headers: actionHeaders(identity), body: JSON.stringify({ full_name: draft.full_name ?? '', email: draft.email ?? '' }) });
        }
        await request<ManagedUser>(`/admin/users/${editing.id}`, { method: 'PATCH', headers: actionHeaders(identity), body: JSON.stringify(userPayload(draft, true)) });
      }
      setEditing(null); markClean(); setReload(value => value + 1);
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  function startReset(user: ManagedUser) {
    setEditing(null); setSecret(null); setError(''); setNewPassword(''); setReveal(false); setResetting(user);
  }
  async function resetPassword(event: FormEvent) {
    event.preventDefault(); if (!resetting) return;
    setBusy(true); setError(''); setSecret(null);
    try {
      const reset = await request<{ temporary_password: string }>(`/admin/users/${resetting.id}/reset-password`, { method: 'POST', headers: actionHeaders(identity), body: JSON.stringify(newPassword ? { password: newPassword } : {}) });
      setCopied(false); setSecret({ username: resetting.username, password: reset.temporary_password, chosen: Boolean(newPassword) });
      setResetting(null); setNewPassword(''); setReload(value => value + 1);
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  async function transfer(user: ManagedUser) {
    if (!window.confirm(`Hand the account over to ${user.username}? They become the owner; you stay an admin. Only the new owner can give it back.`)) return;
    setBusy(true); setError('');
    try {
      await request(`/admin/users/${user.id}/transfer-ownership`, { method: 'POST', headers: actionHeaders(identity) });
      window.location.reload();
    } catch (problem) { setError(errorMessage(problem)); setBusy(false); }
  }
  async function copySecret() {
    if (!secret) return;
    try { await navigator.clipboard.writeText(secret.password); setCopied(true); } catch { setCopied(false); }
  }

  return <>
    <p className="eyebrow">Administration</p><h1>Users</h1>
    <p className="intro">{owner
      ? 'You own this account: you add users, give roles (admins included) and limit which warehouses each person works with. Admins reset passwords and switch accounts on or off.'
      : 'Admins reset passwords and switch accounts on or off. Only the account owner adds users and gives roles.'}</p>
    {error && <p role="alert" className="error-banner">{error}</p>}
    {owner && <div className="toolbar"><button className="primary" onClick={() => open('new')} disabled={busy}>New user</button></div>}
    {loading ? <p role="status">Loading users…</p> : <div className="panel table-scroll"><table>
      <thead><tr><th>User</th><th>Roles</th><th>Facilities</th><th>Status</th><th><span className="visually-hidden">Actions</span></th></tr></thead>
      <tbody>{users.map(user => <tr key={user.id}>
        <td><strong>{user.full_name || user.username}</strong>{user.username === identity.username ? ' (you)' : ''}<span className="cell-note">{user.full_name ? user.username : ''}{user.full_name && user.email ? ' · ' : ''}{user.email ?? ''}</span></td>
        <td>{describeRoles(user.roles)}</td>
        <td>{user.all_facilities ? 'All facilities' : user.facility_ids.map(facilityName).join(', ')}</td>
        <td>{user.active ? (user.password_change_required ? 'Must set password' : 'Active') : 'Inactive'}</td>
        <td className="row-actions">{(owner || canManage(user)) && <button onClick={() => open(user)} disabled={busy}>Edit</button>}{canManage(user) && <button onClick={() => startReset(user)} disabled={busy}>Set password</button>}{owner && user.active && !user.roles.includes('OWNER') && <button onClick={() => void transfer(user)} disabled={busy}>Make owner</button>}</td>
      </tr>)}</tbody>
    </table></div>}
    <p className="field-help">ModuLoad sends no email. A new or reset password appears here once; give it to the person privately (in person, by phone or a messenger). They sign in with their username and that password, then choose their own.</p>
    {secret && <div ref={secretBox} tabIndex={-1} className="notice secret-notice" role="status"><strong>{secret.chosen ? 'Password set' : 'Temporary password'} for {secret.username}</strong>{!secret.chosen && <p><code>{secret.password}</code> <button type="button" onClick={() => void copySecret()}>{copied ? 'Copied' : 'Copy'}</button></p>}<p>{secret.chosen ? 'Use the password you typed.' : 'Shown only once.'} Sign-in: username <strong>{secret.username}</strong> on this site. At first sign-in the user chooses their own password; their other sessions have ended.</p><button onClick={() => setSecret(null)}>Hide</button></div>}
    {resetting && <section className="panel editor" aria-labelledby="reset-title">
      <div className="panel-heading"><div><p className="eyebrow">Password</p><h2 id="reset-title">Set a password for {resetting.username}</h2></div><button onClick={() => setResetting(null)}>Close</button></div>
      <form className="record-form" onSubmit={resetPassword}>
        <label>New password (optional)<input type={reveal ? 'text' : 'password'} autoComplete="new-password" minLength={MIN_PASSWORD} maxLength={1024} value={newPassword} onChange={event => setNewPassword(event.target.value)} /><span className="field-help">At least {MIN_PASSWORD} characters. Leave empty to generate a random one. The user changes it at first sign-in, and their current sessions end.</span></label>
        <label className="check-label"><input type="checkbox" checked={reveal} onChange={event => setReveal(event.target.checked)} />Show password</label>
        <div className="form-actions"><button className="primary" disabled={busy || (newPassword.length > 0 && newPassword.length < MIN_PASSWORD)}>{busy ? 'Saving…' : newPassword ? 'Set this password' : 'Generate a password'}</button></div>
      </form>
    </section>}
    {editing && <section className="panel editor" aria-labelledby="user-editor-title">
      <div className="panel-heading"><div><p className="eyebrow">{editing === 'new' ? 'New account' : 'Account access'}</p><h2 id="user-editor-title">{editing === 'new' ? 'New user' : editing.username}</h2></div><button onClick={() => setEditing(null)}>Close</button></div>
      <form className="record-form" onSubmit={submit}>
        {editing === 'new' && <label>Username<input required minLength={3} maxLength={100} pattern="[A-Za-z0-9][A-Za-z0-9._\-]{2,99}" value={draft.username} onChange={event => setDraft({ ...draft, username: event.target.value })} /><span className="field-help">Lowercase letters, digits, dots, dashes or underscores.</span></label>}
        <label>Full name (optional)<input autoComplete="off" maxLength={100} value={draft.full_name ?? ''} onChange={event => setDraft({ ...draft, full_name: event.target.value })} /></label>
        <label>Email (optional)<input type="email" autoComplete="off" maxLength={254} value={draft.email ?? ''} onChange={event => setDraft({ ...draft, email: event.target.value })} /><span className="field-help">For reference only: ModuLoad sends no email.</span></label>
        <fieldset disabled={!owner}><legend>Roles</legend>{draft.roles.includes('OWNER') && <p className="field-help"><strong>Owner</strong> — moves only with “Make owner”.</p>}{assignableRoles.map(role => <label className="check-label" key={role}><input type="checkbox" checked={draft.roles.includes(role)} onChange={event => setDraft({ ...draft, roles: toggle(draft.roles, role, event.target.checked) })} />{roleLabels[role]}<span className="role-help">{roleHelp[role]}</span></label>)}{!owner && <p className="field-help">Only the account owner changes roles.</p>}</fieldset>
        <fieldset disabled={!owner}><legend>Facility access</legend>
          <label className="check-label"><input type="checkbox" checked={draft.all_facilities} onChange={event => setDraft({ ...draft, all_facilities: event.target.checked, facility_ids: [] })} />All facilities, including ones added later</label>
          {!draft.all_facilities && (facilities.length ? facilities.map(facility => <label className="check-label" key={facility.id}><input type="checkbox" checked={draft.facility_ids.includes(facility.id)} onChange={event => setDraft({ ...draft, facility_ids: toggle(draft.facility_ids, facility.id, event.target.checked) })} />{facility.name}</label>) : <p className="field-help">No facility locations yet. Add a location with kind “Facility location” first.</p>)}
          <p className="field-help">Dispatchers and warehouse managers receive and move stock only at the chosen warehouses. Directories stay visible to every role.</p>
        </fieldset>
        {editing === 'new' && <label>First password (optional)<input type="password" autoComplete="new-password" minLength={MIN_PASSWORD} maxLength={1024} value={draft.password} onChange={event => setDraft({ ...draft, password: event.target.value })} /><span className="field-help">At least {MIN_PASSWORD} characters, or leave empty to generate one. The user changes it at first sign-in.</span></label>}
        {editing !== 'new' && <label className="check-label"><input type="checkbox" checked={draft.active} onChange={event => setDraft({ ...draft, active: event.target.checked })} />Account active</label>}
        <div className="form-actions"><button className="primary" disabled={busy || draft.roles.length === 0 || (!draft.all_facilities && draft.facility_ids.length === 0)}>{busy ? 'Saving…' : editing === 'new' ? 'Create user' : 'Save changes'}</button></div>
      </form>
    </section>}
  </>;
}
