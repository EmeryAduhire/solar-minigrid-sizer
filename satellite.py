"""Satellite monitoring of a field with Sentinel-2 (ESA Copernicus), read through Microsoft Planetary Computer.

No key and no heavy GIS library: Planetary Computer's data API computes the index statistics for the field
polygon on its servers. Per image, only pixels the Sentinel-2 scene classification marks as vegetation (4),
bare soil (5) or water (6) are used, so clouds, cloud shadows and haze are left out.

Indices (Sentinel-2 L2A surface reflectance, 10-20 m pixels):
  NDVI = (B08 - B04) / (B08 + B04)    green, living vegetation
  NDMI = (B8A - B11) / (B8A + B11)    water in leaves and moist soil (also called NDWI, Gao 1996)
  NDWI = (B03 - B08) / (B03 + B08)    open water and flooded land (McFeeters 1996)
Since processing baseline 04.00 (25 Jan 2022) ESA adds 1000 to every band; it is removed here.

These are observations of light reflected by the field. Statements such as "possible stress" are
interpretations, and an index is never a yield measurement.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import statistics
from concurrent.futures import ThreadPoolExecutor

import requests

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
DATA = "https://planetarycomputer.microsoft.com/api/data/v1"
COLL = "sentinel-2-l2a"
CLEAR = "((SCL-5)**2<=1)"           # scene class 4, 5 or 6 (numexpr on the server has no 'or')
MIN_CLEAR = 0.6                     # use an image only if this share of the field is free of cloud
WORKERS = 6
SOURCE = ("Sentinel-2 L2A (ESA Copernicus) via Microsoft Planetary Computer; cloud mask: Sentinel-2 scene "
          "classification (vegetation, bare soil and water pixels only).")


def _expr(offset: int) -> dict:
    o2 = 2 * offset
    nd = lambda a, b: f"({a}-{b})/({a}+{b}-{o2})"          # noqa: E731
    ndvi, ndmi, ndwi = nd("B08", "B04"), nd("B8A", "B11"), nd("B03", "B08")
    return {"clear": f"where({CLEAR},1,0)", "ndvi": f"where({CLEAR},{ndvi},0)", "ndvi2": f"where({CLEAR},({ndvi})**2,0)",
            "ndmi": f"where({CLEAR},{ndmi},0)", "ndwi": f"where({CLEAR},{ndwi},0)", "_ndvi": ndvi}


def _offset(baseline: str | None) -> int:
    try:
        return 1000 if float(baseline or 0) >= 4 else 0
    except ValueError:
        return 0


def ring_geom(ring: list) -> dict:
    """GeoJSON polygon from a [[lon, lat], ...] ring."""
    r = [list(map(float, p)) for p in ring]
    if r[0] != r[-1]:
        r.append(r[0])
    return {"type": "Polygon", "coordinates": [r]}


def square(lat: float, lon: float, half_m: float = 50) -> dict:
    dy = half_m / 111_320
    dx = half_m / (111_320 * max(math.cos(math.radians(lat)), 0.1))
    return ring_geom([[lon - dx, lat - dy], [lon + dx, lat - dy], [lon + dx, lat + dy], [lon - dx, lat + dy]])


def bounds(geom: dict) -> tuple[float, float, float, float]:
    xs = [p[0] for p in geom["coordinates"][0]]
    ys = [p[1] for p in geom["coordinates"][0]]
    return min(xs), min(ys), max(xs), max(ys)


# ---------------- finding images ----------------
def search(geom: dict, start: dt.date, end: dt.date, max_cloud: float = 70) -> list[dict]:
    """Sentinel-2 images over the field, newest first, one per date (the least cloudy)."""
    body = {"collections": [COLL], "intersects": geom, "datetime": f"{start.isoformat()}/{end.isoformat()}",
            "query": {"eo:cloud_cover": {"lt": max_cloud}}, "sortby": [{"field": "datetime", "direction": "desc"}],
            "limit": 200, "fields": {"include": ["id", "properties.datetime", "properties.eo:cloud_cover",
                                                 "properties.s2:processing_baseline"], "exclude": ["assets", "links"]}}
    out, url, n = [], STAC, 0
    while url and n < 5:
        r = requests.post(url, json=body, timeout=40)
        r.raise_for_status()
        j = r.json()
        for f in j.get("features", []):
            p = f["properties"]
            out.append({"id": f["id"], "date": p["datetime"][:10], "cloud": round(p.get("eo:cloud_cover", 0)),
                        "offset": _offset(p.get("s2:processing_baseline"))})
        nxt = next((lk for lk in j.get("links", []) if lk.get("rel") == "next"), None)
        url, body = (nxt["href"], nxt.get("body", body)) if nxt else (None, None)
        n += 1
    best: dict[str, dict] = {}
    for it in out:
        if it["date"] not in best or it["cloud"] < best[it["date"]]["cloud"]:
            best[it["date"]] = it
    return sorted(best.values(), key=lambda x: x["date"], reverse=True)


# ---------------- one image ----------------
def scene_stats(item: dict, geom: dict) -> dict | None:
    """Field averages of the cloud-free pixels of one image, or None if the server cannot read it."""
    e = _expr(item["offset"])
    keys = ["clear", "ndvi", "ndvi2", "ndmi", "ndwi"]
    r = requests.post(f"{DATA}/item/statistics", timeout=60, json={"type": "Feature", "properties": {}, "geometry": geom},
                      params={"collection": COLL, "item": item["id"], "asset_as_band": True,
                              "expression": ";".join(e[k] for k in keys)})
    if not r.ok:
        return None
    st = list(r.json()["properties"]["statistics"].values())
    if len(st) != len(keys):
        return None
    m = {k: v["mean"] for k, v in zip(keys, st)}
    pixels = int(st[0].get("count") or 0)
    out = {"date": item["date"], "id": item["id"], "offset": item["offset"], "clear": round(m["clear"], 3), "pixels": pixels}
    if m["clear"] <= 0.01:
        return {**out, "ndvi": None, "ndvi_sd": None, "ndmi": None, "ndwi": None}
    c = m["clear"]
    ndvi = m["ndvi"] / c
    sd = math.sqrt(max(m["ndvi2"] / c - ndvi ** 2, 0))
    return {**out, "ndvi": round(ndvi, 3), "ndvi_sd": round(sd, 3), "ndmi": round(m["ndmi"] / c, 3),
            "ndwi": round(m["ndwi"] / c, 3)}


def scene_png(item: dict, geom: dict, size: int = 256) -> bytes | None:
    """Coloured NDVI picture of the field (red = little green, green = dense green). Clouds are not masked
    in the picture, so it is shown only for clear images."""
    r = requests.post(f"{DATA}/item/feature.png", timeout=60, json={"type": "Feature", "properties": {}, "geometry": geom},
                      params={"collection": COLL, "item": item["id"], "asset_as_band": True,
                              "expression": _expr(item["offset"])["_ndvi"], "rescale": "0,0.9",
                              "colormap_name": "rdylgn", "max_size": size})
    return r.content if r.ok and r.headers.get("content-type", "").startswith("image/") else None


def true_colour_png(item: dict, geom: dict, size: int = 256) -> bytes | None:
    r = requests.post(f"{DATA}/item/feature.png", timeout=60, json={"type": "Feature", "properties": {}, "geometry": geom},
                      params={"collection": COLL, "item": item["id"], "assets": ["B04", "B03", "B02"],
                              "rescale": f"{item['offset']},{item['offset'] + 2500}", "max_size": size})
    return r.content if r.ok and r.headers.get("content-type", "").startswith("image/") else None


def many(items: list[dict], geom: dict, cache: dict | None = None) -> list[dict]:
    """Statistics for many images in parallel; cache: {item id: result} reused and filled."""
    cache = {} if cache is None else cache
    todo = [it for it in items if it["id"] not in cache]

    def one(it):
        try:
            return it["id"], scene_stats(it, geom)
        except requests.RequestException:
            return it["id"], None
    with ThreadPoolExecutor(WORKERS) as ex:
        for k, v in ex.map(one, todo):
            if v is not None:
                cache[k] = v
    return [cache[it["id"]] for it in items if it["id"] in cache]


# ---------------- reading the numbers ----------------
def ndvi_class(v: float | None) -> str:
    if v is None:
        return "no clear view"
    if v < 0.15:
        return "bare soil, water or harvested"
    if v < 0.3:
        return "very little green: young crop, dry or bare patches"
    if v < 0.5:
        return "medium green: growing crop or partly covered"
    if v < 0.7:
        return "good green cover"
    return "dense green cover"


def clear_series(stats: list[dict]) -> list[dict]:
    return sorted([s for s in stats if s["ndvi"] is not None and s["clear"] >= MIN_CLEAR], key=lambda s: s["date"])


def same_time_before(stats_by_year: dict[int, list[dict]], day: dt.date, window: int = 20) -> list[float]:
    """NDVI of earlier years within ±window days of the same calendar day."""
    vals = []
    for y, ss in stats_by_year.items():
        if y >= day.year:
            continue
        try:
            ref = day.replace(year=y)
        except ValueError:
            ref = day.replace(year=y, day=28)
        for s in clear_series(ss):
            if abs((dt.date.fromisoformat(s["date"]) - ref).days) <= window:
                vals.append(s["ndvi"])
    return vals


def assess(series: list[dict], before: list[float]) -> dict:
    """Plain-language reading of the latest clear image. 'observation' are measured numbers;
    'interpretation' is what they may mean."""
    if not series:
        return {"level": "none", "observation": "No cloud-free image of this field in the period.", "interpretation": ""}
    last = series[-1]
    obs = [f"Latest clear image {last['date']}: NDVI {last['ndvi']:.2f} ({ndvi_class(last['ndvi'])}), "
           f"leaf moisture NDMI {last['ndmi']:.2f}, {round(100 * last['clear'])}% of the field cloud-free."]
    level, notes = "ok", []
    prev = [s for s in series[:-1] if (dt.date.fromisoformat(last["date"]) - dt.date.fromisoformat(s["date"])).days <= 45]
    if prev:
        p = prev[-1]
        ch = last["ndvi"] - p["ndvi"]
        obs.append(f"Change since {p['date']}: {ch:+.2f}.")
        if ch <= -0.15:
            level = "watch"
            notes.append("A sharp fall in green cover: it can be harvest, weeding or ploughing, but also drought, "
                         "pests, disease or flooding. Visit the field.")
    if len(before) >= 2:
        med = statistics.median(before)
        diff = last["ndvi"] - med
        obs.append(f"Same time in earlier years (median of {len(before)} images): {med:.2f}; now {diff:+.2f}.")
        if diff <= -0.15:
            level = "watch"
            notes.append("Less green than usual for this time of year: possible stress or a later or different crop.")
        elif diff >= 0.15:
            notes.append("Greener than usual for this time of year.")
    if last["ndwi"] > 0.05:
        notes.append("Open water signal (NDWI above 0): standing water or flooding is possible.")
    if last["ndvi"] >= 0.4 and last["ndmi"] < 0.0:
        level = "watch"
        notes.append("Green crop with low leaf moisture: possible water stress. Check the soil and the irrigation.")
    if last.get("ndvi_sd") and last["ndvi_sd"] > 0.15 and last["ndvi"] > 0.25:
        notes.append("Uneven field: some parts are much greener than others. Check the weak parts (water, soil, pests).")
    if not notes:
        notes.append("Nothing unusual in the satellite numbers.")
    return {"level": level, "observation": " ".join(obs), "interpretation": " ".join(notes)}


def small_field_note(pixels: int) -> str | None:
    if pixels and pixels < 25:
        return (f"Only about {pixels} satellite pixels (10 m) cover this field: edge pixels mix with neighbours, "
                "so read the numbers as a rough guide.")
    return None


def key(geom: dict) -> str:
    return json.dumps(geom, sort_keys=True, separators=(",", ":"))
