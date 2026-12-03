import { useEffect, useState } from 'react';
import Landing from './components/Landing.jsx';
import Workspace from './components/Workspace.jsx';
import { getJson, useFireguard } from './lib/useFireguard.js';

export default function App() {
  const fg = useFireguard();
  const [screen, setScreen] = useState('landing');
  const [buildings, setBuildings] = useState([]);
  const [samples, setSamples] = useState([]);
  const [scenario, setScenario] = useState(null);
  const [buildingId, setBuildingId] = useState(null);

  useEffect(() => {
    getJson('/api/buildings').then(setBuildings).catch(() => {});
    getJson('/api/samples').then(setSamples).catch(() => {});
  }, [fg.status]);

  // fill defaults the server added (seed, occupants, ...) without discarding local edits
  useEffect(() => { if (fg.init) setScenario((prev) => ({ ...fg.init.scenario, ...(prev || {}) })); }, [fg.init]);

  // configure(scenario) reuses the current building; configure(scenario, buildingId) switches
  const configure = (sc, bid) => {
    const id = bid || buildingId;
    setBuildingId(id);
    setScenario(sc);
    fg.send({ type: 'configure', building_id: id, scenario: sc });
  };
  const launch = (sample) => { setScreen('workspace'); configure(sample.scenario, sample.building_id); };

  if (screen === 'landing') return <Landing buildings={buildings} samples={samples} onLaunch={launch} status={fg.status} onRetry={fg.reconnect} />;
  return <Workspace fg={fg} scenario={scenario} setScenario={setScenario} configure={configure} samples={samples} onHome={() => setScreen('landing')} />;
}
