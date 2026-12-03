"""Per-floor movement grids and connection gates derived from the building JSON.

Cells are addressed by a flat index  i = (floor*H + row)*W + col.
Walkable cells belong to exactly one space (`owner`). Movement between cells of
different spaces is only possible through a *gate* (door/opening/exit/stair), which is
how walls, door widths and capacities are enforced.

Flow-capacity defaults are ASSUMPTIONS (see docs/simulation.md), not validated values.
"""
from __future__ import annotations

import heapq
import math

import numpy as np

from engine.building.validate import OUTSIDE

DOOR_FLOW_PPS_PER_M = 1.3      # people / s / metre of effective width (assumption)
STAIR_FLOW_PPS_PER_M = 1.0     # assumption
EDGE_LAYER_M = 0.3             # effective width = clear width - 0.3 m (assumption)
MIN_FLOW_PPS = 0.3
MOVES8 = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]


def poly_mask(poly, X, Y):
    inside = np.zeros(X.shape, dtype=bool)
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if y1 == y2:
            continue
        cond = (y1 > Y) != (y2 > Y)
        xint = (x2 - x1) * (Y - y1) / (y2 - y1) + x1
        inside ^= cond & (X < xint)
    return inside


class Gate:
    """Static description of one connection as seen by the movement grid."""
    __slots__ = ("id", "kind", "name", "width", "cap", "length", "ends", "at", "zone",
                 "zone_set", "partner", "arrive", "accessible", "initial_blocked", "is_exit")

    def __init__(self, c: dict):
        self.id = c["id"]
        self.kind = c["kind"]
        self.name = c.get("name", c["id"])
        self.width = float(c["width_m"])
        self.length = float(c.get("length_m", 0.0))
        self.ends = [e["space"] for e in c["ends"]]
        self.at = {e["space"]: (float(e["at"][0]), float(e["at"][1])) for e in c["ends"]}
        self.accessible = bool(c["accessible"])
        self.initial_blocked = c.get("initial_state") == "blocked"
        self.is_exit = c["kind"] == "exit"
        per_m = STAIR_FLOW_PPS_PER_M if c["kind"] in ("stair", "ramp") else DOOR_FLOW_PPS_PER_M
        derived = max(MIN_FLOW_PPS, per_m * max(0.0, self.width - EDGE_LAYER_M))
        self.cap = float(c.get("flow_capacity_pps", derived))
        self.zone: dict[int, list[int]] = {}      # space index -> cells from which the gate can be used
        self.zone_set: dict[int, set[int]] = {}
        self.partner: dict[int, int] = {}         # cell -> cell on the other side (-1 = outside)
        self.arrive: dict[int, list[int]] = {}    # stairs: space index -> candidate arrival cells


