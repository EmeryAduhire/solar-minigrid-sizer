"""Longer and wider satellite work for one field, without a page: change between two dates pixel by pixel, green cover
since 2000 (Landsat) and land cover (ESA WorldCover). All through Microsoft Planetary Computer, no key.

Everything here is an observation of reflected light or, for land cover, a class given by a model. What it may mean
(drought, harvest, tired soil) is an interpretation, and is written as "possible".

Landsat Collection 2 Level-2: reflectance = number * 0.0000275 - 0.2. QA_PIXEL bits 0-5 are fill, cloud edge, cirrus,
cloud, cloud shadow and snow; a pixel is used only if none is set. Landsat 5 and 7 see plants a little less green than
Landsat 8 and 9, so their NDVI is corrected: 0.0235 + 0.9723 * NDVI (Roy et al. 2016, doi 10.1016/j.rse.2015.12.024).
"""
from __future__ import annotations

import datetime as dt
import io
import math
import statistics
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import requests
from PIL import Image

import satellite as sat

LANDSAT, COVER = "landsat-c2-l2", "esa-worldcover"
FIRST_YEAR = 2000
PER_YEAR = 4                # the clearest images of each year
CHANGE = .15                # a smaller NDVI difference can be haze, sun angle or a small shift of the picture
MIN_YEARS = 10
SMALL_M2 = 8000             # a smaller field has too few 30 m Landsat pixels
LANDSAT_SOURCE = "Landsat 5, 7, 8 and 9, Collection 2 Level-2 (USGS and NASA) via Microsoft Planetary Computer, pixels of 30 m."
COVER_SOURCE = ("ESA WorldCover 10 m 2021 v200 (CC BY 4.0). © ESA WorldCover project / Contains modified Copernicus Sentinel data (2021) "
                "processed by ESA WorldCover consortium.")
CLASSES = {10: ("Trees", "#006400"), 20: ("Shrubs", "#ffbb22"), 30: ("Grass", "#c9c93a"), 40: ("Crop fields", "#f096ff"),
           50: ("Buildings and roads", "#fa0000"), 60: ("Bare soil or very few plants", "#b4b4b4"), 70: ("Snow and ice", "#f0f0f0"),
           80: ("Water", "#0064c8"), 90: ("Wetland", "#0096a0"), 95: ("Mangroves", "#00cf75"), 100: ("Moss and lichen", "#fae6a0")}
CHANGE_COLOURS = [("Much less green", "#8c510a"), ("Less green", "#d8b365"), ("About the same", "#f5f5f5"), ("Greener", "#5ab4ac"),
                  ("Much greener", "#01665e"), ("Not seen (cloud)", "#777777")]


def _pixels(coll: str, item: str, geom: dict, params: dict, size: int = 256) -> tuple[np.ndarray, np.ndarray]:
    """(bands, inside): the numbers of every pixel, and which pixels are in the field and have data."""
    r = requests.post(f"{sat.DATA}/item/feature.npy", timeout=60, json={"type": "Feature", "properties": {}, "geometry": geom},
                      params={"collection": coll, "item": item, "max_size": size, **params})
    r.raise_for_status()
    a = np.load(io.BytesIO(r.content))
    return a[:-1], a[-1] > 0


# ---------------- change between two dates ----------------
def ndvi_pixels(item: dict, geom: dict) -> tuple[np.ndarray, np.ndarray]:
    """Sentinel-2 NDVI of each pixel (nan where a cloud hides it) and the pixels of the field."""
    e = sat._expr(item["offset"])
    b, inside = _pixels(sat.COLL, item["id"], geom, {"asset_as_band": True, "expression": f"{e['ndvi']};{e['clear']}"})
    return np.where(inside & (b[1] > .5) & np.isfinite(b[0]), b[0], np.nan), inside


