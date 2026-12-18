import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import type { Identity, Kind } from '../api/client';
import { directoryLabels, labels, navigate, type DirectoryView, type Page } from '../app/navigation';
import { canRead, changesNeedApproval, isAdmin } from '../app/permissions';
import { BrandMark } from './Brand';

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
  pin: <><path d="M9 4h6l-1 6 3 3H7l3-3z" /><path d="M12 13v7" /></>,
  chevron: <path d="m7 10 5 5 5-5" />,
};

const PIN_KEY = 'moduload.menuPinned';
const DIRECTORY_ICONS: Record<DirectoryView, string> = { fleet: 'fleet', brokers: 'brokers', carriers: 'carriers', facilities: 'facilities', warehouses: 'warehouses' };
const SHORT: Partial<Record<DirectoryView, string>> = { warehouses: 'Warehouses & docks' };
const ABOUT: Partial<Record<Page, string>> = {
  overview: 'The week at a glance', shipments: 'Loads from rate con to POD', trips: 'Drivers, trucks and stops',
  'local-schedule': 'Local pickups and transfers', warehouse: 'Receiving, storage and docks',
  fleet: 'Drivers, trucks and trailers', brokers: 'Who tenders the loads', carriers: 'Partner carriers',
  facilities: 'Shippers and receivers', warehouses: 'Storage sites and cross-docks',
  approvals: 'Changes waiting for a decision', users: 'Accounts, roles and passwords',
};

export function Icon({ name, size = 20 }: { name: string; size?: number }) {
  return <svg className="nav-icon" viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{ICONS[name]}</svg>;
}

type Entry = { page: Page; label: string; icon: string; count?: number };
type Group = { title: string; entries: Entry[] };

/** What this person may open, grouped the same way in the dropdown and the pinned bar. */
export function menuGroups(identity: Identity, pending: number): Group[] {
  const freight = canRead(identity, 'shipments');
  const storage = canRead(identity, 'warehouse');
  const admin = isAdmin(identity);
  const asks = !admin && changesNeedApproval(identity);
  const work: Entry[] = [{ page: 'overview', label: 'Overview', icon: 'overview' }];
  if (freight) work.push({ page: 'shipments', label: 'Shipments', icon: 'shipments' }, { page: 'trips', label: 'Trips', icon: 'trips' }, { page: 'local-schedule', label: 'Local schedule', icon: 'local-schedule' });
  if (storage) work.push({ page: 'warehouse', label: 'Warehouse', icon: 'warehouse' });
  const directories = (Object.entries(directoryLabels) as [DirectoryView, string][]).map(([view, label]) => ({ page: view, label: SHORT[view] ?? label, icon: DIRECTORY_ICONS[view] }));
  const groups: Group[] = [{ title: 'Operations', entries: work }, { title: 'Directories', entries: directories }];
  if (admin) groups.push({ title: 'Administration', entries: [{ page: 'approvals', label: 'Approvals', icon: 'approvals', count: pending }, { page: 'users', label: 'Users', icon: 'users' }] });
  else if (asks) groups.push({ title: 'Requests', entries: [{ page: 'approvals', label: 'My requests', icon: 'approvals', count: pending }] });
  return groups;
}

function readPinned(): boolean {
  try { return window.localStorage.getItem(PIN_KEY) === '1'; } catch { return false; }
}

/** Pinned (a bar under the header) or tucked under the logo; remembered per browser. */
export function useMenuPin(): [boolean, (next: boolean) => void] {
  const [pinned, setPinned] = useState(readPinned);
  const set = useCallback((next: boolean) => {
    setPinned(next);
    try { window.localStorage.setItem(PIN_KEY, next ? '1' : '0'); } catch { /* storage may be unavailable */ }
  }, []);
  return [pinned, set];
}

function Count({ value }: { value?: number }) {
  return value ? <span className="nav-count" aria-label={`${value} waiting`}>{value}</span> : null;
}

type MenuProps = { identity: Identity; page: Page; pending: number; pinned: boolean; onPin: (next: boolean) => void; footer?: ReactNode };

