import { useState, type FormEvent } from 'react';
import { actionHeaders, errorMessage, request, type Identity } from '../api/client';

export function PasswordChange({ identity, onChanged, required }: { identity: Identity; onChanged: (next: Identity) => void; required: boolean }) {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [done, setDone] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault(); setError(''); setDone(false);
    if (next !== confirm) { setError('The new passwords do not match.'); return; }
    setBusy(true);
    try {
      const updated = await request<Identity>('/auth/password', { method: 'POST', headers: actionHeaders(identity), body: JSON.stringify({ current_password: current, new_password: next }) });
      setCurrent(''); setNext(''); setConfirm(''); setDone(true); onChanged(updated);
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  return <section className="panel account-panel" aria-labelledby="password-title">
    <div className="panel-heading"><div><p className="eyebrow">{required ? 'Action required' : 'Your account'}</p><h2 id="password-title">{required ? 'Set your own password' : 'Change password'}</h2></div></div>
    <form className="record-form" onSubmit={submit}>
      {required && <p className="field-help">Your administrator gave you a temporary password. Choose a new one to continue.</p>}
      {error && <p role="alert" className="error-banner">{error}</p>}
      {done && <p role="status" className="success-banner">Password changed. Other sessions were signed out.</p>}
      <label>{required ? 'Temporary password' : 'Current password'}<input type="password" autoComplete="current-password" required value={current} onChange={event => setCurrent(event.target.value)} /></label>
      <label>New password<input type="password" autoComplete="new-password" required minLength={12} value={next} onChange={event => setNext(event.target.value)} /></label>
      <label>Repeat new password<input type="password" autoComplete="new-password" required minLength={12} value={confirm} onChange={event => setConfirm(event.target.value)} /></label>
      <p className="field-help">At least 12 characters.</p>
      <div className="form-actions"><button className="primary" disabled={busy}>{busy ? 'Saving…' : 'Save password'}</button></div>
    </form>
  </section>;
}
