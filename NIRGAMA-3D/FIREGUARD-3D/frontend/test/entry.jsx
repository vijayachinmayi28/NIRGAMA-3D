// Test entry: exercises the scene and every React component against real engine messages.
import { renderToString } from 'react-dom/server';
import { BuildingScene } from '../src/scene/BuildingScene.js';
import Landing from '../src/components/Landing.jsx';
import Dashboard from '../src/components/Dashboard.jsx';
import AgentPanel from '../src/components/AgentPanel.jsx';
import ComparePanel from '../src/components/ComparePanel.jsx';
import Workspace from '../src/components/Workspace.jsx';
import fixture from './fixture.json';

export function runScene() {
  const container = { clientWidth: 800, clientHeight: 600, appendChild() {} };
  globalThis.document = { createElement: () => ({ getContext: () => ({ fillRect() {}, fillText() {} }), width: 0, height: 0 }) };
  globalThis.requestAnimationFrame = () => 1; globalThis.cancelAnimationFrame = () => {};
  const picks = [];
  const s = new BuildingScene(container, { onFloor: (...a) => picks.push(['floor', ...a]), onConnection: (g) => picks.push(['conn', g]) });
  s.setBuilding(fixture.init);
  s.update(fixture.init.frame);
  fixture.frames.forEach((f) => { s.update(f); s.render(); });
  const aliveMid = Array.from(s.alive).reduce((a, b) => a + b, 0);
  s.setView({ floor: 'F1', overlay: 'density' });
  s.setView({ floor: 'all', overlay: 'congestion', showRoutes: false });
  s.setView({ overlay: 'hazard', showRoutes: true, explode: 2 });
  s.update(fixture.final);
  s.render();
  s.dispose();
  return { agentsInLastFrame: fixture.frames[fixture.frames.length - 1].agents.length, floors: s.floorGroups.length, markers: Object.keys(s.markers).length, alive: aliveMid, expected: fixture.frames[fixture.frames.length - 1].agents.length };
}

export function renderAll() {
  const fg = { status: 'open', init: fixture.init, frame: fixture.frames[fixture.frames.length - 1], series: [[0, 0, 0], [5, 3, 0]],
    metrics: fixture.final.metrics, agent: fixture.agent, analysing: false, error: null, applied: null,
    send() {}, subscribe: () => () => {}, analyse() {}, reconnect() {}, clearError() {} };
  const sc = fixture.init.scenario;
  const out = {};
  out.landing = renderToString(<Landing buildings={[{ id: 'b', name: 'B', description: 'd', floors: 2, spaces: 18, exits: 4, occupants: 410 }]} samples={[{ id: 's', name: 'S', description: 'd' }]} onLaunch={() => {}} status="open" onRetry={() => {}} />);
  out.dashboard = renderToString(<Dashboard init={fg.init} frame={fg.frame} series={fg.series} metrics={fg.metrics} />);
  out.dashboardLive = renderToString(<Dashboard init={fg.init} frame={fg.frame} series={fg.series} metrics={null} />);
  out.agent = renderToString(<AgentPanel fg={fg} scenario={sc} />);
  out.agentEmpty = renderToString(<AgentPanel fg={{ ...fg, agent: null }} scenario={sc} />);
  out.compare = renderToString(<ComparePanel init={fg.init} scenario={sc} />);
  out.workspace = renderToString(<Workspace fg={fg} scenario={sc} setScenario={() => {}} configure={() => {}} samples={[{ id: 's', name: 'S', scenario: sc, building_id: 'b' }]} onHome={() => {}} />);
  return out;
}
