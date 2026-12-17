import { useEffect, useState, type FormEvent } from 'react';
import { actionHeaders, ApiError, errorMessage, request, type Identity, type Kind } from '../api/client';
import { Dashboard } from '../components/Dashboard';
import { HealthPanel } from '../components/HealthPanel';
import { PasswordChange } from '../components/PasswordChange';
import { ReferencePage } from '../components/ReferencePage';
import { ShipmentsPage } from '../components/ShipmentsPage';
import { LocalSchedule } from '../components/LocalSchedule';
import { WarehousePage } from '../components/WarehousePage';
import { TripsPage } from '../components/TripsPage';
import { UsersPage } from '../components/UsersPage';
import { describeRoles, isAdmin } from './permissions';
import { Brand } from '../components/Brand';
import { applyTheme, cachedPreference, useTheme, type ThemePreference } from './theme';
import { directoryLabels, labels, navigate, useRoute, type DirectoryView } from './navigation';
import { DirectoryPage } from '../components/DirectoryPage';
import { HeaderClock } from '../components/HeaderClock';

function Overview() {
  const [counts, setCounts] = useState<Record<Kind, number> | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    request<Record<Kind, number>>('/references/summary', { signal: controller.signal }).then(setCounts).catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, []);
  return <>
    <Dashboard />
    {error && <p role="alert" className="error-banner">{error}</p>}
    <section className="flow-section"><p className="eyebrow">Directories</p><h2>People, places and equipment</h2></section>
    <div className="directory-cards">{(Object.entries(labels) as [Kind, string][]).map(([kind, label]) => <button className="directory-card" key={kind} onClick={() => navigate(kind)}><span>{label}</span><strong>{counts ? counts[kind] : '...'}</strong><small>Active records</small><span className="card-link">Open directory &rarr;</span></button>)}</div>
    <HealthPanel />
  </>;
}

