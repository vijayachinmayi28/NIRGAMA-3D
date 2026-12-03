"""Building and sample-scenario library (framework independent)."""
from __future__ import annotations

import json
from pathlib import Path

from engine.building import load_building, validate_file
from engine.sim.grid import BuildingGrid

ROOT = Path(__file__).resolve().parent.parent


class Library:
    def __init__(self, building_dir: Path | None = None, sample_file: Path | None = None):
        self.building_dir = Path(building_dir or ROOT / "buildings")
        self.sample_file = Path(sample_file or ROOT / "scenarios" / "samples.json")
        self.buildings: dict[str, dict] = {}
        self.grids: dict[str, BuildingGrid] = {}
        self.problems: list[str] = []
        for p in sorted(self.building_dir.glob("*.json")):
            rep = validate_file(p)
            if not rep.ok:
                self.problems.append(f"{p.name}: " + "; ".join(str(i) for i in rep.errors[:3]))
                continue
            b = load_building(p)
            self.buildings[b["id"]] = b
            self.grids[b["id"]] = BuildingGrid(b)

    def list(self) -> list[dict]:
        out = []
        for bid, b in self.buildings.items():
            out.append({"id": bid, "name": b["name"], "description": b.get("description", ""),
                        "floors": len(b["floors"]), "spaces": len(b["spaces"]),
                        "exits": sum(1 for c in b["connections"] if c["kind"] == "exit"),
                        "occupants": sum(s.get("default_occupancy", 0) for s in b["spaces"])})
        return out

    def get(self, building_id: str) -> dict:
        if building_id not in self.buildings:
            raise KeyError(f"unknown building {building_id!r}")
        return self.buildings[building_id]

    def grid(self, building_id: str) -> BuildingGrid:
        self.get(building_id)
        return self.grids[building_id]

    def samples(self) -> list[dict]:
        if not self.sample_file.exists():
            return []
        data = json.loads(self.sample_file.read_text(encoding="utf-8"))
        return [s for s in data if s.get("building_id") in self.buildings]
