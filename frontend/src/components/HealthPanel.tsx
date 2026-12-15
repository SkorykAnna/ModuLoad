import { useEffect, useState } from 'react';
import { checkHealth, type HealthResult } from '../api/health';

export function HealthPanel() {
  const [attempt, setAttempt] = useState(0);
  const [results, setResults] = useState<{ live: HealthResult; ready: HealthResult } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    Promise.all([checkHealth('live', controller.signal), checkHealth('ready', controller.signal)])
      .then(([live, ready]) => { if (!controller.signal.aborted) setResults({ live, ready }); });
    return () => controller.abort();
  }, [attempt]);
  return <section className="panel" aria-labelledby="health-heading">
    <div className="panel-heading"><h2 id="health-heading">Service status</h2>
      <button onClick={() => { setResults(null); setAttempt(value => value + 1); }} disabled={!results}>{results ? 'Check again' : 'Checking…'}</button>
    </div>
    <div aria-live="polite" aria-busy={!results}>{(['live', 'ready'] as const).map(kind =>
      <div className="health-row" key={kind}><div><h3>{kind === 'live' ? 'Backend' : 'Database'}</h3><p>{results?.[kind].message ?? 'Checking local service…'}</p></div>
        <span className={`status ${!results ? 'pending' : results[kind].available ? 'available' : 'unavailable'}`}>{!results ? 'Checking' : results[kind].available ? 'Ready' : 'Unavailable'}</span>
      </div>)}</div>
  </section>;
}
