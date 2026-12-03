# Building JSON schema (version 0.1.0)

One file describes the **static building**. It is the single source of truth: the simulation
engine derives its graph and per-floor grids from it, and the 3D frontend extrudes the same
polygons. Scenario data (fire, blocked exits, occupant profiles, strategy) will live in separate
scenario files that reference ids from this file (planned, not implemented).

The validator in `engine/building/validate.py` is the authority. Run `python -m engine.building`.

## Conventions
- Units: metres. Plan coordinates: `x` to the right, `y` up the plan. Floor height comes from `elevation_m`.
- Polygons: list of `[x, y]`, at least 3 points, simple (non-self-touching), first point **not** repeated.
- Ids: letters, digits, `_`, `-`; unique per list. `OUTSIDE` is a reserved graph node.
- Planned 3D mapping (frontend not built yet): plan `x` -> world x, plan `y` -> world -z, elevation -> world y.

## Top level
| Field | Req | Notes |
|---|---|---|
| `schema_version` | yes | `0.1.x` accepted |
| `id`, `name` | yes | |
| `units` | yes | must be `"m"` |
| `floors`, `spaces`, `connections` | yes | non-empty lists |
| `description`, `grid.cell_size_m`, `source`, `obstacles`, `extensions` | no | `grid.cell_size_m` is the future per-floor raster resolution |

## Objects
| Object | Required fields | Optional fields |
|---|---|---|
| floor | `id name level elevation_m height_m` | |
| space | `id floor type name polygon capacity accessible` | `default_occupancy tags` |
| connection | `id kind ends[2] width_m accessible` | `name flow_capacity_pps length_m rise_m initial_state accessibility tags` |
| obstacle | `id floor kind polygon` | |

- `space.type`: room, corridor, lobby, hall, stair, service. `capacity` = max occupants; `default_occupancy` <= capacity.
- `connection.kind`:
  - `door`, `opening`: same floor; both ends on the walls of their spaces, at the same location.
  - `exit`: one end `OUTSIDE`; the other on the wall of a real space.
  - `stair`, `ramp`: two vertically adjacent floors; `length_m` required; stair ends must be `stair` spaces.
- `ends`: `[{"space": id, "at": [x, y]}, {...}]`. For stairs, `at` is the landing point on each floor (the engine moves agents between them).
- `width_m` is the clear width. `flow_capacity_pps` (people/second) is an optional override; when absent
  the engine will derive it from width (rule to be defined in a later stage and documented there).
- `initial_state`: `open` (default) or `blocked`. Dynamic blocking belongs to scenarios.
- `accessible` (bool) is the routing flag; `accessibility` holds optional detail (`step_free`, `clear_width_m`, `notes`).
  Accessibility-aware routing is a planned extension; the data model is ready for it.

## Extending without redesign
- Any object may carry fields starting with `x_`; the top level also has a free-form `extensions` object.
- Any other unknown field is an error, so typos are caught.
- Occupant profiles, hazards and algorithm settings are scenario concerns. They are not in this schema yet;
  they will reference `space`/`connection` ids. A new minor version (`0.2.0`) adds them with the validator updated.

## What the validator checks
Required/unknown fields, types, ranges, enums, unique ids; polygon validity (no self-crossing, non-zero area);
floor/space references; door and exit placement on walls; stair floor adjacency and types; obstacles inside spaces;
presence of exits; every space has a route to an exit. Warnings: narrow door marked accessible; `rise_m` vs floor elevation mismatch.

## Not checked (yet)
Overlapping spaces, door-width vs wall-length, code-compliance of widths/capacities, stair geometry beyond endpoints.
The sample building's dimensions and headcounts are illustrative and not compliance-checked.
