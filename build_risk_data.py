"""Run once on your computer to download the open data behind the maps of every country:

    python build_risk_data.py files         official boundaries and market prices
    python build_risk_data.py rain          monthly rain (slow: the server wants one file at a time)
    python build_risk_data.py soil          soil maps
    python build_risk_data.py height        land height          } after build_countries.py, because they need the shapes
    python build_risk_data.py temperature   NASA temperature     }

The files go to a folder next to the project, not into the app. Files that are already there are not downloaded again.

Shapes COD-AB official boundaries, and Prices: WFP food prices; both from data.humdata.org (CC BY-IGO).
Rain   CHIRPS v3.0 monthly, 2016-2025, about 5 km. Climate Hazards Center, UC Santa Barbara (public domain).
Height Terrain tiles on AWS (Mapzen / Tilezen; SRTM and other public sources), zoom 11, about 76 m.
Soil   SoilGrids 2.0, ISRIC World Soil Information (CC BY 4.0), 5-15 cm, read at about 1 km. Modelled values, not samples.
Crops  FAO Ecocrop temperature, rain and pH limits, table published by OpenCLIM/ecocrop.
"""
import io
import json
import math
import pathlib
import struct
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import requests
from PIL import Image

import areas
import farm_climate as fc

DATA = pathlib.Path(__file__).resolve().parent.parent / "Solar_MiniGrid_Sizer_open_data"
BOXES = {"Rwanda": (28.80, -2.90, 30.95, -1.00), "Malawi": (32.60, -17.20, 36.00, -9.30),      # west, south, east, north
         "Kenya": (33.85, -4.75, 41.95, 5.50), "Uganda": (29.50, -1.55, 35.05, 4.30), "Tanzania": (29.25, -11.80, 40.50, -0.95),
         "Burundi": (28.95, -4.50, 30.90, -2.25), "Ethiopia": (32.95, 3.35, 48.05, 14.95), "South Sudan": (23.40, 3.45, 36.00, 12.30),
         "Somalia": (40.95, -1.75, 51.50, 12.10), "Djibouti": (41.70, 10.85, 43.50, 12.80), "Eritrea": (36.40, 12.30, 43.20, 18.10)}
OLD = ("Rwanda", "Malawi")                                 # their rain is in the folder "rain"; the others share "rain_east"
EAST = (23.30, -17.30, 51.60, 18.20)
HDX = {"Rwanda": ("rwa", "rwanda"), "Malawi": ("mwi", "malawi"), "Kenya": ("ken", "kenya"), "Uganda": ("uga", "uganda"),
       "Tanzania": ("tza", "united-republic-of-tanzania"), "Burundi": ("bdi", "burundi"), "Ethiopia": ("eth", "ethiopia"),
       "South Sudan": ("ssd", "south-sudan"), "Somalia": ("som", "somalia"), "Djibouti": ("dji", "djibouti"), "Eritrea": ("eri", "eritrea")}
RECENT = [(2026, m) for m in range(6, 12)]                 # newest months, for "rain against normal"
YEARS, ZOOM = range(2016, 2026), 11
CHIRPS = "https://data.chc.ucsb.edu/products/CHIRPS/v3.0/monthly/africa/tifs/chirps-v3.0.{}.{:02d}.tif"
TILES = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{}/{}/{}.png"
SOIL = ("https://maps.isric.org/mapserv?map=/map/{0}.map&SERVICE=WCS&VERSION=2.0.1&REQUEST=GetCoverage&COVERAGEID={0}_5-15cm_mean"
        "&FORMAT=image/tiff&SUBSET=long({1},{3})&SUBSET=lat({2},{4})&SUBSETTINGCRS=http://www.opengis.net/def/crs/EPSG/0/4326"
        "&OUTPUTCRS=http://www.opengis.net/def/crs/EPSG/0/4326&SCALESIZE=long({5}),lat({6})")
ECOCROP = "https://raw.githubusercontent.com/OpenCLIM/ecocrop/main/EcoCrop_DB.csv"
S = requests.Session()
S.mount("https://", requests.adapters.HTTPAdapter(pool_maxsize=16, max_retries=3))
GOT = [0]


def get(url: str, rng: tuple | None = None) -> bytes:
    r = S.get(url, timeout=90, headers={"Range": f"bytes={rng[0]}-{rng[1]}"} if rng else {})
    r.raise_for_status()
    if rng and r.status_code != 206:
        raise ValueError("the server did not send only the part that was asked for")
    GOT[0] += len(r.content)
    return r.content


