import { useEffect, useRef, useState } from 'react';
import type { Identity } from '../api/client';
import { navigate } from '../app/navigation';
import { describeRoles } from '../app/permissions';

/** Two letters for the avatar: from the full name when there is one, else the username. */
export function initials(identity: Pick<Identity, 'username' | 'full_name'>): string {
  const words = (identity.full_name || identity.username.replace(/[._-]+/g, ' ')).trim().split(/\s+/).filter(Boolean);
  const letters = words.length > 1 ? words[0][0] + words[words.length - 1][0] : (words[0] ?? '?').slice(0, 2);
  return letters.toUpperCase();
}

export function AccountMenu({ identity, onSignOut, busy }: { identity: Identity; onSignOut: () => void; busy: boolean }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') { setOpen(false); trigger.current?.focus(); } };
    document.addEventListener('pointerdown', outside);
    document.addEventListener('keydown', escape);
    return () => { document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', escape); };
  }, [open]);
  const name = identity.full_name || identity.username;
  return <div className="account-menu" ref={root}>
    <button ref={trigger} type="button" className="account-trigger" aria-label="Account menu" aria-expanded={open} aria-controls="account-popover" title={name} onClick={() => setOpen(value => !value)}>
      <span className="avatar" aria-hidden="true">{initials(identity)}</span>
      <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m7 10 5 5 5-5" /></svg>
    </button>
    {open && <div id="account-popover" className="account-popover" role="region" aria-label="Account">
      <div className="account-card">
        <span className="avatar large" aria-hidden="true">{initials(identity)}</span>
        <div>
          <strong>{name}</strong>
          <span>{identity.full_name ? identity.username : 'No name added yet'}</span>
          <span>{identity.email || 'No email added'}</span>
        </div>
      </div>
      <p className="account-roles">{describeRoles(identity.roles)} · {identity.organization_name}</p>
      <button type="button" onClick={() => { setOpen(false); navigate('account'); }}>Profile and password</button>
      <button type="button" onClick={() => { setOpen(false); onSignOut(); }} disabled={busy}>Sign out</button>
    </div>}
  </div>;
}
