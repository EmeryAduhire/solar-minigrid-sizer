"""Makes malawi_water.json.gz and malawi_groundwater.png from downloaded files.

python build_water_places.py FOLDER     FOLDER holds rivers.json, lakesg.json (ways), bigw.json (relations), points.json (Overpass "out geom") and gw.png
                                        (Africa Groundwater Atlas map service, layer MWI hydrogeology, web mercator)
"""
import gzip
import json
import math
import pathlib
import re
import sys

import numpy as np
from PIL import Image

D, OUT = pathlib.Path(sys.argv[1]), pathlib.Path(__file__).parent
TOL = 0.0003                                             # about 30 m
COLOURS = {1: (0, 112, 255), 2: (76, 230, 0), 3: (255, 127, 127), 4: (137, 112, 68), 5: (255, 211, 127), 6: (255, 190, 190)}


def simplify(p):
    """Douglas-Peucker without recursion."""
    if len(p) < 3:
        return p
    keep, todo = {0, len(p) - 1}, [(0, len(p) - 1)]
    while todo:
        a, b = todo.pop()
        (ay, ax), (by, bx) = p[a], p[b]
        n = math.hypot(bx - ax, by - ay)
        far, at = 0, None
        for i in range(a + 1, b):
            y, x = p[i]
            d = abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / n if n else math.hypot(x - ax, y - ay)
            if d > far:
                far, at = d, i
        if far > TOL:
            keep.add(at)
            todo += [(a, at), (at, b)]
    return [p[i] for i in sorted(keep)]


def item(kind, tags, pts):
    p = [[round(a * 1e4), round(b * 1e4)] for a, b in simplify(pts)]
    w = {"k": kind, "p": p, "b": [min(a for a, _ in p), min(b for _, b in p), max(a for a, _ in p), max(b for _, b in p)]}
    name = re.sub(r"[<>&\"'`{}]", "", tags.get("name:en") or tags.get("name", ""))[:50]
    if name and name.lower() not in ("water body", "river", "stream", "lake", "pond", "dam", "well", "borehole"):
        w["n"] = name
    if tags.get("intermittent") == "yes" or tags.get("seasonal") not in (None, "no"):
        w["d"] = 1
    return w


def outer(members):
    """Joins the outer ways of a relation into closed rings."""
    ways = [[(g["lat"], g["lon"]) for g in m["geometry"] if g] for m in members if m.get("role") != "inner" and m.get("geometry")]
    rings = []
    while ways:
        r = ways.pop()
        grew = True
        while r[0] != r[-1] and grew:
            grew = False
            for i, w in enumerate(ways):
                if w[0] == r[-1] or w[-1] == r[-1]:
                    r += (w if w[0] == r[-1] else w[::-1])[1:]
                    ways.pop(i)
                    grew = True
                    break
        rings.append(r)
    return rings


def read(name):
    return json.loads((D / f"{name}.json").read_text(encoding="utf8"))


items = [item("Canal" if e["tags"]["waterway"] == "canal" else "River", e["tags"], [(g["lat"], g["lon"]) for g in e["geometry"]])
         for e in read("rivers")]
for e in [x for x in read("lakesg") if x["type"] != "relation"] + read("bigw"):
    t = e["tags"]
    if re.search(r"swim|sew[ae]|waste|tank|\bpool\b|treatment", t.get("name", ""), re.I):
        continue
    if t.get("water") in ("wastewater", "sewage", "swimming_pool", "river", "stream"):
        continue
    for r in outer(e["members"]) if "members" in e else [[(g["lat"], g["lon"]) for g in e.get("geometry", [])]]:
        if len(r) > 3:
            items.append(item("Lake or pond", t, r))
for e in read("points"):
    t, c = e["tags"], e.get("center", e)
    kind = {"dam": "Dam"}.get(t.get("waterway")) or ("Spring" if t.get("natural") == "spring" else
            "Well or borehole" if t.get("man_made") in ("water_well", "borehole") else None)
    if kind:                                             # taps for drinking water are left out
        items.append(item(kind, t, [(c["lat"], c["lon"])]))
raw = json.dumps({"source": "© OpenStreetMap contributors, ODbL", "items": items}, ensure_ascii=False, separators=(",", ":")).encode("utf8")
(OUT / "malawi_water.json.gz").write_bytes(gzip.compress(raw, 9, mtime=0))

a = np.array(Image.open(D / "gw.png").convert("RGBA")).astype(int)
dist = np.stack([((a[..., :3] - np.array(c)) ** 2).sum(-1) for c in COLOURS.values()])
cls = np.where(a[..., 3] > 127, dist.argmin(0) + 1, 0).astype("uint8")
Image.fromarray(cls).save(OUT / "malawi_groundwater.png", optimize=True)
print(len(items), "water places,", sum(len(i["p"]) for i in items), "points;", [f"{f}: {(OUT / f).stat().st_size / 1000:.0f} kB" for f in ("malawi_water.json.gz", "malawi_groundwater.png")])
