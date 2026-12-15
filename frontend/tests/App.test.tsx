import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { HealthPanel } from '../src/components/HealthPanel';

describe('foundation overview', () => {
  it('shows live backend and unavailable database, then recovers on retry', async () => {
    let databaseReady = false;
    const fetchMock = vi.fn(async (url: string) => {
      const ready = url.endsWith('/ready');
      return {
        ok: !ready || databaseReady,
        json: async () => ({ status: ready ? 'ready' : 'alive', demo_mode: true }),
      };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<HealthPanel />);
    expect(screen.getByRole('button', { name: 'Checking…' })).toBeDisabled();
    expect(await screen.findByText('Unavailable')).toBeInTheDocument();
    expect(screen.getByText('Backend is running.')).toBeInTheDocument();
    databaseReady = true;
    fireEvent.click(screen.getByRole('button', { name: 'Check again' }));
    await waitFor(() => expect(screen.getAllByText('Ready')).toHaveLength(2));
    expect(fetchMock).toHaveBeenCalledTimes(4);
  });

  it('shows actionable failures when backend cannot be reached', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('private internal detail')));
    render(<HealthPanel />);
    expect(await screen.findByText(/Backend is unavailable/)).toBeInTheDocument();
    expect(screen.queryByText(/private internal detail/)).not.toBeInTheDocument();
    expect(screen.getAllByText('Unavailable')).toHaveLength(2);
  });
});
