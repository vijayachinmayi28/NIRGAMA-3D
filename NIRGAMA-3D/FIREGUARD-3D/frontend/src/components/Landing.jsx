export default function Landing({ buildings, samples, onLaunch, status, onRetry }) {
  const b = buildings[0];
  return (
    <div className="landing">
      <header className="hero">
        <div className="logo">NIRGAMA <span>3D</span></div>
        <h1>Intelligent Building Evacuation Digital Twin</h1>
        <p className="lead">Load a building, start a fire, watch real simulated occupants evacuate through stairs and exits,
          block routes, and let a tool-using decision agent test alternative strategies before recommending one.</p>
        {status !== 'open' && (
          <div className="callout warn">Backend {status === 'connecting' ? 'connecting…' : 'not reachable.'}{' '}
            {status === 'closed' && <button className="btn" onClick={onRetry}>Retry</button>}</div>
        )}
      </header>

      <section>
        <h2>1 · Choose a scenario</h2>
        <div className="cards">
          {samples.map((s) => (
            <button key={s.id} className="card" disabled={status !== 'open'} onClick={() => onLaunch(s)}>
              <b>{s.name}</b><span>{s.description}</span><em>Launch →</em>
            </button>
          ))}
          {samples.length === 0 && <div className="muted">No sample scenarios found.</div>}
        </div>
      </section>

      <section className="two">
        <div>
          <h2>Building</h2>
          {b ? (
            <div className="panel pad">
              <b>{b.name}</b>
              <p className="muted small">{b.description}</p>
              <p className="small">{b.floors} floors · {b.spaces} spaces · {b.exits} exits · {b.occupants} default occupants</p>
              <button className="btn" disabled title="Floor-plan / JSON upload is planned, not implemented yet">Upload building (planned)</button>
            </div>
          ) : <div className="muted">Loading building…</div>}
        </div>
        <div>
          <h2>How it works</h2>
          <ol className="steps">
            <li><b>Look</b> — rotate, zoom and switch floors in the 3D building.</li>
            <li><b>Break it</b> — place a fire and block exits, stairs or corridors.</li>
            <li><b>Watch</b> — occupants are simulated agents; queues form at doors and stairs.</li>
            <li><b>Ask the agent</b> — it simulates alternatives and recommends a strategy.</li>
            <li><b>Compare</b> — run what-if scenarios side by side and export the results.</li>
          </ol>
        </div>
      </section>
      <footer className="disclaimer">Research / education prototype. Fire and smoke are an illustrative model, not validated fire engineering,
        and this is not a certified life-safety tool. Algorithms available: Cellular Automata. Social Force, RVO and Continuum are planned.</footer>
    </div>
  );
}
