import csv
import io
import json
import unittest

from engine import report
from engine.agent import DecisionAgent
from engine.sim.hazard import FIRE_BLOCK
from engine.sim.scenario import STRATEGIES, ScenarioError, allocate, normalize_scenario
from engine.sim.simulation import Simulation, run_scenario
from server.library import Library
from server.session import LiveSession
from tests.helpers import BUILDING, GRID


def sim(**sc):
    return Simulation(BUILDING, sc, grid=GRID)


class ScenarioTests(unittest.TestCase):
    def test_defaults_and_validation(self):
        sc = normalize_scenario({}, BUILDING)
        self.assertEqual(sc["strategy"], "nearest")
        for bad in ({"strategy": "magic"}, {"algorithm": "sfm"}, {"blocked_connections": ["nope"]},
                    {"fire": {"floor": "F9", "x": 1, "y": 1}}, {"occupants": -3}, {"typo": 1},
                    {"distribution": {"nope": 3}}, {"max_time": 1}):
            with self.assertRaises(ScenarioError, msg=str(bad)):
                normalize_scenario(bad, BUILDING)

    def test_unimplemented_algorithms_not_offered(self):
        for name in ("sfm", "rvo", "continuum"):
            with self.assertRaises(ScenarioError):
                normalize_scenario({"algorithm": name}, BUILDING)

    def test_occupant_count_and_distribution(self):
        self.assertEqual(sim(occupants=100).total, 100)
        self.assertEqual(sim(occupants=100, distribution="uniform").total, 100)
        up = sim(distribution="upper")
        self.assertTrue(all(GRID.space_floor[a.space] == 1 for a in up.agents))
        custom = sim(distribution={"f0_lab_a": 7, "f1_class_a": 5})
        self.assertEqual(custom.total, 12)

    def test_allocate_respects_caps(self):
        out = allocate(100, {"a": 1, "b": 1}, {"a": 10, "b": 500})
        self.assertEqual(out, {"a": 10, "b": 90})


class RoutingTests(unittest.TestCase):
    def test_nearest_picks_closest_exit_for_lobby(self):
        s = sim(distribution={"f0_lobby": 10})
        s.replan()
        self.assertTrue(all(a.route == ["ex_main"] for a in s.agents))

    def test_blocked_exits_are_never_in_routes(self):
        s = sim(blocked_connections=["ex_main", "ex_north"], strategy="optimised")
        s.replan()
        for a in s.agents:
            self.assertTrue(a.route)
            self.assertNotIn("ex_main", a.route)
            self.assertNotIn("ex_north", a.route)

    def test_blocked_exit_is_not_used_in_a_run(self):
        m = sim(blocked_connections=["ex_west"], strategy="optimised").run().metrics()
        used = {e["connection"]: e["evacuated"] for e in m["exit_utilisation"]}
        self.assertEqual(used["ex_west"], 0)
        self.assertTrue(m["completed"])

    def test_blocked_corridor_removes_it_from_routes(self):
        s = sim(distribution={"f0_lobby": 10, "f0_lab_a": 10}, blocked_spaces=["f0_corridor"])
        s.replan()
        for a in s.agents:
            sp = GRID.space_ids[a.space]
            if sp == "f0_lobby":
                self.assertEqual(a.route, ["ex_main"])
            else:   # lab occupants are cut off: there is no route (and none through the blocked corridor)
                self.assertIsNone(a.route)

    def test_capacity_aware_uses_main_exit_more_than_nearest(self):
        near = sim(strategy="nearest").run().metrics()
        opt = sim(strategy="optimised").run().metrics()
        share = lambda m, e: next(x["share"] for x in m["exit_utilisation"] if x["connection"] == e)
        self.assertGreater(share(opt, "ex_main"), share(near, "ex_main"))
        self.assertTrue(near["completed"] and opt["completed"])
        self.assertLess(opt["evacuation_time_s"], near["evacuation_time_s"])
        self.assertLess(opt["time_90pct_s"], near["time_90pct_s"])

    def test_dynamic_reroute_after_exit_blocked_mid_run(self):
        s = sim(strategy="optimised")
        for _ in range(100):
            s.step()
        target = max(s.exit_count, key=s.exit_count.get) if s.exit_count else "ex_west"
        before = s.exit_count.get(target, 0)
        s.set_blocked_connection(target, True)
        for _ in range(8):
            s.step()                      # replan happens within about a second
        pending = [a for a in s.agents if a.state == 0 and a.route]
        self.assertTrue(pending)
        self.assertTrue(all(target not in a.route for a in pending))
        s.run()
        self.assertEqual(s.exit_count.get(target, 0), before + (s.exit_count.get(target, 0) - before))
        # nobody left through the blocked exit after the block (at most those already crossing that tick)
        self.assertLessEqual(s.exit_count.get(target, 0) - before, 1)
        self.assertEqual(s.counts()["evacuated"], s.total)


