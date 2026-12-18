import { useEffect, useState, type ReactNode } from 'react';
import { errorMessage, request, type Identity, type Kind, type RecordData } from '../api/client';
import { directoryLabels, navigate, type DirectoryView, type Route } from '../app/navigation';
import { canWrite } from '../app/permissions';
import { ContactsPanel } from './ContactsPanel';
import { CredentialsPanel } from './CredentialsPanel';
import { cargoSpace, traitChip, when, words, type FeatureDefinition } from './directoryModel';
import { PartyProfilePanel, SiteProfilePanel } from './ProfilePanels';
import { RecordEditor } from './ReferencePage';
import { ResourceStatePanel, StatusBadge } from './ResourceStatePanel';
import { SitesMap, type MapSite } from './SitesMap';
import { TraitsEditor } from './TraitsEditor';
import { confirmDiscard } from '../app/unsaved';

type Row = Record<string, unknown> & { id: string; name: string; active: boolean };
type Page = { items: Row[]; total: number; offset: number; limit: number; as_of?: string; key?: string };
type Clock = { dataset: string | null; demo_as_of: string | null; base_date: string | null };

const INTRO: Record<DirectoryView, string> = {
  fleet: 'Company trucks and drivers. Truck fit uses usable cargo space and payload — not the truck\'s own weight or nominal length.',
  brokers: 'Brokers with approval, communication rules and review tags. One company can also be a carrier: same record, two views.',
  carriers: 'Carriers we hand loads to, with their contracted trucks and drivers.',
  facilities: 'Shipper and receiver sites with their rules and contacts.',
  warehouses: 'Warehouses and cross-docks: ownership, fees and service notes. A profile here creates no stock or storage capacity.',
};

function useClock(): Clock | null {
  const [clock, setClock] = useState<Clock | null>(null);
  useEffect(() => { request<Clock>('/resources/demo-clock').then(setClock).catch(() => setClock(null)); }, []);
  return clock;
}

