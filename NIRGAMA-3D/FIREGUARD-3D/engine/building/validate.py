"""Validation of the NIRGAMA 3D building JSON (schema version 0.1.x).

Pure Python, no third-party dependencies. Two layers:
  1. structural: required/unknown fields, types, enums, ranges, unique ids
  2. semantic: references, geometry, door/stair placement, egress connectivity

Extension rule: any object may carry extra fields whose names start with ``x_``;
the top level also has a free-form ``extensions`` object. Any other unknown
field is an error, so typos are caught instead of silently ignored.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .geometry import (
    EPS, boundary_distance, point_in_polygon, polygon_area, polygon_centroid,
    polygon_self_intersects,
)

SCHEMA_VERSION = "0.1.0"
SUPPORTED_MAJOR_MINOR = (0, 1)
OUTSIDE = "OUTSIDE"              # reserved graph node: beyond the building
BOUNDARY_TOL_M = 0.15            # how far a door may sit from a wall line
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]*$")
VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")

SPACE_TYPES = {"room", "corridor", "lobby", "hall", "stair", "service"}
CONNECTION_KINDS = {"door", "opening", "exit", "stair", "ramp"}
OBSTACLE_KINDS = {"column", "furniture", "equipment", "other"}
INITIAL_STATES = {"open", "blocked"}
SOURCE_TYPES = {"synthetic", "surveyed", "derived", "other"}


@dataclass(frozen=True)
class Issue:
    level: str          # "error" | "warning"
    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.level.upper():7} {self.path}: {self.message}"


@dataclass
class ValidationReport:
    issues: list[Issue] = field(default_factory=list)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.level == "error"]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.level == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


class _Validator:
    def __init__(self, data):
        self.data = data
        self.report = ValidationReport()

    # -- issue helpers -------------------------------------------------
    def err(self, path, msg):
        self.report.issues.append(Issue("error", path, msg))

    def warn(self, path, msg):
        self.report.issues.append(Issue("warning", path, msg))

    # -- generic field helpers -----------------------------------------
    def keys(self, obj, path, required, optional=()) -> bool:
        if not isinstance(obj, dict):
            self.err(path, "must be an object")
            return False
        for k in required:
            if k not in obj:
                self.err(f"{path}.{k}", "required field missing")
        allowed = set(required) | set(optional)
        for k in obj:
            if k not in allowed and not str(k).startswith("x_"):
                self.err(f"{path}.{k}", "unknown field (custom fields must start with 'x_')")
        return True

    def string(self, obj, key, path, required=True):
        if key not in obj:
            return None
        v = obj[key]
        if not isinstance(v, str) or not v.strip():
            self.err(f"{path}.{key}", "must be a non-empty string")
            return None
        return v

    def ident(self, obj, key, path):
        v = self.string(obj, key, path)
        if v is not None and not ID_RE.match(v):
            self.err(f"{path}.{key}", f"invalid id {v!r} (use letters, digits, '_' or '-')")
            return None
        return v

    def number(self, obj, key, path, lo=None, hi=None, exclusive_lo=False):
        if key not in obj:
            return None
        v = obj[key]
        if not _is_num(v):
            self.err(f"{path}.{key}", "must be a finite number")
            return None
        if lo is not None and (v <= lo if exclusive_lo else v < lo):
            self.err(f"{path}.{key}", f"must be {'>' if exclusive_lo else '>='} {lo}")
            return None
        if hi is not None and v > hi:
            self.err(f"{path}.{key}", f"must be <= {hi}")
            return None
        return v

    def integer(self, obj, key, path, lo=None):
        if key not in obj:
            return None
        v = obj[key]
        if not _is_int(v):
            self.err(f"{path}.{key}", "must be an integer")
            return None
        if lo is not None and v < lo:
            self.err(f"{path}.{key}", f"must be >= {lo}")
            return None
        return v

    def boolean(self, obj, key, path):
        if key not in obj:
            return None
        if not isinstance(obj[key], bool):
            self.err(f"{path}.{key}", "must be true or false")
            return None
        return obj[key]

    def enum(self, obj, key, path, allowed):
        if key not in obj:
            return None
        if obj[key] not in allowed:
            self.err(f"{path}.{key}", f"must be one of {sorted(allowed)}")
            return None
        return obj[key]

    def point(self, v, path):
        if (isinstance(v, (list, tuple)) and len(v) == 2
                and all(_is_num(c) for c in v)):
            return (float(v[0]), float(v[1]))
        self.err(path, "must be a [x, y] pair of finite numbers (metres)")
        return None

    def polygon(self, v, path):
        if not isinstance(v, list) or len(v) < 3:
            self.err(path, "must be a list of at least 3 [x, y] points")
            return None
        pts = [self.point(p, f"{path}[{i}]") for i, p in enumerate(v)]
        if any(p is None for p in pts):
            return None
        if pts[0] == pts[-1]:
            self.err(path, "do not repeat the first point at the end (polygons close implicitly)")
            return None
        if polygon_self_intersects(pts):
            self.err(path, "polygon edges cross or touch each other")
            return None
        if abs(polygon_area(pts)) < 1e-6:
            self.err(path, "polygon has zero area")
            return None
        return pts

    def tags(self, obj, path):
        if "tags" in obj:
            t = obj["tags"]
            if not isinstance(t, list) or not all(isinstance(s, str) and s for s in t):
                self.err(f"{path}.tags", "must be a list of non-empty strings")

    # -- sections --------------------------------------------------------
    def run(self) -> ValidationReport:
        d = self.data
        if not self.keys(d, "$", ["schema_version", "id", "name", "units", "floors", "spaces", "connections"],
                         ["description", "grid", "source", "obstacles", "extensions"]):
            return self.report
        self.check_header(d)
        floors = self.check_floors(d.get("floors"))
        spaces = self.check_spaces(d.get("spaces"), floors)
        conns = self.check_connections(d.get("connections"), floors, spaces)
        self.check_obstacles(d.get("obstacles", []), floors, spaces)
        self.check_egress(spaces, conns)
        return self.report

    def check_header(self, d):
        v = d.get("schema_version")
        m = VERSION_RE.match(v) if isinstance(v, str) else None
        if not m:
            if "schema_version" in d:
                self.err("$.schema_version", "must look like '0.1.0'")
        elif (int(m.group(1)), int(m.group(2))) != SUPPORTED_MAJOR_MINOR:
            self.err("$.schema_version", f"unsupported version {v}; this validator supports 0.1.x")
        self.ident(d, "id", "$")
        self.string(d, "name", "$")
        if "units" in d and d["units"] != "m":
            self.err("$.units", "must be 'm' (metres)")
        if "description" in d and not isinstance(d["description"], str):
            self.err("$.description", "must be a string")
        if "grid" in d and self.keys(d["grid"], "$.grid", ["cell_size_m"]):
            self.number(d["grid"], "cell_size_m", "$.grid", lo=0, exclusive_lo=True)
        if "source" in d and self.keys(d["source"], "$.source", ["type"], ["notes"]):
            self.enum(d["source"], "type", "$.source", SOURCE_TYPES)
        if "extensions" in d and not isinstance(d["extensions"], dict):
            self.err("$.extensions", "must be an object")

    def collect(self, items, path, required, optional=(), idkey="id"):
        """Iterate list items with key checking and unique-id tracking."""
        if not isinstance(items, list):
            self.err(path, "must be a list")
            return
        seen = set()
        for i, it in enumerate(items):
            p = f"{path}[{i}]"
            if not self.keys(it, p, required, optional):
                continue
            ident = self.ident(it, idkey, p)
            if ident is not None:
                if ident in seen:
                    self.err(f"{p}.{idkey}", f"duplicate id {ident!r}")
                    continue
                seen.add(ident)
            yield p, it, ident

    def check_floors(self, items):
        floors = {}
        if not isinstance(items, list) or not items:
            if items is not None:
                self.err("$.floors", "must be a non-empty list")
            return floors
        for p, f, fid in self.collect(items, "$.floors", ["id", "name", "level", "elevation_m", "height_m"]):
            self.string(f, "name", p)
            lvl = self.integer(f, "level", p)
            elev = self.number(f, "elevation_m", p)
            self.number(f, "height_m", p, lo=0, exclusive_lo=True)
            if fid is not None and lvl is not None and elev is not None:
                floors[fid] = {"level": lvl, "elevation_m": elev}
        levels = [f["level"] for f in floors.values()]
        if len(levels) != len(set(levels)):
            self.err("$.floors", "floor levels must be unique")
        ordered = sorted(floors.values(), key=lambda f: f["level"])
        for a, b in zip(ordered, ordered[1:]):
            if b["elevation_m"] <= a["elevation_m"]:
                self.err("$.floors", "elevation_m must increase with level")
        return floors

    def check_spaces(self, items, floors):
        spaces = {}
        if not isinstance(items, list) or not items:
            if items is not None:
                self.err("$.spaces", "must be a non-empty list")
            return spaces
        req = ["id", "floor", "type", "name", "polygon", "capacity", "accessible"]
        for p, s, sid in self.collect(items, "$.spaces", req, ["default_occupancy", "tags"]):
            if sid == OUTSIDE:
                self.err(f"{p}.id", f"{OUTSIDE!r} is reserved")
                continue
            fl = self.string(s, "floor", p)
            if fl is not None and fl not in floors:
                self.err(f"{p}.floor", f"unknown floor {fl!r}")
            typ = self.enum(s, "type", p, SPACE_TYPES)
            self.string(s, "name", p)
            poly = self.polygon(s["polygon"], f"{p}.polygon") if "polygon" in s else None
            cap = self.integer(s, "capacity", p, lo=0)
            occ = self.integer(s, "default_occupancy", p, lo=0)
            if cap is not None and occ is not None and occ > cap:
                self.err(f"{p}.default_occupancy", f"{occ} exceeds capacity {cap}")
            self.boolean(s, "accessible", p)
            self.tags(s, p)
            if sid is not None and poly is not None and fl in floors and typ is not None:
                spaces[sid] = {"floor": fl, "type": typ, "polygon": poly}
        return spaces

    def check_end(self, end, path, spaces):
        if not self.keys(end, path, ["space", "at"]):
            return None
        sp = self.string(end, "space", path)
        at = self.point(end["at"], f"{path}.at") if "at" in end else None
        if sp is None or at is None:
            return None
        if sp != OUTSIDE and sp not in spaces:
            self.err(f"{path}.space", f"unknown space {sp!r}")
            return None
        return sp, at

    def check_connections(self, items, floors, spaces):
        conns = {}
        if not isinstance(items, list) or not items:
            if items is not None:
                self.err("$.connections", "must be a non-empty list")
            return conns
        req = ["id", "kind", "ends", "width_m", "accessible"]
        opt = ["name", "flow_capacity_pps", "length_m", "rise_m", "initial_state", "accessibility", "tags"]
        for p, c, cid in self.collect(items, "$.connections", req, opt):
            kind = self.enum(c, "kind", p, CONNECTION_KINDS)
            width = self.number(c, "width_m", p, lo=0, hi=20, exclusive_lo=True)
            acc = self.boolean(c, "accessible", p)
            self.number(c, "flow_capacity_pps", p, lo=0, exclusive_lo=True)
            self.enum(c, "initial_state", p, INITIAL_STATES)
            self.tags(c, p)
            if "name" in c:
                self.string(c, "name", p)
            if "accessibility" in c and self.keys(c["accessibility"], f"{p}.accessibility", [],
                                                  ["step_free", "clear_width_m", "notes"]):
                a = c["accessibility"]
                self.boolean(a, "step_free", f"{p}.accessibility")
                self.number(a, "clear_width_m", f"{p}.accessibility", lo=0, exclusive_lo=True)
                if "notes" in a and not isinstance(a["notes"], str):
                    self.err(f"{p}.accessibility.notes", "must be a string")
            if kind in ("stair", "ramp"):
                self.number(c, "length_m", p, lo=0, exclusive_lo=True)
                if "length_m" not in c:
                    self.err(f"{p}.length_m", f"required for kind {kind!r}")
                self.number(c, "rise_m", p, lo=0)
            else:
                for k in ("length_m", "rise_m"):
                    if k in c:
                        self.warn(f"{p}.{k}", f"ignored for kind {kind!r}")
            if width is not None and acc and width < 0.8:
                self.warn(f"{p}.width_m", "narrow (<0.8 m) but marked accessible")

            ends_raw = c.get("ends")
            if "ends" in c and (not isinstance(ends_raw, list) or len(ends_raw) != 2):
                self.err(f"{p}.ends", "must be a list of exactly 2 ends")
                continue
            if "ends" not in c or kind is None:
                continue
            ends = [self.check_end(e, f"{p}.ends[{i}]", spaces) for i, e in enumerate(ends_raw)]
            if any(e is None for e in ends):
                continue
            self.check_connection_geometry(p, kind, c, ends, floors, spaces)
            if cid is not None:
                conns[cid] = {"kind": kind, "ends": [e[0] for e in ends],
                              "accessible": bool(acc), "blocked": c.get("initial_state") == "blocked"}
        return conns

    def check_connection_geometry(self, p, kind, c, ends, floors, spaces):
        (sa, pa), (sb, pb) = ends
        outs = [s for s, _ in ends if s == OUTSIDE]
        if kind == "exit":
            if len(outs) != 1:
                self.err(f"{p}.ends", f"an exit needs exactly one {OUTSIDE!r} end")
                return
            real_s, real_p = next(e for e in ends if e[0] != OUTSIDE)
            self.on_boundary(f"{p}.ends", real_s, real_p, spaces)
            return
        if outs:
            self.err(f"{p}.ends", f"{OUTSIDE!r} is only allowed for kind 'exit'")
            return
        if sa == sb:
            self.err(f"{p}.ends", "both ends refer to the same space")
            return
        fa, fb = spaces[sa]["floor"], spaces[sb]["floor"]
        if kind in ("door", "opening"):
            if fa != fb:
                self.err(f"{p}.ends", f"a {kind} must connect spaces on the same floor")
                return
            self.on_boundary(f"{p}.ends[0]", sa, pa, spaces)
            self.on_boundary(f"{p}.ends[1]", sb, pb, spaces)
            if math.dist(pa, pb) > 2 * BOUNDARY_TOL_M:
                self.err(f"{p}.ends", "the two ends of a door/opening must be at the same location")
        else:  # stair / ramp
            la = floors.get(fa, {}).get("level")
            lb = floors.get(fb, {}).get("level")
            if fa == fb or la is None or lb is None or abs(la - lb) != 1:
                self.err(f"{p}.ends", f"a {kind} must connect two vertically adjacent floors")
                return
            for i, (s, pt) in enumerate(ends):
                if not point_in_polygon(pt, spaces[s]["polygon"], BOUNDARY_TOL_M):
                    self.err(f"{p}.ends[{i}].at", f"point lies outside space {s!r}")
            if kind == "stair" and not all(spaces[s]["type"] == "stair" for s in (sa, sb)):
                self.err(f"{p}.ends", "a stair must connect two spaces of type 'stair'")
            rise = c.get("rise_m")
            if _is_num(rise):
                dz = abs(floors[fa]["elevation_m"] - floors[fb]["elevation_m"])
                if abs(rise - dz) > 0.05:
                    self.warn(f"{p}.rise_m", f"{rise} differs from floor elevation difference {dz}")

    def on_boundary(self, path, space_id, pt, spaces):
        if boundary_distance(pt, spaces[space_id]["polygon"]) > BOUNDARY_TOL_M:
            self.err(f"{path}.at", f"point is not on the wall of space {space_id!r} "
                                   f"(tolerance {BOUNDARY_TOL_M} m)")

    def check_obstacles(self, items, floors, spaces):
        if items == [] and "obstacles" not in self.data:
            return
        for p, o, _ in self.collect(items, "$.obstacles", ["id", "floor", "kind", "polygon"], []):
            fl = self.string(o, "floor", p)
            if fl is not None and fl not in floors:
                self.err(f"{p}.floor", f"unknown floor {fl!r}")
            self.enum(o, "kind", p, OBSTACLE_KINDS)
            poly = self.polygon(o["polygon"], f"{p}.polygon") if "polygon" in o else None
            if poly is not None and fl in floors:
                c = polygon_centroid(poly)
                if not any(s["floor"] == fl and point_in_polygon(c, s["polygon"])
                           for s in spaces.values()):
                    self.err(f"{p}.polygon", "obstacle is not located inside any space on its floor")

    def check_egress(self, spaces, conns):
        if not conns or not spaces:
            return
        if not any(c["kind"] == "exit" for c in conns.values()):
            self.err("$.connections", "building has no exits")
            return
        adj: dict[str, set[str]] = {}
        for c in conns.values():
            a, b = c["ends"]
            adj.setdefault(a, set()).add(b)
            adj.setdefault(b, set()).add(a)
        seen, stack = {OUTSIDE}, [OUTSIDE]
        while stack:
            for nxt in adj.get(stack.pop(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        for sid in spaces:
            if sid not in seen:
                self.err(f"$.spaces[{sid}]", "no route to any exit through the connection graph")


def validate_building(data) -> ValidationReport:
    """Validate a parsed building JSON document. Never raises on bad input."""
    return _Validator(data).run()
