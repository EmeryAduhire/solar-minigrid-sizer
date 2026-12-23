"""Green plants (NDVI) of a whole country from MODIS, 250 m pixels, for the map on the dashboard.

NASA makes one picture from the best days of 16 days (MOD13Q1 from Terra, MYD13Q1 from Aqua, version 6.1). For each pixel this file
takes the newest value that NASA marks as good; if there is none, the newest marked as usable; cloudy pixels stay empty.
Big countries are read at a lower detail, where the server gives averages of pixels: the reliability number stays true in an average
(checked: 0.005 NDVI of difference), the quality bits do not, so never use those here.
Files ndvi_<country>.json.gz (newer countries: countries/ndvi_<code>.json.gz) hold the last saved result (python ndvi.py makes them again). While the app runs it looks for
newer pictures once a day, in the background, so the page never waits.
"""
from __future__ import annotations

import base64
import datetime as dt
import gzip
import io
import json
import math
import os
import pathlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import requests
from PIL import Image, ImageDraw

import areas
import risk_maps as rm
import satellite as sat

COLL, BAND, QUALITY = "modis-13Q1-061", "250m_16_days_NDVI", "250m_16_days_pixel_reliability"
SOURCE = "MODIS MOD13Q1 and MYD13Q1 v6.1 (NASA) via Microsoft Planetary Computer, pixels of 250 m, best days of 16-day periods."
LIMITS = (.2, .4, .6, .8)
COLOURS = [(226, 60, 40), (244, 130, 40), (250, 204, 40), (150, 208, 50), (24, 150, 50)]
NAMES = ["0.0 – 0.2", "0.2 – 0.4", "0.4 – 0.6", "0.6 – 0.8", "0.8 – 1.0"]
PERIODS = 4                                                 # newest 16-day pictures used to fill clouds
WIDTH = 900
_new: dict[str, dict] = {}
_asked: dict[str, float] = {}
_lock = threading.Lock()
GOT = [0]                                                   # bytes read, for the build scripts


def level(v: float) -> int:
    return sum(v >= x for x in LIMITS)


def _box(country: str) -> tuple[float, float, float, float]:
    w, s, e, n = areas.box(country)
    return w - .02, s - .02, e + .02, n + .02


def _sectors(country: str, box: tuple, w: int, h: int) -> np.ndarray:
    """For each pixel the number of its sector (from 1), 0 outside."""
    im = Image.new("I", (w, h), 0)
    draw = ImageDraw.Draw(im)
    xy = lambda ring: [((x - box[0]) / (box[2] - box[0]) * w, (box[3] - y) / (box[3] - box[1]) * h) for x, y, *_ in ring]      # noqa: E731
    shapes = rm.light_shapes()
    for i, c in enumerate(rm.codes(country), 1):
        g = shapes[c]
        for poly in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]):
            draw.polygon(xy(poly[0]), fill=i, outline=i)
    return np.asarray(im)


def picture(coll: str, item: dict, asset: str, box: tuple, w: int, h: int, empty: int) -> np.ndarray:
    """One layer of one tile on the grid of the country; `empty` where the tile has nothing. Only the part inside the country's box is asked for."""
    out = np.full((h, w), empty, np.int32)
    dx, dy = (box[2] - box[0]) / w, (box[3] - box[1]) / h
    a, b, c, d = item["bbox"]
    x0, x1 = max(0, int((a - box[0]) / dx)), min(w, int((c - box[0]) / dx) + 1)
    y0, y1 = max(0, int((box[3] - d) / dy)), min(h, int((box[3] - b) / dy) + 1)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return out
    part = (box[0] + x0 * dx, box[3] - y1 * dy, box[0] + x1 * dx, box[3] - y0 * dy)
    url = f"{sat.DATA}/item/bbox/{','.join(f'{x:.5f}' for x in part)}/{x1 - x0}x{y1 - y0}.npy"
    for k in range(4):
        try:
            r = requests.get(url, params={"collection": coll, "item": item["id"], "assets": asset, "return_mask": "false"}, timeout=90)
        except requests.RequestException:                      # the line broke: ask again
            if k == 3:
                raise
            time.sleep(5 * (k + 1))
            continue
        if r.status_code == 200:
            GOT[0] += len(r.content)
            out[y0:y1, x0:x1] = np.load(io.BytesIO(r.content))[0]
            return out
        time.sleep(3 * (k + 1))
    r.raise_for_status()
    raise ValueError("no picture")


def combine(pictures: list[tuple[np.ndarray, np.ndarray]]) -> np.ndarray:
    """[(ndvi number, quality number)] newest first -> NDVI, nan where every picture was cloudy."""
    out = np.full(pictures[0][0].shape, np.nan)
    for want in (0, 1):                                     # NASA pixel reliability: 0 = good, 1 = usable, 2 = snow, 3 = cloud, 255 = no value
        for v, q in pictures:
            take = np.isnan(out) & (q == want) & (v >= -2000) & (v <= 10000)
            out[take] = v[take] / 10000
    return out


