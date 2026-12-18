import { fireEvent, render, screen, within } from '@testing-library/react';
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

describe('main menu under the logo', () => {
  it('opens a grouped panel, closes with Escape, and can be pinned as a bar', async () => {
    const { MainMenu, PinnedBar, menuGroups } = await import('../src/components/MainMenu');
    const owner = { ...identity, roles: ['OWNER'] };
    expect(menuGroups(owner, 2).map(group => group.title)).toEqual(['Operations', 'Directories', 'Administration']);
    expect(menuGroups({ ...identity, roles: ['HR'] }, 0).map(group => group.title)).toEqual(['Operations', 'Directories']);
    const pin = vi.fn();
    render(<MainMenu identity={owner} page="shipments" pending={2} pinned={false} onPin={pin} />);
    const trigger = screen.getByRole('button', { name: 'Menu' });
    fireEvent.click(trigger);
    const nav = screen.getByRole('navigation', { name: 'Main navigation' });
    expect(nav).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Shipments' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('button', { name: 'Approvals 2 waiting' })).toBeInTheDocument();
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('navigation', { name: 'Main navigation' })).not.toBeInTheDocument();
    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole('button', { name: 'Pin as a bar under the header' }));
    expect(pin).toHaveBeenCalledWith(true);
    render(<PinnedBar identity={owner} page="fleet" pending={0} onPin={pin} />);
    const bar = screen.getByRole('navigation', { name: 'Pinned menu' });
    fireEvent.click(within(bar).getByRole('button', { name: 'Directories' }));
    expect(within(bar).getByRole('button', { name: 'Company Fleet' })).toHaveAttribute('aria-current', 'page');
    fireEvent.click(within(bar).getByRole('button', { name: 'Unpin the menu bar' }));
    expect(pin).toHaveBeenLastCalledWith(false);
  });
});
