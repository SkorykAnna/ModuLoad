export type HealthResult = { available: boolean; message: string };

export async function checkHealth(
  kind: 'live' | 'ready',
  signal: AbortSignal,
): Promise<HealthResult> {
  const timeout = new AbortController();
  const abort = () => timeout.abort();
  signal.addEventListener('abort', abort, { once: true });
  if (signal.aborted) abort();
  const timer = setTimeout(abort, 5000);
  try {
    const response = await fetch(`/api/v1/health/${kind}`, {
      signal: timeout.signal, cache: 'no-store',
    });
    if (!response.ok) throw new Error('Health unavailable');
    const data: unknown = await response.json();
    if (typeof data !== 'object' || data === null || !('status' in data)
      || data.status !== (kind === 'live' ? 'alive' : 'ready')
      || !('demo_mode' in data) || data.demo_mode !== true) {
      throw new Error('Unexpected health response');
    }
    return {
      available: true,
      message: kind === 'live' ? 'Backend is running.' : 'Database and baseline migration are ready.',
    };
  } catch {
    return {
      available: false,
      message: kind === 'live'
        ? 'Backend is unavailable. Start the local backend and retry.'
        : 'Database readiness could not be confirmed. Check the backend, PostgreSQL, and migrations.',
    };
  } finally {
    clearTimeout(timer);
    signal.removeEventListener('abort', abort);
  }
}
