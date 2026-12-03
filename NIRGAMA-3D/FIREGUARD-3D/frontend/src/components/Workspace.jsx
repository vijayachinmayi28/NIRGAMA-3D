import { useEffect, useRef, useState } from 'react';
import { BuildingScene } from '../scene/BuildingScene.js';
import Dashboard from './Dashboard.jsx';
import ComparePanel from './ComparePanel.jsx';
import AgentPanel from './AgentPanel.jsx';
import Help from './Help.jsx';
import { fmtTime, toggled } from '../lib/logic.js';

function SceneView({ fg, view, handlersRef }) {
  const ref = useRef(null);
  const sceneRef = useRef(null);
  useEffect(() => {
    const s = new BuildingScene(ref.current, {
      onFloor: (...a) => handlersRef.current.onFloor(...a),
      onConnection: (g) => handlersRef.current.onConnection(g),
    });
    sceneRef.current = s;
    const unsub = fg.subscribe((f, initMsg) => { if (!initMsg) s.update(f); });
    return () => { unsub(); s.dispose(); sceneRef.current = null; };
  }, []);
  useEffect(() => {
    const s = sceneRef.current;
    if (fg.init && s) { s.setView(view); s.setBuilding(fg.init); s.update(fg.init.frame); }
  }, [fg.init]);
  useEffect(() => { if (sceneRef.current) sceneRef.current.setView(view); }, [view]);
  return <div className="scene" ref={ref} />;
}

const REBUILD_KEYS = ['occupants', 'distribution', 'behaviour', 'seed'];