function FilterSelect({ label, value, options, onChange }: { label: string; value: string; options: [string, string][]; onChange: (value: string) => void }) {
  return <label className="filter">{label}<select value={value} onChange={event => onChange(event.target.value)}><option value="">All</option>{options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>;
}
const opts = (values: string[]): [string, string][] => values.map(v => [v, words(v)]);

/** Company Fleet, Brokers, Carriers, Facilities, Warehouses & Cross-docks (plan §3). */
export function DirectoryPage({ view, route, identity }: { view: DirectoryView; route: Route; identity: Identity }) {
  const clock = useClock();
  const params = route.params;
  const paramsKey = JSON.stringify(params);
  const tab = view === 'fleet' ? (params.tab === 'drivers' ? 'drivers' : 'trucks') : view;
  const listKey = `${view}:${tab}`;
  const demo = params.clock === 'demo' && clock?.demo_as_of ? clock.demo_as_of : null;
  const [loaded, setLoaded] = useState<Page | null>(null);
  const [features, setFeatures] = useState<FeatureDefinition[]>([]);
  const [query, setQuery] = useState(route.q);
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  const kind: Kind = tab === 'trucks' ? 'vehicles' : tab === 'drivers' ? 'drivers' : view === 'brokers' || view === 'carriers' ? 'parties' : 'locations';
  const writable = canWrite(identity, kind);
  const go = (changes: Record<string, string>) => navigate(view, { ...params, offset: '', ...changes });

  useEffect(() => {
    if (tab !== 'trucks') return;
    request<FeatureDefinition[]>('/feature-definitions?scope=VEHICLE').then(setFeatures).catch(() => setFeatures([]));
  }, [tab]);

  useEffect(() => {
    const controller = new AbortController();
    const params = JSON.parse(paramsKey) as Record<string, string>;
    const search = new URLSearchParams({ q: route.q, offset: String(route.offset), limit: '25', include_inactive: String(route.inactive) });
    for (const name of ['ownership', 'service', 'movement', 'crew', 'feature', 'duty', 'availability', 'assigned', 'approval', 'tag', 'capability', 'fee_mode']) {
      if (params[name]) search.set(name, params[name]);
    }
    if (demo) search.set('as_of', demo);
    let path: string;
    if (tab === 'trucks' || tab === 'drivers') {
      search.set('ownership', params.ownership || 'COMPANY');
      path = `/directory/${tab}?${search}`;
    } else if (view === 'brokers' || view === 'carriers') {
      search.set('role', view === 'brokers' ? 'BROKER' : 'CARRIER'); path = `/directory/parties?${search}`;
    } else {
      search.set('view', view); if (params.ownership) search.set('ownership', params.ownership); path = `/directory/sites?${search}`;
    }
    request<Page>(path, { signal: controller.signal }).then(result => { setLoaded({ ...result, key: listKey }); setError(''); })
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [view, tab, route.q, route.offset, route.inactive, demo, reload, paramsKey, listKey]);

  // Rows of another list (e.g. trucks while switching to drivers) are never rendered with these columns.
  const page = loaded?.key === listKey ? loaded : null;
  const columns = columnsFor(tab);
  const newLabel = tab === 'trucks' ? 'New truck' : tab === 'drivers' ? 'New driver' : view === 'brokers' ? 'New broker' : view === 'carriers' ? 'New carrier' : view === 'warehouses' ? 'New warehouse' : 'New facility';
  return <>
    <div className="page-heading row-heading"><div><p className="eyebrow">Directories</p><h1>{directoryLabels[view]}</h1><p className="intro">{INTRO[view]}</p></div>
      {writable && <button className="primary" onClick={() => go({ id: 'new' })}>{newLabel}</button>}</div>
    {view === 'fleet' && <div className="tabs" role="tablist">{(['trucks', 'drivers'] as const).map(t => <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? 'tab active' : 'tab'} onClick={() => navigate('fleet', { tab: t, clock: params.clock ?? '' })}>{t === 'trucks' ? 'Trucks' : 'Drivers'}</button>)}</div>}
    <section className="panel records-panel">
      <form className="filter-row" onSubmit={event => { event.preventDefault(); go({ q: query }); }}>
        <label className="filter search-filter">Search<input value={query} onChange={event => setQuery(event.target.value)} placeholder={tab === 'trucks' ? 'Unit name…' : tab === 'drivers' ? 'Driver name…' : 'Name, city, ZIP…'} /></label>
        {(tab === 'trucks' || tab === 'drivers') && <FilterSelect label="Ownership" value={params.ownership ?? 'COMPANY'} options={[['COMPANY', 'Company'], ['CONTRACTED', 'Contracted'], ['ALL', 'All resources']]} onChange={v => go({ ownership: v || 'ALL' })} />}
        {tab === 'trucks' && <>
          <FilterSelect label="Service" value={params.service ?? ''} options={opts(['AVAILABLE', 'MAINTENANCE', 'OUT_OF_SERVICE', 'UNKNOWN'])} onChange={v => go({ service: v })} />
          <FilterSelect label="Movement" value={params.movement ?? ''} options={opts(['PARKED', 'IN_TRANSIT', 'AT_STOP', 'UNKNOWN'])} onChange={v => go({ movement: v })} />
          <FilterSelect label="Crew" value={params.crew ?? ''} options={[['UNASSIGNED', 'Unassigned'], ['SOLO', 'Solo'], ['TRUE_TEAM', 'True team']]} onChange={v => go({ crew: v })} />
          <FilterSelect label="Has" value={params.feature ?? ''} options={features.map(f => [f.code, f.label])} onChange={v => go({ feature: v })} />
        </>}
        {tab === 'drivers' && <>
          <FilterSelect label="Duty" value={params.duty ?? ''} options={opts(['DRIVING', 'RESTING', 'IDLE', 'ON_DUTY_NOT_DRIVING', 'UNKNOWN'])} onChange={v => go({ duty: v })} />
          <FilterSelect label="Availability" value={params.availability ?? ''} options={opts(['AVAILABLE', 'UNAVAILABLE', 'UNKNOWN'])} onChange={v => go({ availability: v })} />
          <FilterSelect label="Truck" value={params.assigned ?? ''} options={[['yes', 'Has a truck'], ['no', 'Unassigned']]} onChange={v => go({ assigned: v })} />
        </>}
        {(view === 'brokers' || view === 'carriers') && <>
          <FilterSelect label="Approval" value={params.approval ?? ''} options={opts(['APPROVED', 'PENDING', 'NOT_APPROVED', 'UNKNOWN'])} onChange={v => go({ approval: v })} />
          <FilterSelect label="Tag" value={params.tag ?? ''} options={[['GOOD_BROKER', 'Good broker'], ['GOOD_RATES', 'Good rates'], ['CAUTION', 'Be careful'], ['NO_REPLIES', 'Often unresponsive'], ['SUSPECTED_SCAM', 'Suspected scam'], ['DOUBLE_BROKERING_CONCERN', 'Double-brokering concern'], ['TRACKING_REQUIRED', 'Tracking required'], ['DAT', 'DAT'], ['SELECTUS', 'Selectus']]} onChange={v => go({ tag: v })} />
        </>}
        {view === 'facilities' && <FilterSelect label="Role" value={params.capability ?? ''} options={[['SHIPPER', 'Shipper'], ['RECEIVER', 'Receiver']]} onChange={v => go({ capability: v })} />}
        {view === 'warehouses' && <>
          <FilterSelect label="Type" value={params.capability ?? ''} options={[['WAREHOUSE', 'Warehouse'], ['CROSS_DOCK', 'Cross-dock']]} onChange={v => go({ capability: v })} />
          <FilterSelect label="Ownership" value={params.ownership ?? ''} options={[['COMPANY', 'Ours'], ['EXTERNAL', 'External'], ['UNKNOWN', 'Unknown']]} onChange={v => go({ ownership: v })} />
          <FilterSelect label="Fees" value={params.fee_mode ?? ''} options={opts(['FREE', 'PAID', 'MIXED', 'UNKNOWN'])} onChange={v => go({ fee_mode: v })} />
        </>}
        <label className="check-label"><input type="checkbox" checked={route.inactive} onChange={event => go({ inactive: event.target.checked ? '1' : '' })} />Include inactive</label>
        {(tab === 'trucks' || tab === 'drivers') && clock?.demo_as_of && <div className="segmented small clock-switch" role="group" aria-label="Clock">
          <button type="button" aria-pressed={!demo} onClick={() => go({ clock: '' })}>Now</button>
          <button type="button" aria-pressed={!!demo} onClick={() => go({ clock: 'demo' })}>Demo clock</button></div>}
        <button className="search-button">Search</button>
      </form>
      {demo && <p className="notice demo-clock">Demo as of {when(demo)} ({clock?.dataset}). Statuses and crews are shown at the synthetic dataset's time; sessions and saving use the real clock.</p>}
      {error ? <div className="error-banner" role="alert">{error}<button onClick={() => setReload(n => n + 1)}>Retry</button></div> : !page ? <p className="pad" role="status">Loading…</p> : <>
        {(view === 'facilities' || view === 'warehouses') && <SitesMap sites={page.items as unknown as MapSite[]} onOpen={id => go({ id })} />}
        <div className="table-scroll"><table className="directory-table"><thead><tr>{columns.map(c => <th key={c.label}>{c.label}</th>)}</tr></thead>
          <tbody>{page.items.map(row => <tr key={row.id} className={row.id === route.id ? 'selected-row' : ''} onClick={() => go({ id: row.id })} tabIndex={0} onKeyDown={event => { if (event.key === 'Enter') go({ id: row.id }); }}>
            {columns.map(c => <td key={c.label}>{c.render(row)}</td>)}</tr>)}</tbody></table>
          {!page.items.length && <div className="empty-state"><h3>Nothing matches</h3><p>Change the filters or include inactive records.</p></div>}</div>
        <div className="pagination"><span>{page.total} record{page.total === 1 ? '' : 's'}</span><div>
          <button disabled={!route.offset} onClick={() => go({ offset: String(Math.max(0, route.offset - page.limit)) })}>Previous</button>
          <button disabled={route.offset + page.limit >= page.total} onClick={() => go({ offset: String(route.offset + page.limit) })}>Next</button></div></div>
      </>}
    </section>
    {route.id && <DirectoryDetail key={`${view}:${tab}:${route.id}`} view={view} tab={tab} kind={kind} id={route.id} identity={identity} asOf={demo}
      onClose={() => go({ id: '' })} onSaved={record => { setReload(n => n + 1); go({ id: record.id }); }} />}
  </>;
}

const list = (value: unknown): string[] => Array.isArray(value) ? value as string[] : [];
type Column = { label: string; render: (row: Row) => ReactNode };
const name = (row: Row, sub?: ReactNode) => <><strong>{row.name}</strong>{!row.active && <span className="chip chip-warn">Inactive</span>}{sub && <small>{sub}</small>}</>;
const chips = (items: { code: string; label?: string; quantity: number | null; choice: string | null }[] | undefined) => <div className="chips">{(items ?? []).map(t => <span key={t.code} className="chip">{traitChip(t)}</span>)}</div>;

function columnsFor(tab: string): Column[] {
  if (tab === 'trucks') return [
    { label: 'Unit', render: row => name(row, `${words(String(row.category))}${row.carrier ? ` · ${row.carrier}` : ''}`) },
    { label: 'Cargo L × W × H', render: row => row.category === 'TRACTOR' ? <small>Uses the coupled trailer</small> : cargoSpace(row.cargo_length_in as string | null, row.cargo_width_in as string | null, row.cargo_height_in as string | null) },
    { label: 'Payload', render: row => row.payload_lb ? `${Number(row.payload_lb).toLocaleString('en-US')} lb` : <span className="muted">Unknown</span> },
    { label: 'Service', render: row => <StatusBadge value={String(row.service)} /> },
    { label: 'Movement', render: row => <StatusBadge value={String(row.movement)} /> },
    { label: 'Crew', render: row => row.crew === 'UNASSIGNED' ? <span className="muted">Unassigned</span> : <>{row.crew === 'TRUE_TEAM' ? 'Team: ' : ''}{list(row.drivers).join(' + ')}</> },
    { label: 'Equipment', render: row => chips(row.features as never) },
  ];
  if (tab === 'drivers') return [
    { label: 'Driver', render: row => name(row, row.carrier ? `Contracted · ${row.carrier}` : 'Company') },
    { label: 'Duty', render: row => <StatusBadge value={String(row.duty)} /> },
    { label: 'Availability', render: row => <><StatusBadge value={String(row.availability)} />{row.available_from ? <small>from {when(String(row.available_from))}</small> : null}</> },
    { label: 'Truck', render: row => row.vehicle ? <>{String(row.vehicle)}<small>{row.crew === 'TRUE_TEAM' ? `Team · ${words(String(row.slot))} slot` : 'Solo'}</small></> : <span className="muted">Unassigned</span> },
    { label: 'Scope', render: row => { const s = row.operating_scope as { choice: string; strength: string | null } | undefined; return s ? `${words(s.choice)}${s.strength === 'REQUIRED' ? ' only' : s.strength === 'PREFERRED' ? ' preferred' : ''}` : <span className="muted">—</span>; } },
    { label: 'Avoids', render: row => list(row.avoids).length ? list(row.avoids).join('; ') : <span className="muted">—</span> },
  ];
  if (tab === 'brokers' || tab === 'carriers') return [
    { label: tab === 'brokers' ? 'Broker' : 'Carrier', render: row => name(row, list(row.roles).length > 1 ? list(row.roles).map(r => words(r)).join(' + ') : undefined) },
    { label: 'Approval', render: row => <>{row.do_not_use ? <span className="status-badge tone-bad">Do not use</span> : null}<StatusBadge value={String(row.approval_status)} /></> },
    ...(tab === 'brokers' ? [{ label: 'Channels', render: (row: Row) => row.channel_label ? String(row.channel_label) : <span className="muted">Any</span> }] : [
      { label: 'Resources', render: (row: Row) => `${row.vehicles} trucks · ${row.drivers} drivers` }]),
    { label: 'Tags', render: row => chips(row.tags as never) },
    { label: 'Contacts', render: row => Number(row.contacts) || <span className="muted">None</span> },
  ];
  return [
    { label: 'Site', render: row => name(row, [row.city, row.state].filter(Boolean).join(', ')) },
    { label: 'Address', render: row => <>{String(row.address_line ?? '')}<small>{String(row.postal_code ?? '')} · {row.geocode_status === 'DEMO_POINT' ? 'approximate demo point' : row.mappable ? 'on the map' : 'not on the map'}</small></> },
    { label: tab === 'warehouses' ? 'Type' : 'Roles', render: row => list(row.capabilities).length ? list(row.capabilities).map(c => words(c)).join(', ') : <span className="muted">No profile yet</span> },
    ...(tab === 'warehouses' ? [{ label: 'Ownership · fees', render: (row: Row) => `${words(String(row.ownership ?? 'UNKNOWN'))} · ${words(String(row.fee_mode ?? 'UNKNOWN'))}` },
      { label: 'Cost · speed', render: (row: Row) => `${words(String(row.cost_assessment ?? 'UNKNOWN'))} · ${words(String(row.handling_speed ?? 'UNKNOWN'))}` }] : []),
    { label: 'Rules / tags', render: row => <div className="chips">{list(row.rules).map(r => <span key={r} className="chip">{r}</span>)}{(Array.isArray(row.tags) ? row.tags as { code: string; label: string }[] : []).map(t => <span key={t.code} className="chip chip-warn">{t.label}</span>)}</div> },
    { label: 'Issues', render: row => list(row.issues).length ? list(row.issues).map(i => <span key={i} className="chip chip-warn">{i}</span>) : <span className="muted">—</span> },
  ];
}

const SECTIONS: Record<string, [string, string][]> = {
  trucks: [['overview', 'Overview'], ['capabilities', 'Equipment'], ['assignments', 'Status & crew']],
  drivers: [['overview', 'Overview'], ['capabilities', 'Skills & preferences'], ['credentials', 'Credentials & areas'], ['contacts', 'Phones'], ['assignments', 'Status & truck']],
  brokers: [['overview', 'Overview'], ['profile', 'Approval & channels'], ['capabilities', 'Review tags'], ['contacts', 'Contacts']],
  carriers: [['overview', 'Overview'], ['profile', 'Approval & channels'], ['capabilities', 'Review tags'], ['contacts', 'Contacts'], ['resources', 'Trucks & drivers']],
  facilities: [['overview', 'Address'], ['profile', 'Roles & rules'], ['contacts', 'Contacts'], ['capabilities', 'Review tags']],
  warehouses: [['overview', 'Address'], ['profile', 'Ownership, fees & rules'], ['contacts', 'Contacts'], ['capabilities', 'Service concerns']],
};

function DirectoryDetail({ view, tab, kind, id, identity, asOf, onClose, onSaved }: {
  view: DirectoryView; tab: string; kind: Kind; id: string; identity: Identity; asOf: string | null;
  onClose: () => void; onSaved: (record: RecordData) => void;
}) {
  const [section, setSection] = useState('overview');
  const [record, setRecord] = useState<RecordData | null>(null);
  const writable = canWrite(identity, kind);
  useEffect(() => {
    if (id === 'new') return;
    request<RecordData>(`/references/${kind}/${id}`).then(setRecord).catch(() => setRecord(null));
  }, [kind, id]);
  const sections = SECTIONS[tab] ?? [['overview', 'Overview']];
  return <section className="panel detail-panel" aria-label="Record details">
    <div className="panel-heading"><div><p className="eyebrow">{directoryLabels[view]}</p><h2>{id === 'new' ? 'New record' : record?.name ?? 'Record'}</h2>
      {record?.origin === 'DEMO_SYNTHETIC' && <span className="chip">Synthetic demo record</span>}</div><button aria-label="Close record" onClick={onClose}>×</button></div>
    {id !== 'new' && <div className="tabs" role="tablist">{sections.map(([key, label]) => <button key={key} role="tab" aria-selected={section === key} className={section === key ? 'tab active' : 'tab'} onClick={() => { if (key !== section && confirmDiscard()) setSection(key); }}>{label}</button>)}</div>}
    {(section === 'overview' || id === 'new') && <>
      {id === 'new' && (view === 'brokers' || view === 'carriers') && <p className="notice">Create the company, then pick its roles (Broker / Carrier) in the form; one company can have both.</p>}
      {id === 'new' && (view === 'facilities' || view === 'warehouses') && <p className="notice">Choose “Facility location” and enter the full street address; then open the site's Roles tab.</p>}
      <RecordEditor kind={kind} id={id} identity={identity} embedded onClose={onClose} onSaved={saved => { setRecord(saved); onSaved(saved); }} />
    </>}
    {id !== 'new' && section === 'capabilities' && <TraitsEditor key={id} identity={identity} writable={writable}
      scope={tab === 'trucks' ? 'VEHICLE' : tab === 'drivers' ? 'DRIVER' : view === 'brokers' || view === 'carriers' ? 'PARTY' : 'LOCATION'}
      target={`${tab === 'trucks' ? 'vehicle' : tab === 'drivers' ? 'driver' : view === 'brokers' || view === 'carriers' ? 'party' : 'location'}:${id}`}
      title={tab === 'trucks' ? 'Equipment on board' : tab === 'drivers' ? 'Skills and preferences' : view === 'warehouses' ? 'Service concerns' : 'Review tags'}
      intro={tab === 'trucks' ? 'Yes / No / Unknown are different answers; a blank row means not recorded. Counts: No = 0, Unknown = blank.' : tab === 'drivers' ? 'Reviewed skills and preferences; none of these is a legal or compliance check.' : 'Internal, dated assessments with a reason — not facts about a real company.'} />}
    {id !== 'new' && section === 'contacts' && <ContactsPanel key={id} identity={identity} writable={writable}
      owner={`${tab === 'drivers' ? 'driver' : view === 'brokers' || view === 'carriers' ? 'party' : 'location'}:${id}`}
      defaultPurpose={tab === 'drivers' ? 'SELF' : view === 'facilities' ? 'RECEIVING' : 'DISPATCH'} title={tab === 'drivers' ? 'Phones' : 'Contacts'} />}
    {id !== 'new' && section === 'assignments' && record && <ResourceStatePanel key={`${id}:${asOf}`} kind={tab === 'trucks' ? 'vehicle' : 'driver'} id={id}
      ownership={record.ownership ?? 'COMPANY'} carrierId={record.carrier_party_id ?? null} category={record.category} identity={identity}
      writable={canWrite(identity, 'vehicles') && canWrite(identity, 'drivers')} asOf={asOf} />}
    {id !== 'new' && section === 'credentials' && <CredentialsPanel key={id} driverId={id} identity={identity} writable={writable} />}
    {id !== 'new' && section === 'profile' && (view === 'brokers' || view === 'carriers') && <PartyProfilePanel key={id} partyId={id} identity={identity} writable={writable} carrier={view === 'carriers'} />}
    {id !== 'new' && section === 'profile' && (view === 'facilities' || view === 'warehouses') && <SiteProfilePanel key={id} locationId={id} identity={identity} writable={writable} />}
    {id !== 'new' && section === 'resources' && <CarrierResources carrierId={id} />}
  </section>;
}

function CarrierResources({ carrierId }: { carrierId: string }) {
  const [trucks, setTrucks] = useState<Row[] | null>(null);
  const [drivers, setDrivers] = useState<Row[] | null>(null);
  useEffect(() => {
    request<Page>(`/directory/trucks?ownership=CONTRACTED&carrier_id=${carrierId}&limit=100`).then(p => setTrucks(p.items)).catch(() => setTrucks([]));
    request<Page>(`/directory/drivers?ownership=CONTRACTED&carrier_id=${carrierId}&limit=100`).then(p => setDrivers(p.items)).catch(() => setDrivers([]));
  }, [carrierId]);
  return <section className="panel detail-section"><div className="record-form">
    <h4>Trucks</h4>{trucks?.length ? <ul className="plain-list">{trucks.map(t => <li key={t.id}><button className="link-button" onClick={() => navigate('fleet', { tab: 'trucks', ownership: 'CONTRACTED', id: t.id })}>{t.name}</button> · {cargoSpace(t.cargo_length_in as string | null, t.cargo_width_in as string | null, t.cargo_height_in as string | null)} · {t.payload_lb ? `${Number(t.payload_lb).toLocaleString('en-US')} lb` : 'payload unknown'}</li>)}</ul> : <p className="field-help">No trucks recorded — details may be pending with the carrier.</p>}
    <h4>Drivers</h4>{drivers?.length ? <ul className="plain-list">{drivers.map(d => <li key={d.id}><button className="link-button" onClick={() => navigate('fleet', { tab: 'drivers', ownership: 'CONTRACTED', id: d.id })}>{d.name}</button> · {words(String(d.availability))}</li>)}</ul> : <p className="field-help">No drivers recorded.</p>}
    <p className="field-help">Resources of one carrier cannot be assigned to another.</p>
  </div></section>;
}