class HazardTests(unittest.TestCase):
    def test_fire_spreads_and_creates_smoke_and_unsafe_connections(self):
        s = sim(occupants=40)
        s.ignite("F0", 30, 4)
        for _ in range(150):
            s._hazard_step()
        hz = s.hazard
        self.assertGreater(int(hz.ignited.sum()), 100)
        self.assertGreater(float(hz.smoke.max()), 0.3)
        self.assertGreater(float(hz.fire[0].max()), 0.5)
        self.assertEqual(float(hz.fire[1].max()), 0.0)      # nothing ignites upstairs directly
        self.assertIn("d_f0_workshop", s.haz_blocked)
        # smoke has left the room through the door but stays below the fire's reach
        corridor = GRID.owner[0] == GRID.space_index["f0_corridor"]
        self.assertGreater(float(hz.smoke[0][corridor].max()), 0.0)

    def test_smoke_rises_through_stairs(self):
        s = sim(occupants=10)
        s.ignite("F0", 38, 10)                         # east stairwell, ground floor
        for _ in range(240):
            s._hazard_step()
        upper = GRID.owner[1] == GRID.space_index["f1_stair_e"]
        self.assertGreater(float(s.hazard.smoke[1][upper].max()), 0.0)

    def test_routes_avoid_fire_blocked_connections(self):
        s = sim(fire={"floor": "F0", "x": 30, "y": 7.75, "start_time": 0}, strategy="optimised")
        checks = 0
        for _ in range(4 * 150):
            t0 = s.t
            s.step()
            if s.last_replan == t0 and s.haz_blocked:
                checks += 1
                for a in s.agents:
                    if a.state == 0 and a.route:
                        for c in a.route:
                            self.assertNotIn(c, s.haz_blocked)
            if s.finished:
                break
        self.assertGreater(checks, 0)
        self.assertIn("d_f0_workshop", s.haz_blocked)

    def test_fire_start_time_is_respected(self):
        s = sim(occupants=20, fire={"floor": "F0", "x": 30, "y": 4, "start_time": 20})
        for _ in range(60):
            s.step()
        self.assertFalse(s.hazard.has_fire)
        for _ in range(40):
            s.step()
        self.assertTrue(s.hazard.has_fire)

    def test_hazard_changes_results(self):
        calm = sim(strategy="nearest").run().metrics()
        fire = sim(strategy="nearest", fire={"floor": "F0", "x": 30, "y": 4, "start_time": 0}).run().metrics()
        self.assertNotEqual(calm["evacuation_time_s"], fire["evacuation_time_s"])
        self.assertTrue(fire["hazard"]["fire_started"])

    def test_live_ignite_triggers_replan(self):
        s = sim(occupants=60)
        for _ in range(20):
            s.step()
        s.ignite("F0", 20, 10)
        self.assertTrue(s.need_replan)
        self.assertTrue(s.hazard.has_fire)


class ForkTests(unittest.TestCase):
    def test_fork_continues_exactly_like_the_original(self):
        sc = {"occupants": 200, "strategy": "nearest", "fire": {"floor": "F0", "x": 30, "y": 4, "start_time": 0},
              "blocked_connections": ["ex_east"], "seed": 4}

        def at_t(n):
            s = sim(**sc)
            for _ in range(n):
                s.step()
            return s

        a = at_t(80)
        a.set_strategy("optimised")
        a.run()
        b = at_t(80).fork()
        b.set_strategy("optimised")
        b.run()
        ma, mb = a.metrics(), b.metrics()
        self.assertEqual((ma["evacuation_time_s"], ma["evacuated"], ma["affected"]),
                         (mb["evacuation_time_s"], mb["evacuated"], mb["affected"]))
        self.assertTrue((a.hazard.fire == b.hazard.fire).all())

    def test_forked_hazard_views_track_the_hazard_model(self):
        s = sim(occupants=20)
        s.ignite("F0", 30, 4)
        f = s.fork()
        for _ in range(20):
            f._hazard_step()
        self.assertTrue((f.fire_flat == f.hazard.fire.reshape(-1)).all())
        self.assertGreater(float(f.fire_flat.max()), 0.4)


