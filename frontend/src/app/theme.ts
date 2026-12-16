// Light / Dark / System appearance (ADR 0014). The user's choice lives on the server;
// the last applied choice is cached per browser only to avoid a flash before sign-in.
import { useEffect, useState } from 'react';

export type ThemePreference = 'LIGHT' | 'DARK' | 'SYSTEM';
export type AppliedTheme = 'light' | 'dark';
const CACHE_KEY = 'moduload.theme';

export function resolveTheme(preference: ThemePreference, prefersDark: boolean): AppliedTheme {
  if (preference === 'SYSTEM') return prefersDark ? 'dark' : 'light';
  return preference === 'DARK' ? 'dark' : 'light';
}

const systemDark = () => typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia('(prefers-color-scheme: dark)').matches;

export function cachedPreference(): ThemePreference {
  try {
    const value = window.localStorage.getItem(CACHE_KEY);
    return value === 'LIGHT' || value === 'DARK' || value === 'SYSTEM' ? value : 'SYSTEM';
  } catch { return 'SYSTEM'; }
}

export function applyTheme(preference: ThemePreference): AppliedTheme {
  const applied = resolveTheme(preference, systemDark());
  document.documentElement.dataset.theme = applied;
  document.documentElement.style.colorScheme = applied;
  try { window.localStorage.setItem(CACHE_KEY, preference); } catch { /* storage may be unavailable */ }
  window.dispatchEvent(new CustomEvent('moduload:theme', { detail: applied }));
  return applied;
}

/** Applies the preference now and follows the device while it is SYSTEM. */
export function useTheme(preference: ThemePreference) {
  useEffect(() => {
    applyTheme(preference);
    if (preference !== 'SYSTEM' || typeof window.matchMedia !== 'function') return;
    const media = window.matchMedia('(prefers-color-scheme: dark)');
    const follow = () => applyTheme('SYSTEM');
    media.addEventListener('change', follow);
    return () => media.removeEventListener('change', follow);
  }, [preference]);
}

export function currentTheme(): AppliedTheme {
  return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
}

/** Re-renders when the applied theme changes (e.g. to restyle the map). */
export function useAppliedTheme(): AppliedTheme {
  const [theme, setTheme] = useState<AppliedTheme>(() => (typeof document === 'undefined' ? 'light' : currentTheme()));
  useEffect(() => {
    const update = (event: Event) => setTheme((event as CustomEvent<AppliedTheme>).detail);
    window.addEventListener('moduload:theme', update);
    return () => window.removeEventListener('moduload:theme', update);
  }, []);
  return theme;
}

/** Reads a theme token, e.g. cssColor('--ml-primary'), for canvas drawing such as the map. */
export function cssColor(name: string, fallback: string): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}
