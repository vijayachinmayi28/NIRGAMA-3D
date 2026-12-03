from pathlib import Path

from engine.building import load_building
from engine.sim.grid import BuildingGrid

ROOT = Path(__file__).resolve().parent.parent
BUILDING = load_building(ROOT / "buildings" / "two_floor_teaching_block.json")
GRID = BuildingGrid(BUILDING)
