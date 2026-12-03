import { useState } from 'react';
import { EvacCurve } from './Charts.jsx';
import { bestIndex, deltaPct, downloadText, fmtTime, scenarioTitle } from '../lib/logic.js';
import { postJson } from '../lib/useFireguard.js';

const COLOURS = ['#22d3ee', '#f59e0b', '#a78bfa', '#34d399', '#f472b6', '#60a5fa'];
const ROWS = [
  ['Evacuation time (s)', (m) => m.evacuation_time_s, true],
  ['90% evacuated (s)', (m) => m.time_90pct_s, true],
  ['Evacuated', (m) => m.evacuated, false],
  ['Affected by fire', (m) => m.affected, true],
  ['Exposed occupants', (m) => m.hazard.occupants_exposed, true],
  ['Peak density (p/m²)', (m) => m.peak_density_p_m2, true],
  ['Worst bottleneck (agent·s)', (m) => (m.bottlenecks[0] ? m.bottlenecks[0].wait_agent_seconds : 0), true],
];

export default function ComparePanel({ init, scenario }) {
  const [saved, setSaved] = useState([]);
  const [results, setResults] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  if (!init) return <div className="panel-body muted">Load a scenario first.</div>;
  const bid = init.building.id;

  const run = async (items) => {
    setBusy(true); setErr(null);
    try {
      const body = JSON.stringify({ building_id: bid, scenarios: items.map((i) => i.scenario) });
      const r = JSON.parse(await postJson('/api/compare', JSON.parse(body)));
      setResults(r.results.map((m, i) => ({ ...m, label: items[i].label })));
    } catch (e) { setErr(String(e.message || e)); } finally { setBusy(false); }
  };
  const quick = () => run([
    { label: 'Baseline: nearest exit', scenario: { ...scenario, strategy: 'nearest', name: 'Baseline: nearest exit' } },
    { label: 'Optimised: capacity-aware', scenario: { ...scenario, strategy: 'optimised', name: 'Optimised: capacity-aware' } },
  ]);
  const save = () => setSaved((s) => [...s, { label: `${scenario.name || 'Scenario'} #${s.length + 1} — ${scenarioTitle(scenario)}`, scenario: JSON.parse(JSON.stringify(scenario)), on: true }]);
  const toggle = (i) => setSaved((s) => s.map((x, k) => (k === i ? { ...x, on: !x.on } : x)));
  const runSaved = () => run(saved.filter((s) => s.on).map((s) => ({ label: s.label, scenario: { ...s.scenario, name: s.label } })));
  const exportAs = async (format) => {
    const text = await postJson(`/api/export?format=${format}`, { results });
    downloadText(`nirgama_comparison.${format}`, text, format === 'csv' ? 'text/csv' : 'application/json');
  };

  return (
    <div className="panel-body">
      <p className="small muted">Each run is a full headless simulation with the same seed, so differences come from the scenario, not luck.</p>
      <div className="row gap wrap">
        <button className="btn primary" disabled={busy} onClick={quick}>Compare nearest vs optimised (current scenario)</button>
        <button className="btn" disabled={busy} onClick={save}>Save current scenario</button>
      </div>
      {saved.length > 0 && (
        <>
          <h4>Saved scenarios</h4>
          {saved.map((s, i) => (
            <label key={i} className="check small"><input type="checkbox" checked={s.on} onChange={() => toggle(i)} /> {s.label}</label>
          ))}
          <button className="btn" disabled={busy || saved.filter((s) => s.on).length < 1} onClick={runSaved}>Run selected</button>
        </>
      )}
      {busy && <p className="muted">Running simulations…</p>}
      {err && <p className="bad-t">{err}</p>}
      {results && (
        <>
          <h4>Results</h4>
          <div className="scroll-x">
            <table className="tbl compact">
              <thead><tr><th></th>{results.map((m, i) => <th key={i} style={{ color: COLOURS[i % 6] }}>{m.label.split(' — ')[0]}</th>)}</tr></thead>
              <tbody>
                {ROWS.map(([name, get, low]) => {
                  const vals = results.map(get);
                  const best = bestIndex(vals, low);
                  return (
                    <tr key={name}><td>{name}</td>
                      {vals.map((v, i) => (
                        <td key={i} className={i === best && results.length > 1 && new Set(vals).size > 1 ? 'best' : ''}>
                          {v === null ? '–' : v}
                          {i > 0 && deltaPct(vals[0], v) !== null && v !== vals[0] ? <span className="muted small"> ({deltaPct(vals[0], v) > 0 ? '+' : ''}{deltaPct(vals[0], v)}%)</span> : null}
                        </td>
                      ))}</tr>
                  );
                })}
                <tr><td>Exit utilisation</td>{results.map((m, i) => (
                  <td key={i} className="small">{m.exit_utilisation.map((e) => `${e.connection.replace('ex_', '')}:${e.evacuated}`).join(' ')}</td>))}</tr>
              </tbody>
            </table>
          </div>
          <h4>Evacuation curves</h4>
          <EvacCurve total={results[0].total} curves={results.map((m, i) => ({ label: m.label, series: m.series, colour: COLOURS[i % 6] }))} />
          <p className="small muted">“–” = not completed within the run. Δ is relative to the first column. Best value highlighted.</p>
          <div className="row gap"><button className="btn" onClick={() => exportAs('csv')}>Export CSV</button>
            <button className="btn" onClick={() => exportAs('json')}>Export JSON</button></div>
        </>
      )}
    </div>
  );
}
