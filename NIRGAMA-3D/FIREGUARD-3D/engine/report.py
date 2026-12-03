"""Export scenario results to JSON or CSV text."""
from __future__ import annotations

import csv
import io
import json

COLUMNS = ["name", "strategy", "behaviour", "seed", "total", "evacuated", "affected", "remaining", "completed",
           "evacuation_time_s", "time_90pct_s", "mean_evacuation_time_s", "peak_density_p_m2",
           "occupants_exposed", "total_smoke_exposure_s", "finish_reason", "time_s"]


def _row(m: dict) -> dict:
    flat = {k: m.get(k) for k in COLUMNS}
    flat["name"] = (m.get("scenario") or {}).get("name", m.get("name", ""))
    flat["occupants_exposed"] = m.get("hazard", {}).get("occupants_exposed")
    flat["total_smoke_exposure_s"] = m.get("hazard", {}).get("total_smoke_exposure_s")
    return flat


def to_json(results: list[dict]) -> str:
    return json.dumps({"disclaimer": "Illustrative prototype results; not validated fire engineering.",
                       "results": results}, indent=2)


def to_csv(results: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS + ["exit_" + "utilisation"], lineterminator="\n")
    w.writeheader()
    for m in results:
        row = _row(m)
        row["exit_utilisation"] = "; ".join(f"{e['connection']}={e['evacuated']}" for e in m.get("exit_utilisation", []))
        w.writerow(row)
    return buf.getvalue()


def series_csv(m: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["time_s", "evacuated", "affected"])
    w.writerows(m.get("series", []))
    return buf.getvalue()
