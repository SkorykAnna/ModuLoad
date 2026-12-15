import { useEffect, useState, type FormEvent } from 'react';
import { actionHeaders, errorMessage, request, type Identity, type Page } from '../api/client';
import { describeRoles, roleLabels } from '../app/permissions';

export type ManagedUser = {
  id: string; username: string; active: boolean; roles: string[]; all_facilities: boolean;
  facility_ids: string[]; password_change_required: boolean; created_at: string;
};
type Facility = { id: string; name: string };
type Draft = { username: string; roles: string[]; all_facilities: boolean; facility_ids: string[]; active: boolean };
const emptyDraft: Draft = { username: '', roles: ['DISPATCHER'], all_facilities: true, facility_ids: [], active: true };

export function userPayload(draft: Draft, editing: boolean): Record<string, unknown> {
  const scope = { roles: draft.roles, all_facilities: draft.all_facilities, facility_ids: draft.all_facilities ? [] : draft.facility_ids };
  return editing ? { ...scope, active: draft.active } : { ...scope, username: draft.username.trim().toLowerCase() };
}

export function UsersPage({ identity }: { identity: Identity }) {
  const [users, setUsers] = useState<ManagedUser[]>([]);
  const [facilities, setFacilities] = useState<Facility[]>([]);
  const [loading, setLoading] = useState(true);
  const [reload, setReload] = useState(0);
  const [error, setError] = useState('');
  const [editing, setEditing] = useState<ManagedUser | 'new' | null>(null);
  const [draft, setDraft] = useState<Draft>(emptyDraft);
  const [busy, setBusy] = useState(false);
  const [secret, setSecret] = useState<{ username: string; password: string } | null>(null);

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
    setSecret(null); setError(''); setEditing(target);
    setDraft(target === 'new' ? emptyDraft : { username: target.username, roles: target.roles, all_facilities: target.all_facilities, facility_ids: target.facility_ids, active: target.active });
  }
  function toggle(list: string[], value: string, on: boolean) { return on ? [...list, value] : list.filter(item => item !== value); }

  async function submit(event: FormEvent) {
    event.preventDefault(); if (!editing) return;
    setBusy(true); setError('');
    try {
      if (editing === 'new') {
        const created = await request<{ user: ManagedUser; temporary_password: string }>('/admin/users', { method: 'POST', headers: actionHeaders(identity), body: JSON.stringify(userPayload(draft, false)) });
        setSecret({ username: created.user.username, password: created.temporary_password });
      } else {
        await request<ManagedUser>(`/admin/users/${editing.id}`, { method: 'PATCH', headers: actionHeaders(identity), body: JSON.stringify(userPayload(draft, true)) });
      }
      setEditing(null); setReload(value => value + 1);
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  async function resetPassword(user: ManagedUser) {
    if (!window.confirm(`Issue a new temporary password for ${user.username}? Their current sessions will end.`)) return;
    setBusy(true); setError(''); setSecret(null);
    try {
      const reset = await request<{ temporary_password: string }>(`/admin/users/${user.id}/reset-password`, { method: 'POST', headers: actionHeaders(identity) });
      setSecret({ username: user.username, password: reset.temporary_password }); setReload(value => value + 1);
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }

  return <>
    <p className="eyebrow">Administration</p><h1>Users</h1>
    <p className="intro">Create accounts, choose roles, and limit which facilities each person can work with. Roles: Admin manages everything; Dispatcher edits parties, locations, drivers and vehicles; Read-only browses.</p>
    {error && <p role="alert" className="error-banner">{error}</p>}
    {secret && <div className="notice secret-notice" role="status"><strong>Temporary password for {secret.username}</strong><p><code>{secret.password}</code></p><p>Shown only once. Share it privately; the user must choose a new password at first sign-in.</p><button onClick={() => setSecret(null)}>Hide</button></div>}
    <div className="toolbar"><button className="primary" onClick={() => open('new')} disabled={busy}>New user</button></div>
    {loading ? <p role="status">Loading users…</p> : <div className="panel table-scroll"><table>
      <thead><tr><th>Username</th><th>Roles</th><th>Facilities</th><th>Status</th><th><span className="visually-hidden">Actions</span></th></tr></thead>
      <tbody>{users.map(user => <tr key={user.id}>
        <td>{user.username}{user.username === identity.username ? ' (you)' : ''}</td>
        <td>{describeRoles(user.roles)}</td>
        <td>{user.all_facilities ? 'All facilities' : user.facility_ids.map(facilityName).join(', ')}</td>
        <td>{user.active ? (user.password_change_required ? 'Must set password' : 'Active') : 'Inactive'}</td>
        <td className="row-actions"><button onClick={() => open(user)} disabled={busy}>Edit</button>{user.username !== identity.username && <button onClick={() => resetPassword(user)} disabled={busy}>Reset password</button>}</td>
      </tr>)}</tbody>
    </table></div>}
    {editing && <section className="panel editor" aria-labelledby="user-editor-title">
      <div className="panel-heading"><div><p className="eyebrow">{editing === 'new' ? 'New account' : 'Account access'}</p><h2 id="user-editor-title">{editing === 'new' ? 'New user' : editing.username}</h2></div><button onClick={() => setEditing(null)}>Close</button></div>
      <form className="record-form" onSubmit={submit}>
        {editing === 'new' && <label>Username<input required minLength={3} maxLength={100} pattern="[A-Za-z0-9][A-Za-z0-9._\-]{2,99}" value={draft.username} onChange={event => setDraft({ ...draft, username: event.target.value })} /><span className="field-help">Lowercase letters, digits, dots, dashes or underscores.</span></label>}
        <fieldset><legend>Roles</legend>{Object.entries(roleLabels).map(([role, label]) => <label className="check-label" key={role}><input type="checkbox" checked={draft.roles.includes(role)} onChange={event => setDraft({ ...draft, roles: toggle(draft.roles, role, event.target.checked) })} />{label}</label>)}</fieldset>
        <fieldset><legend>Facility access</legend>
          <label className="check-label"><input type="checkbox" checked={draft.all_facilities} onChange={event => setDraft({ ...draft, all_facilities: event.target.checked, facility_ids: [] })} />All facilities, including ones added later</label>
          {!draft.all_facilities && (facilities.length ? facilities.map(facility => <label className="check-label" key={facility.id}><input type="checkbox" checked={draft.facility_ids.includes(facility.id)} onChange={event => setDraft({ ...draft, facility_ids: toggle(draft.facility_ids, facility.id, event.target.checked) })} />{facility.name}</label>) : <p className="field-help">No facility locations yet. Add a location with kind “Facility location” first.</p>)}
          <p className="field-help">Facility limits apply to warehouse records as those workflows are added. Directories stay visible to every role.</p>
        </fieldset>
        {editing !== 'new' && <label className="check-label"><input type="checkbox" checked={draft.active} onChange={event => setDraft({ ...draft, active: event.target.checked })} />Account active</label>}
        <div className="form-actions"><button className="primary" disabled={busy || draft.roles.length === 0 || (!draft.all_facilities && draft.facility_ids.length === 0)}>{busy ? 'Saving…' : editing === 'new' ? 'Create user' : 'Save access'}</button></div>
      </form>
    </section>}
  </>;
}