def _png(v: np.ndarray, inside: np.ndarray, box: tuple) -> str:
    """Coloured picture; rows moved to the web-map projection."""
    rgba = np.zeros((*v.shape, 4), np.uint8)
    cls = np.digitize(np.nan_to_num(v), LIMITS)
    for i, c in enumerate(COLOURS):
        rgba[(cls == i) & inside & np.isfinite(v) & (v > 0)] = (*c, 235)       # below 0 = water: the picture under it shows
    rgba[inside & np.isnan(v)] = (120, 130, 140, 200)
    m = lambda lat: math.asinh(math.tan(math.radians(lat)))                      # noqa: E731
    y = np.linspace(m(box[3]), m(box[1]), v.shape[0])
    lat = np.degrees(np.arctan(np.sinh(y)))
    rows = np.clip(((box[3] - lat) / (box[3] - box[1]) * v.shape[0]).astype(int), 0, v.shape[0] - 1)
    buf = io.BytesIO()
    Image.fromarray(rgba[rows], "RGBA").quantize(16).save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def fetch(country: str) -> dict:
    box = _box(country)
    w = WIDTH
    h = round(w * (box[3] - box[1]) / (box[2] - box[0]))
    if h > 1500:
        w, h = round(w * 1500 / h), 1500
    r = requests.post(sat.STAC, timeout=60, json={"collections": [COLL], "bbox": list(box), "limit": 40, "sortby": [{"field": "datetime", "direction": "desc"}]})
    r.raise_for_status()
    items = [(f["properties"]["start_datetime"][:10], f["properties"]["end_datetime"][:10], f) for f in r.json()["features"]]
    starts = sorted({a for a, _, _ in items}, reverse=True)[:PERIODS]
    items = [x for x in items if x[0] in starts]
    with ThreadPoolExecutor(6) as ex:
        got = list(ex.map(lambda x: picture(COLL, x[1], x[0], box, w, h, -3000 if x[0] == BAND else 255), [(a, i) for _, _, i in items for a in (BAND, QUALITY)]))
    pairs = [((s, i["id"]), got[2 * k], got[2 * k + 1]) for k, (s, _, i) in enumerate(items)]
    pairs.sort(key=lambda p: p[0], reverse=True)
    v = combine([(a, q) for _, a, q in pairs])
    who = _sectors(country, box, w, h)
    seen = np.isfinite(v) & (v > 0) & (who > 0)
    n, total, size = (np.bincount(a, b, len(rm.codes(country)) + 1) for a, b in ((who[seen], None), (who[seen], v[seen]), (who.ravel(), None)))
    sectors = {c: round(float(total[i] / n[i]), 3) for i, c in enumerate(rm.codes(country), 1) if n[i] >= max(3, .3 * size[i])}
    if len(sectors) < .75 * len(rm.codes(country)):
        raise ValueError("too much cloud or missing pictures")
    return {"from": min(a for a, _, _ in items), "to": max(b for _, b, _ in items), "mean": round(float(v[seen].mean()), 3), "box": [round(x, 4) for x in box],
            "seen": round(float(seen.sum() / (who > 0).sum()), 3), "sectors": sectors, "png": _png(v, who > 0, box)}


def _file(country: str) -> pathlib.Path:
    return areas.FOLDER / f"ndvi_{areas.SHORT[country]}.json.gz" if country in areas.SHORT else pathlib.Path(__file__).with_name(f"ndvi_{country.lower()}.json.gz")


def _look(country: str) -> None:
    try:
        x = fetch(country)
        if x["to"] >= load(country, False)["to"]:
            _new[country] = x
    except Exception as e:
        print("ndvi refresh:", repr(e))


def load(country: str, look: bool = True) -> dict:
    """The newest result this app has. Asks for newer pictures at most once a day, without waiting."""
    if look and "PYTEST_CURRENT_TEST" not in os.environ:
        with _lock:
            due = time.time() - _asked.get(country, 0) > 86400
            if due:
                _asked[country] = time.time()
        if due and (dt.date.today() - dt.date.fromisoformat(saved(country)["to"])).days > 16:
            threading.Thread(target=_look, args=(country,), daemon=True).start()
    return _new.get(country) or saved(country)


_saved: dict[str, dict] = {}


def saved(country: str) -> dict:
    if country not in _saved:
        _saved[country] = json.loads(gzip.decompress(_file(country).read_bytes()))
    return _saved[country]


if __name__ == "__main__":
    import sys
    for c in sys.argv[1:] or areas.CODES.values():
        x = fetch(c)
        _file(c).write_bytes(gzip.compress(json.dumps(x, separators=(",", ":")).encode(), mtime=0))
        print(c, x["from"], x["to"], "average", x["mean"], "seen", x["seen"], "sectors", len(x["sectors"]), "of", len(rm.codes(c)), "kB", _file(c).stat().st_size // 1000)
