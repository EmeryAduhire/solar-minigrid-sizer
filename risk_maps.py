"""Climate risk and crop suitability for every sector or area of every country in the app. No UI, no internet.

Data: risk_areas.json.gz (Rwanda, Malawi) and countries/risk_*.json.gz, made by build_risk_data.py and build_risk_areas.py (sources are written there and in SOURCE).
Risk: one measured or estimated number for each area, cut into classes; the limits are in RISKS and are shown on the page.
Crops: the method of FAO Ecocrop: temperature, rain and soil pH each get 0 (outside the limits of the crop) to 1 (best range),
and the LOWEST of the three counts. For a crop of a few months every planting month is tried and the best one is kept.
"""
from __future__ import annotations

import math
import pathlib
from functools import lru_cache

import numpy as np

import areas
import hazards

FILE = pathlib.Path(__file__).with_name("risk_areas.json.gz")
MON = hazards.MON
LEVELS = ["Low", "Medium", "High", "Very high", "Extreme"]              # "Extreme" is used only for erosion on steep land
SOURCE = ("Rain: CHIRPS v3.0, Climate Hazards Center, UC Santa Barbara, 2016–2025, squares of about 5 km. Temperature: NASA POWER daily data 2016–2025, "
          "squares of about 55 km, corrected for height (estimate). Height and slope: Terrain Tiles on AWS (SRTM and other public data), about 76 m. "
          "Soil: SoilGrids 2.0, ISRIC (CC BY 4.0), 5–15 cm (estimate from a model). Crop limits: FAO Ecocrop.")

# label, what the number is, unit, limits between the classes, True = a lower number is worse
RISKS = {
    "drought": ("Drought", "Rain in the driest year of 2016–2025", "mm", (900, 700, 500), True),
    "rain": ("Heavy rain", "Average rain of the wettest month", "mm", (150, 200, 300), False),
    "erosion": ("Soil erosion", "Erosion score for a row crop without protection (1 = loam, 5 % slope, 1,000 mm of rain)", "", (.35, 1, 2.5, 10), False),
    "heat": ("Heat", "Average afternoon high of the hottest month", "°C", (29, 31, 33), False)}

# temperature (min, best from, best to, max), rain in the growing time (same), soil pH (same), months in the field.
# Limits: FAO Ecocrop. Months: typical, inside the range of Ecocrop; trees and other long crops use the whole year.
CROPS = {
    "Maize": ((10, 18, 33, 47), (400, 600, 1200, 1800), (4.5, 5, 7, 8.5), 4),
    "Beans": ((7, 16, 25, 32), (300, 500, 2000, 4300), (4, 5.5, 7.5, 9), 3),
    "Irish potatoes": ((7, 15, 25, 30), (250, 500, 800, 2000), (4.2, 5, 6.2, 8.5), 4),
    "Sweet potatoes": ((10, 18, 28, 38), (350, 750, 2000, 5000), (4, 5, 7, 8.7), 5),
    "Cassava": ((10, 20, 29, 35), (500, 1000, 1500, 5000), (4, 5.5, 8, 9), 12),
    "Rice (irrigated)": ((10, 20, 30, 36), None, (4.5, 5.5, 7, 9), 5),
    "Sorghum": ((8, 22, 35, 40), (300, 400, 600, 700), (5, 5.5, 7.5, 8), 4),
    "Finger millet": ((8, 18, 30, 35), (300, 500, 1100, 4300), (5.5, 6, 7, 8.2), 4),
    "Wheat": ((5, 15, 23, 27), (300, 750, 900, 1600), (5.5, 6, 7, 8.5), 4),
    "Soya beans": ((10, 20, 33, 38), (450, 600, 1500, 1800), (4.5, 5.5, 6.5, 8.4), 4),
    "Groundnuts": ((10, 22, 32, 45), (400, 600, 1500, 4000), (4.5, 5.5, 6.5, 8.5), 4),
    "Pigeon peas": ((10, 18, 38, 45), (400, 600, 1500, 4000), (4.5, 5, 7, 8.4), 7),
    "Sunflower": ((5, 17, 34, 45), (300, 600, 1000, 1600), (5.5, 6, 7.5, 8), 4),
    "Tomato": ((7, 20, 27, 35), (400, 600, 1300, 1800), (5, 5.5, 6.8, 7.5), 4),
    "Cabbage": ((7, 15, 24, 32), (300, 500, 1000, 2500), (5, 6, 7.5, 8.3), 3),
    "Onion": ((4, 12, 25, 30), (300, 350, 600, 2800), (4.3, 6, 7, 8.3), 4),
    "Tobacco": ((7, 15, 30, 35), (350, 500, 750, 3000), (4.5, 5, 6.5, 7.5), 4),
    "Cotton": ((15, 22, 36, 42), (450, 750, 1200, 1500), (5, 6, 7.5, 9.5), 6),
    "Coffee": ((10, 14, 28, 34), (750, 1400, 2300, 4200), (4.3, 5.5, 7, 8.4), 12),
    "Tea": ((8, 20, 30, 35), (1000, 1400, 2000, 5000), (4, 4.5, 5.5, 6), 12),
    "Macadamia": ((8, 10, 26, 35), (700, 1000, 3000, 3500), (4.5, 5, 6, 7), 12),
    "Avocado": ((10, 14, 40, 45), (300, 500, 2000, 2500), (4.5, 5, 5.8, 7), 12),
    "Mango": ((8, 24, 30, 48), (300, 600, 1500, 2600), (4.3, 5.5, 7.5, 8.5), 12)}
