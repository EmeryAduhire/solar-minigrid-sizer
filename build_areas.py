"""Run on your computer to make areas.json.gz from the official boundary files:

    python build_areas.py rwa_admin_boundaries.geojson.zip mwi_admin_boundaries.gdb.zip

Files: https://data.humdata.org/dataset/cod-ab-rwa (NISR 2018) and cod-ab-mwi (WFP 2025), published by UN OCHA, CC BY-IGO.
Needs geopandas and shapely 2.1 or newer (only here, not in the app). Neighbours keep one shared border after simplifying.
"""
import gzip
import json
import pathlib
import random
import sys
import zipfile

import geopandas as gpd
import pyogrio
import shapely

TOLERANCE = 0.0003          # degrees, about 33 m
EXPECT = {"Rwanda": (30, 416), "Malawi": (32, 432)}


def read(path: str) -> gpd.GeoDataFrame:
    p = pathlib.Path(path).resolve().as_posix()
    with zipfile.ZipFile(path) as z:
        inside = next((n for n in z.namelist() if n.lower().endswith("admin3.geojson")), None) or z.namelist()[0].split("/")[0]
    src = f"/vsizip/{p}/{inside}"
    layer = next(n for n, geom in pyogrio.list_layers(src) if n.lower().endswith(("admin3", "adm3")))
    return gpd.read_file(src, layer=layer).to_crs(4326)


def rows_of(path: str) -> list[dict]:
    g = read(path)
    country = g["adm0_name"].iloc[0]
    full = shapely.make_valid(g.geometry.values)
    simple = shapely.set_precision(shapely.coverage_simplify(full, TOLERANCE), 1e-5)
    rows, used = [], {}
    for r, geom in zip(g.to_dict("records"), simple):
        polys = [x for x in shapely.get_parts([geom]) if x.geom_type == "Polygon" and not x.is_empty]
        assert polys, r["adm3_pcode"]
        dist = r["adm2_name"].strip() + (" (Malawi)" if country == "Malawi" else "")
        name = r["adm3_name"].strip()
        used[dist, name] = used.get((dist, name), 0) + 1
        if used[dist, name] > 1:                                   # two areas with one name in one district
            print("same name twice:", dist, name, r["adm3_pcode"])
            name = f"{name} ({r['adm3_pcode'].split('.')[-1]})"
        rows.append({"code": r["adm3_pcode"], "sector": name, "district": dist, "province": r["adm1_name"].strip(), "country": country,
                     "polys": [[[[round(x, 5), round(y, 5)] for x, y in ring.coords] for ring in (p.exterior, *p.interiors)] for p in polys]})
    got = len({r["district"] for r in rows}), len(rows)
    assert got == EXPECT[country] and len({r["code"] for r in rows}) == got[1] == len({(r["district"], r["sector"]) for r in rows}), got

    # the simplified shapes must give the same area as the official ones, except next to a border
    rnd, wrong, n = random.Random(1), 0, 0
    for a, b in zip(full, simple):
        x0, y0, x1, y1 = a.bounds
        pts = shapely.points([(rnd.uniform(x0, x1), rnd.uniform(y0, y1)) for _ in range(40)])
        pts = pts[shapely.contains(a, pts)]
        out = pts[~shapely.contains(b, pts)]
        n, wrong = n + len(pts), wrong + len(out)
        assert all(shapely.distance(shapely.boundary(a), out) < .001), r["adm3_pcode"]
    print(f"{country}: {got[0]} districts, {got[1]} areas; {wrong} of {n} test points changed area, all within 100 m of a border")
    return rows


def main(paths: list[str]) -> None:
    rows = [r for p in paths for r in rows_of(p)]
    out = pathlib.Path(__file__).with_name("areas.json.gz")
    out.write_bytes(gzip.compress(json.dumps({"source": "UN OCHA COD-AB (NISR 2018, WFP 2025), CC BY-IGO, simplified", "areas": rows},
                                             ensure_ascii=False, separators=(",", ":")).encode("utf8"), 9, mtime=0))
    print(len(rows), "areas,", out.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main(sys.argv[1:])
