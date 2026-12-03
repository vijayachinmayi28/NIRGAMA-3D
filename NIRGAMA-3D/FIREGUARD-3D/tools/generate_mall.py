"""Generate buildings/shopping_mall_three_floor.json (synthetic sample, not a real building).

Run:  python tools/generate_mall.py
The JSON is the source of truth; this script only exists so the layout is easy to tweak and reproduce.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FLOORS = [("G", "Ground Floor", 0), ("L1", "Level 1", 1), ("L2", "Level 2", 2)]
H = 4.0
spaces, conns, obstacles = [], [], []


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def space(fid, key, typ, name, poly, cap, occ=0, acc=True):
    sid = f"{fid.lower()}_{key}"
    spaces.append({"id": sid, "floor": fid, "type": typ, "name": name, "polygon": poly,
                   "capacity": cap, "default_occupancy": occ, "accessible": acc})
    return sid


def conn(cid, kind, name, a, b, width, acc=True, **kw):
    c = {"id": cid, "kind": kind, "name": name, "ends": [a, b], "width_m": width, "accessible": acc}
    c.update(kw)
    conns.append(c)


def end(space_id, x, y):
    return {"space": space_id, "at": [x, y]}


north_x = [6, 18, 30, 42, 54]
south_x = [6, 15, 24]            # south-west shops (lobby 24..36 on every floor)
south_x2 = [36, 45, 54]
shop_names_n = ["Fashion Hub", "Electronics", "Home & Living", "Sports Store"]
shop_names_s = ["Bookstore", "Cafe", "Toy World", "Pharmacy"]
upper_names_n = ["Cinema Foyer", "Food Court", "Gaming Zone", "Department Store"]
upper_names_s = ["Salon & Spa", "Optician", "Fitness Studio", "Kids Play Area"]
OCC_N = {"G": 30, "L1": 28, "L2": 32}
OCC_S = {"G": 18, "L1": 16, "L2": 14}

for fid, fname, lvl in FLOORS:
    low = fid.lower()
    conc = space(fid, "concourse", "corridor", f"{fname} Concourse", rect(6, 14, 54, 22), 220,
                 20 if fid != "L2" else 12)
    sw = space(fid, "stair_w", "stair", f"West Stairwell ({fid})", rect(0, 14, 6, 22), 40, 0, False)
    se = space(fid, "stair_e", "stair", f"East Stairwell ({fid})", rect(54, 14, 60, 22), 40, 0, False)
    lob_type, lob_name = ("lobby", "Entrance Lobby") if lvl == 0 else ("hall", f"Atrium Balcony ({fid})")
    lob = space(fid, "atrium", lob_type, lob_name, rect(24, 0, 36, 14), 100, 14 if lvl == 0 else 10)
    names_n = shop_names_n if lvl == 0 else upper_names_n
    names_s = shop_names_s if lvl == 0 else upper_names_s
    ns = []
    for i in range(4):
        sid = space(fid, f"shop_n{i+1}", "room", f"{names_n[i]} ({fid})",
                    rect(north_x[i], 22, north_x[i + 1], 34), 90, OCC_N[fid])
        ns.append(sid)
        cx = (north_x[i] + north_x[i + 1]) / 2
        conn(f"d_{low}_n{i+1}", "door", f"{names_n[i]} door", end(sid, cx, 22), end(conc, cx, 22), 1.8)
    ss = []
    sx = [(6, 15), (15, 24), (36, 45), (45, 54)]
    for i, (x0, x1) in enumerate(sx):
        sid = space(fid, f"shop_s{i+1}", "room", f"{names_s[i]} ({fid})", rect(x0, 0, x1, 14), 60, OCC_S[fid])
        ss.append(sid)
        cx = (x0 + x1) / 2
        conn(f"d_{low}_s{i+1}", "door", f"{names_s[i]} door", end(sid, cx, 14), end(conc, cx, 14), 1.5)
    conn(f"o_{low}_atrium", "opening", "Atrium opening", end(lob, 30, 14), end(conc, 30, 14), 6.0)
    conn(f"o_{low}_sw", "opening", "West stair lobby", end(sw, 6, 18), end(conc, 6, 18), 3.0)
    conn(f"o_{low}_se", "opening", "East stair lobby", end(se, 54, 18), end(conc, 54, 18), 3.0)
    # kiosks (obstacles) in the concourse
    for k, x in enumerate((20, 40)):
        obstacles.append({"id": f"kiosk_{low}_{k+1}", "floor": fid, "kind": "furniture",
                          "polygon": rect(x, 17.2, x + 2, 18.8)})
    if lvl == 0:
        conn("ex_main", "exit", "Main entrance (step-free)", end(lob, 30, 0), end("OUTSIDE", 30, -1), 4.0,
             accessibility={"step_free": True})
        conn("ex_west", "exit", "West emergency exit", end(sw, 0, 18), end("OUTSIDE", -1, 18), 2.0)
        conn("ex_east", "exit", "East emergency exit", end(se, 60, 18), end("OUTSIDE", 61, 18), 2.0)
        conn("ex_rear", "exit", "Rear service exit", end(ns[1], 24, 34), end("OUTSIDE", 24, 35), 1.6)

for i in range(len(FLOORS) - 1):
    a, b = FLOORS[i][0], FLOORS[i + 1][0]
    for side, x_lo, x_hi, nm in (("w", 1, 5, "West"), ("e", 55, 59, "East")):
        conn(f"st_{side}_{a.lower()}_{b.lower()}", "stair", f"{nm} staircase {a}-{b}",
             end(f"{a.lower()}_stair_{side}", x_lo if side == "w" else x_hi, 18),
             end(f"{b.lower()}_stair_{side}", x_hi if side == "w" else x_lo, 18),
             1.8, False, length_m=8.0, rise_m=H, accessibility={"step_free": False})

building = {
    "schema_version": "0.1.0", "id": "shopping_mall_three_floor",
    "name": "Three-Floor Shopping Mall (sample)",
    "description": "Fictional 60 m x 35 m mall: central concourse, entrance lobby / atrium balconies, "
                   "two stairwells, four ground-floor exits. Synthetic demo data, not a real building; "
                   "dimensions, widths and headcounts are illustrative and not code-compliance checked.",
    "units": "m", "grid": {"cell_size_m": 0.5},
    "source": {"type": "synthetic", "notes": "Generated by tools/generate_mall.py for NIRGAMA 3D."},
    "floors": [{"id": f, "name": n, "level": l, "elevation_m": l * H, "height_m": H} for f, n, l in FLOORS],
    "spaces": spaces, "connections": conns, "obstacles": obstacles, "extensions": {},
}
out = ROOT / "buildings" / "shopping_mall_three_floor.json"
out.write_text(json.dumps(building, indent=1), encoding="utf-8")
print("wrote", out, "spaces", len(spaces), "connections", len(conns),
      "occupants", sum(s["default_occupancy"] for s in spaces))
