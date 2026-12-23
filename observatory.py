"""The countries of the app side by side: climate, risk, the season now, crops, and places that are alike across borders. No screen code, no internet.

Everything comes from the files the other pages already use (risk_maps.py, insight.py). Values of a country are averages over its LAND: a large
area counts more than a small one. They say nothing about how many people live there.
"""
from __future__ import annotations

import math
from functools import lru_cache

import areas
import insight as ins
import risk_maps as rm

COUNTRIES = tuple(areas.CODES.values())
ACID = 5.5
YEARS = tuple(range(2016, 2026))
R_KM = 6371.0072                                            # radius of a ball with the surface of the earth

# key: name, unit, what it is, which end is worse ("high", "low" or None), numbers after the point
METRICS = {
    "check": ("Land that needs a visit now", "%", "Share of the land with the level “Go and check” or “Check first”: plants and rain of the last weeks against their own normal.", "high", 0),
    "dry_now": ("Land with little rain now", "%", f"Share of the land with less than {ins.RAIN_LIMITS[1]} % of its normal rain in the last three months. Land in its dry season is not counted.", "high", 0),
    "brown": ("Land less green than normal", "%", "Share of the seen land where plants are more than 10 % less green than in the same weeks of five years before.", "high", 0),
    "rain": ("Rain in one year", "mm", "Average of 2016–2025.", None, 0),
    "driest": ("Rain in the driest year", "mm", "The driest year of 2016–2025 for the whole country.", "low", 0),
    "swing": ("How much rain changes from year to year", "%", "Usual distance of one year from the average (standard deviation ÷ average), 2016–2025.", "high", 0),
    "drought": ("Land with high drought risk", "%", "Land where the driest year of 2016–2025 brought less than 700 mm.", "high", 0),
    "flood": ("Land under water at times", "%", "Average share of the land that satellites saw under water at times, 1984–2020. Lakes and rivers are not counted.", "high", 1),
    "erosion": ("Land with high erosion risk", "%", "Land where a row crop without protection loses much soil.", "high", 0),
    "acid": ("Land with acid soil", "%", f"Soil more acid than pH {ACID}: many crops need lime there.", "high", 0),
    "temp": ("Average temperature", "°C", "Average of 2016–2025, corrected for height.", None, 1),
    "heat": ("Land with high heat risk", "%", "Land where the average afternoon of the hottest month is 31 °C or more.", "high", 0),
    "height": ("Average height", "m", "Above the sea.", None, 0),
    "km2": ("Land in the app", "km²", "Size of all areas in the app. Large lakes are left out where the source leaves them out.", None, 0)}
NOW = ("check", "dry_now", "brown")
LIMITS = ("Averages are over land, not over people: much of the land in dry countries has few farmers.",
          "The season is not the same everywhere. That is why the last weeks are always compared with the normal of the same place.",
          "The size of the areas is different: a mean of a large area hides its small wet or dry spots.",
          "Crop suitability looks at temperature, rain and soil pH only: not at markets, pests, water for irrigation or whether the land is a park or a town.")


# ---------------- size ----------------
def ring_km2(ring) -> float:
    """Surface of a ring of (lon, lat) on the ball of the earth."""
    p = [(math.radians(x), math.sin(math.radians(y))) for x, y in ring]
    return abs(sum((b[0] - a[0]) * (2 + a[1] + b[1]) for a, b in zip(p, p[1:] + p[:1]))) * R_KM ** 2 / 2


@lru_cache(maxsize=16)
def sizes(country: str) -> dict[str, float]:
    """{area code: km²}, from the light shapes (they are already in memory for the maps)."""
    out, shapes = {}, rm.light_shapes()
    for c in rm.codes(country):
        g = shapes[c]
        out[c] = sum(ring_km2(p[0]) - sum(map(ring_km2, p[1:])) for p in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]))
    return out


def _mean(pairs) -> float | None:
    """Average of (value, weight); values that are None are left out."""
    pairs = [(v, w) for v, w in pairs if v is not None]
    total = sum(w for _, w in pairs)
    return sum(v * w for v, w in pairs) / total if total else None


