"""Simulation orchestrator: spawns occupants, advances hazards, routing and the crowd model."""
from __future__ import annotations

import base64
import copy
import math
import random

import numpy as np

from engine.building.validate import OUTSIDE
from .agent import AFFECTED, EVACUATED, MOVING, TRANSIT, Agent
from .crowd import MODELS
from .grid import BuildingGrid
from .hazard import FIRE_AFFECT, FIRE_BLOCK, Hazard
from .routing import Router
from .scenario import (BEHAVIOURS, PROFILES, STRATEGIES, ScenarioError, allocate, normalize_scenario)

DT = 0.25
HAZARD_EVERY = 4        # ticks (= 1 s)
REPLAN_PERIOD_S = 4.0
STALL_AFTER_S = 90.0

_GRID_CACHE: dict[int, BuildingGrid] = {}


def grid_for(building: dict) -> BuildingGrid:
    key = id(building)
    g = _GRID_CACHE.get(key)
    if g is None or g.building is not building:
        g = BuildingGrid(building)
        _GRID_CACHE[key] = g
    return g


class Simulation:
    def __init__(self, building: dict, scenario: dict | None = None, grid: BuildingGrid | None = None):
        self.building = building
        self.grid = grid or grid_for(building)
        self.sc = normalize_scenario(scenario, building)
        g = self.grid
        self.rng = random.Random(self.sc["seed"])
        self.nprng = np.random.default_rng(self.sc["seed"])
        self.t = 0.0
        self.tick = 0
        self.strategy = self.sc["strategy"]
        self.model = MODELS[self.sc["algorithm"]]()
        self.router = Router(g)
        self.hazard = Hazard(g)
        self.tokens = {gid: 1.0 for gid in g.gates}
        self.blocked_conn = set(self.sc["blocked_connections"]) | {k for k, v in g.gates.items() if v.initial_blocked}
        self.blocked_space = set(self.sc["blocked_spaces"])
        self.blocked_space_idx = {g.space_index[s] for s in self.blocked_space}
        self.haz_blocked: set[str] = set()
        self.haz_ver = 0
        self.space_active = np.zeros(len(g.space_ids), dtype=bool)
        self.fields: dict = {}
        self.occ = [-1] * g.N
        self.agents: list[Agent] = []
        self.transit: list[Agent] = []
        self.exit_count: dict[str, int] = {}
        self.gate_wait = {gid: 0.0 for gid in g.gates}
        self.peak_queue = {gid: 0 for gid in g.gates}
        self.assigned_load: dict[str, int] = {}
        self.heat = np.zeros(g.N, dtype=np.float32)
        self.peak_density = 0.0
        self.density = np.zeros(g.N, dtype=np.float32)
        self.series: list[list] = []
        self.need_replan = True
        self.last_replan = -1e9
        self.last_progress = 0.0
        self.crossings = 0
        self.stuck_requests = 0
        self.fire_pending = self.sc["fire"]
        self.finished = False
        self.finish_reason = None
        self.events: list[dict] = []
        self._spawn()
        self._sample()

    # Flat views are properties on purpose: deepcopy (used by fork) turns cached numpy views into
    # independent copies, which silently froze the hazard fields in forked simulations.
    @property
    def fire_flat(self):
        return self.hazard.fire.reshape(-1)

    @property
    def smoke_flat(self):
        return self.hazard.smoke.reshape(-1)

    @property
    def danger_flat(self):
        return self.hazard.danger.reshape(-1)

    # ---- setup ---------------------------------------------------------
    def _spawn(self):
        g, sc = self.grid, self.sc
        spaces = g.space_info
        dist = sc["distribution"]
        weights, caps = {}, {}
        for si, s in enumerate(spaces):
            cells = len(g.space_cells[si])
            caps[s["id"]] = int(cells * 0.6)
            fl = g.space_floor[si]
            if isinstance(dist, dict):
                w = dist.get(s["id"], 0)
            elif dist == "uniform":
                w = (cells if s["type"] in ("room", "hall", "lobby") else 0)
            elif dist == "ground":
                w = s.get("default_occupancy", 0) if fl == 0 else 0
            elif dist == "upper":
                w = s.get("default_occupancy", 0) if fl > 0 else 0
            else:
                w = s.get("default_occupancy", 0)
            weights[s["id"]] = w
        total = sc["occupants"]
        if isinstance(dist, dict) and total is None:
            counts = {k: min(int(v), caps[k]) for k, v in dist.items()}
            counts = {s["id"]: counts.get(s["id"], 0) for s in spaces}
        else:
            if total is None:
                total = sum(s.get("default_occupancy", 0) for s in spaces)
            counts = allocate(total, weights, caps)
        beh = BEHAVIOURS[sc["behaviour"]]
        ident = 0
        for si, s in enumerate(spaces):
            n = counts.get(s["id"], 0)
            if not n:
                continue
            cells = [c for c in g.space_cells[si] if self.occ[c] == -1]
            for c in self.rng.sample(cells, min(n, len(cells))):
                r = self.rng.random()
                acc = 0.0
                prof = PROFILES[0]
                for p in PROFILES:
                    acc += p[1]
                    if r <= acc:
                        prof = p
                        break
                speed = max(0.5, self.rng.gauss(prof[2], prof[3])) * beh["speed_mult"]
                delay = self.rng.uniform(*beh["delay"])
                a = Agent(ident, c, si, speed, delay, prof[0])
                self.agents.append(a)
                self.occ[c] = ident
                ident += 1
        self.total = len(self.agents)

    # ---- controls ------------------------------------------------------------
    def ignite(self, floor_id: str, x: float, y: float):
        fi = self.grid.floor_index[floor_id]
        i = self.hazard.ignite(fi, x, y)
        self.fire_pending = None
        self.need_replan = True
        self.events.append({"t": self.t, "type": "ignite", "floor": floor_id, "x": x, "y": y})
        return i

    def set_blocked_connection(self, cid: str, blocked: bool):
        if cid not in self.grid.gates:
            raise ScenarioError(f"unknown connection {cid!r}")
        (self.blocked_conn.add if blocked else self.blocked_conn.discard)(cid)
        self.need_replan = True
        self.events.append({"t": self.t, "type": "block" if blocked else "unblock", "connection": cid})

    def set_blocked_space(self, sid: str, blocked: bool):
        if sid not in self.grid.space_index:
            raise ScenarioError(f"unknown space {sid!r}")
        (self.blocked_space.add if blocked else self.blocked_space.discard)(sid)
        self.blocked_space_idx = {self.grid.space_index[s] for s in self.blocked_space}
        self.need_replan = True
        self.events.append({"t": self.t, "type": "block_space" if blocked else "unblock_space", "space": sid})

    def set_strategy(self, name: str):
        if name not in STRATEGIES:
            raise ScenarioError(f"unknown strategy {name!r}")
        self.strategy = name
        self.need_replan = True
        self.events.append({"t": self.t, "type": "strategy", "strategy": name})

    # ---- cost fields (cached per space/connection, refreshed while hazards are active) -----
    def get_field(self, si: int, cid: str):
        ver = (self.haz_ver // 2) if self.space_active[si] else 0
        ent = self.fields.get((si, cid))
        if ent is not None and ent[0] == ver:
            return ent[1]
        g = self.grid
        gate = g.gates[cid]
        if self.hazard.has_fire and self.space_active[si]:
            fire, smoke = self.fire_flat, self.smoke_flat
            dist = g.field(gate.zone[si], si, lambda i: 1.0 + 4.0 * float(smoke[i]),
                           lambda i: fire[i] >= FIRE_BLOCK)
        else:
            dist = g.field(gate.zone[si], si)
        self.fields[(si, cid)] = (ver, dist)
        return dist

    # ---- stepping -----------------------------------------------------------------
    def step(self):
        if self.finished:
            return
        if self.fire_pending and self.t >= self.fire_pending.get("start_time", 0.0):
            f = self.fire_pending
            self.ignite(f["floor"], float(f["x"]), float(f["y"]))
        if self.tick % HAZARD_EVERY == 0:
            self._hazard_step()
        st = STRATEGIES[self.strategy]
        due = st["periodic"] and self.t - self.last_replan >= REPLAN_PERIOD_S
        if (self.need_replan and self.t - self.last_replan >= 1.0) or due or self.last_replan < 0:
            self.replan()
        self.model.step(self, DT)
        if self.hazard.has_fire:
            smoke, fire = self.smoke_flat, self.fire_flat
            for a in self.agents:
                if a.state == MOVING:
                    a.exposure += float(smoke[a.cell]) * DT
                    if fire[a.cell] >= FIRE_AFFECT:
                        a.state = AFFECTED
                        a.route = None
        self.t += DT
        self.tick += 1
        if self.tick % HAZARD_EVERY == 0:
            self._sample()
        self._check_finished()

    def _hazard_step(self):
        hz = self.hazard
        if not hz.has_fire:
            return
        hz.step(1.0, self.nprng)
        self.haz_ver += 1
        self.space_active = hz.space_active()
        g = self.grid
        blocked = set()
        for gid, gate in g.gates.items():
            for cells in gate.zone.values():
                if any(self.fire_flat[c] >= FIRE_BLOCK for c in cells):
                    blocked.add(gid)
                    break
        if blocked != self.haz_blocked:
            self.haz_blocked = blocked
            self.need_replan = True

    def replan(self):
        movers = [a for a in self.agents if a.state == MOVING]
        self.router.plan(self, movers)
        self.last_replan = self.t
        self.need_replan = False

    def _sample(self):
        g = self.grid
        counts = np.zeros(g.N, dtype=np.float32)
        for a in self.agents:
            if a.state in (MOVING, AFFECTED) and a.cell >= 0:
                counts[a.cell] += 1
        c3 = counts.reshape(g.F, g.H, g.W)
        pad = np.pad(c3, ((0, 0), (1, 1), (1, 1)))
        s = sum(pad[:, 1 + dr:1 + dr + g.H, 1 + dc:1 + dc + g.W] for dr in (-1, 0, 1) for dc in (-1, 0, 1))
        self.density = (s / (9 * g.cs * g.cs)).reshape(-1).astype(np.float32)
        self.peak_density = max(self.peak_density, float(self.density.max()))
        for gid, gate in g.gates.items():
            q = 0
            for a in self.agents:
                if a.state == MOVING and a.route and a.route[0] == gid and a.cell >= 0:
                    p = gate.at.get(g.space_ids[a.space])
                    if p is not None:
                        x, y = g.centre(a.cell)
                        if math.hypot(x - p[0], y - p[1]) <= 3.0:
                            q += 1
            if q > self.peak_queue[gid]:
                self.peak_queue[gid] = q
        ev = sum(1 for a in self.agents if a.state == EVACUATED)
        self.series.append([round(self.t, 2), ev, sum(1 for a in self.agents if a.state == AFFECTED)])

    def _check_finished(self):
        active = [a for a in self.agents if a.state in (MOVING, TRANSIT)]
        if not active:
            self.finished, self.finish_reason = True, "all_resolved"
        elif self.t >= self.sc["max_time"]:
            self.finished, self.finish_reason = True, "time_limit"
        elif self.t - self.last_progress > STALL_AFTER_S and self.t > 120:
            self.finished, self.finish_reason = True, "stalled"

    def run(self, max_time: float | None = None):
        limit = self.sc["max_time"] if max_time is None else max_time
        while not self.finished and self.t < limit:
            self.step()
        return self

    def fork(self) -> "Simulation":
        memo = {id(self.grid): self.grid, id(self.building): self.building}
        return copy.deepcopy(self, memo)

    # ---- outputs --------------------------------------------------------------------
    def counts(self):
        ev = sum(1 for a in self.agents if a.state == EVACUATED)
        af = sum(1 for a in self.agents if a.state == AFFECTED)
        tr = len(self.transit)
        return {"total": self.total, "evacuated": ev, "affected": af, "in_stairs": tr,
                "remaining": self.total - ev - af}

    def metrics(self) -> dict:
        g = self.grid
        c = self.counts()
        times = sorted(a.t_out for a in self.agents if a.state == EVACUATED)
        t90 = None
        if self.total and times:
            k = math.ceil(0.9 * self.total)
            t90 = round(times[k - 1], 2) if len(times) >= k else None
        completed = c["evacuated"] == self.total and self.total > 0
        exits = []
        for gid, gate in g.gates.items():
            if gate.is_exit:
                n = self.exit_count.get(gid, 0)
                exits.append({"connection": gid, "name": gate.name, "evacuated": n,
                              "share": round(n / c["evacuated"], 3) if c["evacuated"] else 0.0,
                              "capacity_pps": round(gate.cap, 2), "blocked": gid in self.blocked_conn or gid in self.haz_blocked,
                              "peak_queue": self.peak_queue[gid]})
        bott = sorted(({"connection": gid, "name": gate.name, "kind": gate.kind,
                        "wait_agent_seconds": round(self.gate_wait[gid], 1), "peak_queue": self.peak_queue[gid]}
                       for gid, gate in g.gates.items() if self.gate_wait[gid] > 0),
                      key=lambda b: b["wait_agent_seconds"], reverse=True)[:6]
        expo = [a.exposure for a in self.agents]
        return {
            "scenario": self.sc, "strategy": self.strategy, "algorithm": self.sc["algorithm"],
            "behaviour": self.sc["behaviour"], "seed": self.sc["seed"],
            "time_s": round(self.t, 2), "finished": self.finished, "finish_reason": self.finish_reason,
            "total": c["total"], "evacuated": c["evacuated"], "affected": c["affected"], "remaining": c["remaining"],
            "completed": completed,
            "evacuation_time_s": round(times[-1], 2) if completed else None,
            "time_90pct_s": t90,
            "mean_evacuation_time_s": round(sum(times) / len(times), 2) if times else None,
            "exit_utilisation": exits, "bottlenecks": bott,
            "peak_density_p_m2": round(self.peak_density, 2),
            "hazard": {"fire_started": self.hazard.has_fire, "fire_cells_peak": self.hazard.fire_cells_peak,
                       "occupants_exposed": sum(1 for e in expo if e >= 1.0),
                       "total_smoke_exposure_s": round(sum(expo), 1),
                       "max_individual_exposure_s": round(max(expo), 1) if expo else 0.0,
                       "unsafe_connections": sorted(self.haz_blocked)},
            "series": self.series,
            "notes": ["Fire and smoke are an illustrative model, not validated fire engineering.",
                      "Flow capacities and walking speeds are stated assumptions."],
        }

    def frame(self, with_fields: bool = False) -> dict:
        g = self.grid
        out = []
        for a in self.agents:
            if a.state in (MOVING, AFFECTED) and a.cell >= 0:
                f, r, c = g.rc(a.cell)
                x, y = g.centre(a.cell)
                out.append([a.id, round(x, 2), round(y, 2), round(g.elevation[f], 2), 3 if a.state == AFFECTED else
                            (2 if self.t < a.delay else 0)])
            elif a.state == TRANSIT:
                gate = g.gates[a.tr_gate]
                p0 = gate.at[g.space_ids[a.tr_from]]
                p1 = gate.at[g.space_ids[a.tr_to]]
                z0 = g.elevation[g.space_floor[a.tr_from]]
                z1 = g.elevation[g.space_floor[a.tr_to]]
                u = min(1.0, max(0.0, (self.t - a.tr_t0) / max(1e-6, a.t_end - a.tr_t0)))
                out.append([a.id, round(p0[0] + (p1[0] - p0[0]) * u, 2), round(p0[1] + (p1[1] - p0[1]) * u, 2),
                            round(z0 + (z1 - z0) * u, 2), 1])
        c = self.counts()
        fr = {"t": round(self.t, 2), "agents": out, "counts": c, "finished": self.finished,
              "finish_reason": self.finish_reason, "strategy": self.strategy,
              "blocked_connections": sorted(self.blocked_conn), "blocked_spaces": sorted(self.blocked_space),
              "unsafe_connections": sorted(self.haz_blocked),
              "exit_count": dict(self.exit_count),
              "queues": {k: v for k, v in self.peak_queue.items() if v},
              "fire_started": self.hazard.has_fire,
              "series": self.series[-1] if self.series else None}
        if with_fields:
            fr["fields"] = self.fields_payload()
            fr["routes"] = self.route_summary()
        return fr

    def route_summary(self) -> dict:
        """Aggregate the occupants' *current* remaining routes for drawing in the 3D view.

        links: [x1, y1, floor1, x2, y2, floor2, count] between consecutive connections of a route
        load:  connection id -> number of occupants whose remaining route uses it
        """
        g = self.grid
        load: dict[str, int] = {}
        links: dict[tuple, int] = {}
        for a in self.agents:
            if a.state not in (MOVING, TRANSIT) or not a.route:
                continue
            sp = g.space_ids[a.space] if a.state == MOVING else g.space_ids[a.tr_to]
            prev = None
            for cid in a.route:
                gate = g.gates[cid]
                load[cid] = load.get(cid, 0) + 1
                if prev is not None:
                    pg, psp = prev
                    key = (pg, cid, psp)
                    links[key] = links.get(key, 0) + 1
                nxt = gate.ends[1] if gate.ends[0] == sp else gate.ends[0]
                prev = (cid, nxt)
                sp = nxt
        out = []
        for (c1, c2, shared), n in links.items():
            g1, g2 = g.gates[c1], g.gates[c2]
            if shared not in g1.at or shared not in g2.at:
                continue
            fl = g.space_floor[g.space_index[shared]]
            (x1, y1), (x2, y2) = g1.at[shared], g2.at[shared]
            out.append([round(x1, 2), round(y1, 2), fl, round(x2, 2), round(y2, 2), fl, n])
        return {"links": out, "load": load}

    def fields_payload(self) -> dict:
        g = self.grid
        shape = (g.F, g.H, g.W)

        def enc(arr, scale):
            q = np.clip(arr.reshape(shape) * scale, 0, 255).astype(np.uint8)
            return [base64.b64encode(q[f].tobytes()).decode("ascii") for f in range(g.F)]

        hmax = float(self.heat.max()) if self.heat.size else 0.0
        return {"fire": enc(self.fire_flat, 255), "smoke": enc(self.smoke_flat, 255),
                "density": enc(self.density, 255 / 5.0),
                "congestion": enc(self.heat, 255 / max(hmax, 10.0))}


def run_scenario(building: dict, scenario: dict) -> dict:
    return Simulation(building, scenario).run().metrics()
