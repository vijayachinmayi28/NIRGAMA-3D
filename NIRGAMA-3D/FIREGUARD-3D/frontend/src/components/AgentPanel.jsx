import { fmtTime } from '../lib/logic.js';

export default function AgentPanel({ fg, scenario }) {
  const { agent, analysing, applied, frame, init } = fg;
  const labels = init ? init.strategies : {};
  const canAnalyse = !!init && !analysing;
  return (
    <div className="panel-body">
      <p className="small muted">
        The decision agent observes the live simulation, inspects hazards, evaluates route loads, then <b>forks the simulation</b> and
        runs a look-ahead for each strategy before recommending one. Every step is shown below. No external AI service is used.
      </p>
      <button className="btn primary" disabled={!canAnalyse} onClick={() => fg.analyse(200)}>
        {analysing ? 'Analysing (running look-ahead simulations)…' : 'Analyse situation'}
      </button>
      {agent && (
        <>
          <div className={`callout ${agent.keep_current ? '' : 'accent'}`}>
            <b>{agent.headline}</b>
            <span className="small muted"> (analysed at {fmtTime(agent.at_time_s)}, {agent.horizon_s}s look-ahead)</span>
          </div>
          <h4>Why</h4>
          <ul className="facts">{agent.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
          <h4>Strategies compared (real rollouts)</h4>
          <table className="tbl compact">
            <thead><tr><th>Strategy</th><th>Out</th><th>Affected</th><th>Exposed</th><th>90%</th></tr></thead>
            <tbody>
              {agent.candidates.map((c) => (
                <tr key={c.strategy} className={c.strategy === agent.recommended ? 'hl' : ''}>
                  <td>{labels[c.strategy] ? labels[c.strategy].label : c.strategy}{c.current ? ' (current)' : ''}</td>
                  <td>{c.evacuated}/{c.total}</td><td>{c.affected}</td><td>{c.occupants_exposed}</td>
                  <td>{c.time_90pct_s !== null ? fmtTime(c.time_90pct_s) : '–'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="row gap">
            <button className="btn primary" disabled={agent.keep_current || applied === agent.recommended}
              onClick={() => fg.send({ type: 'agent_apply', strategy: agent.recommended })}>
              {agent.keep_current ? 'Nothing to apply' : applied === agent.recommended ? 'Applied' : `Apply “${agent.recommended}”`}
            </button>
          </div>
          <h4>Agent trace</h4>
          <ol className="trace">
            {agent.trace.map((t) => (
              <li key={t.step}><code>{t.tool}</code>{t.args && t.args.strategy ? <span className="muted"> ({t.args.strategy})</span> : null}
                <div className="small muted">{t.summary}</div></li>
            ))}
          </ol>
        </>
      )}
    </div>
  );
}
