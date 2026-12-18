import { useEffect, useState } from 'react';
import { actionHeaders, errorMessage, request, type Identity } from '../api/client';
import { useUnsavedChanges } from '../app/unsaved';
import { blankTrait, traitDraft, traitPayload, words, type FeatureDefinition, type Trait, type TraitDraft } from './directoryModel';

type Scope = 'VEHICLE' | 'DRIVER' | 'PARTY' | 'LOCATION';
const TRI = [['YES', 'Yes'], ['NO', 'No'], ['UNKNOWN', 'Unknown']] as const;

/**
 * Catalog-driven capabilities / tags. "Not recorded" (no row) differs from "Unknown" and
 * from "No"; counts follow No → 0, Unknown → blank, Yes → blank or ≥ 1 (checked on the server).
 */
export function TraitsEditor({ scope, target, identity, writable, title, intro }: {
  scope: Scope; target: string; identity: Identity; writable: boolean; title: string; intro: string;
}) {
  const [catalog, setCatalog] = useState<FeatureDefinition[]>([]);
  const [drafts, setDrafts] = useState<Record<string, TraitDraft>>({});
  const [saved, setSaved] = useState<Trait[]>([]);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  useUnsavedChanges(title.toLowerCase(), dirty);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      request<FeatureDefinition[]>(`/feature-definitions?scope=${scope}`, { signal: controller.signal }),
      request<Trait[]>(`/traits?target=${encodeURIComponent(target)}`, { signal: controller.signal }),
    ]).then(([definitions, traits]) => { setCatalog(definitions); load(definitions, traits); })
      .catch(problem => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [scope, target]);

  function load(definitions: FeatureDefinition[], traits: Trait[]) {
    const byCode = new Map(traits.map(trait => [trait.code, trait]));
    setDrafts(Object.fromEntries(definitions.map(d => [d.code, byCode.has(d.code) ? traitDraft(byCode.get(d.code)!) : blankTrait(d.code)])));
    setSaved(traits); setDirty(false);
  }
  const edit = (code: string, patch: Partial<TraitDraft>) => { setDrafts(current => ({ ...current, [code]: { ...current[code], ...patch, set: true } })); setDirty(true); setNotice(''); };
  const clear = (code: string) => { setDrafts(current => ({ ...current, [code]: blankTrait(code) })); setDirty(true); };

  async function save() {
    setBusy(true); setError('');
    const savedCodes = new Set(saved.map(t => t.code));
    const values = catalog.filter(d => drafts[d.code]?.set || savedCodes.has(d.code)).map(d => traitPayload(d, drafts[d.code]));
    try {
      const traits = await request<Trait[]>('/traits', { method: 'PUT', headers: actionHeaders(identity), body: JSON.stringify({ target, values }) });
      load(catalog, traits); setNotice('Saved.');
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
  }

  const tags = scope === 'PARTY' || scope === 'LOCATION';
  return <section className="panel detail-section" aria-label={title}>
    <div className="panel-heading"><div><h3>{title}</h3><p className="field-help">{intro}</p></div></div>
    <div className="record-form">
      {error && <p role="alert" className="error-banner">{error}</p>}
      {notice && <p role="status" className="success-banner">{notice}</p>}
      <div className={tags ? 'trait-tags' : 'trait-grid'}>
        {catalog.map(definition => {
          const draft = drafts[definition.code] ?? blankTrait(definition.code);
          const id = `trait-${definition.code}`;
          if (definition.value_type === 'TAG') {
            return <div key={definition.code} className={`trait-tag ${draft.set ? 'on' : ''}`}>
              <label className="check-label"><input type="checkbox" checked={draft.set} disabled={!writable} onChange={event => event.target.checked ? edit(definition.code, {}) : clear(definition.code)} />{definition.label}</label>
              {draft.set && <input aria-label={`${definition.label} note`} value={draft.note} disabled={!writable} maxLength={2000}
                placeholder={definition.requires_note ? 'Reason and source (required)' : 'Note (optional)'} required={definition.requires_note} onChange={event => edit(definition.code, { note: event.target.value })} />}
              {definition.help_text && <small>{definition.help_text}</small>}
            </div>;
          }
          return <fieldset key={definition.code} className="trait-row" disabled={!writable}>
            <legend id={id}>{definition.label}</legend>
            {definition.value_type === 'CHOICE'
              ? <select aria-labelledby={id} value={draft.set ? draft.choice : ''} onChange={event => event.target.value ? edit(definition.code, { choice: event.target.value }) : clear(definition.code)}>
                  <option value="">Not recorded</option>{(definition.allowed_values ?? []).map(value => <option key={value} value={value}>{words(value)}</option>)}
                </select>
              : <div className="segmented small" role="group" aria-labelledby={id}>
                  <button type="button" aria-pressed={!draft.set} onClick={() => clear(definition.code)}>—</button>
                  {TRI.map(([value, label]) => <button key={value} type="button" aria-pressed={draft.set && draft.presence === value}
                    onClick={() => edit(definition.code, { presence: value, quantity: value === 'YES' ? draft.quantity : '', items: value === 'YES' ? draft.items : [] })}>{label}</button>)}
                </div>}
            {definition.value_type === 'PRESENCE_COUNT' && draft.set && draft.presence === 'YES' && <label className="inline-field">Count<input type="number" min={1} step={1} value={draft.quantity} placeholder="Unknown" onChange={event => edit(definition.code, { quantity: event.target.value })} /></label>}
            {definition.value_type === 'PRESENCE_COUNT' && draft.set && draft.presence === 'NO' && <small>Count 0</small>}
            {definition.value_type === 'PRESENCE_ITEMS' && draft.set && draft.presence === 'YES' && <div className="item-checks">
              {(definition.allowed_values ?? []).map(item => <label key={item} className="check-label"><input type="checkbox" checked={draft.items.includes(item)}
                onChange={event => edit(definition.code, { items: event.target.checked ? [...draft.items, item] : draft.items.filter(x => x !== item) })} />{words(item)}</label>)}
            </div>}
            {definition.supports_strength && draft.set && draft.choice && draft.choice !== 'ANY' && <select aria-label={`${definition.label} strength`} value={draft.strength} onChange={event => edit(definition.code, { strength: event.target.value })}>
              <option value="">Strength not set</option><option value="PREFERRED">Preferred</option><option value="REQUIRED">Required (only)</option></select>}
            {definition.number_label && draft.set && (draft.presence === 'YES' || draft.choice) && <label className="inline-field">{definition.number_label}<input type="number" min={0} step="0.01" value={draft.number_value} placeholder="Unknown" onChange={event => edit(definition.code, { number_value: event.target.value })} /></label>}
            {draft.set && <input className="trait-note" aria-label={`${definition.label} note`} value={draft.note} maxLength={2000} placeholder="Note / source (optional)" onChange={event => edit(definition.code, { note: event.target.value })} />}
            {definition.help_text && <small>{definition.help_text}</small>}
          </fieldset>;
        })}
      </div>
      {writable && <div className="form-actions"><span>{dirty ? 'Unsaved changes' : 'Saved values'}</span><button className="primary" disabled={busy || !dirty} onClick={save}>{busy ? 'Saving…' : 'Save'}</button></div>}
    </div>
  </section>;
}
