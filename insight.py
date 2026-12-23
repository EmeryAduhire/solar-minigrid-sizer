"""What is happening, where, why it matters and what to look at next, for every sector or area. No UI, no internet.

The numbers are measured (countries/watch_*.json.gz, made by build_watch.py: satellites and rain record, each with its dates). The words come from
fixed rules in READINGS, always the same for the same numbers. They say what is LIKELY and what to check in the field, not what is certain.
impact() compares the areas of a project with similar areas, before and after its start: a first signal, not a proof.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np

import areas
import risk_maps as rm

SOURCE = ("Greenness: MODIS MOD13Q1 and MYD13Q1 v6.1 (NASA), via Microsoft Planetary Computer. Rain: CHIRPS v3.0, Climate Hazards Center, UC Santa Barbara. "
          "Water on land: Global Surface Water 1984–2020, European Commission Joint Research Centre / Copernicus (Pekel and others, 2016).")
LIMITS = ("Averages of a whole sector or area: one field can be very different. The satellite sees all green plants (crops, grass, forest), not one crop. "
          "It cannot see the cause: go and look before you decide. Short floods and floods under trees or cloud are not in the water map.")
GREEN = ["Much less green", "Less green", "Near normal", "Greener", "Much greener"]
RAIN = ["Much less rain", "Less rain", "Near normal", "More rain", "Much more rain"]
WET = ["Very dry plants", "Dry plants", "Medium", "Moist plants", "Very moist plants"]
FLOOD = ["Almost none", "A little", "Some", "Much", "Very much"]
GREEN_LIMITS, RAIN_LIMITS = (-20, -10, 10, 20), (60, 80, 120, 150)          # % against normal; % of normal
WET_LIMITS, FLOOD_LIMITS = (.15, .3, .45, .6), (.3, 1, 3, 8)                 # index; % of the land
BARE = .2                                                                    # usual greenness below this: hardly any plants
DRY_TIME = 30                                                                # mm in three months: a dry season, no comparison
LEVELS = ["Nothing unusual", "Keep an eye on it", "Go and check", "Check first"]

# key: (short name, what, why it matters, what to do next)
READINGS = {
    "drought": ("Drought stress likely", "Plants are less green than normal, and the last three months had less rain than normal.",
                "The crops are probably short of water. The harvest can be lower, first on sandy soil and on slopes.",
                ["Visit some fields this week: are leaves rolled, and is the soil dry 10 cm down?", "Give water first to crops that are flowering.",
                 "Tell farmers, the cooperative and the buyers early which fields will give less."]),
    "weak_wet": ("Weak plants in wet weather", "Plants are less green than normal although there was more rain than normal.",
                 "Water standing in fields, nitrogen washed out of the soil, disease or late planting can cause this.",
                 ["Look for standing water and open the drains.", "Look for yellow lower leaves and spots of disease; use the plant photo check.",
                  "Ask when the fields were planted: late planting also looks less green."]),
    "weak": ("Plants weaker than normal", "Plants are less green than normal, but the rain was near normal.",
             "Rain is probably not the reason. Pests, disease, late planting, an early harvest or cleared land can be.",
             ["Visit fields and look for pests and disease; use the plant photo check.", "Ask if farmers planted late, harvested early or left land unplanted.",
              "Compare with the neighbouring areas on the map."]),
    "early": ("Rain shortage, plants still green", "The last three months had less rain than normal, but plants are not less green.",
              "The soil is probably getting drier. If it stays dry, the crops will suffer next: there is still time to act.",
              ["Look at the rain forecast on this page before you plant or spread fertiliser.", "Mulch, weed, and fill tanks and ponds now.",
               "For new planting choose early or drought-tolerant varieties."]),
    "unseen": ("Rain shortage, plants not seen", "The last three months had less rain than normal. There is no clear satellite picture of the plants.",
               "The soil is probably getting drier, and the app cannot see if the plants already suffer.",
               ["Visit some fields this week: are leaves rolled, and is the soil dry 10 cm down?", "Mulch, weed, and fill tanks and ponds now."]),
    "dryland": ("Rain shortage on dry land", "The last three months had less rain than normal. Few plants grow here, so greenness from space says little.",
                "Water points, grazing land and small irrigated plots suffer first.",
                ["Ask how the wells, ponds and water points are now.", "Ask herders where the grass is finished and where the animals are moving.",
                 "Water gardens early in the morning or in the evening, and cover the soil with mulch."]),
    "wet": ("Very wet", "The last three months had much more rain than normal.",
            "Full rivers and wet soil make floods, erosion and fungal disease more likely.",
            ["Clean the drains and keep seed, fertiliser and pumps on high ground.", "Look for gullies on slopes and close small ones early.",
             "Check beans, potatoes and tomatoes for fungal disease."]),
    "fine": ("Nothing unusual", "Plants are as green as normal or greener, and the rain was not short.",
             "No sign of stress from space. A single field can still have a problem.",
             ["Keep the normal field visits.", "Write down today's numbers: they are a good starting point to measure a project later."]),
    "unknown": ("Not enough data", "Cloud, water or a very small area: there is no clear satellite picture.",
                "The app cannot say how the plants are here.", ["Ask people on the ground, or draw your field and use the 10 m satellite picture."])}


CODE = {v: k.lower() for k, v in areas.CODES.items()}                          # Kenya -> ken: names of the files


@lru_cache(maxsize=16)
def watch(country: str) -> dict:
    return areas.unpack(areas.FOLDER / f"watch_{CODE[country]}.json.gz")


def _row(code: str) -> dict | None:
    return watch(areas.info(code)["country"])["areas"].get(code)


def _class(v: float, limits: tuple) -> int:
    return sum(v >= x for x in limits)


# ---------------- the measured numbers ----------------
def plants(code: str) -> dict | None:
    """Greenness of the newest weeks against the average of the same weeks in the five years before."""
    n = _row(code)["n"]
    before = [x for x in n[:-1] if x is not None]
    if n[-1] is None or len(before) < 3:
        return None
    normal = sum(before) / len(before)
    pct = 100 * (n[-1] - normal) / normal
    cls = _class(pct, GREEN_LIMITS) if abs(n[-1] - normal) >= .02 else 2      # smaller differences are noise
    return {"now": n[-1], "normal": round(normal, 3), "pct": round(pct), "class": cls}


def rain(code: str) -> dict:
    """Rain of the three newest months against the same months of 2016-2025. class None = the dry season of this place."""
    r = _row(code)
    dry = r["u"] < DRY_TIME
    pct = None if dry else round(100 * r["r"] / r["u"])
    return {"mm": r["r"], "normal": r["u"], "pct": pct, "class": None if dry else _class(pct, RAIN_LIMITS)}


def wet(code: str) -> dict | None:
    """Water in the plants (index from two infrared bands)."""
    w = _row(code)["w"]
    return None if w is None else {"value": w, "class": _class(w, WET_LIMITS)}


def flood(code: str) -> dict | None:
    """Share of the land that the satellites saw under water at times, 1984-2020."""
    f = _row(code)["f"]
    return None if f is None else {"pct": f, "class": _class(f, FLOOD_LIMITS)}


# ---------------- what it means ----------------
def reading(code: str) -> tuple[str, int | None]:
    """(key in READINGS, level 0-3; None = not enough data)."""
    p, r = plants(code), rain(code)["class"]
    g = p["class"] if p else None
    if p and p["normal"] < BARE and r is not None and r <= 1:
        return "dryland", 2 if r == 0 or g <= 1 else 1
    if g is not None and g <= 1:
        if r is not None and r <= 1:
            return "drought", 3 if g == 0 or r == 0 else 2
        return ("weak_wet" if r is not None and r >= 3 else "weak"), 2 if g == 0 else 1
    if r is not None and r <= 1:
        return "early" if p else "unseen", 2 if r == 0 else 1
    if r == 4:
        f = flood(code)
        return "wet", 2 if (f and f["class"] >= 2) or rm.risks(code)["erosion"][1] >= 3 else 1
    return ("unknown", None) if p is None else ("fine", 0)


def extra(code: str) -> str:
    """One more reason that comes from this place: flood-prone or steep land in a wet time, a dry climate in a dry time."""
    key, _ = reading(code)
    f, k = flood(code), rm.risks(code)
    if key in ("wet", "weak_wet"):
        if f and f["class"] >= 2:
            return f"{f['pct']:.0f} % of this land was under water at times between 1984 and 2020."
        if k["erosion"][1] >= 3:
            return "Much of this land is steep, so heavy rain can carry the soil away."
    if key in ("drought", "early", "unseen", "dryland") and k["drought"][1] >= 2:
        return f"This place is often dry: only {k['drought'][0]:,} mm of rain in its driest year."
    return ""


def score(code: str) -> tuple:
    """Order of the list: level first, then how far the numbers are from normal."""
    p, r = plants(code), rain(code)
    return reading(code)[1] or 0, max(-(p["pct"] if p else 0), 0) + max(100 - (r["pct"] if r["pct"] is not None else 100), 0)


@lru_cache(maxsize=16)
def ranked(country: str) -> tuple[str, ...]:
    """Every area of a country, the one to check first at the top."""
    return tuple(sorted(rm.codes(country), key=score, reverse=True))


def groups(country: str) -> list[dict]:
    """[{key, level, codes}]: the same kind of news together, the most serious first. Without 'fine' and 'unknown'."""
    out: dict[str, dict] = {}
    for c in ranked(country):
        key, lv = reading(c)
        if lv:
            g = out.setdefault(key, {"key": key, "level": lv, "codes": []})
            g["codes"].append(c)
    return sorted(out.values(), key=lambda g: (-g["level"], -len(g["codes"])))


def text(code: str) -> str:
    """Short facts for the AI helper."""
    p, r, key = plants(code), rain(code), reading(code)[0]
    w = watch(areas.info(code)["country"])
    return (f"Satellite {w['from']} to {w['to']}: " + (f"plants {p['pct']:+d} % against normal greenness (NDVI {p['now']:.2f}). " if p else "no clear picture. ")
            + f"Rain {w['months'][0]} to {w['months'][-1]}: {r['mm']} mm, normal {r['normal']} mm. Reading by fixed rules: {READINGS[key][0]}.")


# ---------------- impact of a project ----------------
def similar(codes: list[str], country: str, n: int = 12) -> list[str]:
    """The areas most like the project areas before it began: rain, temperature, height, slope and usual greenness."""
    def facts(c):
        r, p = rm.record(c), plants(c)
        return [sum(r["rain"]) / 300, sum(r["temp"]) / 12 / 2, r["height"][0] / 400, r["slope"] / 8, (p["normal"] if p else 9) / .1]
    middle = np.mean([facts(c) for c in codes], axis=0)
    rest = [c for c in rm.codes(country) if c not in codes and plants(c)]
    return sorted(rest, key=lambda c: float(np.sum((np.array(facts(c)) - middle) ** 2)))[:n]


def series(codes: list[str], country: str) -> dict[int, float | None]:
    """{year: average greenness of these areas in the same weeks}. Only areas seen in every year, so the years can be compared."""
    w = watch(country)
    rows = [w["areas"][c]["n"] for c in codes if None not in w["areas"][c]["n"]]
    return {y: round(sum(r[i] for r in rows) / len(rows), 3) if rows else None for i, y in enumerate(w["years"])}


def impact(codes: list[str], others: list[str], country: str, start: int) -> dict | None:
    """Change of the project areas after the start year, minus the change of the similar areas in the same time.
    'low' and 'high': the usual size of such differences, found by treating each similar area as if it were the project."""
    w = watch(country)
    years = w["years"]
    before, after = [i for i, y in enumerate(years) if y < start], [i for i, y in enumerate(years) if y >= start]

    def change(c):
        n = w["areas"][c]["n"]
        return None if None in n else sum(n[i] for i in after) / len(after) - sum(n[i] for i in before) / len(before)
    if len(before) < 2 or not after:
        return None
    a, b = ([x for c in cs if (x := change(c)) is not None] for cs in (codes, others))
    if not a or len(b) < 6:
        return None
    usual = [x - (sum(b) - x) / (len(b) - 1) for x in b]
    diff = sum(a) / len(a) - sum(b) / len(b)
    spread = 2 * float(np.std(usual, ddof=1)) / len(a) ** .5
    return {"project": round(sum(a) / len(a), 3), "similar": round(sum(b) / len(b), 3), "difference": round(diff, 3), "usual": round(spread, 3),
            "clear": abs(diff) > spread, "areas": len(a), "compared": len(b), "years_before": [years[i] for i in before], "years_after": [years[i] for i in after]}
