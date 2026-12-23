"""Makes the boundary files of the countries added after Rwanda and Malawi (run after: python build_risk_data.py files):

    python build_countries.py

countries/areas_<code>.json.gz   official shapes, slightly simplified, to find in which area a point is
countries/shapes_<code>.json.gz  the same shapes, lighter, only for drawing
countries/index.json.gz          names, box and a point inside, for every area of all countries (also Rwanda and Malawi)

Source: COD-AB files of UN OCHA on data.humdata.org (CC BY-IGO). Needs geopandas and shapely 2.1 or newer (only here, not in the app).
The Ilemi Triangle and Abyei, which the UN files list apart from the countries around them, are left out.
"""
import gzip
import json
import pathlib
import random
import re
import zipfile
from concurrent.futures import ProcessPoolExecutor

import geopandas as gpd
import pyogrio
import shapely
import shapely.geometry

import areas
from build_risk_data import DATA, HDX

OUT = pathlib.Path(__file__).with_name("countries")
# country: (level used as district, level used as sector, expected numbers, tolerance of the shapes, tolerance for drawing) in degrees
LEVELS = {"Kenya": (1, 2, (47, 290), .001, .006), "Uganda": (2, 3, (135, 203), .001, .005), "Tanzania": (1, 2, (31, 170), .0015, .007),
          "Burundi": (2, 3, (42, 462), .0004, .002), "Ethiopia": (2, 3, (107, 1148), .0015, .007), "South Sudan": (1, 2, None, .0015, .008),
          "Somalia": (1, 2, None, .0015, .008), "Djibouti": (1, 2, None, .0008, .003), "Eritrea": (1, 2, None, .001, .005)}


def pack(name: str, what) -> int:
    p = OUT / name
    p.write_bytes(gzip.compress(json.dumps(what, ensure_ascii=False, separators=(",", ":")).encode("utf8"), 9, mtime=0))
    return p.stat().st_size // 1024


def read(country: str, level: int) -> gpd.GeoDataFrame:
    f = DATA / "boundaries" / f"{HDX[country][0]}_admin_boundaries.gdb.zip"
    with zipfile.ZipFile(f) as z:
        src = f"/vsizip/{f.as_posix()}/{z.namelist()[0].split('/')[0]}"
    layer = next(n for n, _ in pyogrio.list_layers(src) if n.lower().endswith((f"admin{level}", f"adm{level}")))
    g = gpd.read_file(src, layer=layer).to_crs(4326)
    return g[~g[f"adm{level}_name"].isin(["Ilemi Triangle", "Abyei"])].reset_index(drop=True)


def clean(name: str) -> str:
    return re.sub(r"\s+", " ", str(name).replace("(", "- ").replace(")", "")).strip()


def one(country: str) -> list[dict]:
    d, s, expect, tol, light = LEVELS[country]
    g, two = read(country, s), HDX[country][0]
    full = shapely.make_valid(g.geometry.values)
    simple = shapely.make_valid(shapely.set_precision(shapely.coverage_simplify(full, tol), 1e-4))
    draw = shapely.make_valid(shapely.set_precision(shapely.coverage_simplify(full, light), 1e-3))
    rows, index, shapes, used, parent = [], [], {}, {}, {}
    for r in g.to_dict("records"):                                # zones of two regions can have one name
        parent.setdefault(clean(r[f"adm{d}_name"]), set()).add(r[f"adm{d}_pcode"])
    for r, a, b, c in zip(g.to_dict("records"), full, simple, draw):
        code = r[f"adm{s}_pcode"]
        polys = [x for x in shapely.get_parts([b]) if x.geom_type == "Polygon" and not x.is_empty]
        if not polys:                                             # smaller than the grid: keep the official shape
            polys = [x for x in shapely.get_parts([a]) if x.geom_type == "Polygon"]
        dist, name = clean(r[f"adm{d}_name"]), clean(r[f"adm{s}_name"])
        dist = f"{dist}{', ' + clean(r['adm1_name']) if len(parent[dist]) > 1 else ''} ({country})"
        used[dist, name] = used.get((dist, name), 0) + 1
        if used[dist, name] > 1:
            name = f"{name} {code}"
        row = {"code": code, "sector": name, "district": dist, "province": clean(r["adm1_name"]), "country": country}
        rows.append({**row, "polys": [[[[round(x, 4), round(y, 4)] for x, y in ring.coords] for ring in (p.exterior, *p.interiors)] for p in polys]})
        pt = max(polys, key=lambda p: p.area).representative_point()
        xs, ys = [x for p in rows[-1]["polys"] for x, _ in p[0]], [y for p in rows[-1]["polys"] for _, y in p[0]]
        index.append({**row, "box": [min(xs), min(ys), max(xs), max(ys)], "at": [round(pt.y, 3), round(pt.x, 3)]})
        parts = [x for x in shapely.get_parts([c]) if x.geom_type == "Polygon" and not x.is_empty] or polys
        shapes[code] = {"type": "MultiPolygon", "coordinates": [[[[round(x, 3), round(y, 3)] for x, y in ring.coords] for ring in (p.exterior, *p.interiors)] for p in parts]}
    got = len({r["district"] for r in rows}), len(rows)
    assert (not expect or got == expect) and len({r["code"] for r in rows}) == got[1] == len({(r["district"], r["sector"]) for r in rows}), (country, got)
    assert len({r["code"][:3] for r in rows}) == 1, country

    rnd, wrong, n = random.Random(1), 0, 0
    for a, r in zip(full, rows):
        b = shapely.make_valid(shapely.geometry.shape({"type": "MultiPolygon", "coordinates": r["polys"]}))
        x0, y0, x1, y1 = a.bounds
        pts = shapely.points([(rnd.uniform(x0, x1), rnd.uniform(y0, y1)) for _ in range(30)])
        pts = pts[shapely.contains(a, pts)]
        out = pts[~shapely.contains(b, pts)]
        n, wrong = n + len(pts), wrong + len(out)
        assert all(shapely.distance(shapely.boundary(a), out) < 3 * tol + .001), r["code"]
    print(f"{country}: {got[0]} districts, {got[1]} areas, codes {rows[0]['code']}…; {wrong} of {n} test points changed area, all beside a border;",
          pack(f"areas_{two}.json.gz", rows), "KB,", pack(f"shapes_{two}.json.gz", shapes), "KB for drawing", flush=True)
    return index


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    index = []
    for r in json.loads(gzip.decompress(areas.FILE.read_bytes()))["areas"]:                  # Rwanda and Malawi stay in their own files
        xs, ys = [x for p in r["polys"] for x, _ in p[0]], [y for p in r["polys"] for _, y in p[0]]
        p = shapely.make_valid(shapely.geometry.shape({"type": "MultiPolygon", "coordinates": r["polys"]}))
        pt = p.representative_point()
        index.append({k: r[k] for k in ("code", "sector", "district", "province", "country")} | {"box": [min(xs), min(ys), max(xs), max(ys)], "at": [round(pt.y, 3), round(pt.x, 3)]})
    with ProcessPoolExecutor(3) as ex:
        index += [r for rows in ex.map(one, LEVELS) for r in rows]
    assert len({r["code"] for r in index}) == len(index)
    print(len(index), "areas in the index,", pack("index.json.gz", index), "KB")