ECOCROP_CODE = {"Maize": 2175, "Beans": 1668, "Irish potatoes": 1971, "Sweet potatoes": 1265, "Cassava": 1420, "Rice (irrigated)": 1574,
                "Sorghum": 48747, "Finger millet": 5657, "Wheat": 2114, "Soya beans": 1150, "Groundnuts": 2199, "Pigeon peas": 576,
                "Sunflower": 1191, "Tomato": 1379, "Cabbage": 554, "Onion": 364, "Tobacco": 1534, "Cotton": 1160, "Coffee": 749, "Tea": 599,
                "Macadamia": 1382, "Avocado": 1659, "Mango": 1416}
FIT = ["Not suitable", "Poor", "Fair", "Good", "Very good"]         # score below .2, .4, .6, .8, from .8
FIT_LIMITS = (.2, .4, .6, .8)


def _reader(first: str, other: str):
    """Rwanda and Malawi are together in one file; every other country has its own."""
    both = lru_cache(maxsize=1)(lambda: areas.unpack(FILE.with_name(first)))
    return areas.ByCountry(lambda c: areas.unpack(areas.FOLDER / f"{other}_{areas.SHORT[c]}.json.gz") if c in areas.SHORT else both())


_records, _shapes = _reader("risk_areas.json.gz", "risk"), _reader("risk_shapes.json.gz", "shapes")


def _all() -> areas.ByCountry:
    return _records


def codes(country: str) -> tuple[str, ...]:
    return areas.codes(country)


def light_shapes() -> areas.ByCountry:
    """{code: GeoJSON geometry}, simplified more than areas.py, so that the map opens fast on a phone. Only for drawing."""
    return _shapes


def record(code: str) -> dict | None:
    return _all().get(code or "")


# ---------------- risk ----------------
def soil_factor(soil: dict | None) -> float:
    """K of the soil loss equation from sand, silt, clay and organic carbon (Williams, EPIC model), in t ha h / (ha MJ mm)."""
    if not soil:
        return .030
    sand, silt, clay, c = soil["sand"], soil["silt"], soil["clay"], soil["oc"] / 10
    sn = 1 - sand / 100
    return (.1317 * (.2 + .3 * math.exp(-.0256 * sand * (1 - silt / 100))) * (silt / max(clay + silt, 1)) ** .3
            * (1 - .25 * c / (c + math.exp(3.72 - 2.95 * c))) * (1 - .7 * sn / (sn + math.exp(-5.51 + 22.9 * sn))))


def value(r: dict, risk: str) -> float:
    if risk == "drought":
        return min(r["years"])
    if risk == "rain":
        return round(max(r["rain"]))
    if risk == "heat":
        return max(r["hot"])
    return round(sum(r["rain"]) / 1000 * soil_factor(r["soil"]) / .030 * r["ls"], 2)


def level(risk: str, v: float) -> int:
    """0 (low) to 3 (very high), or 4 (extreme) for erosion."""
    *_, limits, lower_is_worse = RISKS[risk]
    return sum(v < x if lower_is_worse else v >= x for x in limits)


def risks(code: str) -> dict[str, tuple[float, int]]:
    r = _all()[code]
    return {k: (v := value(r, k), level(k, v)) for k in RISKS}


# ---------------- crops ----------------
def _fit(x, lim):
    a, b, c, d = lim
    return np.clip(np.minimum((x - a) / (b - a), (d - x) / (d - c)), 0, 1)


