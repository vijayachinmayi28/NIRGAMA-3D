import base64
import unittest

from engine.sim.agent import AFFECTED, EVACUATED, MOVING
from engine.sim.grid import DOOR_FLOW_PPS_PER_M, EDGE_LAYER_M
from engine.sim.simulation import Simulation
from tests.helpers import BUILDING, GRID


def sim(**sc):
    return Simulation(BUILDING, sc, grid=GRID)


def assert_invariants(test, s):
    seen = {}
    for a in s.agents:
        if a.cell >= 0:
            test.assertNotIn(a.cell, seen, "two agents share a cell")
            seen[a.cell] = a.id
            test.assertEqual(s.occ[a.cell], a.id)
            test.assertGreaterEqual(GRID.owner_flat[a.cell], 0, "agent inside a wall/obstacle")
            test.assertEqual(GRID.owner_flat[a.cell], a.space)
    for i, v in enumerate(s.occ):
        if v != -1:
            test.assertEqual(s.agents[v].cell, i)


class GridTests(unittest.TestCase):
    def test_every_connection_has_a_gate_with_cells(self):
        self.assertEqual(set(GRID.gates), {c["id"] for c in BUILDING["connections"]})
        for g in GRID.gates.values():
            self.assertTrue(g.zone, g.id)
            self.assertTrue(all(cells for cells in g.zone.values()), g.id)

    def test_flow_capacity_derived_from_width(self):
        g = GRID.gates["ex_main"]
        self.assertAlmostEqual(g.cap, DOOR_FLOW_PPS_PER_M * (2.4 - EDGE_LAYER_M), places=6)

    def test_walls_exist_and_gaps_at_doors(self):
        self.assertTrue(all(len(w) > 0 for w in GRID.walls))
        # the wall line y=8 on floor 0 has a gap at the lab door (x 9.5..10.5)
        segs = [s for s in GRID.walls[0] if abs(s[1] - 8) < 1e-6 and abs(s[3] - 8) < 1e-6]
        covered = any(min(s[0], s[2]) <= 10 <= max(s[0], s[2]) for s in segs)
        self.assertFalse(covered, "door position is covered by a wall")

    def test_obstacles_are_not_walkable(self):
        i = GRID.cell_at(0, 18.0, 16.0)       # centre of column col_aud_1
        self.assertEqual(GRID.owner_flat[i], -1)

    def test_agents_never_cross_walls(self):
        s = sim(occupants=150, behaviour="panic")
        for n in range(240):
            s.step()
            if n % 8 == 0:
                assert_invariants(self, s)

    def test_all_agents_resolve_in_drill(self):
        s = sim().run()
        m = s.metrics()
        self.assertTrue(m["completed"])
        self.assertEqual(m["evacuated"], m["total"])
        self.assertEqual(m["total"], 410)
        self.assertEqual(sum(e["evacuated"] for e in m["exit_utilisation"]), 410)


class CapacityTests(unittest.TestCase):
    def test_exit_throughput_never_exceeds_capacity(self):
        s = sim(occupants=250, behaviour="panic", distribution="ground").run()
        for gid, gate in GRID.gates.items():
            if not gate.is_exit:
                continue
            times = sorted(a.t_out for a in s.agents if a.exit_id == gid)
            for i, t0 in enumerate(times):
                in_window = sum(1 for t in times[i:] if t < t0 + 10.0)
                self.assertLessEqual(in_window, gate.cap * 10.0 + 3, f"{gid} exceeded capacity")

    def test_stairs_limit_upper_floor_throughput(self):
        s = sim(distribution="upper").run()
        m = s.metrics()
        self.assertTrue(m["completed"])
        n = m["total"]
        lower_bound = n / (GRID.gates["st_west"].cap + GRID.gates["st_east"].cap)
        self.assertGreater(m["evacuation_time_s"], lower_bound)
        self.assertGreater(s.crossings, n)         # every occupant used a stair and at least one door

    def test_queue_forms_at_bottleneck(self):
        m = sim().run().metrics()
        self.assertTrue(m["bottlenecks"])
        self.assertGreater(m["bottlenecks"][0]["wait_agent_seconds"], 0)
        self.assertGreater(m["peak_density_p_m2"], 1.0)


class MultiFloorTests(unittest.TestCase):
    def test_upper_floor_routes_use_stairs_then_exit(self):
        s = sim(distribution="upper")
        s.replan()
        g = GRID
        for a in s.agents[:60]:
            self.assertTrue(a.route)
            kinds = [g.gates[c].kind for c in a.route]
            self.assertIn("stair", kinds)
            self.assertEqual(kinds[-1], "exit")
            sp = g.space_ids[a.space]
            for c in a.route:               # consecutive connections must be adjacent through shared spaces
                ends = g.gates[c].ends
                self.assertIn(sp, ends)
                sp = ends[1] if ends[0] == sp else ends[0]
            self.assertEqual(sp, "OUTSIDE")

    def test_agents_change_floor_in_transit(self):
        s = sim(distribution="upper")
        seen = False
        for _ in range(800):
            s.step()
            if s.transit:
                seen = True
                z = [fr[3] for fr in s.frame()["agents"] if fr[4] == 1]
                self.assertTrue(all(0.0 <= v <= 3.6 for v in z))
                break
        self.assertTrue(seen)


class DeterminismTests(unittest.TestCase):
    def test_same_seed_same_result(self):
        a = sim(occupants=120, seed=5).run().metrics()
        b = sim(occupants=120, seed=5).run().metrics()
        self.assertEqual((a["evacuation_time_s"], a["time_90pct_s"]), (b["evacuation_time_s"], b["time_90pct_s"]))

    def test_fork_is_independent(self):
        s = sim(occupants=100)
        for _ in range(40):
            s.step()
        before = ([a.cell for a in s.agents], s.t, s.counts())
        f = s.fork()
        for _ in range(120):
            f.step()
        self.assertEqual(([a.cell for a in s.agents], s.t, s.counts()), before)
        self.assertGreater(f.t, s.t)
        self.assertIsNot(f.agents[0], s.agents[0])

    def test_field_payload_shapes(self):
        s = sim(occupants=50)
        p = s.fields_payload()
        for k in ("fire", "smoke", "density", "congestion"):
            self.assertEqual(len(p[k]), GRID.F)
            self.assertEqual(len(base64.b64decode(p[k][0])), GRID.H * GRID.W)


if __name__ == "__main__":
    unittest.main()
