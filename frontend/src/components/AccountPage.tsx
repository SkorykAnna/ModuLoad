import { useState, type FormEvent } from 'react';
import { actionHeaders, errorMessage, request, type Identity } from '../api/client';
import { describeRoles } from '../app/permissions';
import { useUnsavedChanges } from '../app/unsaved';
import { PasswordChange } from './PasswordChange';

export function AccountPage({ identity, onChanged }: { identity: Identity; onChanged: (next: Identity) => void }) {
  const [fullName, setFullName] = useState(identity.full_name ?? '');
  const [email, setEmail] = useState(identity.email ?? '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);
  useUnsavedChanges('your profile', fullName !== (identity.full_name ?? '') || email !== (identity.email ?? ''));
  async function submit(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError(''); setSaved(false);
    try {
      const next = await request<Identity>('/auth/profile', { method: 'PUT', headers: actionHeaders(identity), body: JSON.stringify({ full_name: fullName, email }) });
      setFullName(next.full_name ?? ''); setEmail(next.email ?? ''); setSaved(true); onChanged(next);
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  return <>
    <p className="eyebrow">Your account</p><h1>Profile and password</h1>
    <p className="intro">Signed in as <strong>{identity.username}</strong> · {describeRoles(identity.roles)} · {identity.organization_name}. Your username and roles come from the account owner.</p>
    <div className="account-grid">
      <section className="panel account-panel" aria-labelledby="profile-title">
        <div className="panel-heading"><div><h2 id="profile-title">Profile</h2></div></div>
        <form className="record-form" onSubmit={submit}>
          {error && <p role="alert" className="error-banner">{error}</p>}
          {saved && <p role="status" className="success-banner">Profile saved.</p>}
          <label>Full name<input autoComplete="name" maxLength={100} value={fullName} onChange={event => setFullName(event.target.value)} /></label>
          <label>Email<input type="email" autoComplete="email" maxLength={254} value={email} onChange={event => setEmail(event.target.value)} /><span className="field-help">Shown to you and the people who manage users. ModuLoad sends no email.</span></label>
          <div className="form-actions"><button className="primary" disabled={busy}>{busy ? 'Saving…' : 'Save profile'}</button></div>
        </form>
      </section>
      <PasswordChange identity={identity} required={false} onChanged={onChanged} />
    </div>
  </>;
}
