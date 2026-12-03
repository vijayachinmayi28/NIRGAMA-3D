export default function Help({ onClose }) {
  return (
    <div className="overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2>Quick guide</h2>
        <ol className="steps">
          <li><b>Press Start.</b> Occupants (blue) walk to exits. Yellow = on stairs, grey = still reacting, red = caught by fire.</li>
          <li><b>Place fire:</b> choose “Place fire”, then click a floor in the 3D view. Before Start it ignites after a few seconds; during a run it ignites immediately.</li>
          <li><b>Block routes:</b> choose “Block route”, then click a door / exit / stair marker, or use the checklists. Red marker = blocked, orange = unsafe because of fire.</li>
          <li><b>Overlays:</b> Hazard (fire/smoke), Density (people/m²) or Congestion (cumulative waiting). Cyan lines show the current planned routes.</li>
          <li><b>Agent tab:</b> “Analyse situation” runs look-ahead simulations for each strategy and explains its recommendation. Apply it and watch the effect.</li>
          <li><b>Compare tab:</b> run nearest-exit vs capacity-aware routing, or save several scenarios and compare them.</li>
        </ol>
        <p className="disclaimer">Illustrative prototype; not validated fire engineering.</p>
        <button className="btn primary" onClick={onClose}>Got it</button>
      </div>
    </div>
  );
}
