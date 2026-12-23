"""Official districts and their smaller areas in eastern Africa (sectors in Rwanda, Traditional Authorities in Malawi,
sub-counties in Kenya and so on): which one a point is in, and their shapes. No UI, no internet.

Data: areas.json.gz, made by build_areas.py from the UN OCHA boundary files on data.humdata.org (CC BY-IGO):
Rwanda from the National Institute of Statistics of Rwanda (2018), Malawi from WFP (2025). Slightly simplified.
The other countries are in the folder countries/, made by build_countries.py. Names, boxes and codes of all countries are in
countries/index.json.gz; the shapes of a country are read only when somebody uses that country.
In this module "sector" means the smallest area used in a country, "district" the level above it (names in KIND).
"""
from __future__ import annotations

import gzip
import json
import math
import pathlib
from collections.abc import Mapping
from functools import lru_cache

FILE = pathlib.Path(__file__).with_name("areas.json.gz")
SOURCES = {"Rwanda": "Boundaries: National Institute of Statistics of Rwanda (NISR), 2018, published by UN OCHA (CC BY-IGO), simplified. "
                     "For planning, not for legal limits.",
           "Malawi": "Boundaries: World Food Programme (WFP), 2025, published by UN OCHA (CC BY-IGO), simplified. "
                     "For planning, not for legal limits."}
FOLDER = FILE.with_name("countries")
CODES = {"RWA": "Rwanda", "MWI": "Malawi", "KEN": "Kenya", "UGA": "Uganda", "TZA": "Tanzania", "BDI": "Burundi", "ETH": "Ethiopia",
         "SSD": "South Sudan", "SOM": "Somalia", "DJI": "Djibouti", "ERI": "Eritrea"}                 # first letters of the area codes
SHORT = {"Kenya": "ken", "Uganda": "uga", "Tanzania": "tza", "Burundi": "bdi", "Ethiopia": "eth", "South Sudan": "ssd", "Somalia": "som",
         "Djibouti": "dji", "Eritrea": "eri"}                                                          # names of the files
WHO = {"Kenya": "Independent Electoral and Boundaries Commission (IEBC)", "Uganda": "Uganda Bureau of Statistics", "Tanzania": "National Bureau of Statistics of Tanzania, 2018",
       "Burundi": "Bureau de Centralisation de Géomatique, 2026", "Ethiopia": "Central Statistics Agency of Ethiopia and regional bureaus", "South Sudan": "National Bureau of Statistics of South Sudan, 2022",
       "Somalia": "OCHA Somalia", "Djibouti": "DISED, 2023", "Eritrea": "OCHA"}
SOURCES |= {c: f"Boundaries of {c}: {w}, published by UN OCHA (CC BY-IGO), simplified. For planning, not for legal limits." for c, w in WHO.items()}
# (district, sector, sectors) as people of the country call them
KIND = {"Rwanda": ("District", "Sector", "Sectors"), "Malawi": ("District", "Area", "Areas"), "Kenya": ("County", "Sub-county", "Sub-counties"),
        "Uganda": ("District", "County", "Counties"), "Tanzania": ("Region", "District", "Districts"), "Burundi": ("Commune", "Zone", "Zones"),
        "Ethiopia": ("Zone", "Woreda", "Woredas"), "South Sudan": ("State", "County", "Counties"), "Somalia": ("Region", "District", "Districts"),
        "Djibouti": ("Region", "Sub-prefecture", "Sub-prefectures"), "Eritrea": ("Region", "Sub-region", "Sub-regions")}
NEAR_M = 150.0            # closer than this to a border, a phone position or a simplified line can be on the wrong side


def unpack(path: pathlib.Path):
    return json.loads(gzip.decompress(path.read_bytes()))


@lru_cache(maxsize=1)
def index() -> dict[str, dict]:
    """{code: {code, sector, district, province, country, box, at}} of every country, without the shapes."""
    return {r["code"]: r for r in unpack(FOLDER / "index.json.gz")}


# seasons in one line for the farm book (usual months, from the national services and FAO crop calendars; they shift inside a country)
SEASONS = {
    "Rwanda": "Rwanda: Season A Sep–Jan, B Feb–Jun, C Jul–Aug (valleys). Name seasons as you like.",
    "Malawi": "Malawi: main rainy season about Nov–Apr; dimba or irrigated crops about May–Oct. Name seasons as you like.",
    "Burundi": "Burundi: Season A Sep–Jan, B Feb–Jun, C Jul–Sep (valleys). Name seasons as you like."}
OTHER_SEASONS = "Look at the rain of your place on the page “Insight maps” to choose the months. Name seasons as you like."


def hours(country: str | None) -> int:
    """Hours before UTC; no country here has summer time."""
    return 2 if country in (None, "Rwanda", "Malawi", "Burundi", "South Sudan") else 3


@lru_cache(maxsize=16)
def codes(country: str) -> tuple[str, ...]:
    return tuple(c for c, r in index().items() if r["country"] == country)


@lru_cache(maxsize=16)
def box(country: str) -> tuple[float, float, float, float]:
    b = [index()[c]["box"] for c in codes(country)]
    return min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b)


class ByCountry(Mapping):
    """{area code: something}. The part of a country is read from its file the first time one of its codes is asked for."""

    def __init__(self, read):
        self.part = lru_cache(maxsize=16)(read)                  # read(country) -> {code: something}

    def __getitem__(self, code):
        return self.part(CODES[str(code)[:3]])[code]             # an unknown code is a KeyError, as in a dictionary

    def __iter__(self):
        return iter(index())

    def __len__(self):
        return len(index())


@lru_cache(maxsize=1)
def _first_two() -> list[dict]:
    return unpack(FILE)["areas"]


def _read(country: str) -> dict[str, dict]:
    rows = unpack(FOLDER / f"areas_{SHORT[country]}.json.gz") if country in SHORT else [r for r in _first_two() if r["country"] == country]
    return {r["code"]: {**r, "box": index()[r["code"]]["box"]} for r in rows}


_shapes = ByCountry(_read)


def _all() -> ByCountry:
    """{code: {code, sector, district, province, country, polys, box}}"""
    return _shapes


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
    """{code, sector, district, province, country, border_m} of a position; None outside the countries of the app."""
    try:
        x, y = float(lon), float(lat)
    except (TypeError, ValueError):
        return None
    for code, r in index().items():
        a, b, c, d = r["box"]
        if not (a <= x <= c and b <= y <= d):
            continue
        s = _all()[code]
        if any(_inside(x, y, p[0]) and not any(_inside(x, y, h) for h in p[1:]) for p in s["polys"]):
            return {**info(s["code"]), "border_m": round(_border_m(x, y, s["polys"]))}
    return None


def info(code: str | None) -> dict | None:
    s = index().get(code or "")
    return {k: s[k] for k in ("code", "sector", "district", "province", "country")} if s else None


@lru_cache(maxsize=1)
def districts() -> dict[str, dict[str, str]]:
    """{district: {sector: code}}: country after country (Rwanda, Malawi, then the others), each in alphabetical order."""
    out, order = {}, list(CODES.values())
    for s in sorted(index().values(), key=lambda s: (order.index(s["country"]), s["district"], s["sector"])):
        out.setdefault(s["district"], {})[s["sector"]] = s["code"]
    return out


def country(district: str | None) -> str | None:
    codes = districts().get(district or "")
    return index()[next(iter(codes.values()))]["country"] if codes else None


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
    return [{"type": "Feature", "properties": info(c), "geometry": shape(c)} for c, s in index().items()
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
