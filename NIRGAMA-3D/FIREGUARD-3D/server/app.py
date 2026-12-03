"""FastAPI application: REST + WebSocket + static frontend."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from engine import report
from engine.sim.scenario import ScenarioError
from engine.sim.simulation import run_scenario
from .library import Library
from .session import LiveSession

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "frontend" / "dist"
FRAME_PERIOD_S = 1 / 15

library = Library()
app = FastAPI(title="NIRGAMA 3D", version="1.0.0")


@app.get("/api/health")
def health():
    return {"status": "ok", "buildings": len(library.buildings), "problems": library.problems}


@app.get("/api/buildings")
def buildings():
    return library.list()


@app.get("/api/buildings/{building_id}")
def building(building_id: str):
    try:
        return library.get(building_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc))


@app.get("/api/samples")
def samples():
    return library.samples()


@app.post("/api/compare")
async def compare(request: Request):
    body = await request.json()
    try:
        b = library.get(body["building_id"])
        scenarios = body["scenarios"]
        if not isinstance(scenarios, list) or not 1 <= len(scenarios) <= 6:
            raise ScenarioError("scenarios must be a list of 1 to 6 scenarios")
        results = []
        for sc in scenarios:
            results.append(await asyncio.to_thread(run_scenario_on, b, sc))
        return {"results": results}
    except (KeyError, ScenarioError) as exc:
        raise HTTPException(400, str(exc))


def run_scenario_on(b, sc):
    from engine.sim.simulation import Simulation
    return Simulation(b, sc, grid=library.grid(b["id"])).run().metrics()


@app.post("/api/export")
async def export(request: Request, format: str = "csv"):
    body = await request.json()
    results = body.get("results", [])
    if format == "json":
        return PlainTextResponse(report.to_json(results), media_type="application/json")
    if format == "csv":
        return PlainTextResponse(report.to_csv(results), media_type="text/csv")
    raise HTTPException(400, "format must be csv or json")


@app.websocket("/ws")
async def ws(websocket: WebSocket):
    await websocket.accept()
    session = LiveSession(library)
    queue: asyncio.Queue = asyncio.Queue()

    async def reader():
        try:
            while True:
                await queue.put(await websocket.receive_json())
        except Exception:
            await queue.put(None)

    task = asyncio.create_task(reader())
    last = time.monotonic()
    try:
        while True:
            while not queue.empty():
                msg = queue.get_nowait()
                if msg is None:
                    return
                if isinstance(msg, dict) and msg.get("type") in ("agent_analyze", "configure", "reset"):
                    out = await asyncio.to_thread(session.handle, msg)
                else:
                    out = session.handle(msg if isinstance(msg, dict) else {})
                for m in out:
                    await websocket.send_json(m)
                last = time.monotonic()
            now = time.monotonic()
            frames = await asyncio.to_thread(session.advance, now - last) if session.running else []
            last = now
            for f in frames:
                await websocket.send_json(f)
            await asyncio.sleep(FRAME_PERIOD_S)
    except (WebSocketDisconnect, RuntimeError):
        return
    finally:
        task.cancel()


if (DIST / "index.html").exists():
    app.mount("/", StaticFiles(directory=str(DIST), html=True), name="ui")
else:
    @app.get("/", response_class=HTMLResponse)
    def no_frontend():
        return ("<h2>NIRGAMA 3D backend is running</h2><p>The frontend has not been built. "
                "Run <code>start.bat</code> (builds it automatically) or <code>cd frontend &amp;&amp; npm install &amp;&amp; npm run build</code>.</p>")
