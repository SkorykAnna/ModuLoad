import { useEffect, useState, type ReactNode } from 'react';
import type { Identity, Kind } from '../api/client';
import { directoryLabels, labels, navigate, type DirectoryView, type Page } from '../app/navigation';
import { canRead, changesNeedApproval, isAdmin } from '../app/permissions';
import { Brand, BrandMark } from './Brand';

const KEY = 'moduload.navCollapsed';

// 24 × 24 line icons, drawn with the text colour.
const ICONS: Record<string, ReactNode> = {
  overview: <><rect x="3.5" y="3.5" width="7" height="7" rx="1.5" /><rect x="13.5" y="3.5" width="7" height="7" rx="1.5" /><rect x="3.5" y="13.5" width="7" height="7" rx="1.5" /><rect x="13.5" y="13.5" width="7" height="7" rx="1.5" /></>,
  shipments: <><path d="M3.5 7.5 12 3l8.5 4.5v9L12 21l-8.5-4.5z" /><path d="M3.5 7.5 12 12l8.5-4.5M12 12v9" /></>,
  trips: <><circle cx="6" cy="18" r="2.5" /><circle cx="18" cy="6" r="2.5" /><path d="M8.5 18H15a3 3 0 0 0 0-6H9a3 3 0 0 1 0-6h6.5" /></>,
  'local-schedule': <><rect x="3.5" y="5" width="17" height="15.5" rx="2" /><path d="M3.5 10h17M8 3v4M16 3v4M8 14h3" /></>,
  warehouse: <><path d="M3 9.5 12 4l9 5.5V20H3z" /><path d="M7.5 20v-6h9v6M7.5 17h9" /></>,
  fleet: <><path d="M2.5 6.5h11v10h-11zM13.5 10h4l3 3.5v3h-7" /><circle cx="6.5" cy="17.5" r="1.8" /><circle cx="17" cy="17.5" r="1.8" /></>,
  brokers: <><rect x="3" y="7.5" width="18" height="12" rx="2" /><path d="M9 7.5V5.5a1.5 1.5 0 0 1 1.5-1.5h3A1.5 1.5 0 0 1 15 5.5v2M3 12.5h18" /></>,
  carriers: <><rect x="3.5" y="4.5" width="17" height="15" rx="2" /><circle cx="9" cy="10.5" r="2.2" /><path d="M5.8 16.5a3.5 3.5 0 0 1 6.4 0M14.5 9.5h3.5M14.5 13h3.5" /></>,
  facilities: <><path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0C18.5 15.4 12 21 12 21z" /><circle cx="12" cy="10" r="2.3" /></>,
  warehouses: <><path d="m12 3.5 8.5 4.5-8.5 4.5L3.5 8z" /><path d="m3.5 12 8.5 4.5 8.5-4.5M3.5 16l8.5 4.5 8.5-4.5" /></>,
  approvals: <><rect x="3.5" y="3.5" width="17" height="17" rx="3" /><path d="m8 12.5 2.8 2.8L16.5 9" /></>,
  users: <><circle cx="9" cy="8.5" r="3.2" /><path d="M3.5 19.5a5.5 5.5 0 0 1 11 0M15.5 5.6a3.2 3.2 0 0 1 0 6.1M17.5 14.5a5.5 5.5 0 0 1 3 5" /></>,
  records: <><path d="M4 6.5h10M4 12h16M4 17.5h7" /><circle cx="17" cy="6.5" r="2" /><circle cx="14" cy="17.5" r="2" /></>,
  collapse: <path d="m14.5 6-6 6 6 6" />,
  expand: <path d="m9.5 6 6 6-6 6" />,
};
// Shorter names where the full one does not fit the menu.
const SHORT: Partial<Record<DirectoryView, string>> = { warehouses: 'Warehouses & docks' };
const DIRECTORY_ICONS: Record<DirectoryView, string> = { fleet: 'fleet', brokers: 'brokers', carriers: 'carriers', facilities: 'facilities', warehouses: 'warehouses' };

function Icon({ name }: { name: string }) {
  return <svg className="nav-icon" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{ICONS[name]}</svg>;
}

function readCollapsed(): boolean {
  try { return window.localStorage.getItem(KEY) === '1'; } catch { return false; }
}

type Props = { identity: Identity; page: Page; pending: number; open: boolean; onClose: () => void; account: ReactNode };

