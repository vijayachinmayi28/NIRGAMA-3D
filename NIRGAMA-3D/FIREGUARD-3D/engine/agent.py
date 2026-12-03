"""Tool-based evacuation decision-support agent.

A transparent observe -> inspect -> evaluate -> simulate -> recommend loop. Each step calls a named
tool on the live simulation and is recorded in a trace shown to the user. The key tool,
`simulate_strategy`, forks the live simulation and runs a look-ahead rollout, so recommendations rest
on actual simulation results, not on a fixed rule. No LLM or external service is used.
"""
from __future__ import annotations

from engine.building.validate import OUTSIDE
from engine.sim.agent import AFFECTED, EVACUATED, MOVING, TRANSIT
from engine.sim.scenario import STRATEGIES

DEFAULT_HORIZON_S = 200.0


class DecisionAgent:
    def __init__(self, sim, horizon: float = DEFAULT_HORIZON_S):
        self.sim = sim
        self.horizon = horizon
        self.trace: list[dict] = []
        self.tools = {
            "observe_state": self.observe_state,
            "inspect_hazards": self.inspect_hazards,
            "evaluate_routes": self.evaluate_routes,
            "simulate_strategy": self.simulate_strategy,
        }

    # ---- tools ----------------------------------------------------------------
    def observe_state(self):
        s, g = self.sim, self.sim.grid
        per_floor = {fid: 0 for fid in g.floor_ids}
        for a in s.agents:
            if a.state == MOVING:
                per_floor[g.floor_ids[g.space_floor[a.space]]] += 1
            elif a.state == TRANSIT:
                per_floor[g.floor_ids[g.space_floor[a.tr_from]]] += 1
        c = s.counts()
        return {"time_s": round(s.t, 1), "strategy": s.strategy, **c, "remaining_by_floor": per_floor}

    def inspect_hazards(self):
        s, g = self.sim, self.sim.grid
        smoky = {}
        for si, sid in enumerate(g.space_ids):
            f = g.space_floor[si]
            m = s.hazard.smoke[f][g.owner[f] == si]
            if m.size and float(m.mean()) > 0.05:
                smoky[sid] = round(float(m.mean()), 2)
        return {"fire_started": s.hazard.has_fire, "fire_cells": int(s.hazard.ignited.sum()),
                "smoky_spaces": smoky, "unsafe_connections": sorted(s.haz_blocked),
                "blocked_connections": sorted(s.blocked_conn), "blocked_spaces": sorted(s.blocked_space)}

    def evaluate_routes(self, strategy: str | None = None):
        s = self.sim.fork()
        if strategy:
            s.strategy = strategy
        s.replan()
        g = s.grid
        exits, worst = [], 0.0
        for gid, gate in g.gates.items():
            demand = s.assigned_load.get(gid, 0)
            if gate.is_exit or gate.kind in ("stair", "ramp"):
                drain = demand / gate.cap if gate.cap else 0.0
                worst = max(worst, drain)
                exits.append({"connection": gid, "name": gate.name, "kind": gate.kind, "assigned": demand,
                              "capacity_pps": round(gate.cap, 2), "drain_s": round(drain, 1)})
        exits.sort(key=lambda e: e["drain_s"], reverse=True)
        return {"strategy": strategy or self.sim.strategy, "max_drain_s": round(worst, 1), "connections": exits[:8]}

    def simulate_strategy(self, strategy: str, horizon: float | None = None):
        s = self.sim.fork()
        s.set_strategy(strategy)
        h = horizon or self.horizon
        s.run(max_time=s.t + h)
        m = s.metrics()
        return {"strategy": strategy, "horizon_s": h, "evacuated": m["evacuated"], "total": m["total"],
                "affected": m["affected"], "occupants_exposed": m["hazard"]["occupants_exposed"],
                "time_90pct_s": m["time_90pct_s"], "evacuation_time_s": m["evacuation_time_s"],
                "end_time_s": m["time_s"], "finish_reason": m["finish_reason"]}

    # ---- loop ----------------------------------------------------------------------
    def _call(self, tool, summary_fn, **kwargs):
        res = self.tools[tool](**kwargs)
        self.trace.append({"step": len(self.trace) + 1, "tool": tool, "args": kwargs, "summary": summary_fn(res)})
        return res

    def analyze(self) -> dict:
        s = self.sim
        self.trace = []
        obs = self._call("observe_state", lambda r: f"t={r['time_s']}s, {r['evacuated']}/{r['total']} evacuated, "
                         f"{r['remaining']} remaining {r['remaining_by_floor']}, routing='{r['strategy']}'")
        haz = self._call("inspect_hazards", lambda r: (
            f"fire cells={r['fire_cells']}, smoky spaces={len(r['smoky_spaces'])}, unsafe connections="
            f"{len(r['unsafe_connections'])}, user-blocked={len(r['blocked_connections']) + len(r['blocked_spaces'])}"))
        names = list(STRATEGIES)
        cur = s.strategy
        routes = {}
        for n in names:
            routes[n] = self._call("evaluate_routes", lambda r: f"max drain {r['max_drain_s']}s at "
                                   f"{r['connections'][0]['name'] if r['connections'] else '-'}", strategy=n)
        rolls = {}
        for n in names:
            rolls[n] = self._call("simulate_strategy", lambda r: (
                f"{r['evacuated']}/{r['total']} evacuated within {r['horizon_s']:.0f}s, affected={r['affected']}, "
                f"exposed={r['occupants_exposed']}, t90={r['time_90pct_s']}"), strategy=n)

        def key(n):
            r = rolls[n]
            return (-r["evacuated"], r["affected"], r["occupants_exposed"], r["end_time_s"])

        best = min(names, key=key)
        kc, kb = rolls[cur], rolls[best]
        marginal = (kb["evacuated"] - kc["evacuated"] < 1 and kc["affected"] - kb["affected"] < 1
                    and kb["end_time_s"] > 0.98 * kc["end_time_s"] and kc["occupants_exposed"] <= kb["occupants_exposed"])
        keep = best == cur or marginal
        rec = cur if keep else best
        reasons = []
        wc = routes[cur]["connections"][0] if routes[cur]["connections"] else None
        wb = routes[rec]["connections"][0] if routes[rec]["connections"] else None
        if wc:
            reasons.append(f"Under '{cur}' routing the most loaded connection is {wc['name']}: {wc['assigned']} occupants "
                           f"assigned against {wc['capacity_pps']} people/s, about {wc['drain_s']:.0f}s to drain.")
        if wb and rec != cur:
            reasons.append(f"Under '{rec}' the most loaded connection is {wb['name']} at about {wb['drain_s']:.0f}s to drain "
                           f"(max {routes[rec]['max_drain_s']}s vs {routes[cur]['max_drain_s']}s).")
        reasons.append(f"Look-ahead simulation ({self.horizon:.0f}s): '{cur}' evacuates {kc['evacuated']}/{kc['total']} "
                       f"(affected {kc['affected']}, exposed {kc['occupants_exposed']})"
                       + ("" if keep else f"; '{rec}' evacuates {kb['evacuated']}/{kb['total']} "
                                          f"(affected {kb['affected']}, exposed {kb['occupants_exposed']})") + ".")
        if rec != cur and kb["time_90pct_s"] is not None and kc["time_90pct_s"] is not None:
            reasons.append(f"Time until 90% of occupants are out: {kb['time_90pct_s']:.0f}s under '{rec}' vs "
                           f"{kc['time_90pct_s']:.0f}s under '{cur}'; completion {kb['end_time_s']:.0f}s vs {kc['end_time_s']:.0f}s.")
        if haz["unsafe_connections"]:
            reasons.append("Connections currently unsafe because of fire: " + ", ".join(haz["unsafe_connections"]) + ".")
        if haz["blocked_connections"] or haz["blocked_spaces"]:
            reasons.append("User-blocked: " + ", ".join(haz["blocked_connections"] + haz["blocked_spaces"]) + ".")
        reasons.append("Fire/smoke and flow capacities are illustrative assumptions; this is decision support for a prototype, not a safety certification.")
        headline = (f"Keep '{cur}' routing: no tested alternative is meaningfully better."
                    if keep else f"Switch from '{cur}' to '{rec}' routing.")
        cands = []
        for n in names:
            cands.append({"strategy": n, "label": STRATEGIES[n]["label"], **{k: rolls[n][k] for k in (
                "evacuated", "total", "affected", "occupants_exposed", "time_90pct_s", "evacuation_time_s", "end_time_s")},
                "max_drain_s": routes[n]["max_drain_s"], "current": n == cur})
        self.trace.append({"step": len(self.trace) + 1, "tool": "recommend", "args": {},
                           "summary": headline})
        return {"headline": headline, "recommended": rec, "keep_current": keep, "reasons": reasons,
                "candidates": cands, "trace": self.trace, "horizon_s": self.horizon,
                "observation": obs, "hazards": haz}
