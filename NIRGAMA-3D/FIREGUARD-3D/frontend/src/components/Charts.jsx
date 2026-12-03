import { seriesPoints } from '../lib/logic.js';

export function EvacCurve({ series, total, curves, height = 110 }) {
  // curves: [{label, series, colour}] (comparison) or default single live series
  const list = curves || [{ label: 'Evacuated', series, colour: '#22d3ee' }];
  const tMax = Math.max(10, ...list.map((c) => (c.series.length ? c.series[c.series.length - 1][0] : 0)));
  const w = 300;
  return (
    <svg viewBox={`0 0 ${w} ${height + 18}`} className="chart" role="img" aria-label="Evacuation progress over time">
      <rect x="0" y="0" width={w} height={height} fill="rgba(255,255,255,0.03)" rx="6" />
      {[0.25, 0.5, 0.75].map((g) => <line key={g} x1="0" x2={w} y1={height * g} y2={height * g} stroke="rgba(255,255,255,0.07)" />)}
      {list.map((c, i) => (
        <polyline key={i} fill="none" stroke={c.colour} strokeWidth="2" points={seriesPoints(c.series, total, tMax, w, height)} />
      ))}
      <text x="2" y={height + 13} fill="#8b9bb4" fontSize="10">0 s</text>
      <text x={w - 2} y={height + 13} fill="#8b9bb4" fontSize="10" textAnchor="end">{Math.round(tMax)} s</text>
    </svg>
  );
}

export function Bar({ value, max, colour = '#22d3ee', label, right }) {
  const w = max > 0 ? Math.min(100, (100 * value) / max) : 0;
  return (
    <div className="barrow">
      <div className="barlabel"><span>{label}</span><span className="muted">{right}</span></div>
      <div className="bartrack"><div className="barfill" style={{ width: `${w}%`, background: colour }} /></div>
    </div>
  );
}
