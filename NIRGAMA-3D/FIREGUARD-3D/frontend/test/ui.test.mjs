import test from 'node:test';
import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const stub = resolve(here, 'three-stub.mjs');

async function load() {
  const out = join(mkdtempSync(join(tmpdir(), 'fg-ui-')), 'entry.mjs');
  await build({
    entryPoints: [resolve(here, 'entry.jsx')], bundle: true, platform: 'node', format: 'esm', outfile: out,
    jsx: 'automatic', loader: { '.js': 'jsx', '.jsx': 'jsx' }, logLevel: 'silent',
    alias: { three: stub, 'three/addons/controls/OrbitControls.js': stub },
    banner: { js: "import { createRequire as __cr } from 'node:module'; const require = __cr(import.meta.url);" },
  });
  return import(pathToFileURL(out).href);
}

test('3D scene builds the building and consumes real simulation frames', async () => {
  const m = await load();
  const r = m.runScene();
  assert.equal(r.floors, 2);
  assert.ok(r.markers >= 23);
  assert.ok(r.alive > 0, 'agents tracked from frames');
  assert.equal(r.alive, r.expected, 'scene tracks exactly the agents in the latest frame');
});

test('every React component renders with real engine data', async () => {
  const m = await load();
  const html = m.renderAll();
  assert.match(html.landing, /Intelligent Building Evacuation Digital Twin/);
  assert.match(html.dashboard, /Exit utilisation/);
  assert.match(html.dashboard, /Run summary/);
  assert.match(html.dashboardLive, /Bottlenecks/);
  assert.match(html.agent, /Agent trace/);
  assert.match(html.agentEmpty, /Analyse situation/);
  assert.match(html.compare, /nearest vs optimised/);
  assert.match(html.workspace, /Evacuation strategy/);
  assert.match(html.workspace, /Cellular Automata/);
});