@lru_cache(maxsize=64)
def crop_fit(crop: str, country: str) -> dict[str, dict]:
    """{code: {score 0-1, fit 0-4, start: month 0-11 or None, why: what limits it, or ''}}"""
    temp, rain, ph, n = CROPS[crop]
    cs = codes(country)
    T, R = (np.array([_all()[c][k] for c in cs], dtype=float) for k in ("temp", "rain"))
    acid = np.array([(_all()[c]["soil"] or {}).get("ph", np.nan) for c in cs])
    P = np.where(np.isnan(acid), 1.0, _fit(acid, ph))
    best: dict = {}
    for s in range(12 if n < 12 else 1):
        ms = [(s + k) % 12 for k in range(n)]
        by_month = _fit(T[:, ms], temp)
        t, worst = by_month.min(1), T[:, ms][np.arange(len(cs)), by_month.argmin(1)]
        total = R[:, ms].sum(1)
        w = _fit(total, rain) if rain else np.ones(len(cs))
        for i, c in enumerate(cs):
            score = round(float(min(t[i], w[i], P[i])), 2)         # rounded first: the word always fits the number shown
            rank = (score, float(t[i] + w[i]))
            if c not in best or rank > best[c]["rank"]:
                why = ""
                if score < .8:
                    if P[i] <= min(t[i], w[i]):
                        why = "soil too acid" if acid[i] < ph[1] else "soil too alkaline"
                    elif t[i] <= w[i]:
                        why = "too cool" if worst[i] < temp[1] else "too hot"
                    else:
                        why = "not enough rain" if total[i] < rain[1] else "too much rain"
                best[c] = {"score": score, "fit": sum(score >= x for x in FIT_LIMITS), "start": s if n < 12 else None, "why": why,
                           "rank": rank}
    return {c: {k: v for k, v in b.items() if k != "rank"} for c, b in best.items()}


def fit_by_month(crop: str, code: str, water: bool = False) -> list[dict]:
    """[{score, why, up}] for planting in January ... December in one area; the same rules as crop_fit(). water = the field can be watered.
    up = more rain than in the month before: the rains are starting, not ending."""
    temp, rain, ph, n = CROPS[crop]
    r, out = _all()[code], []
    acid = (r["soil"] or {}).get("ph")
    p = 1.0 if acid is None else float(_fit(acid, ph))
    for s in range(12):
        ms = [(s + k) % 12 for k in range(n)]
        t, worst = min((float(_fit(r["temp"][m], temp)), r["temp"][m]) for m in ms)
        total = sum(r["rain"][m] for m in ms)
        w = float(_fit(total, rain)) if rain and not (water and total < rain[1]) else 1.0
        score, why = round(min(t, w, p), 2), ""
        if score < .8:
            why = (("soil too acid" if acid < ph[1] else "soil too alkaline") if p <= min(t, w) else ("too cool" if worst < temp[1] else "too hot") if t <= w
                   else "not enough rain" if total < rain[1] else "too much rain")
        out.append({"score": score, "why": why, "up": r["rain"][s] > r["rain"][s - 1]})
    return out


def best_crops(code: str) -> list[dict]:
    """All crops for one area, best first."""
    country = areas.info(code)["country"]
    return sorted(({"crop": k, **crop_fit(k, country)[code]} for k in CROPS), key=lambda r: -r["score"])


def advice(code: str) -> list[str]:
    """The first actions for the high risks of an area, from the lists the farm page already uses."""
    key = {"drought": "dry", "rain": "rain", "erosion": "erosion", "heat": "heat"}
    top = sorted(((lv, k) for k, (_, lv) in risks(code).items() if lv >= 2), key=lambda x: -x[0])
    return [hazards.ACTIONS[key[k]][1][0] for _, k in top]


def text(code: str) -> str:
    """Short facts for the AI helper."""
    r, i = record(code), areas.info(code)
    if not r:
        return ""
    return (f"{i['sector']}, {i['district']}: average height {r['height'][0]} m, average slope {r['slope']} %, rain {sum(r['rain']):.0f} mm a year; "
            + "; ".join(f"{RISKS[k][0]} risk {LEVELS[lv].lower()} ({v} {RISKS[k][2]})".replace(" )", ")") for k, (v, lv) in risks(code).items())
            + "; best fitting crops (climate and soil pH, estimate): " + ", ".join(c["crop"] for c in best_crops(code)[:5]))