def tif_tags(url: str) -> tuple[str, dict]:
    """The directory of a TIFF file (here it is at the end of the file): {tag: (type, count, values)}."""
    head = get(url, (0, 15))
    e = "<" if head[:2] == b"II" else ">"
    if struct.unpack(e + "H", head[2:4])[0] != 42:
        raise ValueError("not a classic TIFF")
    base = struct.unpack(e + "I", head[4:8])[0]
    head, at, out = get(url, (base, base + 40000)), 0, {}
    for i in range(struct.unpack(e + "H", head[at:at + 2])[0]):
        tag, typ, n = struct.unpack(e + "HHI", head[at + 2 + 12 * i:at + 10 + 12 * i])
        code, size = {1: ("B", 1), 2: ("c", 1), 3: ("H", 2), 4: ("I", 4), 12: ("d", 8)}.get(typ, ("B", 1))
        p = at + 10 + 12 * i
        if n * size > 4:
            p = struct.unpack(e + "I", head[p:p + 4])[0] - base
        out[tag] = (typ, n, struct.unpack(e + f"{n}{code}", head[p:p + n * size]))
    return e, out


def hdx(name: str) -> None:
    """Official boundaries and market prices of one country."""
    code, long = HDX[name]
    for package, want, folder in ((f"cod-ab-{code}", "gdb.zip", "boundaries"), (f"wfp-food-prices-for-{long}", "food prices", "wfp_prices")):
        f = DATA / folder / (f"{code}_admin_boundaries.gdb.zip" if folder == "boundaries" else f"wfp_food_prices_{code}.csv")
        if f.exists():
            continue
        r = S.get("https://data.humdata.org/api/3/action/package_show", params={"id": package}, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        url = next(x["url"] for x in r.json()["result"]["resources"] if want in x["name"].lower())
        b = S.get(url, timeout=300, headers={"User-Agent": "Mozilla/5.0"})
        b.raise_for_status()
        GOT[0] += len(b.content)
        f.write_bytes(b.content)


def rain_month(job) -> None:
    """Only the rows of the region are read from each file, less than half of it."""
    y, m = job
    f = DATA / "rain_east" / f"{y}-{m:02d}.npz"
    if f.exists():
        return
    time.sleep(8)
    url = CHIRPS.format(y, m)
    e, t = tif_tags(url)
    if 273 not in t:
        raise ValueError(f"tiled file, tags {sorted(t)}")
    width, rows = t[256][2][0], t[278][2][0]
    x0, y0, dx = t[33922][2][3], t[33922][2][4], t[33550][2][0]
    out = {}
    for name, (w, s, ea, n) in {"East": EAST}.items():
        a, b = int((y0 - n) / dx) // rows, int((y0 - s) / dx) // rows
        off, cnt = t[273][2][a:b + 1], t[279][2][a:b + 1]
        raw = get(url, (off[0], off[-1] + cnt[-1] - 1))
        # a small TIFF with only these strips, so that Pillow does the unpacking
        k, h = len(off), (b - a + 1) * rows
        keep = {256: (4, [width]), 257: (4, [h]), 258: (3, [32]), 259: (3, [t[259][2][0]]), 262: (3, [1]), 277: (3, [1]),
                278: (4, [rows]), 317: (3, [t.get(317, (3, 1, [1]))[2][0]]), 339: (3, [3])}
        data_at = 8 + 2 + 12 * (len(keep) + 2) + 4
        lists_at = data_at
        body_at = lists_at + 8 * k
        ent = b""
        for tag, typ, n_, val in sorted([(g, ty, 1, struct.pack(e + "I", v[0]) if ty == 4 else struct.pack(e + "HH", v[0], 0))
                                         for g, (ty, v) in keep.items()]
                                        + [(273, 4, k, struct.pack(e + "I", lists_at if k > 1 else body_at)),
                                           (279, 4, k, struct.pack(e + "I", lists_at + 4 * k if k > 1 else cnt[0]))]):
            ent += struct.pack(e + "HHI", tag, typ, n_) + val
        tif = ((b"II" if e == "<" else b"MM") + struct.pack(e + "HI", 42, 8) + struct.pack(e + "H", len(keep) + 2) + ent + b"\0" * 4
               + struct.pack(e + f"{k}I", *[body_at + o - off[0] for o in off]) + struct.pack(e + f"{k}I", *cnt) + raw)
        img = np.asarray(Image.open(io.BytesIO(tif)), dtype="float32")
        c0, c1 = int((w - x0) / dx), int((ea - x0) / dx) + 1
        out[name] = img[:, c0:c1]
        out[name + "_geo"] = np.array([x0 + c0 * dx, y0 - a * rows * dx, dx])            # west, north, step
    np.savez_compressed(f, **out)


def coast(a: np.ndarray, steps: int = 6) -> np.ndarray:
    """The rain files have -9999 on the sea and big lakes: near the shore these squares take the average of their land neighbours
    (repeated a few times), so that the interpolation inside a coastal area uses only land values. Far from land: 0."""
    a = np.where(a < 0, np.nan, a.astype(np.float32))
    for _ in range(steps):
        gap = np.isnan(a)
        if not gap.any():
            break
        total, n = np.zeros_like(a), np.zeros_like(a)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                b = np.full_like(a, np.nan)
                b[max(dy, 0):a.shape[0] + min(dy, 0), max(dx, 0):a.shape[1] + min(dx, 0)] = \
                    a[max(-dy, 0):a.shape[0] + min(-dy, 0), max(-dx, 0):a.shape[1] + min(-dx, 0)]
                ok = ~np.isnan(b)
                total[ok] += b[ok]
                n += ok
        a = np.where(gap & (n > 0), total / np.maximum(n, 1), a)
    return np.nan_to_num(a, nan=0.0)


def tile_xy(lon: float, lat: float) -> tuple[int, int]:
    n = 2 ** ZOOM
    return int((lon + 180) / 360 * n), int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)


