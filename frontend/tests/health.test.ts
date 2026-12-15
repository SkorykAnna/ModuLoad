import { describe, expect, it, vi } from 'vitest';
import { checkHealth } from '../src/api/health';

describe('health contract', () => {
  it.each([{}, { status: 'alive' }, { status: 'ready', demo_mode: false }, null])(
    'rejects malformed or non-demo responses %j', async (payload) => {
      vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => payload }));
      expect((await checkHealth('ready', new AbortController().signal)).available).toBe(false);
    },
  );

  it('aborts a request that exceeds its local timeout', async () => {
    vi.useFakeTimers();
    try {
      vi.stubGlobal('fetch', vi.fn((_url: string, options: RequestInit) => new Promise((_resolve, reject) => {
        options.signal?.addEventListener('abort', () => reject(new Error('aborted')));
      })));
      const pending = checkHealth('live', new AbortController().signal);
      await vi.advanceTimersByTimeAsync(5000);
      expect((await pending).available).toBe(false);
    } finally { vi.useRealTimers(); }
  });
});
