"""Regression tests for the three-floor shopping mall sample (real engine runs, no mocks)."""
import unittest

from engine.building import load_building, validate_file
from engine.sim.scenario import STRATEGIES
from engine.sim.simulation import run_scenario
from server.library import Library
from tests.helpers import ROOT

MALL = ROOT / "buildings" / "shopping_mall_three_floor.json"


class MallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = load_building(MALL)

    def test_validates_clean(self):
        rep = validate_file(MALL)
        self.assertTrue(rep.ok, [str(i) for i in rep.errors])
        self.assertEqual(len(rep.warnings), 0)

    def test_structure(self):
        self.assertEqual(len(self.b["floors"]), 3)
        kinds = [c["kind"] for c in self.b["connections"]]
        self.assertEqual(kinds.count("exit"), 4)
        self.assertEqual(kinds.count("stair"), 4)     # 2 stairwells x 2 floor gaps

    def test_library_and_samples_load(self):
        lib = Library()
        self.assertIn("shopping_mall_three_floor", lib.buildings)
        ids = {s["id"] for s in lib.samples() if s["building_id"] == "shopping_mall_three_floor"}
        self.assertEqual(ids, {"mall_demo_fire_exit_blocked", "mall_drill", "mall_upper_fire_stair_blocked"})

    def test_every_sample_scenario_runs_every_strategy(self):
        for smp in Library().samples():
            if smp["building_id"] != "shopping_mall_three_floor":
                continue
            for strat in STRATEGIES:
                r = run_scenario(self.b, {**smp["scenario"], "strategy": strat})
                self.assertEqual(r["evacuated"] + r["affected"] + r["remaining"], r["total"])
                self.assertEqual(r["total"], 638)

    def test_deterministic_for_same_seed(self):
        sc = {"name": "d", "strategy": "optimised", "seed": 9, "fire": {"floor": "G", "x": 30, "y": 18, "start_time": 5}}
        a, b = run_scenario(self.b, sc), run_scenario(self.b, sc)
        for k in ("evacuated", "affected", "remaining", "time_s"):
            self.assertEqual(a[k], b[k])


if __name__ == "__main__":
    unittest.main()
