import type { ReactNode } from 'react';
import type { ThemePreference } from '../app/theme';

const THEMES: [ThemePreference, string, ReactNode][] = [
  ['LIGHT', 'Light', <><circle cx="12" cy="12" r="4" /><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" /></>],
  ['DARK', 'Dark', <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" />],
  ['SYSTEM', 'Same as this device', <><rect x="3" y="4.5" width="18" height="12" rx="2" /><path d="M9 20h6M12 16.5V20" /></>],
];

/** Light, dark or follow the device, as three small icon buttons. */
export function ThemeSwitch({ value, onChange, disabled }: { value: ThemePreference; onChange: (theme: ThemePreference) => void; disabled?: boolean }) {
  return <div className="theme-switch" role="group" aria-label="Appearance">
    {THEMES.map(([theme, label, icon]) => <button key={theme} type="button" title={label} aria-label={label} aria-pressed={value === theme} disabled={disabled} onClick={() => onChange(theme)}>
      <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{icon}</svg>
    </button>)}
  </div>;
}
