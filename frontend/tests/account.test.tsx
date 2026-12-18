import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { Identity } from '../src/api/client';
import { AccountMenu, initials } from '../src/components/AccountMenu';
import { ThemeSwitch } from '../src/components/ThemeSwitch';

const identity: Identity = { username: 'demo.admin', organization_id: 'o', organization_name: 'ModuLoad Demo', roles: ['OWNER'], csrf_token: 't', full_name: null, email: null };

describe('account menu', () => {
  it('builds avatar letters from the name, else the username', () => {
    expect(initials({ username: 'demo.admin', full_name: 'Anna Skoryk' })).toBe('AS');
    expect(initials({ username: 'demo.admin', full_name: null })).toBe('DA');
    expect(initials({ username: 'viewer', full_name: '' })).toBe('VI');
  });

  it('opens with the person, their roles and the account actions; Escape closes it', () => {
    const signOut = vi.fn();
    render(<AccountMenu identity={{ ...identity, full_name: 'Anna Skoryk', email: 'anna@example.com' }} onSignOut={signOut} busy={false} />);
    const trigger = screen.getByRole('button', { name: 'Account menu' });
    expect(trigger).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(trigger);
    expect(screen.getByText('Anna Skoryk')).toBeInTheDocument();
    expect(screen.getByText('anna@example.com')).toBeInTheDocument();
    expect(screen.getByText(/Owner · ModuLoad Demo/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Sign out' }));
    expect(signOut).toHaveBeenCalledOnce();
    fireEvent.click(trigger);
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('region', { name: 'Account' })).not.toBeInTheDocument();
  });

  it('theme buttons are icons with names', () => {
    const choose = vi.fn();
    render(<ThemeSwitch value="DARK" onChange={choose} />);
    expect(screen.getByRole('button', { name: 'Dark' })).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(screen.getByRole('button', { name: 'Light' }));
    expect(choose).toHaveBeenCalledWith('LIGHT');
  });
});
