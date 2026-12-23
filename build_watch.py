"""Makes countries/watch_<code>.json.gz: what the satellites and the rain record say NOW about every area, against its own normal.

    python build_watch.py plants [country ...]    greenness of the newest weeks and of the same weeks in five years before; water in the plants
    python build_watch.py water [country ...]     land that is under water at times
    python build_watch.py join [country ...]      adds the rain (python build_risk_data.py rain) and writes the files for the app
    python build_watch.py districts               outlines of the districts, for drawing

plants  NDVI of MODIS MOD13Q1 and MYD13Q1 v6.1 (NASA): the four newest 16-day pictures, best value of each pixel, and the same pictures of
        the five nearest years for which the archive has all of them (2025 has none for October to mid-November). Only pixels that NASA marks good or usable. Water in the plants: (NIR - MIR) / (NIR + MIR) of the same pictures (NDWI with
        band 7, about 2.1 micrometres; Chen, Huang and Jackson 2005).
water   JRC Global Surface Water 1984-2020 (Landsat, 30 m), occurrence: land that was water in 1 to 50 % of the observations = under water
        at times. More than 50 % = lake, river or swamp and is not counted. Short floods, floods under trees and floods under cloud are not seen.
rain    CHIRPS v3.0: the three newest months against the average of the same months of 2016-2025.
Each area is measured on a grid of samples, not on every pixel; an area with fewer than 5 samples gets no value. Nothing is filled in.
"""
from __future__ import annotations

import gzip
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import requests

import areas
import ndvi
import risk_maps as rm
import satellite as sat
from build_risk_data import DATA, RECENT, YEARS, coast
from ndvi import GOT, picture

OUT = DATA / "watch"
CODE = {v: k.lower() for k, v in areas.CODES.items()}
NIR, MIR = "250m_16_days_NIR_reflectance", "250m_16_days_MIR_reflectance"
BEFORE = 5                                                  # years of the normal
LEAST = 5


def search(coll: str, box: tuple, when: str | None = None) -> list[dict]:
    q = {"collections": [coll], "bbox": list(box), "limit": 250, "sortby": [{"field": "datetime", "direction": "desc"}]}
    r = requests.post(sat.STAC, timeout=60, json={**q, **({"datetime": when} if when else {})})
    r.raise_for_status()
    return r.json()["features"]


def grid(country: str, width: int) -> tuple:
    w, s, e, n = areas.box(country)
    box = (w - .02, s - .02, e + .02, n + .02)
    h = round(width * (box[3] - box[1]) / (box[2] - box[0]))
    if h > width * 1.5:
        width, h = round(width * width * 1.5 / h), round(width * 1.5)
    return box, width, h, ndvi._sectors(country, box, width, h)


def means(who: np.ndarray, v: np.ndarray, ok: np.ndarray, n: int) -> list:
    """Average of v in every area (None with too few samples)."""
    c, t = np.bincount(who[ok], None, n + 1), np.bincount(who[ok], v[ok], n + 1)
    return [round(float(t[i] / c[i]), 3) if c[i] >= LEAST else None for i in range(1, n + 1)]