# ---------------- one country ----------------
@lru_cache(maxsize=16)
def country(name: str) -> dict:
    """Every number of METRICS, the rain of each year, and how complete the data is."""
    km, rec = sizes(name), {c: rm.record(c) for c in rm.codes(name)}
    land = sum(km.values())
    risk = {c: rm.risks(c) for c in km}
    share = lambda test: None if (m := _mean((None if (t := test(c)) is None else float(t), w) for c, w in km.items())) is None else 100 * m                        # noqa: E731
    yearly = [_mean((rec[c]["years"][i], w) for c, w in km.items()) for i in range(len(YEARS))]
    normal = sum(yearly) / len(yearly)
    plants, rain, read = ({c: f(c) for c in km} for f in (ins.plants, ins.rain, ins.reading))
    wet_time = sum(w for c, w in km.items() if rain[c]["class"] is not None)
    out = {"check": share(lambda c: None if read[c][1] is None else read[c][1] >= 2), "dry_now": share(lambda c: None if rain[c]["class"] is None else rain[c]["class"] <= 1) if wet_time else None,
           "brown": share(lambda c: None if plants[c] is None else plants[c]["class"] <= 1), "rain": normal, "driest": min(yearly), "swing": 100 * math.sqrt(sum((y - normal) ** 2 for y in yearly) / (len(yearly) - 1)) / normal,
           **{k: share(lambda c, k=k: risk[c][k][1] >= 2) for k in ("drought", "erosion", "heat")}, "flood": _mean(((ins.flood(c) or {}).get("pct"), w) for c, w in km.items()),
           "acid": share(lambda c: None if not rec[c]["soil"] else rec[c]["soil"]["ph"] < ACID), "temp": _mean((sum(rec[c]["temp"]) / 12, w) for c, w in km.items()), "height": _mean((rec[c]["height"][0], w) for c, w in km.items()), "km2": land}
    w = ins.watch(name)
    return {"values": out, "years": dict(zip(YEARS, yearly)), "driest_year": YEARS[yearly.index(min(yearly))], "season": 100 * wet_time / land, "from": w["from"], "to": w["to"], "months": (w["months"][0], w["months"][-1]), "areas": len(km),
            "have": {"climate": share(lambda c: bool(rec[c]["rain"])), "soil": share(lambda c: bool(rec[c]["soil"])), "plants": share(lambda c: plants[c] is not None), "rain now": share(lambda c: rain[c]["normal"] is not None)}}


def ranking(key: str, names) -> list[tuple[str, float | None]]:
    """[(country, value)], the largest first (the smallest first where a small number is worse). No value = last."""
    got = [(n, country(n)["values"][key]) for n in names]
    up = METRICS[key][3] == "low"
    return sorted(got, key=lambda x: (x[1] is None, (x[1] or 0) * (1 if up else -1)))


def number(key: str, v: float | None) -> str:
    unit, places = METRICS[key][1], METRICS[key][4]
    return "–" if v is None else f"{v:,.{places}f} {unit}"


def findings(names) -> list[tuple[str, str, str, str]]:
    """(state, what and where, why it matters, what next); state = good, look, bad"""
    out = []
    get = {n: country(n)["values"] for n in names}
    top = ranking("check", names)
    worst = [x for x in top if (x[1] or 0) >= 30] or [x for x in top[:1] if (x[1] or 0) >= 10]
    if worst:
        n = worst[0][0]
        out.append(("bad" if worst[0][1] >= 30 else "look", "Much of the land needs a visit now: " + " · ".join(f"{k} ({v:.0f} %)" for k, v in worst[:4]), "Plants or rain are clearly below their own normal there. Early help costs less than help after the harvest is lost.",
                    f"Open Insight maps, choose {n}, and read which districts come first."))
    dry = [(n, v) for n, v in ranking("dry_now", names) if v and v >= 30 and n not in dict(worst) and country(n)["season"] >= 20]
    if dry:
        out.append(("look", "Little rain in the last three months on much of the land: " + " · ".join(f"{n} ({v:.0f} %)" for n, v in dry[:4]), "Seed may dry out and pasture gets short. Prices can rise, also in the neighbour countries.", "Compare market prices, and check the forecast before planting."))
    swing = [x for x in ranking("swing", names) if x[1]]
    if len(swing) > 1:
        n, v = swing[0]
        y = country(n)
        out.append(("look", f"{n} has the least steady rain: one year is often {v:.0f} % away from the average", f"Its driest year was {y['driest_year']} with {y['values']['driest']:,.0f} mm instead of {y['values']['rain']:,.0f} mm.", "Plan with the driest year, not with the average: water storage, drought-hardy seed, insurance."))
    ero = [x for x in ranking("erosion", names) if x[1]]
    if len(ero) > 1:
        out.append(("look", f"{ero[0][0]} has the largest share of land with high erosion risk: {ero[0][1]:.0f} %", "Rain on steep land without cover carries the good soil away for ever.", "Look at terraces, grass strips and trees in the programmes of this country, and learn from places that are alike."))
    fine = [n for n in names if get[n]["check"] is not None and get[n]["check"] < 5 and (get[n]["dry_now"] or 0) < 30]         # a country with little rain is not "near normal"
    if fine:
        out.append(("good", "Almost no land needs a visit now: " + ", ".join(fine[:6]), "Plants and rain are near their normal.", "Use the quiet time: write down today's numbers as a starting point for new projects."))
    return sorted(out, key=lambda c: ("bad", "look", "good").index(c[0]))


