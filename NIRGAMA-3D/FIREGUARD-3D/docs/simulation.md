# Simulation model and assumptions

All numbers below are **assumptions chosen for a demonstration**, not validated engineering data. They live in the named constants shown.

## Time and space
- Fixed step `DT = 0.25 s`; hazard step every 1 s; cell size from the building (`grid.cell_size_m`, sample 0.5 m); one occupant per cell.

## Crowd (Cellular Automata)
- Each tick agents accumulate a movement budget `speed × dt / cell_size`; they step to a free Moore-neighbourhood cell that lowers the
  cost-to-go field of their next gate (no corner cutting; occasional sidestep to relieve jams). Random update order from a seeded RNG.
- Speed profiles (`PROFILES`): adult 70% 1.30 m/s, child 10% 1.00, elderly 20% 0.85 (± sd). Behaviour presets (`BEHAVIOURS`): guided (delay 1–5 s),
  mixed (2–15 s), panic (0–3 s, speed ×1.2). Smoke slows movement by up to 60%.
- Capacity: every connection has a token bucket refilled at its flow capacity (people/s). Derived default: `1.3 × (width − 0.3 m)` for doors/openings/exits,
  `1.0 × (width − 0.3 m)` for stairs (`DOOR_FLOW_PPS_PER_M`, `STAIR_FLOW_PPS_PER_M`, `EDGE_LAYER_M`); override with `flow_capacity_pps` in the JSON.
- Stairs: timed transfer of `length_m / (0.7 m/s × speed factor)` between landing points on two floors; arrival waits if the landing is full.

## Fire and smoke (illustrative)
- Fire: stochastic spread to same-space neighbours (`FIRE_SPREAD_CELLS_PER_S = 0.07`, reduced across doors), intensity grows 0.05/s.
  Cells with intensity ≥ 0.3 are impassable; occupants in cells ≥ 0.5 become "affected" and stop.
- Smoke: produced by burning cells, diffuses within a space and through doors, rises through stairwells, slight decay.
- Connections whose gate cells burn become "unsafe" and are removed from routing.
- No heat release rate, ventilation, buoyancy, toxicity or structural effects. Do not interpret outputs as fire-engineering predictions.

## Routing and strategies
Route = list of connections to an exit, found by Dijkstra from the agent's current position over travel time:
walking distance / speed + door/stair crossing time + strategy terms.
| Strategy | Congestion term (`w_cong`) | Hazard term (`w_haz`) | Re-planning |
|---|---|---|---|
| `nearest` | 0 | 0 (only blocked/fire-blocked connections are avoided) | on events only |
| `optimised` | 1 × projected drain time `assigned/capacity` | 1 × (smoke + fire-proximity penalty) | every 4 s and on events |
| `optimised_safe` | 1 | 3 | every 4 s and on events |

Agents are assigned in order of distance to the nearest exit so earlier assignments load the connections first (greedy load balancing).
Events that trigger re-planning: ignition, blocking/unblocking, a connection becoming fire-blocked, strategy change.

## Metrics
Evacuation time (last person out, only if all evacuated), time to 90% out, mean exit time, per-exit counts and shares, peak queue within 3 m of each gate,
cumulative waiting seconds per connection (bottleneck ranking), peak local density (3×3 cells), smoke exposure (smoke-intensity × seconds per occupant;
"exposed" = ≥ 1 smoke·s), affected-by-fire count. Density and congestion heatmaps are rendered from the same grids.