export function App() {
  const [identity, setIdentity] = useState<Identity | null>(null);
  const [loading, setLoading] = useState(true);
  const [username, setUsername] = useState('demo.admin');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const route = useRoute();
  useTheme(identity?.ui_theme ?? cachedPreference());

  async function chooseTheme(ui_theme: ThemePreference) {
    if (!identity) return;
    applyTheme(ui_theme);
    setIdentity({ ...identity, ui_theme });
    try { setIdentity(await request<Identity>('/auth/preferences', { method: 'PUT', headers: actionHeaders(identity), body: JSON.stringify({ ui_theme }) })); }
    catch (problem) { setError(errorMessage(problem)); }
  }

  useEffect(() => {
    const controller = new AbortController();
    request<Identity>('/auth/session', { signal: controller.signal }).then(setIdentity).catch(problem => {
      if (!controller.signal.aborted && !(problem instanceof ApiError && problem.status === 401)) setError(errorMessage(problem));
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, []);
  async function signIn(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError('');
    try { setIdentity(await request<Identity>('/auth/login', { method: 'POST', body: JSON.stringify({ username, password }) })); setPassword(''); }
    catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  async function signOut() {
    if (!identity) return;
    if (!window.dispatchEvent(new Event('moduload:before-navigate', { cancelable: true }))) return;
    setBusy(true); setError('');
    try { await request<void>('/auth/logout', { method: 'POST', headers: actionHeaders(identity) }); setIdentity(null); }
    catch (problem) { if (problem instanceof ApiError && problem.status === 401) setIdentity(null); else setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }
  if (loading) return <div className="login-page"><p role="status">Opening ModuLoad...</p></div>;
  if (!identity) return <div className="login-page"><section className="login-card"><div className="login-brand"><Brand /></div><span className="demo-badge">DEMO</span><h1>Sign in to your workspace</h1><p className="intro">Explore the local demo with the account provided for this workspace.</p>
    <form onSubmit={signIn}>{error && <p role="alert" className="error-banner">{error}</p>}<label>Username<input value={username} autoComplete="username" required onChange={event => setUsername(event.target.value)} /></label><label>Password<input type="password" value={password} autoComplete="current-password" required onChange={event => setPassword(event.target.value)} /></label><button className="primary" disabled={busy}>{busy ? 'Signing in...' : 'Sign in'}</button></form><p className="field-help">Admin manages data and users, Dispatcher edits operational directories, Read-only browses. All initial records are synthetic.</p></section></div>;
  if (identity.password_change_required) return <div className="login-page"><div className="login-card wide"><PasswordChange identity={identity} required onChanged={setIdentity} /><button className="link-button" onClick={signOut} disabled={busy}>Sign out</button></div></div>;
  const admin = isAdmin(identity);
  let content;
  if (route.page === 'overview') content = <Overview />;
  else if (route.page === 'account') content = <PasswordChange identity={identity} required={false} onChanged={setIdentity} />;
  else if (route.page === 'local-schedule') content = <LocalSchedule route={route} identity={identity} />;
  else if (route.page === 'warehouse') content = <WarehousePage route={route} identity={identity} />;
  else if (route.page === 'trips') content = <TripsPage key={`${route.id}`} route={route} identity={identity} />;
  else if (route.page === 'shipments') content = <ShipmentsPage key={`${route.id}:${route.q}:${route.status}:${route.offset}`} route={route} identity={identity} />;
  else if (route.page in directoryLabels) content = <DirectoryPage key={route.page} view={route.page as DirectoryView} route={route} identity={identity} />;
  else if (route.page === 'users') content = admin ? <UsersPage identity={identity} /> : <p role="alert" className="error-banner">Only administrators can manage users.</p>;
  else content = <ReferencePage key={`${route.page}:${route.q}:${route.inactive}:${route.offset}`} kind={route.page as Kind} route={route} identity={identity} />;
  return <div className="app-layout">
    <a className="skip-link" href="#main" onClick={event => { event.preventDefault(); document.getElementById('main')?.focus(); }}>Skip to content</a>
    <aside className="sidebar"><a href="#/overview" className="brand-link" aria-label="ModuLoad home" onClick={event => { event.preventDefault(); navigate('overview'); }}><Brand /></a>
      <nav aria-label="Main navigation"><button className={route.page === 'overview' ? 'nav-active nav-button' : 'nav-button'} onClick={() => navigate('overview')}>Overview</button><p className="nav-caption">Operations</p><button className={`nav-button ${route.page === 'shipments' ? 'nav-active' : ''}`} onClick={() => navigate('shipments')}>Shipments</button><button className={`nav-button ${route.page === 'trips' ? 'nav-active' : ''}`} onClick={() => navigate('trips')}>Trips</button><button className={`nav-button ${route.page === 'local-schedule' ? 'nav-active' : ''}`} onClick={() => navigate('local-schedule')}>Local Schedule</button><button className={`nav-button ${route.page === 'warehouse' ? 'nav-active' : ''}`} onClick={() => navigate('warehouse')}>Warehouse</button><p className="nav-caption">Directories</p>{(Object.entries(directoryLabels) as [DirectoryView, string][]).map(([view, label]) => <button key={view} className={`nav-button ${route.page === view ? 'nav-active' : ''}`} onClick={() => navigate(view)}>{label}</button>)}<details className="planned-modules settings-group" open={(Object.keys(labels) as string[]).includes(route.page)}><summary className="nav-caption">Settings &amp; all records</summary>{(Object.entries(labels) as [Kind, string][]).map(([kind, label]) => <button key={kind} className={`nav-button ${route.page === kind ? 'nav-active' : ''}`} onClick={() => navigate(kind)}>{kind === 'equipment-profiles' ? label : `All ${label.toLowerCase()}`}</button>)}</details>{admin && <><p className="nav-caption">Administration</p><button className={`nav-button ${route.page === 'users' ? 'nav-active' : ''}`} onClick={() => navigate('users')}>Users</button></>}<details className="planned-modules"><summary className="nav-caption">Planned workflows</summary><ul className="module-list">{['Outbound Planning', 'Finance', 'Imports'].map(name => <li key={name}><span>{name}</span><span className="planned">Planned</span></li>)}</ul></details></nav><p className="sidebar-note">Synthetic demo data<br />Local workspace only</p></aside>
    <div className="workspace"><header className="topbar"><div><strong>{identity.organization_name}</strong><span className="account-label">{identity.username} &middot; {describeRoles(identity.roles)}</span></div><div className="topbar-actions"><HeaderClock /><ThemeSwitch value={identity.ui_theme ?? 'SYSTEM'} onChange={chooseTheme} disabled={busy} /><strong className="demo-badge">DEMO</strong><button onClick={() => navigate('account')}>Password</button><button onClick={signOut} disabled={busy}>Sign out</button></div></header>
      <main id="main" tabIndex={-1}>{error && <p className="error-banner" role="alert">{error}</p>}{content}<footer>ModuLoad &middot; Educational TMS prototype</footer></main></div>
  </div>;
}

const THEMES: [ThemePreference, string][] = [['LIGHT', 'Light'], ['DARK', 'Dark'], ['SYSTEM', 'System']];

export function ThemeSwitch({ value, onChange, disabled }: { value: ThemePreference; onChange: (theme: ThemePreference) => void; disabled?: boolean }) {
  return <div className="theme-switch" role="group" aria-label="Appearance">
    {THEMES.map(([theme, label]) => <button key={theme} type="button" aria-pressed={value === theme} disabled={disabled} onClick={() => onChange(theme)}>{label}</button>)}
  </div>;
}
