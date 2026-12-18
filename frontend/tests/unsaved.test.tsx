import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Identity } from '../src/api/client';
import { navigate } from '../src/app/navigation';
import { confirmDiscard, unsavedLabels, useUnsavedChanges } from '../src/app/unsaved';
import { AccountPage } from '../src/components/AccountPage';
import { TraitsEditor } from '../src/components/TraitsEditor';

const identity: Identity = { username: 'demo.admin', organization_id: 'o', organization_name: 'ModuLoad Demo', roles: ['OWNER'], csrf_token: 't', full_name: 'Anna', email: null };

function Editor({ label }: { label: string }) {
  const [text, setText] = useState('');
  const markClean = useUnsavedChanges(label, text !== '');
  return <><input aria-label={label} value={text} onChange={e => setText(e.target.value)} /><button onClick={() => { markClean(); navigate('trips'); }}>Save {label}</button></>;
}

afterEach(() => { vi.restoreAllMocks(); window.location.hash = '#/overview'; });

describe('unsaved changes guard', () => {
  it('asks once for every dirty editor, keeps the page when declined and leaves when accepted', () => {
    window.location.hash = '#/overview';
    render(<><Editor label="the record" /><Editor label="the load plan" /></>);
    fireEvent.change(screen.getByLabelText('the record'), { target: { value: 'x' } });
    fireEvent.change(screen.getByLabelText('the load plan'), { target: { value: 'y' } });
    expect(unsavedLabels()).toEqual(['the record', 'the load plan']);
    const ask = vi.spyOn(window, 'confirm').mockReturnValue(false);
    let moved = true;
    act(() => { moved = navigate('shipments'); });
    expect(moved).toBe(false);
    expect(ask).toHaveBeenCalledTimes(1);
    expect(ask.mock.calls[0][0]).toContain('the record, the load plan');
    expect(window.location.hash).toBe('#/overview');
    expect(screen.getByLabelText('the record')).toHaveValue('x'); // the draft stays
    ask.mockReturnValue(true);
    act(() => { moved = navigate('shipments'); });
    expect(moved).toBe(true);
  });

  it('warns on reload or closing the tab only while something is unsaved', () => {
    render(<Editor label="the profile" />);
    const clean = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(clean);
    expect(clean.defaultPrevented).toBe(false);
    fireEvent.change(screen.getByLabelText('the profile'), { target: { value: 'x' } });
    const dirty = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(dirty);
    expect(dirty.defaultPrevented).toBe(true);
  });

  it('a successful save navigates without a prompt', () => {
    const ask = vi.spyOn(window, 'confirm');
    render(<Editor label="the shipment" />);
    fireEvent.change(screen.getByLabelText('the shipment'), { target: { value: 'x' } });
    act(() => { fireEvent.click(screen.getByRole('button', { name: 'Save the shipment' })); });
    expect(ask).not.toHaveBeenCalled();
    expect(window.location.hash).toBe('#/trips');
  });

  it('sign out and internal tabs use the same question', () => {
    render(<Editor label="the contact form" />);
    fireEvent.change(screen.getByLabelText('the contact form'), { target: { value: 'x' } });
    vi.spyOn(window, 'confirm').mockReturnValue(false);
    expect(confirmDiscard()).toBe(false);
    expect(window.dispatchEvent(new Event('moduload:before-navigate', { cancelable: true }))).toBe(false);
  });

  it('a capabilities editor is dirty after an edit, and a failed save keeps what was typed', async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.includes('/feature-definitions')) return { ok: true, status: 200, json: async () => [{ code: 'LIFTGATE', label: 'Liftgate', scope: 'VEHICLE', value_type: 'PRESENCE', allowed_values: null, number_label: null, supports_strength: false, requires_note: false, help_text: null }] };
      if (init?.method === 'PUT') return { ok: false, status: 409, json: async () => ({ code: 'STALE_VERSION', message: 'Changed by someone else.' }) };
      return { ok: true, status: 200, json: async () => [] };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<TraitsEditor scope="VEHICLE" target="vehicle:v1" identity={identity} writable title="Equipment on board" intro="" />);
    await screen.findByText('Liftgate');
    fireEvent.click(screen.getByRole('button', { name: 'Yes' }));
    expect(unsavedLabels()).toEqual(['equipment on board']);
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Changed by someone else.');
    expect(screen.getByRole('button', { name: 'Yes' })).toHaveAttribute('aria-pressed', 'true');
    expect(unsavedLabels()).toEqual(['equipment on board']);
  });

  it('the profile form is dirty until saved', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ ...identity, full_name: 'Anna Skoryk' }) })));
    render(<AccountPage identity={identity} onChanged={() => undefined} />);
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'Anna Skoryk' } });
    expect(unsavedLabels()).toEqual(['your profile']);
    fireEvent.click(screen.getByRole('button', { name: 'Save profile' }));
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Profile saved.'));
  });
});
