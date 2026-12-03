import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from engine.building import (
    OUTSIDE, BuildingValidationError, load_building, spaces_with_egress,
    validate_building, validate_file,
)

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "buildings" / "two_floor_teaching_block.json"


def sample():
    with open(SAMPLE, encoding="utf-8") as fh:
        return json.load(fh)


def find(items, ident):
    return next(i for i in items if i["id"] == ident)


class SampleBuildingTests(unittest.TestCase):
    def setUp(self):
        self.b = load_building(SAMPLE)

    def test_validates_cleanly(self):
        rep = validate_file(SAMPLE)
        self.assertTrue(rep.ok, [str(i) for i in rep.issues])
        self.assertEqual(rep.warnings, [])

    def test_inventory(self):
        self.assertEqual([f["id"] for f in self.b["floors"]], ["F0", "F1"])
        self.assertEqual(len(self.b["spaces"]), 18)
        kinds = [c["kind"] for c in self.b["connections"]]
        self.assertEqual(kinds.count("exit"), 4)
        self.assertEqual(kinds.count("stair"), 2)
        self.assertEqual(len(self.b["obstacles"]), 3)

    def test_ids_unique(self):
        for key in ("floors", "spaces", "connections", "obstacles"):
            ids = [i["id"] for i in self.b[key]]
            self.assertEqual(len(ids), len(set(ids)), key)

    def test_occupancy_totals(self):
        per_floor = {}
        for s in self.b["spaces"]:
            per_floor[s["floor"]] = per_floor.get(s["floor"], 0) + s.get("default_occupancy", 0)
            self.assertLessEqual(s.get("default_occupancy", 0), s["capacity"])
        self.assertEqual(per_floor, {"F0": 195, "F1": 215})

    def test_every_space_reaches_an_exit(self):
        self.assertEqual(spaces_with_egress(self.b), {s["id"] for s in self.b["spaces"]})

    def test_first_floor_depends_on_stairs(self):
        # With both stairs blocked, no first-floor space has a route out.
        for c in self.b["connections"]:
            if c["kind"] == "stair":
                c["initial_state"] = "blocked"
        reach = spaces_with_egress(self.b, include_blocked=False)
        self.assertTrue(all(not s.startswith("f1_") for s in reach))
        self.assertIn("f0_lab_a", reach)

    def test_one_stair_blocked_keeps_first_floor_connected(self):
        find(self.b["connections"], "st_west")["initial_state"] = "blocked"
        reach = spaces_with_egress(self.b, include_blocked=False)
        self.assertIn("f1_class_a", reach)  # still reachable via the east stair

    def test_accessibility_audit_matches_design(self):
        # Ground floor has step-free egress; first floor does not (stairs only).
        acc = spaces_with_egress(self.b, accessible_only=True)
        self.assertIn("f0_lobby", acc)
        self.assertIn("f0_auditorium", acc)
        self.assertFalse(any(s.startswith("f1_") for s in acc))

    def test_exit_geometry_points_outside(self):
        for c in self.b["connections"]:
            if c["kind"] == "exit":
                self.assertEqual([e["space"] for e in c["ends"]].count(OUTSIDE), 1)


