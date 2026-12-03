"""Simplified fire and smoke model on the movement grid.

ILLUSTRATIVE ONLY. It is not a validated fire-engineering model: no heat release rate,
ventilation, buoyancy or toxicity physics. It exists to drive evacuation behaviour in the demo.
"""
from __future__ import annotations

import numpy as np

FIRE_BLOCK = 0.30       # fire intensity above which a cell is impassable for routing/movement
FIRE_AFFECT = 0.50      # occupant in a cell at/above this intensity is flagged "affected"
FIRE_SPREAD_CELLS_PER_S = 0.07
FIRE_GROWTH_PER_S = 0.05
SMOKE_PRODUCTION_PER_S = 0.012
SMOKE_DIFFUSION = 0.12
SMOKE_DECAY_PER_S = 0.002
SMOKE_STAIR_RISE = 0.15
GATE_SPREAD_FACTOR = 0.25
DANGER_RADIUS_CELLS = 8   # routing treats cells this close to fire as risky (anticipates spread)


class Hazard:
    def __init__(self, grid):
        self.g = grid
        shape = (grid.F, grid.H, grid.W)
        self.fire = np.zeros(shape, dtype=np.float32)
        self.smoke = np.zeros(shape, dtype=np.float32)
        self.ignited = np.zeros(shape, dtype=bool)
        self.walk = grid.owner >= 0
        own = grid.owner
        # same-space adjacency masks: mask_d[f,r,c] True if the neighbour in direction d is in the same space
        self.same = {}
        for name, (dr, dc) in {"n": (-1, 0), "s": (1, 0), "w": (0, -1), "e": (0, 1)}.items():
            sh = np.roll(own, (-dr, -dc), axis=(1, 2))
            m = (sh == own) & (own >= 0)
            if dr == -1:
                m[:, 0, :] = False
            if dr == 1:
                m[:, -1, :] = False
            if dc == -1:
                m[:, :, 0] = False
            if dc == 1:
                m[:, :, -1] = False
            self.same[name] = (m, dr, dc)
        # cell pairs across doors/openings (smoke and fire can pass, reduced for fire)
        a, b = [], []
        for gt in grid.gates.values():
            if gt.kind in ("door", "opening"):
                for x, y in gt.partner.items():
                    if x < y:
                        a.append(x)
                        b.append(y)
        self.pa = np.array(a, dtype=np.int64)
        self.pb = np.array(b, dtype=np.int64)
        # stair coupling: lower zone -> upper zone
        self.stair_links = []
        for gt in grid.gates.values():
            if gt.kind == "stair":
                sa, sb = gt.ends
                ia, ib = grid.space_index[sa], grid.space_index[sb]
                lo, hi = (ia, ib) if grid.space_floor[ia] < grid.space_floor[ib] else (ib, ia)
                self.stair_links.append((np.array(gt.zone[lo]), np.array(gt.zone[hi])))
        self.has_fire = False
        self.fire_cells_peak = 0
        self.danger = np.zeros(shape, dtype=np.float32)

    # ---- control ---------------------------------------------------------
    def ignite(self, floor_index, x, y):
        i = self.g.cell_at(floor_index, x, y)
        if self.g.owner_flat[i] < 0:   # snap to the nearest walkable cell on that floor
            cells = np.flatnonzero(self.g.owner[floor_index].reshape(-1) >= 0) + floor_index * self.g.H * self.g.W
            cx = np.array([self.g.centre(int(k))[0] for k in cells])
            cy = np.array([self.g.centre(int(k))[1] for k in cells])
            i = int(cells[int(np.argmin((cx - x) ** 2 + (cy - y) ** 2))])
        self.ignited.reshape(-1)[i] = True
        self.fire.reshape(-1)[i] = max(self.fire.reshape(-1)[i], 0.4)
        self.has_fire = True
        return i

    # ---- dynamics (call once per simulated second) ------------------------------
    def step(self, dt, rng: np.random.Generator):
        if not self.has_fire:
            return
        fire, smoke, ig = self.fire, self.smoke, self.ignited
        burning = ig & (fire > 0.3)
        p = 1.0 - np.exp(-FIRE_SPREAD_CELLS_PER_S * dt)
        new = np.zeros_like(ig)
        for m, dr, dc in self.same.values():
            src = np.roll(burning, (-dr, -dc), axis=(1, 2))   # src[X] = burning[X + (dr, dc)]
            cand = src & m & ~ig & self.walk
            new |= cand & (rng.random(ig.shape) < p)
        flat_b = burning.reshape(-1)
        if len(self.pa):
            ga = flat_b[self.pa] & ~ig.reshape(-1)[self.pb]
            gb = flat_b[self.pb] & ~ig.reshape(-1)[self.pa]
            q = p * GATE_SPREAD_FACTOR
            nf = new.reshape(-1)
            nf[self.pb[ga & (rng.random(len(self.pa)) < q)]] = True
            nf[self.pa[gb & (rng.random(len(self.pa)) < q)]] = True
        ig |= new
        fire[new] = 0.35
        fire[ig] = np.minimum(1.0, fire[ig] + FIRE_GROWTH_PER_S * dt)
        # smoke: production, diffusion within spaces and through doors, stair rise, decay
        smoke += SMOKE_PRODUCTION_PER_S * dt * fire * ig
        delta = np.zeros_like(smoke)
        for m, dr, dc in self.same.values():
            nb = np.roll(smoke, (-dr, -dc), axis=(1, 2))
            delta += np.where(m, nb - smoke, 0.0)
        smoke += SMOKE_DIFFUSION * dt * delta
        if len(self.pa):
            sf = smoke.reshape(-1)
            d = 0.5 * SMOKE_DIFFUSION * dt * (sf[self.pb] - sf[self.pa])
            np.add.at(sf, self.pa, d)
            np.add.at(sf, self.pb, -d)
        sf = smoke.reshape(-1)
        for lo, hi in self.stair_links:
            gap = float(sf[lo].mean() - sf[hi].mean())
            if gap > 0:
                amt = SMOKE_STAIR_RISE * dt * gap
                sf[lo] -= amt
                sf[hi] += amt
        smoke -= SMOKE_DECAY_PER_S * dt
        np.clip(smoke, 0.0, 1.0, out=smoke)
        smoke[~self.walk] = 0.0
        self.fire_cells_peak = max(self.fire_cells_peak, int(ig.sum()))
        self._update_danger()

    def _update_danger(self):
        """Proximity to fire within the same space (linear fall-off), used only by routing."""
        d = self.ignited.astype(np.float32)
        frontier = d.copy()
        for k in range(1, DANGER_RADIUS_CELLS + 1):
            grown = frontier.copy()
            for m, dr, dc in self.same.values():
                grown = np.maximum(grown, np.where(m, np.roll(frontier, (-dr, -dc), axis=(1, 2)), 0.0))
            new = (grown > 0) & (d == 0)
            d[new] = 1.0 - k / (DANGER_RADIUS_CELLS + 1)
            frontier = np.where(grown > 0, 1.0, 0.0).astype(np.float32)
        self.danger = d

    # ---- queries ----------------------------------------------------------------
    def fire_at(self, i):
        return float(self.fire.reshape(-1)[i])

    def smoke_at(self, i):
        return float(self.smoke.reshape(-1)[i])

    def space_active(self):
        """Boolean per space: any smoke or fire present (used to refresh cached cost fields)."""
        g = self.g
        out = np.zeros(len(g.space_ids), dtype=bool)
        if not self.has_fire:
            return out
        act = (self.smoke > 0.02) | (self.fire > 0)
        for si in range(len(g.space_ids)):
            f = g.space_floor[si]
            out[si] = bool(act[f][g.owner[f] == si].any())
        return out