def change(now: tuple, before: tuple) -> dict:
    """Difference of two dates. Shares are of the pixels seen on both dates."""
    (a, inside), (b, other) = now, before
    if a.shape != b.shape:                                  # another satellite track can give one row more or less
        i, j = (np.arange(n) * m // n for n, m in zip(a.shape, b.shape))
        b, other = b[np.ix_(i, j)], other[np.ix_(i, j)]
    inside = inside | other
    d = a - b
    seen = np.isfinite(d)
    n = int(seen.sum())
    share = lambda m: float(m.sum() / n) if n else 0.0      # noqa: E731
    return {"map": d, "inside": inside, "pixels": n, "seen": n / max(int(inside.sum()), 1), "less": share(d <= -CHANGE), "more": share(d >= CHANGE),
            "mean": float(np.nanmean(d)) if n else None}


def _rgb(h: str) -> tuple:
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def _png(rgba: np.ndarray) -> bytes:
    """Pixels stay squares when the map is enlarged."""
    k = max(1, 384 // max(rgba.shape[:2]))
    buf = io.BytesIO()
    Image.fromarray(np.kron(rgba, np.ones((k, k, 1), np.uint8)), "RGBA").save(buf, "PNG")
    return buf.getvalue()


def change_png(c: dict) -> bytes:
    d, out = c["map"], np.zeros((*c["map"].shape, 4), np.uint8)
    out[c["inside"]] = (*_rgb(CHANGE_COLOURS[5][1]), 200)
    for (_, colour), m in zip(CHANGE_COLOURS, (d <= -2 * CHANGE, (d > -2 * CHANGE) & (d <= -CHANGE), abs(d) < CHANGE, (d >= CHANGE) & (d < 2 * CHANGE), d >= 2 * CHANGE)):
        out[m] = (*_rgb(colour), 235)
    return _png(out)


# ---------------- green cover since 2000 ----------------
def pick(items: list[dict], months: tuple, per_year: int = PER_YEAR) -> list[dict]:
    """The clearest images of each year in these months; Landsat 5 and 7 before 2013, then 8 and 9."""
    years: dict[int, dict] = {}
    for x in sorted(items, key=lambda x: x["cloud"]):
        y, m = int(x["date"][:4]), int(x["date"][5:7])
        if m in months and (x["platform"] in ("landsat-5", "landsat-7")) == (y < 2013):
            day = years.setdefault(y, {})
            if len(day) < per_year:
                day.setdefault(x["date"], x)
    return [x for y in sorted(years) for x in years[y].values()]


def search_landsat(geom: dict, end: dt.date) -> list[dict]:
    body = {"collections": [LANDSAT], "intersects": geom, "datetime": f"{FIRST_YEAR}-01-01/{end.isoformat()}", "query": {"eo:cloud_cover": {"lt": 60}},
            "limit": 500, "fields": {"include": ["id", "properties.datetime", "properties.eo:cloud_cover", "properties.platform"], "exclude": ["assets", "links"]}}
    url, out, n = sat.STAC, [], 0
    while url and n < 8:
        r = requests.post(url, json=body, timeout=60)
        r.raise_for_status()
        j = r.json()
        out += [{"id": f["id"], "date": f["properties"]["datetime"][:10], "cloud": f["properties"].get("eo:cloud_cover", 0),
                 "platform": f["properties"]["platform"]} for f in j.get("features", [])]
        nxt = next((x for x in j.get("links", []) if x.get("rel") == "next"), None)
        url, body = (nxt["href"], nxt.get("body", body)) if nxt else (None, None)
        n += 1
    return out


def landsat_mean(bands: np.ndarray, inside: np.ndarray, platform: str) -> tuple[float | None, int]:
    """(mean NDVI of the clear pixels, number of clear pixels)"""
    red, nir, qa = bands
    r, n = red * .0000275 - .2, nir * .0000275 - .2
    ok = inside & ((qa.astype(np.int64) & 0b111111) == 0) & (r > 0) & (n > 0)
    if not ok.any():
        return None, 0
    v = float(((n[ok] - r[ok]) / (n[ok] + r[ok])).mean())
    return (.0235 + .9723 * v if platform in ("landsat-5", "landsat-7") else v), int(ok.sum())


def history(geom: dict, months: tuple, end: dt.date) -> dict:
    """{'images': images read, 'years': [{'year', 'ndvi', 'images'}]}"""
    items = pick(search_landsat(geom, end), months)

    def one(x):
        try:
            v, n = landsat_mean(*_pixels(LANDSAT, x["id"], geom, {"asset_as_band": True, "expression": "red;nir08;qa_pixel"}), x["platform"])
            return {**x, "ndvi": v, "n": n}
        except (requests.RequestException, ValueError) as e:
            print("landsat:", repr(e))
            return None
    with ThreadPoolExecutor(sat.WORKERS) as ex:
        got = list(ex.map(one, items))
    if items and sum(x is None for x in got) > len(items) / 2:
        raise RuntimeError("Landsat service")               # half an answer would look like a trend
    return {"images": len(items), "years": yearly([x for x in got if x])}


def yearly(stats: list[dict]) -> list[dict]:
    """Middle value of each year. An image counts only if it shows at least 60 % of the field."""
    full = max((x["n"] for x in stats), default=0)
    by: dict[int, list] = {}
    for x in stats:
        if x["ndvi"] is not None and x["n"] >= sat.MIN_CLEAR * full:
            by.setdefault(int(x["date"][:4]), []).append(x["ndvi"])
    return [{"year": y, "ndvi": round(statistics.median(v), 3), "images": len(v)} for y, v in sorted(by.items())]


def trend(years: list[dict]) -> dict | None:
    """Theil-Sen slope and Mann-Kendall test: both ignore single odd years. None with fewer than 10 years."""
    n = len(years)
    if n < MIN_YEARS:
        return None
    pairs = [(b["ndvi"] - a["ndvi"], b["year"] - a["year"]) for i, a in enumerate(years) for b in years[i + 1:]]
    slope = statistics.median(d / t for d, t in pairs)
    s = sum((d > 0) - (d < 0) for d, _ in pairs)
    ties = [sum(x["ndvi"] == v for x in years) for v in {x["ndvi"] for x in years}]
    var = (n * (n - 1) * (2 * n + 5) - sum(t * (t - 1) * (2 * t + 5) for t in ties)) / 18
    z = (s - (s > 0) + (s < 0)) / math.sqrt(var) if var else 0.0
    p = math.erfc(abs(z) / math.sqrt(2))
    total = slope * (years[-1]["year"] - years[0]["year"])
    new = [(b["ndvi"] - a["ndvi"]) / (b["year"] - a["year"]) for i, a in enumerate(years) for b in years[i + 1:] if a["year"] >= 2013]
    # new satellites came in 2013: a trend counts only if they alone show the same direction
    sure = p < .05 and abs(total) >= .05 and bool(new) and statistics.median(new) * slope > 0
    return {"from": years[0]["year"], "to": years[-1]["year"], "per10": round(10 * slope, 3), "total": round(total, 3), "p": round(p, 4),
            "word": ("up" if slope > 0 else "down") if sure else "none"}


# ---------------- land cover ----------------
def cover_item(geom: dict) -> str | None:
    r = requests.post(sat.STAC, timeout=40, json={"collections": [COVER], "intersects": {"type": "Point", "coordinates": middle(geom)[::-1]},
                                                  "datetime": "2021-01-01/2021-12-31", "limit": 10})
    r.raise_for_status()
    return next((f["id"] for f in r.json()["features"] if "_2021_" in f["id"]), None)


def middle(geom: dict) -> list[float]:
    """[lat, lon]"""
    x0, y0, x1, y1 = sat.bounds(geom)
    return [(y0 + y1) / 2, (x0 + x1) / 2]


def cover(item: str, geom: dict) -> tuple[np.ndarray, np.ndarray]:
    b, inside = _pixels(COVER, item, geom, {"assets": "map"}, 400)
    return b[0].astype(int), inside


def cover_shares(c: np.ndarray, inside: np.ndarray) -> dict[int, float]:
    """{class: share}, largest first"""
    v, n = np.unique(c[inside & (c > 0)], return_counts=True)
    return {int(a): float(k / n.sum()) for a, k in sorted(zip(v, n), key=lambda x: -x[1])}


def cover_png(c: np.ndarray, inside: np.ndarray) -> bytes:
    out = np.zeros((*c.shape, 4), np.uint8)
    for k, (_, colour) in CLASSES.items():
        out[inside & (c == k)] = (*_rgb(colour), 255)
    return _png(out)