class ValidationFailureTests(unittest.TestCase):
    def assertInvalid(self, mutate, fragment):
        b = sample()
        mutate(b)
        rep = validate_building(b)
        self.assertFalse(rep.ok, "expected validation to fail")
        text = "\n".join(str(i) for i in rep.errors)
        self.assertIn(fragment, text)

    def test_missing_required_field(self):
        self.assertInvalid(lambda b: b.pop("floors"), "required field missing")

    def test_unknown_field_rejected(self):
        self.assertInvalid(lambda b: b["spaces"][0].update(colour="red"), "unknown field")

    def test_bad_schema_version(self):
        self.assertInvalid(lambda b: b.update(schema_version="9.0.0"), "unsupported version")
        self.assertInvalid(lambda b: b.update(schema_version="one"), "must look like")

    def test_wrong_units(self):
        self.assertInvalid(lambda b: b.update(units="ft"), "must be 'm'")

    def test_duplicate_id(self):
        self.assertInvalid(lambda b: b["spaces"][1].update(id=b["spaces"][0]["id"]), "duplicate id")

    def test_reserved_outside_id(self):
        self.assertInvalid(lambda b: b["spaces"][0].update(id="OUTSIDE"), "reserved")

    def test_unknown_floor(self):
        self.assertInvalid(lambda b: b["spaces"][0].update(floor="F9"), "unknown floor")

    def test_unknown_space_in_connection(self):
        self.assertInvalid(lambda b: b["connections"][0]["ends"][0].update(space="nope"), "unknown space")

    def test_occupancy_over_capacity(self):
        self.assertInvalid(lambda b: b["spaces"][4].update(default_occupancy=999), "exceeds capacity")

    def test_negative_width(self):
        self.assertInvalid(lambda b: b["connections"][0].update(width_m=-1), "must be >")

    def test_zero_area_polygon(self):
        self.assertInvalid(lambda b: b["spaces"][0].update(polygon=[[0, 0], [1, 1], [2, 2]]), "zero area")

    def test_self_intersecting_polygon(self):
        self.assertInvalid(
            lambda b: b["spaces"][0].update(polygon=[[0, 0], [4, 4], [4, 0], [0, 4]]), "cross or touch")

    def test_self_intersecting_polygon_with_nonzero_area(self):
        self.assertInvalid(
            lambda b: b["spaces"][0].update(polygon=[[0, 0], [6, 0], [0, 4], [4, 6]]), "cross or touch")

    def test_repeated_closing_point(self):
        self.assertInvalid(
            lambda b: b["spaces"][0].update(polygon=[[0, 0], [4, 0], [4, 4], [0, 0]]), "do not repeat")

    def test_door_not_on_wall(self):
        def m(b):
            for e in find(b["connections"], "d_f0_lab_a")["ends"]:
                e["at"] = [10, 5]
        self.assertInvalid(m, "not on the wall")

    def test_door_ends_must_coincide(self):
        self.assertInvalid(
            lambda b: find(b["connections"], "d_f0_lab_a")["ends"][1].update(at=[14, 8]),
            "same location")

    def test_door_across_floors_rejected(self):
        self.assertInvalid(
            lambda b: find(b["connections"], "d_f0_lab_a")["ends"][1].update(space="f1_corridor"),
            "same floor")

    def test_exit_requires_outside(self):
        self.assertInvalid(
            lambda b: find(b["connections"], "ex_main")["ends"][1].update(space="f0_corridor"),
            "exactly one")

    def test_outside_only_for_exits(self):
        self.assertInvalid(
            lambda b: find(b["connections"], "d_f0_lab_a")["ends"][1].update(space="OUTSIDE"),
            "only allowed for kind 'exit'")

    def test_stair_same_floor_rejected(self):
        self.assertInvalid(
            lambda b: find(b["connections"], "st_west")["ends"][1].update(space="f0_stair_e"),
            "vertically adjacent")

    def test_stair_must_join_stair_spaces(self):
        def m(b):
            find(b["spaces"], "f1_stair_w")["type"] = "room"
        self.assertInvalid(m, "type 'stair'")

    def test_stair_requires_length(self):
        self.assertInvalid(lambda b: find(b["connections"], "st_west").pop("length_m"), "required for kind")

    def test_obstacle_outside_any_space(self):
        self.assertInvalid(
            lambda b: b["obstacles"][0].update(polygon=[[100, 100], [101, 100], [101, 101], [100, 101]]),
            "not located inside")

    def test_no_exits(self):
        def m(b):
            b["connections"] = [c for c in b["connections"] if c["kind"] != "exit"]
        self.assertInvalid(m, "no exits")

    def test_isolated_space_has_no_route(self):
        def m(b):
            b["connections"] = [c for c in b["connections"]
                                if "f0_seminar" not in [e["space"] for e in c["ends"]]]
        self.assertInvalid(m, "f0_seminar")

    def test_non_object_root(self):
        rep = validate_building([])
        self.assertFalse(rep.ok)

    def test_garbage_never_raises(self):
        for junk in (None, 5, "x", {"floors": 3, "spaces": "a", "connections": {}}):
            validate_building(junk)  # must not raise


class WarningTests(unittest.TestCase):
    def test_narrow_accessible_door_warns(self):
        b = sample()
        find(b["connections"], "d_f0_seminar")["width_m"] = 0.7
        rep = validate_building(b)
        self.assertTrue(rep.ok)
        self.assertTrue(any("narrow" in w.message for w in rep.warnings))

    def test_rise_mismatch_warns(self):
        b = sample()
        find(b["connections"], "st_west")["rise_m"] = 3.0
        rep = validate_building(b)
        self.assertTrue(rep.ok)
        self.assertTrue(any("rise_m" in w.path for w in rep.warnings))


class ExtensibilityTests(unittest.TestCase):
    def test_x_fields_and_extensions_allowed(self):
        b = sample()
        b["x_scenario_hint"] = {"anything": [1, 2, 3]}
        b["extensions"] = {"profiles": [], "hazards": [], "algorithms": {"ca": {}}}
        b["spaces"][0]["x_ceiling_material"] = "concrete"
        b["connections"][0]["x_fire_rating_min"] = 30
        b["floors"][0]["x_notes"] = "ok"
        self.assertTrue(validate_building(b).ok)

    def test_schema_does_not_mutate_input(self):
        b = sample()
        snapshot = copy.deepcopy(b)
        validate_building(b)
        self.assertEqual(b, snapshot)


class LoaderTests(unittest.TestCase):
    def test_load_invalid_raises_with_report(self):
        b = sample()
        b.pop("name")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "bad.json"
            p.write_text(json.dumps(b), encoding="utf-8")
            with self.assertRaises(BuildingValidationError) as cm:
                load_building(p)
            self.assertFalse(cm.exception.report.ok)

    def test_malformed_json_reported(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "broken.json"
            p.write_text("{not json", encoding="utf-8")
            self.assertFalse(validate_file(p).ok)
            with self.assertRaises(BuildingValidationError):
                load_building(p)

    def test_missing_file_reported(self):
        self.assertFalse(validate_file(ROOT / "buildings" / "does_not_exist.json").ok)


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "engine.building", *args],
                              cwd=ROOT, capture_output=True, text=True, timeout=60)

    def test_cli_ok_on_default_buildings(self):
        r = self.run_cli()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("OK", r.stdout)

    def test_cli_fails_on_invalid_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "bad.json"
            p.write_text("{}", encoding="utf-8")
            r = self.run_cli(str(p))
        self.assertEqual(r.returncode, 1)
        self.assertIn("INVALID", r.stdout)


if __name__ == "__main__":
    unittest.main()
