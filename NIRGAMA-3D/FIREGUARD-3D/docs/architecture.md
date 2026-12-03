# Architecture

## Layers (each importable and testable on its own)
| Layer | Package | Responsibility |
|---|---|---|
| Building model | `engine/building` | JSON schema validation, geometry, connectivity graph queries |
| Movement grid | `engine/sim/grid.py` | Rasterises each floor from the polygons (cell = `grid.cell_size_m`), marks obstacles, derives **gates** (cells on both sides of every door/opening/exit, stair landing zones), wall segments for rendering. Cells of different spaces connect only through gates. |
| Hazards | `engine/sim/hazard.py` | Illustrative fire + smoke on the grids; smoke passes doors and rises through stairs |
| Routing | `engine/sim/routing.py` | Dijkstra over the space/connection graph; strategies = cost weights (`engine/sim/scenario.py`) |
| Crowd models | `engine/sim/crowd.py` | `CrowdModel.step(sim, dt)` interface; `CellularAutomata` is the only registered model |
| Orchestrator | `engine/sim/simulation.py` | Spawns occupants, advances hazard → routing → crowd model, metrics, frames, `fork()` |
| Decision agent | `engine/agent.py` | Tool-based observe/inspect/evaluate/simulate/recommend loop |
| Session | `server/session.py` | The WebSocket protocol, free of any web framework (unit-tested directly) |
| API | `server/app.py` | Thin FastAPI wrapper: REST + `/ws` + static frontend |
| Frontend | `frontend/src` | React UI; `scene/BuildingScene.js` renders the building and the streamed simulation state with Three.js |

The frontend never computes results: every position, count and chart comes from the Python engine over the WebSocket
(`frame` messages) or REST (`/api/compare`). The building JSON feeds both the engine (grids, gates) and the 3D view (walls come
from the same grid cells where agents cannot walk, so visuals and movement agree).

## Data flow
`configure` → server builds `Simulation` → `init` (building, gates, walls, first frame) → `start` → server loop advances
`speed × wall-time` of simulation and streams `frame`s (agent positions each frame; fire/smoke/density/congestion grids and route
summary about once per simulated second). Live commands (`ignite`, `block_*`, `set_strategy`, `agent_*`) mutate or query the same simulation.

## Swappable algorithms
A model implements `step(sim, dt)` using the shared state (`sim.agents`, `sim.occ`, gate tokens, `sim.get_field`, route per agent) and is added to
`MODELS`. The scenario's `algorithm` field selects it, and unavailable algorithms are rejected by validation (tested).
SFM, RVO and Continuum are **not** implemented and are listed in the UI as planned only.

## Decision agent
Tools: `observe_state`, `inspect_hazards`, `evaluate_routes(strategy)`, `simulate_strategy(strategy, horizon)`.
`simulate_strategy` forks the live simulation (deep copy including RNG state) and runs it forward, so the look-ahead is the same
model that will run live: applying the recommended strategy reproduces the predicted result exactly (tested via `fork` equivalence).
Candidates are ranked by (people out within the horizon, affected, exposed, completion time). The reasons and the full tool trace are returned to the UI.