/** The ModuLoad logo opens the whole menu as a panel that drops down under it. */
export function MainMenu({ identity, page, pending, pinned, onPin, footer }: MenuProps) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const close = useCallback((focus: boolean) => { setOpen(false); if (focus) trigger.current?.focus(); }, []);
  useEffect(() => {
    if (!open) return;
    (panel.current?.querySelector<HTMLElement>('[aria-current="page"]') ?? panel.current?.querySelector<HTMLElement>('button'))?.focus();
    const outside = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) close(false); };
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') close(true); };
    document.addEventListener('pointerdown', outside);
    document.addEventListener('keydown', escape);
    return () => { document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', escape); };
  }, [open, close]);
  const go = (target: Page) => { setOpen(false); navigate(target); };
  const groups = menuGroups(identity, pending);
  return <div className="launcher" ref={root}>
    <button ref={trigger} type="button" className="launcher-trigger" aria-label="Menu" aria-expanded={open} aria-controls="main-menu" title="Menu" onClick={() => setOpen(value => !value)}>
      <BrandMark size={30} /><span className="launcher-name">ModuLoad</span><Icon name="chevron" size={16} />{pending > 0 && !open && <span className="launcher-dot" aria-hidden="true" />}
    </button>
    {open && <div ref={panel} id="main-menu" className="launcher-panel">
      <nav aria-label="Main navigation" className="launcher-groups">
        {groups.map(group => <section key={group.title} className="launcher-group" aria-label={group.title}>
          <h2>{group.title}</h2>
          {group.entries.map(entry => <button key={entry.page} type="button" className={`launcher-item${page === entry.page ? ' is-active' : ''}`} aria-current={page === entry.page ? 'page' : undefined} aria-labelledby={`menu-label-${entry.page}`} aria-describedby={`menu-about-${entry.page}`} onClick={() => go(entry.page)}>
            <span className="launcher-icon"><Icon name={entry.icon} /></span>
            <span className="launcher-text"><span className="launcher-label" id={`menu-label-${entry.page}`}>{entry.label}<Count value={entry.count} /></span><span className="launcher-about" id={`menu-about-${entry.page}`}>{ABOUT[entry.page]}</span></span>
          </button>)}
          {group.title === 'Directories' && <div className="launcher-records" role="group" aria-label="All records">
            <h3>All records</h3>
            {(Object.entries(labels) as [Kind, string][]).map(([kind, label]) => <button key={kind} type="button" className={page === kind ? 'is-active' : ''} aria-current={page === kind ? 'page' : undefined} onClick={() => go(kind)}>{kind === 'equipment-profiles' ? label : `All ${label.toLowerCase()}`}</button>)}
          </div>}
        </section>)}
      </nav>
      <div className="launcher-foot">
        <button type="button" className="pin-toggle" aria-pressed={pinned} onClick={() => { onPin(!pinned); close(true); }}>
          <Icon name="pin" size={16} />{pinned ? 'Unpin the menu bar' : 'Pin as a bar under the header'}
        </button>
        {footer && <div className="launcher-extra">{footer}</div>}
      </div>
    </div>}
  </div>;
}

/** The pinned version: one slim row under the header; directories open from their own button. */
export function PinnedBar({ identity, page, pending, onPin }: Omit<MenuProps, 'pinned' | 'footer'>) {
  const [more, setMore] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!more) return;
    const outside = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setMore(false); };
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') setMore(false); };
    document.addEventListener('pointerdown', outside);
    document.addEventListener('keydown', escape);
    return () => { document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', escape); };
  }, [more]);
  const groups = menuGroups(identity, pending);
  const [work, directories, ...rest] = groups;
  const inDirectories = directories.entries.some(entry => entry.page === page) || page in labels;
  const go = (target: Page) => { setMore(false); navigate(target); };
  const tab = (entry: Entry) => <button key={entry.page} type="button" className={`bar-item${page === entry.page ? ' is-active' : ''}`} aria-current={page === entry.page ? 'page' : undefined} title={entry.label} onClick={() => go(entry.page)}>
    <Icon name={entry.icon} size={17} /><span className="bar-label">{entry.label}</span><Count value={entry.count} />
  </button>;
  return <nav className="menu-bar" aria-label="Pinned menu" ref={root}>
    {work.entries.map(tab)}
    <span className="bar-divider" aria-hidden="true" />
    <div className="bar-more">
      <button type="button" className={`bar-item${inDirectories ? ' is-active' : ''}`} aria-expanded={more} onClick={() => setMore(value => !value)} title="Directories">
        <Icon name="records" size={17} /><span className="bar-label">Directories</span><Icon name="chevron" size={14} />
      </button>
      {more && <div className="bar-popover">
        {directories.entries.map(entry => <button key={entry.page} type="button" className={page === entry.page ? 'is-active' : ''} aria-current={page === entry.page ? 'page' : undefined} onClick={() => go(entry.page)}><Icon name={entry.icon} size={17} />{entry.label}</button>)}
        <hr />
        {(Object.entries(labels) as [Kind, string][]).map(([kind, label]) => <button key={kind} type="button" className={page === kind ? 'is-active' : ''} aria-current={page === kind ? 'page' : undefined} onClick={() => go(kind)}>{kind === 'equipment-profiles' ? label : `All ${label.toLowerCase()}`}</button>)}
      </div>}
    </div>
    {rest.length > 0 && <span className="bar-divider" aria-hidden="true" />}
    {rest.flatMap(group => group.entries).map(tab)}
    <button type="button" className="bar-unpin" onClick={() => onPin(false)} title="Unpin: keep the menu under the logo" aria-label="Unpin the menu bar"><Icon name="pin" size={16} /></button>
  </nav>;
}
