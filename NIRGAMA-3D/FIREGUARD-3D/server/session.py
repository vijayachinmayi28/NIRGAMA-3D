"""Live simulation session: the WebSocket protocol, independent of any web framework.

Client -> server messages (JSON objects with a "type"):
  configure {building_id, scenario}      build a fresh simulation (paused) and send "init"
  start | pause | resume | reset
  speed {value}                          simulated seconds per wall second (0.5 .. 20)
  ignite {floor, x, y}                   start (or add) a fire now
  block_connection {id, blocked}         block / unblock a door, exit or stair
  block_space {id, blocked}              block / unblock a room or corridor for routing
  set_strategy {strategy}
  agent_analyze {horizon?}               run the decision-support agent (may take several seconds)
  agent_apply {strategy}                 apply a strategy (normally the agent's recommendation)
  snapshot                               send a full frame now
Server -> client: init, frame, agent_result, ack, error.
"""
from __future__ import annotations

from engine.agent import DecisionAgent
from engine.sim.scenario import ALGORITHMS, BEHAVIOURS, PLANNED_ALGORITHMS, STRATEGIES, ScenarioError
from engine.sim.simulation import DT, Simulation

MAX_TICKS_PER_ADVANCE = 80


class LiveSession:
    def __init__(self, library):
        self.lib = library
        self.sim: Simulation | None = None
        self.building_id: str | None = None
        self.scenario: dict = {}
        self.running = False
        self.speed = 1.0
        self._budget = 0.0
        self._last_fields_t = -1e9

    # ---- helpers -------------------------------------------------------------
    def _need_sim(self):
        if self.sim is None:
            raise ScenarioError("no building loaded; send 'configure' first")
        return self.sim

    def _gate_info(self):
        g = self.sim.grid
        out = []
        for gid, gate in g.gates.items():
            out.append({"id": gid, "kind": gate.kind, "name": gate.name, "width_m": gate.width,
                        "capacity_pps": round(gate.cap, 2), "accessible": gate.accessible,
                        "ends": gate.ends, "at": {k: list(v) for k, v in gate.at.items()},
                        "floors": sorted({g.floor_ids[g.space_floor[g.space_index[s]]] for s in gate.ends
                                          if s in g.space_index})})
        return out

    def _init_message(self):
        sim, g = self.sim, self.sim.grid
        return {"type": "init", "building": sim.building, "scenario": sim.sc,
                "grid": {"cell_size_m": g.cs, "origin": [g.ox, g.oy], "rows": g.H, "cols": g.W,
                         "floors": [{"id": g.floor_ids[i], "name": g.floor_names[i], "elevation_m": g.elevation[i],
                                     "height_m": g.height[i]} for i in range(g.F)],
                         "walls": g.walls},
                "gates": self._gate_info(),
                "strategies": {k: {"label": v["label"], "description": v["description"]} for k, v in STRATEGIES.items()},
                "behaviours": {k: v["label"] for k, v in BEHAVIOURS.items()},
                "algorithms": {"available": ALGORITHMS, "planned": PLANNED_ALGORITHMS},
                "running": self.running, "speed": self.speed,
                "frame": self._frame(force_fields=True)}

    def _frame(self, force_fields=False):
        sim = self.sim
        with_fields = force_fields or sim.t - self._last_fields_t >= 1.0
        if with_fields:
            self._last_fields_t = sim.t
        f = sim.frame(with_fields=with_fields)
        f["type"] = "frame"
        f["running"] = self.running
        return f

    # ---- protocol --------------------------------------------------------------
    def handle(self, msg: dict) -> list[dict]:
        try:
            return self._handle(msg)
        except (ScenarioError, KeyError, ValueError, TypeError) as exc:
            msg_text = exc.args[0] if isinstance(exc, KeyError) and exc.args else str(exc)
            return [{"type": "error", "message": str(msg_text)}]

    def _handle(self, msg: dict) -> list[dict]:
        kind = msg.get("type")
        if kind == "configure":
            bid = msg.get("building_id")
            b = self.lib.get(bid)
            self.building_id = bid
            self.scenario = dict(msg.get("scenario") or {})
            self.sim = Simulation(b, self.scenario, grid=self.lib.grid(bid))
            self.running = False
            self._budget = 0.0
            self._last_fields_t = -1e9
            return [self._init_message()]
        sim = self._need_sim()
        if kind in ("start", "resume"):
            self.running = not sim.finished
            return [self._frame()]
        if kind == "pause":
            self.running = False
            return [self._frame()]
        if kind == "reset":
            self.running = False
            self._budget = 0.0
            self._last_fields_t = -1e9
            self.sim = Simulation(sim.building, self.scenario, grid=sim.grid)
            return [self._init_message()]
        if kind == "speed":
            v = float(msg["value"])
            if not 0.5 <= v <= 20:
                raise ScenarioError("speed must be between 0.5 and 20")
            self.speed = v
            return [{"type": "ack", "speed": v}]
        if kind == "ignite":
            sim.ignite(str(msg["floor"]), float(msg["x"]), float(msg["y"]))
            return [self._frame(force_fields=True)]
        if kind == "block_connection":
            sim.set_blocked_connection(str(msg["id"]), bool(msg.get("blocked", True)))
            return [self._frame(force_fields=True)]
        if kind == "block_space":
            sim.set_blocked_space(str(msg["id"]), bool(msg.get("blocked", True)))
            return [self._frame(force_fields=True)]
        if kind in ("set_strategy", "agent_apply"):
            sim.set_strategy(str(msg["strategy"]))
            out = [self._frame(force_fields=True)]
            if kind == "agent_apply":
                out.insert(0, {"type": "ack", "applied": msg["strategy"]})
            return out
        if kind == "agent_analyze":
            horizon = float(msg.get("horizon", 200.0))
            if not 20 <= horizon <= 600:
                raise ScenarioError("horizon must be between 20 and 600 seconds")
            res = DecisionAgent(sim, horizon).analyze()
            res["type"] = "agent_result"
            res["at_time_s"] = round(sim.t, 2)
            return [res]
        if kind == "snapshot":
            return [self._frame(force_fields=True)]
        raise ScenarioError(f"unknown message type {kind!r}")

    def advance(self, wall_dt: float) -> list[dict]:
        """Advance the simulation by wall_dt seconds of real time (scaled by speed); returns frames."""
        if not self.running or self.sim is None:
            return []
        self._budget += wall_dt * self.speed
        ticks = min(MAX_TICKS_PER_ADVANCE, int(self._budget / DT))
        self._budget -= ticks * DT
        for _ in range(ticks):
            self.sim.step()
            if self.sim.finished:
                break
        if self.sim.finished:
            self.running = False
            f = self._frame(force_fields=True)
            f["metrics"] = self.sim.metrics()
            return [f]
        return [self._frame()] if ticks else []
