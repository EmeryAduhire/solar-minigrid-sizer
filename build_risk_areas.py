"""Run after build_risk_data.py (python build_risk_areas.py): makes risk_areas.json.gz, one record for each official
sector of Rwanda and area of Malawi. The app reads only that small file.

rain    average of each month, mm (CHIRPS v3.0, 2016-2025), and the total of each year
temp    average temperature of each month, and its average daily maximum (hot), deg C (NASA POWER daily data, 2016-2025),
        moved from the height of the NASA square to the average height of the area with 6.5 deg C per 1,000 m: an ESTIMATE
height  average, lowest and highest, m; slope average and share of land steeper than 16 and 30 % (squares of about 76 m,
        so short steep slopes are missed)
soil    pH, clay, sand, silt (%) and organic carbon (g/kg) at 5-15 cm (SoilGrids 2.0): an ESTIMATE from a model
ls      average slope factor of the soil loss equation, 1 = slope of 5 % (same formula as hazards.erosion)
"""
import functools
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import math
import re
import sys

import numpy as np
import shapely
import shapely.geometry
from PIL import Image
from shapely.geometry import MultiPolygon

import areas
import farm_climate as fc
from build_risk_data import BOXES, DATA, YEARS, ZOOM

LAPSE = 0.0065
OUT = areas.FILE.with_name("risk_areas.json.gz")
N = 2 ** ZOOM * 256


def temps(name: str) -> dict:
    """NASA POWER squares: {'lat','lon','T2M','T2M_MAX'}, already moved to sea level."""
    f = DATA / f"nasa_temperature_daily_{name}.json"
    if not f.exists():
        w, s, e, n = BOXES[name]
        cells = [(la / 2, lo * .625) for la in range(math.floor(s * 2), math.ceil(n * 2) + 1)
                 for lo in range(math.floor(w / .625), math.ceil(e / .625) + 1)]            # middles of the NASA squares

        def one(c):
            rows, height = fc.daily_months(*c, YEARS[0], YEARS[-1])
            z = fc.climate_normals(rows)
            return c, height, z["tmean"], z["tmax"]
        with ThreadPoolExecutor(4) as ex:
            res = list(ex.map(one, cells))
        f.write_text(json.dumps({"T2M": [[c[1], c[0], h, *a] for c, h, a, _ in res], "T2M_MAX": [[c[1], c[0], h, *b] for c, h, _, b in res]}),
                     encoding="utf8")
    got, out = json.loads(f.read_text(encoding="utf8")), {}
    for p, rows in got.items():
        a = np.array(rows, dtype=float)
        if a.min() < -500:
            raise ValueError("gaps in the NASA grid")
        lon, lat = np.unique(a[:, 0]), np.unique(a[:, 1])
        g = np.full((len(lat), len(lon), 12), np.nan)
        g[np.searchsorted(lat, a[:, 1]), np.searchsorted(lon, a[:, 0])] = a[:, 3:] + LAPSE * a[:, 2:3]
        assert not np.isnan(g).any(), "the NASA grid is not a full rectangle"
        out |= {"lat": lat, "lon": lon, p: g}
    return out


def bilinear(g, ys, xs, y, x):
    """Value of grid g (first two axes: ys, xs, both rising) at the points y, x."""
    fy = np.clip(np.interp(y, ys, np.arange(len(ys))), 0, len(ys) - 1.000001)
    fx = np.clip(np.interp(x, xs, np.arange(len(xs))), 0, len(xs) - 1.000001)
    i, j = fy.astype(int), fx.astype(int)
    a, b = (fy - i)[:, None], (fx - j)[:, None]
    return (1 - a) * ((1 - b) * g[i, j] + b * g[i, j + 1]) + a * ((1 - b) * g[i + 1, j] + b * g[i + 1, j + 1])


@functools.lru_cache(maxsize=400)
def tile(x: int, y: int) -> np.ndarray:
    a = np.asarray(Image.open(DATA / "height" / f"{ZOOM}_{x}_{y}.png").convert("RGB"), dtype=np.float32)
    return a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768


def land(poly, box) -> dict:
    """Height and slope inside the shape, from the height tiles."""
    px = lambda lon: (lon + 180) / 360 * N                                                              # noqa: E731
    py = lambda lat: (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * N                     # noqa: E731
    x0, x1, y0, y1 = int(px(box[0])), int(px(box[2])) + 1, int(py(box[3])), int(py(box[1])) + 1
    tx, ty = range(x0 // 256, x1 // 256 + 1), range(y0 // 256, y1 // 256 + 1)
    z = np.vstack([np.hstack([tile(a, b) for a in tx]) for b in ty])
    ox, oy = tx[0] * 256, ty[0] * 256
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y0 + y1) / 2 / N))))
    step = 40075016.7 / N * math.cos(math.radians(lat))
    gy, gx = np.gradient(z, step)
    cut = np.s_[y0 - oy:y1 - oy + 1, x0 - ox:x1 - ox + 1]
    z, s = z[cut], 100 * np.hypot(gx, gy)[cut]
    xs = (np.arange(z.shape[1]) + x0 + .5) / N * 360 - 180
    ys = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * (np.arange(z.shape[0]) + y0 + .5) / N))))
    m = shapely.contains_xy(poly, *np.meshgrid(xs, ys))
    if m.sum() < 5:
        raise ValueError("too few height points")
    z, s = z[m], s[m]
    th = np.arctan(s / 100)
    e = np.select([s >= 5, s >= 3.5, s >= 1], [.5, .4, .3], .2)
    ls = (50 / 22.13) ** e * (65.41 * np.sin(th) ** 2 + 4.56 * np.sin(th) + .065)
    t5 = math.atan(.05)
    ls5 = (50 / 22.13) ** .5 * (65.41 * math.sin(t5) ** 2 + 4.56 * math.sin(t5) + .065)
    return {"height": [round(float(v)) for v in (z.mean(), np.percentile(z, 1), np.percentile(z, 99))], "slope": round(float(s.mean()), 1),
            "steep": [round(100 * float((s > k).mean())) for k in (16, 30)], "ls": round(float(ls.mean() / ls5), 2)}


