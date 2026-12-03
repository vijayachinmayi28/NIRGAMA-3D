"""Scenario definition, normalisation and the evacuation strategy / behaviour presets."""
from __future__ import annotations

from engine.building.validate import OUTSIDE

STRATEGIES = {
    "nearest": {"label": "Nearest exit (baseline)", "w_cong": 0.0, "w_haz": 0.0, "periodic": False,
                "description": "Shortest path to an exit. Ignores queues and smoke; only avoids blocked connections and fire."},
    "optimised": {"label": "Capacity & congestion-aware", "w_cong": 1.0, "w_haz": 1.0, "periodic": True,
                  "description": "Travel time + projected queueing at each door/stair/exit + smoke penalty; re-planned every few seconds."},
    "optimised_safe": {"label": "Hazard-averse optimised", "w_cong": 1.0, "w_haz": 3.0, "periodic": True,
                       "description": "As 'optimised' but weighs smoke exposure three times more strongly."},
}

# Illustrative assumptions, not measured data. Reaction delay is the pre-movement time in seconds.
BEHAVIOURS = {
    "guided": {"label": "Guided / drilled", "delay": (1.0, 5.0), "speed_mult": 1.0},
    "mixed": {"label": "Mixed", "delay": (2.0, 15.0), "speed_mult": 1.0},
    "panic": {"label": "Panic", "delay": (0.0, 3.0), "speed_mult": 1.2},
}
# (name, share, mean speed m/s, sd) - assumptions
PROFILES = [("adult", 0.70, 1.30, 0.15), ("child", 0.10, 1.00, 0.12), ("elderly", 0.20, 0.85, 0.12)]

ALGORITHMS = {"ca": "Cellular Automata (Moore neighbourhood)"}
PLANNED_ALGORITHMS = {"sfm": "Social Force Model", "rvo": "Reciprocal Velocity Obstacles",
                      "continuum": "Continuum crowd"}


class ScenarioError(ValueError):
    pass


def default_scenario(building: dict) -> dict:
    return {"name": "Baseline", "algorithm": "ca", "strategy": "nearest", "behaviour": "mixed",
            "occupants": None, "distribution": "default", "fire": None,
            "blocked_connections": [], "blocked_spaces": [], "seed": 1, "max_time": 600.0}


def normalize_scenario(raw: dict | None, building: dict) -> dict:
    sc = default_scenario(building)
    raw = dict(raw or {})
    unknown = set(raw) - set(sc)
    if unknown:
        raise ScenarioError(f"unknown scenario fields: {sorted(unknown)}")
    sc.update(raw)
    conns = {c["id"] for c in building["connections"]}
    spaces = {s["id"] for s in building["spaces"]}
    floors = {f["id"] for f in building["floors"]}
    if sc["algorithm"] not in ALGORITHMS:
        raise ScenarioError(f"algorithm {sc['algorithm']!r} is not available (available: {sorted(ALGORITHMS)})")
    if sc["strategy"] not in STRATEGIES:
        raise ScenarioError(f"unknown strategy {sc['strategy']!r}")
    if sc["behaviour"] not in BEHAVIOURS:
        raise ScenarioError(f"unknown behaviour {sc['behaviour']!r}")
    if sc["occupants"] is not None:
        if not isinstance(sc["occupants"], int) or isinstance(sc["occupants"], bool) or not 0 <= sc["occupants"] <= 2000:
            raise ScenarioError("occupants must be an integer between 0 and 2000")
    d = sc["distribution"]
    if isinstance(d, dict):
        bad = set(d) - spaces
        if bad:
            raise ScenarioError(f"distribution refers to unknown spaces: {sorted(bad)}")
    elif d not in ("default", "uniform", "ground", "upper"):
        raise ScenarioError("distribution must be default, uniform, ground, upper or a {space: count} map")
    for k, valid in (("blocked_connections", conns), ("blocked_spaces", spaces)):
        if not isinstance(sc[k], list) or any(x not in valid for x in sc[k]):
            raise ScenarioError(f"{k} must be a list of known ids")
    f = sc["fire"]
    if f is not None:
        if not isinstance(f, dict) or f.get("floor") not in floors:
            raise ScenarioError("fire.floor must be a known floor id")
        for k in ("x", "y"):
            if not isinstance(f.get(k), (int, float)) or isinstance(f.get(k), bool):
                raise ScenarioError(f"fire.{k} must be a number")
        f.setdefault("start_time", 0.0)
    if not isinstance(sc["seed"], int):
        raise ScenarioError("seed must be an integer")
    if not isinstance(sc["max_time"], (int, float)) or not 10 <= sc["max_time"] <= 3600:
        raise ScenarioError("max_time must be between 10 and 3600 seconds")
    return sc


def allocate(total: int, weights: dict, caps: dict) -> dict:
    """Largest-remainder allocation of `total` people over weights, respecting per-space caps."""
    out = {k: 0 for k in weights}
    live = {k: w for k, w in weights.items() if w > 0 and caps.get(k, 0) > 0}
    remaining = total
    while remaining > 0 and live:
        s = sum(live.values())
        shares = {k: remaining * w / s for k, w in live.items()}
        base = {k: min(int(v), caps[k] - out[k]) for k, v in shares.items()}
        for k, v in base.items():
            out[k] += v
        remaining -= sum(base.values())
        order = sorted(live, key=lambda k: shares[k] - int(shares[k]), reverse=True)
        for k in order:
            if remaining <= 0:
                break
            if out[k] < caps[k]:
                out[k] += 1
                remaining -= 1
        live = {k: w for k, w in live.items() if out[k] < caps[k]}
    return out
