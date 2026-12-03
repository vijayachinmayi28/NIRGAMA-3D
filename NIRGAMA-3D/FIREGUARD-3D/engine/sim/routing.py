"""Graph-level evacuation routing over spaces and connections.

Each agent's route is a list of connection ids ending in an exit. Costs are travel times (s):
walking distance / speed, stair traversal, a smoke penalty and, for capacity-aware strategies,
the projected drain time of every connection on the path given the agents already assigned to it.
"""
from __future__ import annotations

import heapq
import math

from engine.building.validate import OUTSIDE
from .hazard import FIRE_BLOCK
from .scenario import STRATEGIES

STAIR_SPEED_MPS = 0.7      # assumption
DOOR_PASS_S = 0.5          # fixed cost of passing a door (s)
INF = float("inf")


class Router:
    def __init__(self, grid):
        self.grid = grid
        self.exit_points = [(g.at[next(s for s in g.ends if s != OUTSIDE)],
                             grid.space_floor[grid.space_index[next(s for s in g.ends if s != OUTSIDE)]])
                            for g in grid.gates.values() if g.is_exit]

    def traverse(self, sim, floor, p, q, speed, w_haz):
        d = math.hypot(q[0] - p[0], q[1] - p[1])
        base = d / speed
        hz = sim.hazard
        if not hz.has_fire:
            return base
        n = max(1, int(d))
        fire, smoke, danger = sim.fire_flat, sim.smoke_flat, sim.danger_flat
        s_sum = d_sum = 0.0
        blocked = 0
        for k in range(n + 1):
            t = k / n
            i = self.grid.cell_at(floor, p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
            if fire[i] >= FIRE_BLOCK:
                blocked += 1
            s_sum += smoke[i]
            d_sum += danger[i]
        m = n + 1
        # fire on the straight line is a heavy cost, not a veto: the movement field walks around it,
        # and gates that are themselves on fire are excluded separately (sim.haz_blocked)
        return base * (1.0 + w_haz * (3.0 * s_sum + 4.0 * d_sum) / m + 12.0 * blocked / m)

    def route_for(self, sim, ag, st, load):
        grid = self.grid
        start_space = ag.space
        start_pos = grid.centre(ag.cell)
        heap = [(0.0, 0, start_space, start_pos, None, ())]
        seen = set()
        counter = 1
        while heap:
            cost, _, si, pos, via, path = heapq.heappop(heap)
            if si == -1:
                return list(path)
            if (si, via) in seen:
                continue
            seen.add((si, via))
            floor = grid.space_floor[si]
            for cid in grid.space_gates[si]:
                if cid == via or cid in sim.blocked_conn or cid in sim.haz_blocked:
                    continue
                g = grid.gates[cid]
                other = g.ends[1] if g.ends[0] == grid.space_ids[si] else g.ends[0]
                if other == OUTSIDE:
                    ti = -1
                else:
                    ti = grid.space_index[other]
                    if ti in sim.blocked_space_idx:
                        continue
                if via is None and sim.hazard.has_fire and ag.cell not in sim.get_field(si, cid):
                    continue          # the agent cannot physically reach this gate (fire in the way)
                walk = self.traverse(sim, floor, pos, g.at[grid.space_ids[si]], ag.speed, st["w_haz"])
                if g.kind in ("stair", "ramp"):
                    cross = g.length / STAIR_SPEED_MPS
                else:
                    cross = DOOR_PASS_S
                wait = st["w_cong"] * load.get(cid, 0) / g.cap if st["w_cong"] else 0.0
                npos = g.at.get(other, g.at[grid.space_ids[si]])
                counter += 1
                heapq.heappush(heap, (cost + walk + cross + wait, counter, ti, npos, cid, path + (cid,)))
        return None

    def plan(self, sim, agents):
        st = STRATEGIES[sim.strategy]
        load: dict[str, int] = {}
        for a in sim.agents:                      # agents already in transit keep their routes and count as demand
            if a.state == 1 and a.route:
                for c in a.route:
                    load[c] = load.get(c, 0) + 1
        grid = self.grid

        def prio(a):
            x, y = grid.centre(a.cell)
            f = grid.space_floor[a.space]
            best = 1e9
            for (p, ef) in self.exit_points:
                best = min(best, math.hypot(p[0] - x, p[1] - y) + 15.0 * abs(ef - f))
            return (best, a.id)

        ordered = sorted(agents, key=prio) if st["w_cong"] else agents
        for a in ordered:
            r = self.route_for(sim, a, st, load)
            a.route = r
            if r:
                for c in r:
                    load[c] = load.get(c, 0) + 1
        sim.assigned_load = load