class ComparisonAgentReportTests(unittest.TestCase):
    def test_run_scenario_pair_uses_real_simulation(self):
        a = run_scenario(BUILDING, {"strategy": "nearest", "occupants": 120})
        b = run_scenario(BUILDING, {"strategy": "optimised", "occupants": 120})
        for m in (a, b):
            self.assertEqual(m["total"], 120)
            self.assertTrue(m["series"])
            self.assertIn("exit_utilisation", m)
        self.assertNotEqual(a["series"], b["series"])

    def test_agent_trace_and_recommendation(self):
        s = sim(occupants=120, strategy="nearest", fire={"floor": "F0", "x": 30, "y": 4, "start_time": 0},
                blocked_connections=["ex_east"])
        for _ in range(40):
            s.step()
        res = DecisionAgent(s, horizon=60).analyze()
        tools = [t["tool"] for t in res["trace"]]
        for need in ("observe_state", "inspect_hazards", "evaluate_routes", "simulate_strategy", "recommend"):
            self.assertIn(need, tools)
        self.assertEqual(tools.count("simulate_strategy"), len(STRATEGIES))
        self.assertIn(res["recommended"], STRATEGIES)
        self.assertEqual(len(res["candidates"]), len(STRATEGIES))
        self.assertTrue(res["reasons"])
        self.assertEqual(s.strategy, "nearest")           # analysis must not change the live simulation
        self.assertAlmostEqual(s.t, 10.0)

    def test_agent_recommendation_can_be_applied(self):
        s = sim(occupants=80)
        s.set_strategy("optimised")
        self.assertEqual(s.strategy, "optimised")
        s.run()
        self.assertTrue(s.metrics()["completed"])

    def test_report_exports(self):
        ms = [run_scenario(BUILDING, {"name": "A", "occupants": 60}),
              run_scenario(BUILDING, {"name": "B", "occupants": 60, "strategy": "optimised"})]
        rows = list(csv.DictReader(io.StringIO(report.to_csv(ms))))
        self.assertEqual([r["name"] for r in rows], ["A", "B"])
        self.assertEqual(rows[0]["total"], "60")
        self.assertEqual(len(json.loads(report.to_json(ms))["results"]), 2)
        self.assertIn("time_s,evacuated", report.series_csv(ms[0]).replace(" ", ""))


class SessionProtocolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = Library()

    def test_full_workflow(self):
        s = LiveSession(self.lib)
        self.assertEqual(s.handle({"type": "start"})[0]["type"], "error")      # nothing loaded yet
        init = s.handle({"type": "configure", "building_id": "two_floor_teaching_block",
                         "scenario": {"occupants": 60}})[0]
        self.assertEqual(init["type"], "init")
        self.assertEqual(len(init["frame"]["agents"]), 60)
        self.assertEqual(len(init["grid"]["floors"]), 2)
        self.assertEqual(init["algorithms"]["available"].keys(), {"ca"})
        self.assertIn("sfm", init["algorithms"]["planned"])
        s.handle({"type": "start"})
        frames = []
        for _ in range(30):
            frames += s.advance(0.2)
        self.assertTrue(frames)
        self.assertGreater(frames[-1]["t"], 3.0)
        fr = s.handle({"type": "ignite", "floor": "F0", "x": 10, "y": 4})[0]
        self.assertTrue(fr["fire_started"])
        fr = s.handle({"type": "block_connection", "id": "ex_main", "blocked": True})[0]
        self.assertIn("ex_main", fr["blocked_connections"])
        fr = s.handle({"type": "set_strategy", "strategy": "optimised"})[0]
        self.assertEqual(fr["strategy"], "optimised")
        res = s.handle({"type": "agent_analyze", "horizon": 40})[0]
        self.assertEqual(res["type"], "agent_result")
        out = s.handle({"type": "agent_apply", "strategy": res["recommended"]})
        self.assertEqual(out[0]["type"], "ack")
        s.handle({"type": "pause"})
        self.assertEqual(s.advance(1.0), [])
        init2 = s.handle({"type": "reset"})[0]
        self.assertEqual(init2["frame"]["t"], 0.0)

    def test_errors_do_not_crash(self):
        s = LiveSession(self.lib)
        s.handle({"type": "configure", "building_id": "two_floor_teaching_block", "scenario": {}})
        for bad in ({"type": "ignite"}, {"type": "block_connection", "id": "zzz"}, {"type": "speed", "value": 500},
                    {"type": "set_strategy", "strategy": "x"}, {"type": "configure", "building_id": "nope"},
                    {"type": "wat"}, {"type": "agent_analyze", "horizon": 1}):
            out = s.handle(bad)
            self.assertEqual(out[0]["type"], "error", bad)

    def test_run_to_completion_sends_metrics(self):
        s = LiveSession(self.lib)
        s.handle({"type": "configure", "building_id": "two_floor_teaching_block", "scenario": {"occupants": 30}})
        s.handle({"type": "speed", "value": 20})
        s.handle({"type": "start"})
        last = None
        for _ in range(400):
            fr = s.advance(0.5)
            if fr:
                last = fr[-1]
            if not s.running:
                break
        self.assertIsNotNone(last)
        self.assertTrue(last["finished"])
        self.assertIn("metrics", last)
        self.assertEqual(last["metrics"]["evacuated"], 30)


if __name__ == "__main__":
    unittest.main()