def plants(country: str) -> None:
    box, w, h, who = grid(country, 480)
    n = len(rm.codes(country))
    items = [(f["properties"]["start_datetime"][:10], f["properties"]["end_datetime"][:10], f) for f in search(ndvi.COLL, box)]
    newest = sorted({a for a, _, _ in items}, reverse=True)[:ndvi.PERIODS]
    out = {"from": min(a for a, _, _ in items if a in newest), "to": max(b for a, b, _ in items if a in newest), "years": [], "ndvi": []}
    for back in range(BEFORE + 3):
        if len(out["years"]) > BEFORE:
            break
        # the pictures start on the same days every year (day 1, 9, 17 ... of the year; one day apart after a leap year)
        days = {int(time.strftime("%j", time.strptime(d, "%Y-%m-%d"))): int(d[:4]) - back for d in newest}
        if back:
            first, last = f"{int(newest[-1][:4]) - back}{newest[-1][4:]}", f"{int(newest[0][:4]) - back}{newest[0][4:]}"
            found = [(f["properties"]["start_datetime"][:10], f) for f in search(ndvi.COLL, box, f"{first}T00:00:00Z/{last}T23:59:59Z")]
        else:
            found = [(a, i) for a, _, i in items]
        got = [(d, i) for d, i in found if any(abs(int(time.strftime("%j", time.strptime(d, "%Y-%m-%d"))) - x) <= 1 and d[:4] == str(y) for x, y in days.items())]
        if len({d for d, _ in got}) < ndvi.PERIODS:
            print(country, int(newest[0][:4]) - back, "is left out: the archive has only", sorted({d for d, _ in got}))
            continue
        got = list({".".join(g["id"].split(".")[:3]): (d, g) for d, g in sorted(got, key=lambda g: g[1]["id"])}.values())    # made twice: the later one
        got.sort(key=lambda g: g[0], reverse=True)
        layers = [ndvi.BAND, ndvi.QUALITY] + ([] if back else [NIR, MIR])
        with ThreadPoolExecutor(6) as ex:
            pics = list(ex.map(lambda j: picture(ndvi.COLL, j[1], j[0], box, w, h, -3000), [(a, i) for _, i in got for a in layers]))
        k = len(layers)
        pairs = [(pics[i], np.where(pics[i] < -2000, 255, pics[i + 1])) for i in range(0, len(pics), k)]
        v = ndvi.combine(pairs)
        ok = np.isfinite(v) & (v > 0) & (who > 0)
        out["years"].insert(0, int(newest[0][:4]) - back)
        out["ndvi"].insert(0, means(who, v, ok, n))
        if not back:
            wet = [np.where((x := pics[i + 2].astype(float)) + (y := pics[i + 3].astype(float)) > 0, 10000 * (x - y) / np.maximum(x + y, 1), -3000).astype(int) for i in range(0, len(pics), k)]
            z = ndvi.combine([(np.where((pics[i * k + 2] > 0) & (pics[i * k + 3] > 0), np.maximum(a, -1999), -3000), q) for i, (a, (_, q)) in enumerate(zip(wet, pairs))])
            out["wet"] = means(who, z, np.isfinite(z) & ok, n)
        print(country, out["years"][0], "seen", round(float(ok.sum() / (who > 0).sum()), 2), "average", round(float(v[ok].mean()), 3), "MB", round(GOT[0] / 1e6, 1), flush=True)
    assert len(out["years"]) == BEFORE + 1, out["years"]
    (OUT / f"plants_{CODE[country]}.json").write_text(json.dumps(out), encoding="utf8")


def water(country: str) -> None:
    box, w, h, who = grid(country, 1360)
    n = len(rm.codes(country))
    items = search("jrc-gsw", box)
    with ThreadPoolExecutor(4) as ex:
        pics = list(ex.map(lambda i: picture("jrc-gsw", i, "occurrence", box, w, h, 0), items))
    occ = np.zeros((h, w), np.int32)
    for p in pics:
        occ = np.where((p > 0) & (p <= 100), np.maximum(occ, p), occ)
    c = np.bincount(who.ravel(), None, n + 1)
    lake, some = (np.bincount(who[m], None, n + 1) for m in ((occ > 50) & (who > 0), (occ > 0) & (occ <= 50) & (who > 0)))
    out = [round(100 * float(some[i] / max(c[i] - lake[i], 1)), 2) if c[i] - lake[i] >= 25 else None for i in range(1, n + 1)]
    (OUT / f"water_{CODE[country]}.json").write_text(json.dumps(out), encoding="utf8")
    v = [x for x in out if x is not None]
    print(country, "tiles", len(items), "areas", len(v), "of", n, "share under water at times", [round(float(x), 2) for x in np.percentile(v, [10, 50, 75, 90, 97, 100])],
          "MB", round(GOT[0] / 1e6, 1), flush=True)


