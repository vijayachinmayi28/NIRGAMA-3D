import { Bar, EvacCurve } from './Charts.jsx';
import { downloadText, fmtTime, pct } from '../lib/logic.js';
import { postJson } from '../lib/useFireguard.js';

const REASONS = { all_resolved: 'All occupants resolved', time_limit: 'Time limit reached', stalled: 'Stalled (no progress)' };

export default function Dashboard({ init, frame, series, metrics }) {
  if (!init || !frame) return <div className="panel-body muted">Load a scenario to see live analytics.</div>;
  const c = frame.counts;
  const gates = init.gates;
  const exits = gates.filter((g) => g.kind === 'exit');
  const unavailable = new Set([...(frame.blocked_connections || []), ...(frame.unsafe_connections || [])]);
  const blockedExits = exits.filter((g) => unavailable.has(g.id));
  const queues = Object.entries(frame.queues || {}).sort((a, b) => b[1] - a[1]).slice(0, 4);
  const name = (id) => (init.gates.find((g) => g.id === id) || { name: id }).name;
  const maxExit = Math.max(1, ...exits.map((g) => frame.exit_count[g.id] || 0));
  const status = frame.finished ? (REASONS[frame.finish_reason] || 'Finished') : frame.running ? 'Running' : frame.t > 0 ? 'Paused' : 'Ready';

  const exportAs = async (format) => {
    const text = await postJson(`/api/export?format=${format}`, { results: [metrics] });
    downloadText(`nirgama_report.${format}`, text, format === 'csv' ? 'text/csv' : 'application/json');
  };

  return (
    <div className="panel-body">
      <div className="kpis">
        <div className="kpi"><b>{c.total}</b><span>Total</span></div>
        <div className="kpi good"><b>{c.evacuated}</b><span>Evacuated</span></div>
        <div className="kpi"><b>{c.remaining}</b><span>Remaining</span></div>
        <div className="kpi bad"><b>{c.affected}</b><span>Affected</span></div>
      </div>
      <div className="progress"><div style={{ width: `${pct(c.evacuated, c.total)}%` }} /></div>
      <div className="row between small"><span>{pct(c.evacuated, c.total)}% evacuated · {c.in_stairs} on stairs</span>
        <span className="badge">{status} · {fmtTime(frame.t)}</span></div>

      <h4>Evacuation progress</h4>
      <EvacCurve series={series} total={c.total} />

      <h4>Hazards &amp; availability</h4>
      <ul className="facts">
        <li>Fire: <b className={frame.fire_started ? 'bad-t' : ''}>{frame.fire_started ? 'active (illustrative model)' : 'none'}</b></li>
        <li>Unsafe connections (fire): <b>{(frame.unsafe_connections || []).length}</b></li>
        <li>Exits available: <b>{exits.length - blockedExits.length}</b> / {exits.length}
          {blockedExits.length ? <span className="muted"> — blocked: {blockedExits.map((g) => g.name).join(', ')}</span> : null}</li>
      </ul>

      <h4>Exit utilisation</h4>
      {exits.map((g) => (
        <Bar key={g.id} label={g.name} value={frame.exit_count[g.id] || 0} max={maxExit}
          right={`${frame.exit_count[g.id] || 0} out · ${g.capacity_pps}/s${unavailable.has(g.id) ? ' · BLOCKED' : ''}`}
          colour={unavailable.has(g.id) ? '#ef4444' : '#22c55e'} />
      ))}

      <h4>Bottlenecks (peak queue within 3 m)</h4>
      {queues.length === 0 ? <p className="muted small">No queues yet.</p> : queues.map(([id, q]) => (
        <Bar key={id} label={name(id)} value={q} max={Math.max(...queues.map((x) => x[1]))} colour="#f59e0b" right={`${q} waiting`} />
      ))}

      {metrics && (
        <>
          <h4>Run summary</h4>
          <table className="tbl">
            <tbody>
              <tr><td>Evacuation time</td><td>{metrics.evacuation_time_s !== null ? `${fmtTime(metrics.evacuation_time_s)} (${metrics.evacuation_time_s}s)` : 'not completed'}</td></tr>
              <tr><td>90% evacuated at</td><td>{metrics.time_90pct_s !== null ? fmtTime(metrics.time_90pct_s) : '–'}</td></tr>
              <tr><td>Mean exit time</td><td>{metrics.mean_evacuation_time_s !== null ? `${metrics.mean_evacuation_time_s}s` : '–'}</td></tr>
              <tr><td>Peak local density</td><td>{metrics.peak_density_p_m2} people/m²</td></tr>
              <tr><td>Occupants with smoke exposure ≥ 1 s</td><td>{metrics.hazard.occupants_exposed}</td></tr>
              <tr><td>Total smoke exposure</td><td>{metrics.hazard.total_smoke_exposure_s} smoke·s</td></tr>
              <tr><td>Top bottleneck</td><td>{metrics.bottlenecks[0] ? `${metrics.bottlenecks[0].name} (${metrics.bottlenecks[0].wait_agent_seconds} agent·s)` : '–'}</td></tr>
            </tbody>
          </table>
          <div className="row gap"><button className="btn" onClick={() => exportAs('csv')}>Export CSV</button>
            <button className="btn" onClick={() => exportAs('json')}>Export JSON</button></div>
        </>
      )}
      <p className="disclaimer">Fire/smoke are an illustrative model, not validated fire engineering. Capacities and speeds are stated assumptions.</p>
    </div>
  );
}