export default function Workspace({ fg, scenario, setScenario, configure, samples, onHome }) {
  const [tab, setTab] = useState('dashboard');
  const [tool, setTool] = useState('none');
  const [view, setView] = useState({ floor: 'all', overlay: 'hazard', explode: 1, showRoutes: true });
  const [speed, setSpeed] = useState(2);
  const [help, setHelp] = useState(() => { try { return !localStorage.getItem('fg_help'); } catch (_) { return true; } });
  const { init, frame } = fg;
  const handlersRef = useRef({});

  const closeHelp = () => { setHelp(false); try { localStorage.setItem('fg_help', '1'); } catch (_) { /* ignore */ } };
  useEffect(() => { fg.send({ type: 'speed', value: speed }); }, [speed, init]);

  if (!init || !frame || !scenario) return <div className="center muted">Loading scenario…</div>;
  const running = !!frame.running;
  const started = frame.t > 0;
  const blockedC = new Set(frame.blocked_connections || []);
  const blockedS = new Set(frame.blocked_spaces || []);

  const edit = (patch) => setScenario({ ...scenario, ...patch });
  const dirty = REBUILD_KEYS.some((k) => JSON.stringify(init.scenario[k]) !== JSON.stringify(scenario[k]));
  const apply = (sc = scenario) => { setTool('none'); configure(sc); };

  const placeFire = (floor, x, y) => {
    if (started) {
      fg.send({ type: 'ignite', floor, x, y });
      setScenario({ ...scenario, fire: { floor, x, y, start_time: Math.round(frame.t) } });
    } else {
      apply({ ...scenario, fire: { floor, x, y, start_time: 5 } });
    }
  };
  const setBlockedConn = (id, on) => {
    fg.send({ type: 'block_connection', id, blocked: on });
    setScenario({ ...scenario, blocked_connections: toggled(scenario.blocked_connections, id, on) });
  };
  const setBlockedSpace = (id, on) => {
    fg.send({ type: 'block_space', id, blocked: on });
    setScenario({ ...scenario, blocked_spaces: toggled(scenario.blocked_spaces, id, on) });
  };
  handlersRef.current = {
    onFloor: (floor, x, y) => { if (tool === 'fire') placeFire(floor, x, y); },
    onConnection: (gid) => { if (tool === 'block') setBlockedConn(gid, !blockedC.has(gid)); },
  };

  const gates = init.gates;
  const exits = gates.filter((g) => g.kind === 'exit');
  const stairs = gates.filter((g) => g.kind === 'stair' || g.kind === 'ramp');
  const corridors = init.building.spaces.filter((s) => s.type === 'corridor');
  const floors = init.grid.floors;

  return (
    <div className="workspace">
      <div className="topbar">
        <button className="link" onClick={onHome}>← NIRGAMA <b>3D</b></button>
        <span className="muted small ellipsis">{init.building.name} · {scenario.name}</span>
        <div className="spacer" />
        {!running && !frame.finished && !started && <button className="btn primary" onClick={() => fg.send({ type: 'start' })}>▶ Start</button>}
        {running && <button className="btn" onClick={() => fg.send({ type: 'pause' })}>⏸ Pause</button>}
        {!running && !frame.finished && started && <button className="btn primary" onClick={() => fg.send({ type: 'resume' })}>▶ Resume</button>}
        <button className="btn" onClick={() => apply()}>↺ Reset</button>
        <label className="small muted">Speed
          <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
            {[1, 2, 5, 10, 20].map((v) => <option key={v} value={v}>{v}×</option>)}
          </select></label>
        <span className="badge">{fmtTime(frame.t)}</span>
        <button className="btn" onClick={() => setHelp(true)}>?</button>
      </div>

      <div className="main">
        <aside className="left">
          <h3>Scenario</h3>
          <label>Preset
            <select value="" onChange={(e) => { const s = samples.find((x) => x.id === e.target.value); if (s) configure(s.scenario, s.building_id); }}>
              <option value="">Load a preset…</option>
              {samples.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select></label>
          <label>Occupants <b>{scenario.occupants === null ? `default (${init.frame.counts.total})` : scenario.occupants}</b>
            <input type="range" min="0" max="600" step="10" value={scenario.occupants === null ? 410 : scenario.occupants}
              onChange={(e) => edit({ occupants: Number(e.target.value) })} />
            <span className="check small"><input type="checkbox" checked={scenario.occupants === null}
              onChange={(e) => edit({ occupants: e.target.checked ? null : 300 })} /> use building default</span></label>
          <label>Distribution
            <select value={typeof scenario.distribution === 'string' ? scenario.distribution : 'default'} onChange={(e) => edit({ distribution: e.target.value })}>
              <option value="default">Building default</option><option value="uniform">Uniform by room area</option>
              <option value="ground">Ground floor only</option><option value="upper">Upper floor only</option>
            </select></label>
          <label>Occupant behaviour
            <select value={scenario.behaviour} onChange={(e) => edit({ behaviour: e.target.value })}>
              {Object.entries(init.behaviours).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select></label>
          <label>Seed <input type="number" value={scenario.seed} onChange={(e) => edit({ seed: Number(e.target.value) || 0 })} /></label>
          <button className={`btn ${dirty ? 'primary' : ''}`} onClick={() => apply()}>{dirty ? 'Apply changes (restart)' : 'Restart'}</button>

          <h3>Evacuation strategy</h3>
          <select value={scenario.strategy} onChange={(e) => { edit({ strategy: e.target.value }); fg.send({ type: 'set_strategy', strategy: e.target.value }); }}>
            {Object.entries(init.strategies).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
          </select>
          <p className="small muted">{init.strategies[scenario.strategy].description}</p>

          <h3>Emergency</h3>
          <div className="row gap wrap">
            <button className={`btn ${tool === 'fire' ? 'fire' : ''}`} onClick={() => setTool(tool === 'fire' ? 'none' : 'fire')}>🔥 Place fire</button>
            <button className={`btn ${tool === 'block' ? 'fire' : ''}`} onClick={() => setTool(tool === 'block' ? 'none' : 'block')}>⛔ Block route</button>
          </div>
          {tool === 'fire' && <p className="small hint">Click a floor in the 3D view. {started ? 'Ignites immediately.' : 'Ignites a few seconds after Start.'}</p>}
          {tool === 'block' && <p className="small hint">Click a door, exit or stair marker (or use the lists below).</p>}
          {scenario.fire && <p className="small">Fire: {scenario.fire.floor} at ({scenario.fire.x}, {scenario.fire.y}) m
            {!started && <button className="link" onClick={() => apply({ ...scenario, fire: null })}> clear</button>}</p>}

          <h4>Exits</h4>
          {exits.map((g) => <label key={g.id} className="check small"><input type="checkbox" checked={blockedC.has(g.id)} onChange={(e) => setBlockedConn(g.id, e.target.checked)} /> Block {g.name}</label>)}
          <h4>Stairs</h4>
          {stairs.map((g) => <label key={g.id} className="check small"><input type="checkbox" checked={blockedC.has(g.id)} onChange={(e) => setBlockedConn(g.id, e.target.checked)} /> Block {g.name}</label>)}
          <h4>Corridors</h4>
          {corridors.map((s) => <label key={s.id} className="check small"><input type="checkbox" checked={blockedS.has(s.id)} onChange={(e) => setBlockedSpace(s.id, e.target.checked)} /> Block {s.name}</label>)}

          <h4>Simulation algorithm</h4>
          <p className="small">✔ Cellular Automata (active)</p>
          <p className="small muted">Planned, not available: {Object.values(init.algorithms.planned).join(', ')}</p>
        </aside>

        <section className="centre">
          <SceneView fg={fg} view={view} handlersRef={handlersRef} />
          <div className="hud tl">
            <div className="seg">
              <button className={view.floor === 'all' ? 'on' : ''} onClick={() => setView({ ...view, floor: 'all' })}>All floors</button>
              {floors.map((f) => <button key={f.id} className={view.floor === f.id ? 'on' : ''} onClick={() => setView({ ...view, floor: f.id })}>{f.name}</button>)}
            </div>
            <div className="seg">
              {[['hazard', 'Hazard'], ['density', 'Density'], ['congestion', 'Congestion']].map(([k, l]) => (
                <button key={k} className={view.overlay === k ? 'on' : ''} onClick={() => setView({ ...view, overlay: k })}>{l}</button>))}
            </div>
            <label className="check small"><input type="checkbox" checked={view.showRoutes} onChange={(e) => setView({ ...view, showRoutes: e.target.checked })} /> Routes</label>
            <label className="small muted">Floor spacing <input type="range" min="0" max="3" step="0.25" value={view.explode} onChange={(e) => setView({ ...view, explode: Number(e.target.value) })} /></label>
          </div>
          {tool !== 'none' && <div className="hud banner">{tool === 'fire' ? 'Click a floor to place the fire' : 'Click a door / exit / stair to block or unblock it'}</div>}
          <div className="hud bl legend">
            <i style={{ background: '#4cc9f0' }} /> moving <i style={{ background: '#f7b32b' }} /> stairs <i style={{ background: '#9aa5b1' }} /> reacting <i style={{ background: '#ff3b30' }} /> affected
            <br /><i style={{ background: '#22c55e' }} /> exit <i style={{ background: '#38bdf8' }} /> door <i style={{ background: '#ef4444' }} /> blocked <i style={{ background: '#f97316' }} /> unsafe
          </div>
          {fg.error && <div className="hud error" onClick={fg.clearError}>⚠ {fg.error} (click to dismiss)</div>}
          {fg.status !== 'open' && <div className="hud error">Connection {fg.status}. <button className="btn" onClick={fg.reconnect}>Reconnect</button></div>}
        </section>

        <aside className="right">
          <div className="tabs">
            {[['dashboard', 'Dashboard'], ['compare', 'Compare'], ['agent', 'Agent']].map(([k, l]) => (
              <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l}</button>))}
          </div>
          {tab === 'dashboard' && <Dashboard init={init} frame={frame} series={fg.series} metrics={fg.metrics} />}
          {tab === 'compare' && <ComparePanel init={init} scenario={scenario} />}
          {tab === 'agent' && <AgentPanel fg={fg} scenario={scenario} />}
        </aside>
      </div>
      {help && <Help onClose={closeHelp} />}
    </div>
  );
}