def country(name: str) -> dict:
    w, s, e, n = BOXES[name]
    z = [np.load(DATA / "rain" / f"{y}-{m:02d}.npz") for y in YEARS for m in range(1, 13)]
    west, north, dx = z[0][name + "_geo"]
    assert all(np.allclose(k[name + "_geo"], (west, north, dx)) for k in z), "the rain files have different grids"
    rain = np.stack([k[name] for k in z], axis=-1)[::-1]                     # south to north
    ry = north - (np.arange(rain.shape[0]) + .5) * dx
    ry, rx = ry[::-1], west + (np.arange(rain.shape[1]) + .5) * dx
    assert rain.min() >= 0 and rain.max() < 3000, (rain.min(), rain.max())
    soil = {k: np.asarray(Image.open(DATA / "soil" / f"{k}_{name}.tif"), dtype=float) for k in ("phh2o", "clay", "sand", "silt", "soc")}
    t, out = temps(name), {}
    for code, a in areas._all().items():
        if a["country"] != name:
            continue
        poly = shapely.make_valid(MultiPolygon([(p[0], p[1:]) for p in a["polys"]]))
        shapely.prepare(poly)
        b = a["box"]
        gx, gy = np.meshgrid(np.arange(b[0], b[2], .005) + .0025, np.arange(b[1], b[3], .005) + .0025)
        m = shapely.contains_xy(poly, gx, gy)
        x, y = gx[m], gy[m]
        if not len(x):
            c = poly.representative_point()
            x, y = np.array([c.x]), np.array([c.y])
        r = bilinear(rain, ry, rx, y, x).mean(0).reshape(len(YEARS), 12)
        g = land(poly, b)
        T = {p: bilinear(t[p], t["lat"], t["lon"], y, x).mean(0) - LAPSE * g["height"][0] for p in ("T2M", "T2M_MAX")}
        h, k = soil["clay"].shape
        i, j = np.clip(((n - y) / (n - s) * h).astype(int), 0, h - 1), np.clip(((x - w) / (e - w) * k).astype(int), 0, k - 1)
        ok = soil["clay"][i, j] > 0                                          # 0 = no soil value (lake or town)
        sv = {q: float(v[i, j][ok].mean()) / (100 if q == "xx" else 10) for q, v in soil.items()} if ok.any() else None
        out[code] = {"rain": [round(float(v), 1) for v in r.mean(0)], "years": [round(float(v)) for v in r.sum(1)],
                     "temp": [round(float(v), 1) for v in T["T2M"]], "hot": [round(float(v), 1) for v in T["T2M_MAX"]], **g,
                     "soil": {"ph": round(sv["phh2o"], 2), "clay": round(sv["clay"]), "sand": round(sv["sand"]), "silt": round(sv["silt"]),
                              "oc": round(sv["soc"], 1)} if sv else None}
    return out


def light() -> dict:
    """Simplified shapes for drawing the maps."""
    out = {}
    for f in areas.features():
        g = shapely.make_valid(shapely.geometry.shape(f["geometry"])).simplify(.002)
        out[f["properties"]["code"]] = shapely.geometry.mapping(shapely.set_precision(g, .0005))
    return out


if __name__ == "__main__":
    text = json.dumps(light(), separators=(",", ":"), default=float)
    text = re.sub(r"(\d\.\d{4})\d+", r"\1", text)                    # 4 decimals, about 11 m
    OUT.with_name("risk_shapes.json.gz").write_bytes(gzip.compress(text.encode(), 9, mtime=0))
    if "--shapes" in sys.argv:
        sys.exit(print("shapes only"))
    out = {}
    for c in BOXES:
        out |= country(c)
    assert set(out) == set(areas._all())
    OUT.write_bytes(gzip.compress(json.dumps(out, separators=(",", ":")).encode(), 9, mtime=0))
    print(len(out), "areas,", OUT.stat().st_size // 1024, "KB; without soil value:", [k for k, v in out.items() if not v["soil"]])
    for c in BOXES:
        v = [r for k, r in out.items() if areas.info(k)["country"] == c]
        q = lambda f: [round(float(x), 2) for x in np.percentile([f(r) for r in v], [0, 10, 25, 50, 75, 90, 100])]      # noqa: E731
        print(c, "| rain", q(lambda r: sum(r["rain"])), "| driest year", q(lambda r: min(r["years"])), "| wettest month", q(lambda r: max(r["rain"])),
              "\n  temp", q(lambda r: np.mean(r["temp"])), "| hottest day", q(lambda r: max(r["hot"])), "| height", q(lambda r: r["height"][0]),
              "\n  slope", q(lambda r: r["slope"]), "| steep16", q(lambda r: r["steep"][0]), "| ls", q(lambda r: r["ls"]),
              "\n  ph", q(lambda r: r["soil"]["ph"] if r["soil"] else 6), "| clay", q(lambda r: r["soil"]["clay"] if r["soil"] else 30),
              "| oc", q(lambda r: r["soil"]["oc"] if r["soil"] else 10))