class BuildingGrid:
    def __init__(self, building: dict):
        self.building = building
        self.cs = float(building.get("grid", {}).get("cell_size_m", 0.5))
        floors = sorted(building["floors"], key=lambda f: f["level"])
        self.floor_ids = [f["id"] for f in floors]
        self.floor_names = [f["name"] for f in floors]
        self.elevation = [float(f["elevation_m"]) for f in floors]
        self.height = [float(f["height_m"]) for f in floors]
        self.floor_index = {fid: i for i, fid in enumerate(self.floor_ids)}
        pts = [p for s in building["spaces"] for p in s["polygon"]]
        self.ox = min(p[0] for p in pts)
        self.oy = min(p[1] for p in pts)
        self.W = int(math.ceil((max(p[0] for p in pts) - self.ox) / self.cs - 1e-9))
        self.H = int(math.ceil((max(p[1] for p in pts) - self.oy) / self.cs - 1e-9))
        self.F = len(self.floor_ids)
        self.N = self.F * self.H * self.W
        self.space_ids = [s["id"] for s in building["spaces"]]
        self.space_index = {sid: i for i, sid in enumerate(self.space_ids)}
        self.space_info = building["spaces"]
        self.space_floor = [self.floor_index[s["floor"]] for s in building["spaces"]]
        self._rasterise()
        self.owner_flat = self.owner.reshape(-1)
        self._build_adjacency()
        self.gates: dict[str, Gate] = {}
        for c in building["connections"]:
            g = Gate(c)
            self._build_gate(g)
            self.gates[g.id] = g
        self.space_gates: dict[int, list[str]] = {i: [] for i in range(len(self.space_ids))}
        for g in self.gates.values():
            for sid in g.ends:
                if sid != OUTSIDE:
                    self.space_gates[self.space_index[sid]].append(g.id)
        self.space_cells = [np.flatnonzero(self.owner_flat == i).tolist() for i in range(len(self.space_ids))]
        self.walls = self._build_walls()

    # ---- coordinates -------------------------------------------------
    def idx(self, f, r, c):
        return (f * self.H + r) * self.W + c

    def rc(self, i):
        f, rem = divmod(i, self.H * self.W)
        r, c = divmod(rem, self.W)
        return f, r, c

    def centre(self, i):
        f, r, c = self.rc(i)
        return self.ox + (c + 0.5) * self.cs, self.oy + (r + 0.5) * self.cs

    def cell_at(self, f, x, y):
        c = min(self.W - 1, max(0, int((x - self.ox) // self.cs)))
        r = min(self.H - 1, max(0, int((y - self.oy) // self.cs)))
        return self.idx(f, r, c)

    # ---- construction ---------------------------------------------------
    def _rasterise(self):
        xs = self.ox + (np.arange(self.W) + 0.5) * self.cs
        ys = self.oy + (np.arange(self.H) + 0.5) * self.cs
        X, Y = np.meshgrid(xs, ys)
        self.owner = np.full((self.F, self.H, self.W), -1, dtype=np.int16)
        for si, s in enumerate(self.building["spaces"]):
            f = self.floor_index[s["floor"]]
            m = poly_mask([tuple(p) for p in s["polygon"]], X, Y) & (self.owner[f] == -1)
            self.owner[f][m] = si
        self.obstacle = np.zeros_like(self.owner, dtype=bool)
        for o in self.building.get("obstacles", []):
            f = self.floor_index[o["floor"]]
            m = poly_mask([tuple(p) for p in o["polygon"]], X, Y)
            self.obstacle[f] |= m
            self.owner[f][m] = -1

    def _build_adjacency(self):
        H, W, F = self.H, self.W, self.F
        own = self.owner

        def same(f, r, c, r2, c2):
            return (0 <= r2 < H and 0 <= c2 < W and own[f, r, c] >= 0
                    and own[f, r2, c2] == own[f, r, c])

        self.adj: list[list[tuple[int, float]]] = [[] for _ in range(self.N)]
        for f in range(F):
            for r in range(H):
                for c in range(W):
                    if own[f, r, c] < 0:
                        continue
                    i = self.idx(f, r, c)
                    for dr, dc in MOVES8:
                        r2, c2 = r + dr, c + dc
                        if not same(f, r, c, r2, c2):
                            continue
                        if dr and dc and not (same(f, r, c, r + dr, c) and same(f, r, c, r, c + dc)):
                            continue  # no corner cutting
                        self.adj[i].append((self.idx(f, r2, c2), 1.41421356 if dr and dc else 1.0))

    def _build_gate(self, g: Gate):
        cs = self.cs
        if g.kind in ("door", "opening", "exit"):
            self._door_pairs(g)
        else:
            for sid in g.ends:
                si = self.space_index[sid]
                f = self.space_floor[si]
                ax, ay = g.at[sid]
                rad = max(0.9, g.width / 2 + 0.3)
                cells = [i for i in self.space_cells_raw(si)
                         if math.hypot(self.centre(i)[0] - ax, self.centre(i)[1] - ay) <= rad]
                if not cells:
                    cells = [self.cell_at(f, ax, ay)]
                g.zone[si] = cells
                g.zone_set[si] = set(cells)
                near = sorted(self.space_cells_raw(si),
                              key=lambda i: math.hypot(self.centre(i)[0] - ax, self.centre(i)[1] - ay))
                g.arrive[si] = near[:40]

    def space_cells_raw(self, si):
        f = self.space_floor[si]
        base = f * self.H * self.W
        sub = np.flatnonzero(self.owner[f].reshape(-1) == si)
        return (sub + base).tolist()

    def _door_pairs(self, g: Gate):
        cs = self.cs
        half = g.width / 2 + cs / 4
        if g.is_exit:
            real = next(s for s in g.ends if s != OUTSIDE)
            out_at = g.at[OUTSIDE]
            ax, ay = g.at[real]
            dx, dy = out_at[0] - ax, out_at[1] - ay
            d = (0, int(math.copysign(1, dx))) if abs(dx) >= abs(dy) else (int(math.copysign(1, dy)), 0)
            dirs = [d]
            sides = [real]
        else:
            sides = list(g.ends)
            dirs = [(-1, 0), (1, 0), (0, -1), (0, 1)]
        pairs = []
        for sid in sides:
            si = self.space_index[sid]
            f = self.space_floor[si]
            ax, ay = g.at[sid]
            for i in self.space_cells_raw(si):
                x, y = self.centre(i)
                if math.hypot(x - ax, y - ay) > half + cs:
                    continue
                _, r, c = self.rc(i)
                for dr, dc in dirs:
                    r2, c2 = r + dr, c + dc
                    inb = 0 <= r2 < self.H and 0 <= c2 < self.W
                    if g.is_exit:
                        ok = (not inb) or self.owner[f, r2, c2] == -1
                    else:
                        other = self.space_index[g.ends[1] if sid == g.ends[0] else g.ends[0]]
                        ok = inb and self.owner[f, r2, c2] == other
                    if not ok:
                        continue
                    mx, my = x + dc * cs / 2, y + dr * cs / 2
                    pairs.append((math.hypot(mx - ax, my - ay), i, self.idx(f, r2, c2) if inb else -1, si))
        if not pairs:
            raise ValueError(f"connection {g.id!r}: no wall cells found at its position")
        near = [p for p in pairs if p[0] <= half] or [min(pairs)]
        for _, a, b, si in near:
            g.partner[a] = b
            if b >= 0:
                g.partner[b] = a
            g.zone.setdefault(si, []).append(a)
            if b >= 0:
                sj = int(self.owner_flat[b])
                g.zone.setdefault(sj, []).append(b)
        for si, cells in g.zone.items():
            cells[:] = sorted(set(cells))
            g.zone_set[si] = set(cells)

    def _build_walls(self):
        """Merged wall segments per floor: [[x0,y0,x1,y1], ...] from cell boundaries without a gate."""
        H, W = self.H, self.W
        gate_pairs = set()
        for g in self.gates.values():
            if g.kind in ("door", "opening", "exit"):
                for a, b in g.partner.items():
                    gate_pairs.add((a, b))
        out = []
        for f in range(self.F):
            pad = np.full((H + 2, W + 2), -1, dtype=np.int16)
            pad[1:-1, 1:-1] = self.owner[f]
            segs = []
            # vertical boundaries between column c and c+1 (c = -1..W-1)
            for c in range(-1, W):
                run = None
                for r in range(H + 1):
                    wall = False
                    if r < H:
                        a, b = int(pad[r + 1, c + 1]), int(pad[r + 1, c + 2])
                        if a != b and (a >= 0 or b >= 0):
                            ia = self.idx(f, r, c) if c >= 0 else -2
                            ib = self.idx(f, r, c + 1) if c + 1 < W else -2
                            wall = not ((ia, ib) in gate_pairs or (ib, ia) in gate_pairs
                                        or (ia, -1) in gate_pairs and b < 0 or (ib, -1) in gate_pairs and a < 0)
                    if wall and run is None:
                        run = r
                    if not wall and run is not None:
                        x = self.ox + (c + 1) * self.cs
                        segs.append([x, self.oy + run * self.cs, x, self.oy + r * self.cs])
                        run = None
            for r in range(-1, H):
                run = None
                for c in range(W + 1):
                    wall = False
                    if c < W:
                        a, b = int(pad[r + 1, c + 1]), int(pad[r + 2, c + 1])
                        if a != b and (a >= 0 or b >= 0):
                            ia = self.idx(f, r, c) if r >= 0 else -2
                            ib = self.idx(f, r + 1, c) if r + 1 < H else -2
                            wall = not ((ia, ib) in gate_pairs or (ib, ia) in gate_pairs
                                        or (ia, -1) in gate_pairs and b < 0 or (ib, -1) in gate_pairs and a < 0)
                    if wall and run is None:
                        run = c
                    if not wall and run is not None:
                        y = self.oy + (r + 1) * self.cs
                        segs.append([self.ox + run * self.cs, y, self.ox + c * self.cs, y])
                        run = None
            out.append([[round(v, 3) for v in s] for s in segs])
        return out

    # ---- cost fields ----------------------------------------------------------
    def field(self, sources, space_index, cell_cost=None, blocked=None):
        """Dijkstra distance (in cell units) inside one space from `sources` (cells).

        cell_cost(i) -> multiplier (>=1) for entering cell i; blocked(i) -> True to forbid.
        """
        dist = {}
        heap = []
        for s in sources:
            if blocked is None or not blocked(s):
                dist[s] = 0.0
                heap.append((0.0, s))
        heapq.heapify(heap)
        while heap:
            d, i = heapq.heappop(heap)
            if d > dist.get(i, 1e18):
                continue
            for j, step in self.adj[i]:
                if blocked is not None and blocked(j):
                    continue
                nd = d + step * (cell_cost(j) if cell_cost else 1.0)
                if nd < dist.get(j, 1e18):
                    dist[j] = nd
                    heapq.heappush(heap, (nd, j))
        return dist