# ---------------- one crop ----------------
@lru_cache(maxsize=64)
def crop(name: str) -> list[dict]:
    """For every country: share of the land where the crop fits, the best planting months, and what limits it elsewhere."""
    out = []
    for n in COUNTRIES:
        km, fit = sizes(n), rm.crop_fit(name, n)
        land = sum(km.values())
        good = {c: w for c, w in km.items() if fit[c]["fit"] >= 3}
        months: dict[int, float] = {}
        why: dict[str, float] = {}
        for c, w in km.items():
            if c in good and fit[c]["start"] is not None:
                months[fit[c]["start"]] = months.get(fit[c]["start"], 0) + w
            elif c not in good and fit[c]["why"]:
                why[fit[c]["why"]] = why.get(fit[c]["why"], 0) + w
        best = [m for m, _ in sorted(months.items(), key=lambda x: -x[1])[:2]]
        out.append({"country": n, "good": 100 * sum(good.values()) / land, "km2": sum(good.values()), "very": 100 * sum(w for c, w in good.items() if fit[c]["fit"] == 4) / land, "fair": 100 * sum(w for c, w in km.items() if fit[c]["fit"] == 2) / land,
                    "months": sorted(best), "why": max(why, key=why.get) if why else ""})
    return sorted(out, key=lambda r: -r["good"])


# ---------------- places that are alike ----------------
SCALE = {"rain": 300.0, "temp": 2.0, "height": 400.0, "slope": 8.0, "ph": .7}                                                                   # one step = clearly different for a farmer
ALIKE = (.6, 1.2)                                           # average distance in steps: very alike, alike, else "only partly"


def _facts(c: str) -> dict:
    r = rm.record(c)
    return {"rain": sum(r["rain"]), "temp": sum(r["temp"]) / 12, "height": r["height"][0], "slope": r["slope"], "ph": (r["soil"] or {}).get("ph")}


def _season(a: dict, b: dict) -> float:
    """How different the rain is over the year, 0 = the same: half the sum of the differences of the monthly shares."""
    x, y = ([v / max(sum(r["rain"]), 1) for v in r["rain"]] for r in (a, b))
    return sum(abs(p - q) for p, q in zip(x, y)) / 2


def twins(code: str, names, n: int = 10, one_each: bool = True) -> list[dict]:
    """Areas of these countries that are most like this one in climate, height, slope, soil and season of the rain, the most alike first."""
    me, mine = _facts(code), rm.record(code)
    out = []
    for name in names:
        rows = []
        for c in rm.codes(name):
            if c == code:
                continue
            f = _facts(c)
            steps = [(f[k] - me[k]) / s for k, s in SCALE.items() if f[k] is not None and me[k] is not None] + [_season(mine, rm.record(c)) / .25]
            rows.append({"code": c, "country": name, "distance": math.sqrt(sum(s * s for s in steps) / len(steps)), **f})
        rows.sort(key=lambda r: r["distance"])
        seen: set[str] = set()
        for r in rows:                                      # neighbours of one district tell the same story: one is enough
            d = areas.info(r["code"])["district"]
            if not one_each or d not in seen:
                seen.add(d)
                out.append(r)
            if len(seen) >= n:
                break
    return sorted(out, key=lambda r: r["distance"])[:n]


def alike(distance: float) -> int:
    """0 = very alike, 1 = alike, 2 = only partly."""
    return sum(distance > x for x in ALIKE)


def shared_crops(a: str, b: str) -> list[str]:
    """Crops that fit well in both places, the best first."""
    score = [{k: rm.crop_fit(k, areas.info(c)["country"])[c]["score"] for k in rm.CROPS} for c in (a, b)]
    both = {k: min(score[0][k], score[1][k]) for k in rm.CROPS}
    return [k for k in sorted(both, key=lambda k: -both[k]) if both[k] >= rm.FIT_LIMITS[2]]
