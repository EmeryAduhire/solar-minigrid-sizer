"""Official districts and their smaller areas in Rwanda (sectors) and Malawi (Traditional Authorities and others):
which one a point is in, and their shapes. No UI, no internet.

Data: areas.json.gz, made by build_areas.py from the UN OCHA boundary files on data.humdata.org (CC BY-IGO):
Rwanda from the National Institute of Statistics of Rwanda (2018), Malawi from WFP (2025). Slightly simplified.
In this module "sector" means a Rwandan sector or a Malawian area.
"""
from __future__ import annotations

import gzip
import json
import math
import pathlib
from functools import lru_cache

FILE = pathlib.Path(__file__).with_name("areas.json.gz")
SOURCES = {"Rwanda": "Boundaries: National Institute of Statistics of Rwanda (NISR), 2018, published by UN OCHA (CC BY-IGO), simplified. "
                     "For planning, not for legal limits.",
           "Malawi": "Boundaries: World Food Programme (WFP), 2025, published by UN OCHA (CC BY-IGO), simplified. "
                     "For planning, not for legal limits."}
KIND = {"Rwanda": "sector", "Malawi": "area (Traditional Authority)"}
NEAR_M = 150.0            # closer than this to a border, a phone position or a simplified line can be on the wrong side


@lru_cache(maxsize=1)
def _all() -> dict[str, dict]:
    """{code: {code, sector, district, province, country, polys, box}}"""
    out = {}
    for r in json.loads(gzip.decompress(FILE.read_bytes()))["areas"]:
        xs = [x for poly in r["polys"] for x, _ in poly[0]]
        ys = [y for poly in r["polys"] for _, y in poly[0]]
        out[r["code"]] = {**r, "box": (min(xs), min(ys), max(xs), max(ys))}
    return out


def _inside(x: float, y: float, ring: list) -> bool:
    odd = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            odd = not odd
    return odd


def _border_m(x: float, y: float, polys: list) -> float:
    """Distance in metres from a point to the nearest border line."""
    kx, ky, best = 111320 * math.cos(math.radians(y)), 110574.0, math.inf
    for poly in polys:
        for ring in poly:
            for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
                ax, ay, bx, by = (x1 - x) * kx, (y1 - y) * ky, (x2 - x) * kx, (y2 - y) * ky
                dx, dy = bx - ax, by - ay
                t = max(0.0, min(1.0, -(ax * dx + ay * dy) / ((dx * dx + dy * dy) or 1)))
                best = min(best, math.hypot(ax + t * dx, ay + t * dy))
    return best


def locate(lat, lon) -> dict | None:
    """{code, sector, district, province, country, border_m} of a position; None outside Rwanda and Malawi."""
    try:
        x, y = float(lon), float(lat)
    except (TypeError, ValueError):
        return None
    for s in _all().values():
        a, b, c, d = s["box"]
        if a <= x <= c and b <= y <= d and any(_inside(x, y, p[0]) and not any(_inside(x, y, h) for h in p[1:]) for p in s["polys"]):
            return {**info(s["code"]), "border_m": round(_border_m(x, y, s["polys"]))}
    return None


def info(code: str | None) -> dict | None:
    s = _all().get(code or "")
    return {k: s[k] for k in ("code", "sector", "district", "province", "country")} if s else None


@lru_cache(maxsize=1)
def districts() -> dict[str, dict[str, str]]:
    """{district: {sector: code}}: Rwanda first, then Malawi, each in alphabetical order."""
    out: dict = {}
    for s in sorted(_all().values(), key=lambda s: (s["country"] != "Rwanda", s["district"], s["sector"])):
        out.setdefault(s["district"], {})[s["sector"]] = s["code"]
    return out


def country(district: str | None) -> str | None:
    codes = districts().get(district or "")
    return _all()[next(iter(codes.values()))]["country"] if codes else None


def source(names) -> str:
    """Source line for the countries of these districts."""
    return " ".join(SOURCES[c] for c in SOURCES if c in {country(n) for n in names})


def district_name(text: str | None) -> str | None:
    """Official district name for what was typed or chosen ('Gasabo (Kigali)' -> 'Gasabo', 'Dowa' -> 'Dowa (Malawi)')."""
    key = lambda s: str(s or "").split("(")[0].replace(" ", "").lower()         # noqa: E731  'Nkhata Bay' = 'Nkhatabay'
    exact, k = str(text or "").strip().lower(), key(text)
    return (next((d for d in districts() if d.lower() == exact), None)
            or next((d for d in districts() if k and key(d) == k), None)
            or next((d for d in districts() if k and key(d) == k + "city"), None))      # 'Mzuzu' = 'Mzuzu City'


def shape(code: str) -> dict | None:
    """GeoJSON geometry of one sector."""
    s = _all().get(code or "")
    return {"type": "MultiPolygon", "coordinates": s["polys"]} if s else None


def features(codes=None, district: str | None = None) -> list[dict]:
    """GeoJSON features of the sectors asked for (all of them when nothing is given)."""
    return [{"type": "Feature", "properties": info(c), "geometry": shape(c)} for c, s in _all().items()
            if (codes is None or c in codes) and (district is None or s["district"] == district)]


def middle(lon_lat_ring: list) -> tuple[float, float] | None:
    """(lat, lon) of the middle of a drawn plot."""
    pts = lon_lat_ring[:-1] if len(lon_lat_ring) > 1 and lon_lat_ring[0] == lon_lat_ring[-1] else lon_lat_ring
    return (sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts)) if pts else None


def of_farm(book: dict) -> dict | None:
    """Best guess of a farm's sector: from the drawn plots (how = "plot"), else from the map position (how = "position")."""
    rings = sorted((p for p in book.get("plots") or [] if p.get("ring")), key=lambda p: -float(p.get("area_m2") or 0))
    for p in rings:
        at = middle(p["ring"])
        got = locate(*at) if at else None
        if got:
            return {**got, "how": "plot"}
    f = book.get("farm") or {}
    got = locate(f.get("lat"), f.get("lon"))
    return {**got, "how": "position"} if got else None
