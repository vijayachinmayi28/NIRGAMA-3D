import test from 'node:test';
import assert from 'node:assert/strict';
import { fmtTime, pct, decodeB64, toWorld, fromWorld, explodedY, fillOverlay, deltaPct, bestIndex,
         seriesPoints, toggled, scenarioTitle } from '../src/lib/logic.js';

test('fmtTime', () => { assert.equal(fmtTime(65), '1:05'); assert.equal(fmtTime(null), '–'); });
test('pct', () => { assert.equal(pct(1, 4), 25); assert.equal(pct(1, 0), 0); });
test('decodeB64 round trip', () => {
  const b64 = Buffer.from([0, 1, 2, 255]).toString('base64');
  assert.deepEqual(Array.from(decodeB64(b64)), [0, 1, 2, 255]);
});
test('world mapping is invertible', () => {
  const c = [20, 10];
  const [wx, wz] = toWorld(5, 3, c);
  assert.deepEqual(fromWorld(wx, wz, c), [5, 3]);
});
test('explodedY', () => { assert.equal(explodedY(0, 3.6, 2), 0); assert.equal(explodedY(3.6, 3.6, 2), 5.6); });
test('overlay colours', () => {
  const f = { fire: new Uint8Array([0, 255, 0]), smoke: new Uint8Array([0, 0, 200]),
              density: new Uint8Array(3), congestion: new Uint8Array(3) };
  const out = fillOverlay('hazard', f, 1, 3, new Uint8Array(12));
  assert.equal(out[3], 0);                 // empty cell transparent
  assert.ok(out[7] > 0 && out[4] === 255); // fire cell is red and visible
  assert.ok(out[11] > 0 && out[8] < 200);  // smoke cell grey and visible
  const d = fillOverlay('density', { ...f, density: new Uint8Array([0, 255, 100]) }, 1, 3, new Uint8Array(12));
  assert.ok(d[7] > 0 && d[3] === 0);
});
test('comparisons', () => {
  assert.equal(deltaPct(100, 90), -10);
  assert.equal(deltaPct(0, 5), null);
  assert.equal(bestIndex([5, null, 3]), 2);
  assert.equal(bestIndex([5, 7, 3], false), 1);
});
test('seriesPoints', () => {
  assert.equal(seriesPoints([[0, 0], [10, 5]], 10, 10, 100, 50), '0.0,50.0 100.0,25.0');
  assert.equal(seriesPoints([], 10, 10, 100, 50), '');
});
test('toggled', () => { assert.deepEqual(toggled(['b'], 'a', true), ['a', 'b']); assert.deepEqual(toggled(['a'], 'a', false), []); });
test('scenarioTitle', () => {
  assert.equal(scenarioTitle({ strategy: 'optimised_safe', fire: { floor: 'F0' }, blocked_connections: ['x'], occupants: 100 }),
    'optimised safe, fire @ F0, 1 blocked, 100 occ.');
});
