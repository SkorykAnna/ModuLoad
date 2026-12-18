import { useCallback, useEffect, useId, useRef, type RefObject } from 'react';

/**
 * One guard for every editor with unsaved changes (ADR 0025).
 *
 * An editor registers while it is mounted and reports whether it holds unsaved input. Every way
 * of leaving asks once for all of them: the menu and links (`navigate`), browser Back / Forward
 * (navigation.ts restores the history entry when the answer is no), sign out, internal tabs and
 * closing a record card (`confirmDiscard`), and reload or closing the browser tab
 * (`beforeunload`). Saving successfully clears the flag before the editor navigates.
 */
type Entry = { label: string; dirty: () => boolean };
const entries = new Map<string, Entry>();
let installed = false;

export function unsavedLabels(): string[] {
  return [...new Set([...entries.values()].filter(entry => entry.dirty()).map(entry => entry.label))];
}

/** True when nothing is unsaved or the person agrees to discard it. Asks at most once. */
export function confirmDiscard(): boolean {
  const labels = unsavedLabels();
  if (!labels.length) return true;
  return window.confirm(`Unsaved changes in ${labels.join(', ')}. Leave and discard them?`);
}

function install() {
  if (installed) return;
  installed = true;
  window.addEventListener('moduload:before-navigate', event => { if (!confirmDiscard()) event.preventDefault(); });
  window.addEventListener('beforeunload', event => {
    if (unsavedLabels().length) { event.preventDefault(); event.returnValue = ''; }
  });
}

/**
 * Register an editor. Pass a boolean (kept in sync after each render) or a ref the editor updates
 * itself. Returns `markClean`, which clears a boolean editor at once, e.g. right after a save that
 * navigates in the same tick.
 */
export function useUnsavedChanges(label: string, dirty: boolean | RefObject<boolean>): () => void {
  const id = useId();
  const own = useRef(false);
  const external = typeof dirty === 'boolean' ? null : dirty;
  useEffect(() => { if (typeof dirty === 'boolean') own.current = dirty; }, [dirty]);
  useEffect(() => {
    install();
    entries.set(id, { label, dirty: () => Boolean((external ?? own).current) });
    return () => { entries.delete(id); };
  }, [id, label, external]);
  return useCallback(() => { own.current = false; }, []);
}
