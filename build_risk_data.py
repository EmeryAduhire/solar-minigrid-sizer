"""Run once on your computer (python build_risk_data.py) to download the open data behind the risk and suitability maps.
The files go to a folder next to the project, not into the app. Files that are already there are not downloaded again.

Rain   CHIRPS v3.0 monthly, 2016-2025, about 5 km. Climate Hazards Center, UC Santa Barbara (public domain).
Height Terrain tiles on AWS (Mapzen / Tilezen; SRTM and other public sources), zoom 11, about 76 m.
Soil   SoilGrids 2.0, ISRIC World Soil Information (CC BY 4.0), 5-15 cm, read at about 1 km. Modelled values, not samples.
Crops  FAO Ecocrop temperature, rain and pH limits, table published by OpenCLIM/ecocrop.
"""
import io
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

DATA = pathlib.Path(__file__).resolve().parent.parent / "Solar_MiniGrid_Sizer_open_data"
BOXES = {"Rwanda": (28.80, -2.90, 30.95, -1.00), "Malawi": (32.60, -17.20, 36.00, -9.30)}     # west, south, east, north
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


def rain_month(job) -> None:
    """Only the rows of our two countries are read from each file, about a fifth of it."""
    y, m = job
    f = DATA / "rain" / f"{y}-{m:02d}.npz"
    if f.exists():
        return
    time.sleep(12)
    url = CHIRPS.format(y, m)
    e, t = tif_tags(url)
    if 273 not in t:
        raise ValueError(f"tiled file, tags {sorted(t)}")
    width, rows = t[256][2][0], t[278][2][0]
    x0, y0, dx = t[33922][2][3], t[33922][2][4], t[33550][2][0]
    out = {}
    for name, (w, s, ea, n) in BOXES.items():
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


def tile_xy(lon: float, lat: float) -> tuple[int, int]:
    n = 2 ** ZOOM
    return int((lon + 180) / 360 * n), int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)


def tiles() -> list[tuple[int, int]]:
    out = set()
    for a in areas._all().values():
        w, s, e, n = a["box"]
        (x0, y0), (x1, y1) = tile_xy(w, n), tile_xy(e, s)
        out |= {(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)}
    return sorted(out)


def tile(xy) -> None:
    f = DATA / "height" / f"{ZOOM}_{xy[0]}_{xy[1]}.png"
    if not f.exists():
        f.write_bytes(get(TILES.format(ZOOM, *xy)))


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
    for x in ("rain", "height", "soil"):
        (DATA / x).mkdir(parents=True, exist_ok=True)
    if not (DATA / "EcoCrop_DB.csv").exists():
        (DATA / "EcoCrop_DB.csv").write_bytes(get(ECOCROP))
    bad = 0
    for label, fn, jobs, n in (("soil", soil, [(a, b) for a in ("phh2o", "clay", "sand", "silt", "soc") for b in BOXES], 2),
                               ("rain", rain_month, [(y, m) for y in YEARS for m in range(1, 13)], 1),     # one at a time: the server refuses more
                               ("height", tile, tiles(), 12)):
        errors = []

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