def tiles() -> list[tuple[int, int]]:
    out = set()
    for a in areas.index().values():
        w, s, e, n = a["box"]
        (x0, y0), (x1, y1) = tile_xy(w, n), tile_xy(e, s)
        out |= {(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)}
    return sorted(out)                                       # squares next to a border are there too: the slope needs them


def tile(xy) -> None:
    f = DATA / "height" / f"{ZOOM}_{xy[0]}_{xy[1]}.png"
    if not f.exists():
        f.write_bytes(get(TILES.format(ZOOM, *xy)))


def cells() -> list[tuple[float, float]]:
    """Middles (lat, lon) of the NASA squares in and around every area of the newer countries."""
    out = set()
    for a in areas.index().values():
        if a["country"] not in OLD:
            w, s, e, n = a["box"]
            out |= {(la / 2, lo * .625) for la in range(math.floor(s * 2), math.ceil(n * 2) + 1) for lo in range(math.floor(w / .625), math.ceil(e / .625) + 1)}
    return sorted(out)


def temperature(c) -> None:
    """Ten years of daily NASA data -> average of each month, and the height of the square."""
    f = DATA / "nasa_cells" / f"{c[0]:.1f}_{c[1]:.3f}.json"
    if not f.exists():
        rows, height = fc.daily_months(*c, YEARS[0], YEARS[-1])
        z = fc.climate_normals(rows)
        f.write_text(json.dumps({"height": height, "T2M": z["tmean"], "T2M_MAX": z["tmax"]}), encoding="utf8")


def soil(job) -> None:
    what, name = job
    f = DATA / "soil" / f"{what}_{name}.tif"
    if not f.exists():
        w, s, e, n = BOXES[name]
        b = get(SOIL.format(what, w, s, e, n, round((e - w) * 100), round((n - s) * 100)))
        if b[:2] not in (b"II", b"MM"):
            raise ValueError(b[:300])
        f.write_bytes(b)


if __name__ == "__main__":
    todo = sys.argv[1:] or ["files", "rain", "soil", "height", "temperature"]
    for x in ("rain_east", "nasa_cells", "height", "soil", "boundaries", "wfp_prices"):
        (DATA / x).mkdir(parents=True, exist_ok=True)
    if not (DATA / "EcoCrop_DB.csv").exists():
        (DATA / "EcoCrop_DB.csv").write_bytes(get(ECOCROP))
    jobs_of = {"files": (hdx, lambda: [c for c in HDX if c not in OLD], 2),
               "soil": (soil, lambda: [(a, b) for a in ("phh2o", "clay", "sand", "silt", "soc") for b in BOXES], 2),
               "rain": (rain_month, lambda: RECENT + [(y, m) for y in YEARS for m in range(1, 13)], 1),     # one at a time: the server refuses more
               "height": (tile, tiles, 12), "temperature": (temperature, cells, 4)}
    bad = 0
    for label in todo:
        fn, jobs, n = jobs_of[label]
        jobs, errors = jobs(), []

        def safe(j):
            try:
                fn(j)
            except Exception as ex:
                errors.append((j, repr(ex)[:300]))
        with ThreadPoolExecutor(n) as ex:
            list(ex.map(safe, jobs))
        bad += len(errors)
        print(label, len(jobs) - len(errors), "of", len(jobs), "ready;", round(GOT[0] / 1e6, 1), "MB so far", errors[:3], flush=True)
    sys.exit(bool(bad))
