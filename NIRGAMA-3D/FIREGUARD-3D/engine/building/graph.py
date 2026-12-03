"""Space-connectivity queries on a (validated) building document."""
from __future__ import annotations

from .validate import OUTSIDE


def build_graph(building: dict, include_blocked: bool = True,
                accessible_only: bool = False) -> dict[str, set[str]]:
    """Undirected adjacency map: node = space id (plus OUTSIDE), edge = connection."""
    adj: dict[str, set[str]] = {s["id"]: set() for s in building["spaces"]}
    adj[OUTSIDE] = set()
    for c in building["connections"]:
        if not include_blocked and c.get("initial_state") == "blocked":
            continue
        if accessible_only and not c["accessible"]:
            continue
        a, b = (e["space"] for e in c["ends"])
        adj.setdefault(a, set()).add(b)
        adj.setdefault(b, set()).add(a)
    return adj


def spaces_with_egress(building: dict, include_blocked: bool = True,
                       accessible_only: bool = False) -> set[str]:
    """Space ids that have a route to OUTSIDE (optionally step-free/accessible only)."""
    adj = build_graph(building, include_blocked, accessible_only)
    seen, stack = {OUTSIDE}, [OUTSIDE]
    while stack:
        for nxt in adj.get(stack.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    spaces = {s["id"] for s in building["spaces"]}
    if accessible_only:
        spaces = {s["id"] for s in building["spaces"] if s["accessible"]}
    return seen & spaces