def rain(country: str, months: list) -> tuple[list, list]:
    """(mm of the newest months, average of the same months of the ten years) for every area, and the number of dry samples."""
    from build_risk_areas import bilinear
    files = {(y, m): np.load(DATA / "rain_east" / f"{y}-{m:02d}.npz") for y in (*YEARS, months[0][0]) for m in {m for _, m in months}}
    west, north, dx = next(iter(files.values()))["East_geo"]
    now = sum(files[k]["East"].astype(float) for k in months)
    normal = sum(files[(y, m)]["East"].astype(float) for y in YEARS for _, m in months) / len(YEARS)
    ry = (north - (np.arange(now.shape[0]) + .5) * dx)[::-1]
    rx = west + (np.arange(now.shape[1]) + .5) * dx
    g = coast(np.stack([now, normal], -1))[::-1]
    box, w, h, who = grid(country, 1200)
    j, i = np.nonzero(who)
    y, x = box[3] - (j + .5) / h * (box[3] - box[1]), box[0] + (i + .5) / w * (box[2] - box[0])
    v = bilinear(g, ry, rx, y, x)
    k, n = who[j, i], len(rm.codes(country))
    c = np.bincount(k, None, n + 1)
    a, b = (np.bincount(k, v[:, q], n + 1) / np.maximum(c, 1) for q in (0, 1))
    at = np.array([areas.index()[z]["at"] for z in rm.codes(country)])
    p = bilinear(g, ry, rx, at[:, 0], at[:, 1])               # a very small area: its own point
    return ([round(float(a[q] if c[q] >= LEAST else p[q - 1, 0])) for q in range(1, n + 1)],
            [round(float(b[q] if c[q] >= LEAST else p[q - 1, 1])) for q in range(1, n + 1)])


def join(*names) -> None:
    months = RECENT[-3:]
    for country in names or CODE:
        code = CODE[country]
        p, f = (json.loads((OUT / f"{k}_{code}.json").read_text(encoding="utf8")) for k in ("plants", "water"))
        now, normal = rain(country, months)
        rows = {c: {"n": [y[i] for y in p["ndvi"]], "w": p["wet"][i], "r": now[i], "u": normal[i], "f": f[i]} for i, c in enumerate(rm.codes(country))}
        out = {"from": p["from"], "to": p["to"], "years": p["years"], "months": [f"{y}-{m:02d}" for y, m in months], "areas": rows}
        file = areas.FOLDER / f"watch_{code}.json.gz"
        file.write_bytes(gzip.compress(json.dumps(out, separators=(",", ":")).encode(), 9, mtime=0))
        print(country, file.stat().st_size // 1000, "kB; rain now / normal, middle area:", int(np.median(now)), int(np.median(normal)))


def districts() -> None:
    import shapely
    from shapely.geometry import mapping, shape
    for country, code in CODE.items():
        by: dict[str, list] = {}
        for c in rm.codes(country):
            by.setdefault(areas.index()[c]["district"], []).append(shapely.make_valid(shape(rm.light_shapes()[c])))
        out = {}
        for d, gs in by.items():
            g = shapely.unary_union([x.buffer(.002) for x in gs]).buffer(-.002).simplify(.002)
            parts = [shapely.Polygon(x.exterior, [r for r in x.interiors if shapely.Polygon(r).area > .002]) for x in (g.geoms if g.geom_type == "MultiPolygon" else [g])]
            big = max(parts, key=lambda x: x.area)
            g = shapely.MultiPolygon([x for x in parts if x.area > .0005] or [big])
            at = big.representative_point()
            m = mapping(shapely.set_precision(g, .001))
            out[d] = {"at": [round(at.y, 3), round(at.x, 3)], "lines": [[[round(x, 3), round(y, 3)] for x, y in ring] for poly in
                                                                          ([m["coordinates"]] if m["type"] == "Polygon" else m["coordinates"]) for ring in poly]}
        file = areas.FOLDER / f"districts_{code}.json.gz"
        file.write_bytes(gzip.compress(json.dumps(out, separators=(",", ":"), ensure_ascii=False).encode("utf8"), 9, mtime=0))
        print(country, len(out), "districts", file.stat().st_size // 1000, "kB")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    what, *names = sys.argv[1:]
    if what in ("plants", "water"):
        for c in names or areas.CODES.values():
            {"plants": plants, "water": water}[what](c)
    else:
        {"join": join, "districts": districts}[what](*names)
