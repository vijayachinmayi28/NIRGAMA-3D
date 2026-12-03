"""Regenerate frontend/test/fixture.json from the real engine:  python -m tests.make_frontend_fixture"""
import json
from pathlib import Path

from server.library import Library
from server.session import LiveSession

OUT = Path(__file__).resolve().parent.parent / "frontend" / "test" / "fixture.json"


def main():
    lib = Library()
    s = LiveSession(lib)
    sc = {"name": "fixture", "occupants": 80, "strategy": "optimised", "seed": 3,
          "fire": {"floor": "F0", "x": 30, "y": 4, "start_time": 0}, "blocked_connections": ["ex_east"]}
    init = s.handle({"type": "configure", "building_id": "two_floor_teaching_block", "scenario": sc})[0]
    s.handle({"type": "start"})
    frames = []
    for _ in range(80):
        frames += s.advance(0.4)
    agent = s.handle({"type": "agent_analyze", "horizon": 40})[0]
    s.speed = 20
    final = None
    for _ in range(600):
        fr = s.advance(0.5)
        if fr:
            final = fr[-1]
        if not s.running:
            break
    OUT.write_text(json.dumps({"init": init, "frames": frames[-6:], "agent": agent, "final": final}), encoding="utf-8")
    print("wrote", OUT, OUT.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
