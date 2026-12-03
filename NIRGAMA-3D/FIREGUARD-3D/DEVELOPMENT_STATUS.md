# NIRGAMA 3D — Development status and implementation audit

Repo folder is still `FIREGUARD-3D` (kept so nothing breaks); the product name is **NIRGAMA 3D**.
Audit date: 2026-12-03. Everything below was checked against the real files, not assumed.

## 1. What I verified in this session (sandbox: Python 3.12, Node 22, numpy only, NO network)
| Check | Result |
|---|---|
| `python -m engine.building` (validate both buildings) | OK, 0 errors / 0 warnings for the teaching block and the new mall |
| `python -m unittest discover -s tests -t .` | **100 tests run, OK, 5 skipped** (the 5 skipped are the FastAPI tests: `fastapi` is not installable offline). Takes ~165 s because the mall tests run the real engine 10+ times |
| Headless engine runs on the mall (638 occupants) | ~2 s per run; all 3 strategies complete; counts add up (evacuated + affected + remaining = total); deterministic per seed |

## 2. NOT verified (could not be run here) — run these first on your Windows laptop
1. `start.bat` end to end (the file itself says it was never executed on Windows).
2. FastAPI REST + WebSocket (`tests/test_api.py` skips here). `start.bat test` will run them once `pip install -r requirements.txt` has happened.
3. `npm install` + `npm run build` + frontend tests (`node --test`) — no npm registry access here, so esbuild/three/react were not installed.
4. Any real-browser rendering of the Three.js scene, including the new mall. The frontend tests use a Three.js **stub**, not the real package.
5. Whether the mall looks right in 3D (camera framing for a 60x35 m footprint, stair rendering between 3 floors).

## 3. Audit of the uploaded project
**Implemented and covered by passing tests:** building JSON schema + validator; per-floor movement grid with door/exit/stair gates and capacities; Cellular Automata crowd model (independent implementation, no T.R.A.G.I.C. code); fire + smoke model incl. stairwell rise; blocking of exits/stairs/doors/spaces; 3 routing strategies (`nearest`, `optimised`, `optimised_safe`) with dynamic re-planning; metrics (evacuation time, t90, mean time, exit utilisation, bottlenecks, density, smoke exposure); decision agent with fork-based look-ahead; CSV/JSON export; text report.
**Implemented, unverified here:** FastAPI REST/WebSocket; React UI (landing, workspace, dashboard, compare, agent panels); Three.js scene (floor selection, floor-spacing "explode", overlays, picking).
**Missing / partial vs. the master prompt (not built — do not claim in the demo):**
- Social Force, RVO, Continuum models (interface exists; only CA registered; UI lists them as "planned").
- Floor-plan image upload / building editor / PDF/DXF/IFC import.
- Accessibility-aware routing (schema has `accessible` flags only).
- PDF reports; evacuation replay; occupant-profile UI beyond behaviour presets; WebSocket tests in a real browser.
- Per-floor transparency slider and a room-click info panel: the scene has wall opacity fixed at 0.55 and picks floors/connections, not rooms. Needs work in `frontend/src/scene/BuildingScene.js`.
- docs requested by the prompt that do not exist yet: `routing-and-optimisation.md`, `decision-support-agent.md`, `floor-plan-import.md`, `testing.md`, `demo-guide.md`, `limitations-and-assumptions.md` (existing: `architecture.md`, `building-schema.md`, `simulation.md`, README, DEMO.md, NOTICE.md).
- Competitor comparison table (Pathfinder/AnyLogic/FDS/Revit) — needs web research, not done.

## 4. Changes made this session
- Added `tools/generate_mall.py` → `buildings/shopping_mall_three_floor.json` (3 floors, 36 spaces, 41 connections, 638 default occupants, 4 exits, 2 stairwells x 2 floor gaps, kiosks as obstacles). Synthetic and illustrative; widths/headcounts not code-checked.
- Added 3 mall scenarios to `scenarios/samples.json` and `tests/test_mall.py` (5 tests).
- Rebranded user-facing text FIREGUARD 3D → NIRGAMA 3D (README, UI, launcher, server, docs, package name, export file names). Internal identifiers (`useFireguard.js`, `fg_help` localStorage key, folder name) intentionally unchanged.
- README status table and DEMO.md updated. `frontend/test/fixture.json` still contains the old name in a note string; regenerate it with `tests/make_frontend_fixture.py` if you care.

## 5. Observed engine behaviour on the mall (single seed each — an observation, not a benchmark)
- Concourse fire, main + east exits blocked, seed 5: affected = 4 (nearest), 5 (optimised), 1 (optimised_safe).
- L1 fire near west stair, west G–L1 stair blocked, seed 5: all 638 evacuated under every strategy; completion 311.8 s / 309.0 s / 306.3 s.
Differences are small and one seed proves nothing; use multiple seeds before quoting any improvement.

## 6. Exact next steps (in order)
1. On Windows: `start.bat check` then `start.bat`. Fix whatever the launcher or API tests reveal.
2. Open the mall scenario in the browser; fix camera framing / stair rendering if needed.
3. Add room picking + info panel and a transparency slider in `BuildingScene.js` / `Workspace.jsx`.
4. Add a multi-seed batch comparison endpoint so claims about strategies are statistically meaningful.
5. Building editor + PNG floor-plan assisted import (manual tracing UI; do not claim auto-recognition).
6. Port T.R.A.G.I.C.'s SFM/RVO ideas only as independent implementations behind `CrowdModel.step`, each with its own tests.
7. Write the missing docs listed in section 3; research competitors before writing the comparison table.