/**
 * Main navigation. Wide by default; collapses to a rail of icons (remembered per browser).
 * On phones it is a drawer opened from the top bar.
 */
export function Sidebar({ identity, page, pending, open, onClose, account }: Props) {
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [records, setRecords] = useState(() => (Object.keys(labels) as string[]).includes(page));
  useEffect(() => { if (!open) return; const close = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose(); }; window.addEventListener('keydown', close); return () => window.removeEventListener('keydown', close); }, [open, onClose]);
  function toggle() {
    setCollapsed(value => { try { window.localStorage.setItem(KEY, value ? '0' : '1'); } catch { /* storage may be unavailable */ } return !value; });
  }
  const go = (target: Page) => { navigate(target); onClose(); };
  const item = (target: Page, label: string, icon: string, count = 0) =>
    <button key={target} className={`nav-item${page === target ? ' is-active' : ''}`} aria-current={page === target ? 'page' : undefined} title={collapsed ? label : undefined} onClick={() => go(target)}>
      <Icon name={icon} /><span className="nav-label">{label}</span>{count > 0 && <span className="nav-count" aria-label={`${count} waiting`}>{count}</span>}
    </button>;
  const freight = canRead(identity, 'shipments');
  const storage = canRead(identity, 'warehouse');
  const admin = isAdmin(identity);
  const asks = !admin && changesNeedApproval(identity);

  return <>
    {open && <div className="nav-backdrop" onClick={onClose} aria-hidden="true" />}
    <aside className={`sidebar${collapsed ? ' is-collapsed' : ''}${open ? ' is-open' : ''}`} aria-label="Main menu">
      <button className="nav-close" aria-label="Close the menu" onClick={onClose}><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg></button>
      <a href="#/overview" className="brand-link" aria-label="ModuLoad home" onClick={event => { event.preventDefault(); go('overview'); }}>
        {collapsed ? <BrandMark size={34} /> : <Brand />}
      </a>
      <nav aria-label="Main navigation">
        {item('overview', 'Overview', 'overview')}
        {(freight || storage) && <p className="nav-caption">Operations</p>}
        {freight && <>{item('shipments', 'Shipments', 'shipments')}{item('trips', 'Trips', 'trips')}{item('local-schedule', 'Local schedule', 'local-schedule')}</>}
        {storage && item('warehouse', 'Warehouse', 'warehouse')}
        <p className="nav-caption">Directories</p>
        {(Object.entries(directoryLabels) as [DirectoryView, string][]).map(([view, label]) => item(view, SHORT[view] ?? label, DIRECTORY_ICONS[view]))}
        {(admin || asks) && <p className="nav-caption">{admin ? 'Administration' : 'Requests'}</p>}
        {admin && <>{item('approvals', 'Approvals', 'approvals', pending)}{item('users', 'Users', 'users')}</>}
        {asks && item('approvals', 'My requests', 'approvals', pending)}
        <p className="nav-caption">Settings</p>
        <button className={`nav-item${records ? ' is-expanded' : ''}`} aria-expanded={records} title={collapsed ? 'All records' : undefined} onClick={() => { if (collapsed) toggle(); setRecords(value => collapsed || !value); }}>
          <Icon name="records" /><span className="nav-label">All records</span><span className="nav-chevron" aria-hidden="true">{records ? '▾' : '▸'}</span>
        </button>
        {records && !collapsed && <div className="nav-sub">{(Object.entries(labels) as [Kind, string][]).map(([kind, label]) =>
          <button key={kind} className={`nav-subitem${page === kind ? ' is-active' : ''}`} aria-current={page === kind ? 'page' : undefined} onClick={() => go(kind)}>{kind === 'equipment-profiles' ? label : `All ${label.toLowerCase()}`}</button>)}</div>}
      </nav>
      <div className="sidebar-foot">
        <div className="sidebar-account">{account}</div>
        {!collapsed && <p className="sidebar-note">Synthetic demo data. Finance and imports are planned.</p>}
        <button className="nav-item nav-toggle" onClick={toggle} aria-label={collapsed ? 'Expand the menu' : 'Collapse the menu'} title={collapsed ? 'Expand the menu' : undefined}>
          <Icon name={collapsed ? 'expand' : 'collapse'} /><span className="nav-label">Collapse</span>
        </button>
      </div>
    </aside>
  </>;
}
