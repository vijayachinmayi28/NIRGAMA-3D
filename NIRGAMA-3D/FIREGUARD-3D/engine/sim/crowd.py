"""Crowd movement models behind one interface.

Only the Cellular Automata model is implemented. SFM / RVO / Continuum from T.R.A.G.I.C. are
NOT integrated yet; they would implement `CrowdModel.step` and be registered in MODELS.

The CA model is an independent implementation of the T.R.A.G.I.C.-style idea (agents step to
Moore-neighbourhood cells that descend a BFS/Dijkstra cost field towards their next gate, one agent
per cell). No T.R.A.G.I.C. source code is used. Door, exit and stair throughput is enforced with a
per-connection token bucket (flow capacity).
"""
from __future__ import annotations

from engine.sim.agent import AFFECTED, EVACUATED, MOVING, TRANSIT
from engine.sim.hazard import FIRE_AFFECT, FIRE_BLOCK
from engine.sim.routing import STAIR_SPEED_MPS


class CrowdModel:
    name = "base"
    label = "base"

    def step(self, sim, dt: float) -> None:       # pragma: no cover - interface
        raise NotImplementedError


class CellularAutomata(CrowdModel):
    name = "ca"
    label = "Cellular Automata (Moore neighbourhood)"

    def step(self, sim, dt):
        g, t = sim.grid, sim.t
        for gid, tok in sim.tokens.items():
            cap = g.gates[gid].cap
            sim.tokens[gid] = min(2.0, tok + cap * dt)
        for ag in list(sim.transit):
            if t >= ag.t_end:
                self._arrive(sim, ag)
        movers = [a for a in sim.agents if a.state == MOVING and t >= a.delay]
        sim.rng.shuffle(movers)
        smoke = sim.smoke_flat
        for ag in movers:
            factor = 1.0 - 0.6 * float(smoke[ag.cell]) if sim.hazard.has_fire else 1.0
            ag.budget = min(2.5, ag.budget + ag.speed * factor * dt / g.cs)
            steps = 0
            while ag.budget >= 1.0 and steps < 3 and ag.state == MOVING:
                cost = self._move(sim, ag, dt)
                if cost is None:
                    ag.budget = min(ag.budget, 1.0)
                    if ag.route:
                        ag.wait += dt
                        sim.heat[ag.cell] += dt
                    break
                ag.budget -= cost
                steps += 1

    # ---- movement -------------------------------------------------------
    def _move(self, sim, ag, dt):
        g = sim.grid
        if not ag.route:
            sim.stuck_requests += 1
            return None
        cid = ag.route[0]
        gate = g.gates[cid]
        if cid in sim.blocked_conn or cid in sim.haz_blocked:
            ag.route = None
            sim.need_replan = True
            return None
        zone = gate.zone_set.get(ag.space)
        if zone is None:
            ag.route = None
            sim.need_replan = True
            return None
        if ag.cell in zone:
            return self._cross(sim, ag, gate, dt)
        field = sim.get_field(ag.space, cid)
        cur = field.get(ag.cell)
        if cur is None:
            ag.route = None
            sim.need_replan = True
            return None
        occ, fire = sim.occ, sim.fire_flat
        best, bestv, side = [], cur, []
        for j, step in g.adj[ag.cell]:
            if occ[j] != -1 or fire[j] >= FIRE_BLOCK:
                continue
            v = field.get(j)
            if v is None:
                continue
            if v < bestv - 1e-9:
                bestv, best = v, [(j, step)]
            elif best and abs(v - bestv) < 1e-9:
                best.append((j, step))
            elif v <= cur + 1.0:
                side.append((j, step))
        if best:
            j, step = best[0] if len(best) == 1 else sim.rng.choice(best)
        elif side and sim.rng.random() < 0.15:
            j, step = sim.rng.choice(side)       # occasional sidestep relieves local jams
        else:
            return None
        occ[ag.cell] = -1
        occ[j] = ag.id
        ag.cell = j
        return step

    def _cross(self, sim, ag, gate, dt):
        if sim.tokens[gate.id] < 1.0:
            sim.gate_wait[gate.id] += dt
            return None
        g = sim.grid
        if gate.kind in ("stair", "ramp"):
            to_id = gate.ends[1] if g.space_ids[ag.space] == gate.ends[0] else gate.ends[0]
            to = g.space_index[to_id]
            sim.tokens[gate.id] -= 1.0
            sim.occ[ag.cell] = -1
            ag.state = TRANSIT
            ag.tr_gate, ag.tr_from, ag.tr_to, ag.tr_t0 = gate.id, ag.space, to, sim.t
            ag.t_end = sim.t + gate.length / (STAIR_SPEED_MPS * min(1.2, max(0.5, ag.speed / 1.3)))
            ag.route = ag.route[1:]
            ag.cell = -1
            sim.transit.append(ag)
            sim.crossings += 1
            sim.last_progress = sim.t
            return 1.0
        dest = gate.partner.get(ag.cell)
        if dest is None:
            return None
        if dest == -1:
            sim.tokens[gate.id] -= 1.0
            sim.occ[ag.cell] = -1
            ag.state = EVACUATED
            ag.t_out = sim.t
            ag.exit_id = gate.id
            ag.route = []
            ag.cell = -1
            sim.exit_count[gate.id] = sim.exit_count.get(gate.id, 0) + 1
            sim.last_progress = sim.t
            return 1.0
        if sim.occ[dest] != -1:
            sim.gate_wait[gate.id] += dt
            return None
        sim.tokens[gate.id] -= 1.0
        sim.occ[ag.cell] = -1
        sim.occ[dest] = ag.id
        ag.cell = dest
        ag.space = int(g.owner_flat[dest])
        ag.route = ag.route[1:]
        sim.crossings += 1
        sim.last_progress = sim.t
        return 1.0

    def _arrive(self, sim, ag):
        gate = sim.grid.gates[ag.tr_gate]
        for c in gate.arrive[ag.tr_to]:
            if sim.occ[c] == -1 and sim.fire_flat[c] < FIRE_BLOCK:
                sim.occ[c] = ag.id
                ag.cell, ag.space, ag.state = c, ag.tr_to, MOVING
                sim.transit.remove(ag)
                return
        ag.t_end = sim.t + 1.0                  # landing is full; wait on the stair


MODELS = {"ca": CellularAutomata}
