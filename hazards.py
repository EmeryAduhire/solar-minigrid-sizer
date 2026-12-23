"""Weather alerts, wind, soil erosion and climate change for a farm, with simple actions.

Data (free, no key, CC BY 4.0): Open-Meteo.com forecast, ERA5 history and CMIP6 climate models.
Wind history and climate models for the listed districts are stored in hazard_cache.json, so the
page is fast and works when the service is busy. Erosion is a relative score built from the USLE
factors (rain, soil, slope, cover, protection): it is NOT a measured soil loss in tonnes.
"""
from __future__ import annotations

import json
import math
import pathlib
from collections import Counter

import requests

MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DIRS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"]
MODELS = ["MRI_AGCM3_2_S", "EC_Earth3P_HR", "MPI_ESM1_2_XR", "CMCC_CM2_VHR4"]
PAST, FUTURE = (1991, 2010), (2031, 2050)
RAIN_DAY, RAIN_EXTREME, GUST, GUST_STRONG, HOT, DRY_RUN = 50, 100, 50, 75, 35, 7     # alert limits

SOILS = {"I don't know": .030, "Sandy": .015, "Loam (mixed)": .030, "Silty (smooth like flour)": .045,
         "Clay": .022}
COVERS = {"Bare or freshly dug": 1.0, "Maize, tobacco, cotton or vegetables in rows": .40,
          "Beans, groundnuts or sweet potatoes": .30, "Maize with beans or another mixed crop": .22,
          "Tea, coffee, banana or fruit trees": .12, "Grass or pasture": .04}
MEASURES = {"Ridges or planting across the slope": .55, "Mulch or crop residue on the soil": .35,
            "Grass strips (vetiver, Napier)": .50, "Terraces or stone lines": .25}

ACTIONS = {
    "rain": ("Heavy rain and flood", [
        "Before: clean the drains, harvest what is ready, move seed, fertiliser and pumps to high ground.",
        "During: stay away from rivers and do not cross moving water. Do not spray or spread fertiliser.",
        "After: open drains so water leaves the field, check for fungal disease, replant gaps with a short-season crop."]),
    "dry": ("Drought and dry spells", [
        "Before: mulch, store water in a tank or pond, choose early or drought-tolerant varieties, sorghum or cassava.",
        "During: water early morning or evening, weed, and give water first to crops that are flowering.",
        "After: cut failed crops for fodder, keep seed safe, replant when the soil is wet again."]),
    "wind": ("Strong wind", [
        "Before: plant a line of trees or tall grass across the wind, stake bananas and tomatoes, tie down panels and roofs.",
        "During: stay away from trees, loose roof sheets and power lines. Do not spray.",
        "After: check panel bolts and cables with the power off, lift and support plants, harvest fallen crops quickly."]),
    "heat": ("Extreme heat", [
        "Before: mulch, plant shade trees, plan planting so that flowering is not in the hottest month.",
        "During: water early morning or evening, give animals shade and clean water, rest people at midday.",
        "After: check for dry or fallen flowers and for pests such as spider mites."]),
    "erosion": ("Soil erosion", [
        "Before the rains: make ridges across the slope, plant vetiver or Napier strips, keep crop residue on the soil.",
        "During the rains: guide water to a grassed drain, close small gullies early with stones or branches.",
        "After: add compost or manure, plant a cover crop, repair ridges and terraces."]),
    "climate": ("Climate change", [
        "Grow more than one crop, and test heat- and drought-tolerant varieties on a small part first.",
        "Plant trees between crops, keep the soil covered and store rain water.",
        "Use the official seasonal forecast to choose planting dates, and ask about crop insurance or a savings group."])}


def _json(url: str, params: dict, timeout: int | tuple) -> dict:
    r = requests.get(url, params=params, timeout=timeout)
    r.raise_for_status()
    return r.json()["daily"]


# ---------------- next 16 days ----------------
def forecast(lat: float, lon: float) -> list[dict]:
    d = _json("https://api.open-meteo.com/v1/forecast", {
        "latitude": round(lat, 2), "longitude": round(lon, 2), "timezone": "auto", "forecast_days": 16,
        "daily": "precipitation_sum,precipitation_probability_max,temperature_2m_max,wind_gusts_10m_max,"
                 "wind_direction_10m_dominant"}, (6, 12))          # a weak connection must not hold the whole page
    out = [{"date": t, "rain": r, "chance": c, "tmax": x, "gust": g, "dir": w} for t, r, c, x, g, w in zip(
        d["time"], d["precipitation_sum"], d["precipitation_probability_max"], d["temperature_2m_max"],
        d["wind_gusts_10m_max"], d["wind_direction_10m_dominant"])]
    return [x for x in out if None not in (x["rain"], x["tmax"], x["gust"])]


def forecast_many(points: list[tuple[float, float]]) -> list[list[dict]]:
    """Rain and highest temperature of the next 7 days for many places in one request."""
    r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=30, params={
        "latitude": ",".join(f"{p[0]:.2f}" for p in points), "longitude": ",".join(f"{p[1]:.2f}" for p in points), "timezone": "Africa/Nairobi", "forecast_days": 7,
        "daily": "precipitation_sum,temperature_2m_max"})
    r.raise_for_status()
    rows = r.json()
    rows = rows if isinstance(rows, list) else [rows]
    if len(rows) != len(points):
        raise ValueError("the forecast has another number of places")
    return [[{"date": t, "rain": a, "tmax": b} for t, a, b in zip(x["daily"]["time"], x["daily"]["precipitation_sum"], x["daily"]["temperature_2m_max"])
             if None not in (a, b)] for x in rows]


def alerts(days: list[dict]) -> list[dict]:
    """[{'kind','level' 1-2,'text','dates'}] from the forecast."""
    out = []

    def add(kind, level, text, sel):
        if sel:
            out.append({"kind": kind, "level": level, "text": text, "dates": [x["date"] for x in sel]})
    top = max((x["rain"] for x in days), default=0)
    add("rain", 2 if top >= RAIN_EXTREME else 1, f"Heavy rain, up to {top:.0f} mm in one day",
        [x for x in days if x["rain"] >= RAIN_DAY])
    top = max((x["gust"] for x in days), default=0)
    add("wind", 2 if top >= GUST_STRONG else 1, f"Strong wind, gusts up to {top:.0f} km/h", [x for x in days if x["gust"] >= GUST])
    top = max((x["tmax"] for x in days), default=0)
    add("heat", 2 if top >= HOT + 5 else 1, f"Very hot, up to {top:.0f} °C", [x for x in days if x["tmax"] >= HOT])
    run, best = [], []
    for x in days:
        run = run + [x] if x["rain"] < 2 else []
        best = run if len(run) > len(best) else best
    if len(best) >= DRY_RUN:
        add("dry", 2 if len(best) >= 14 else 1, f"{len(best)} days in a row with almost no rain", best)
    return out


# ---------------- wind history and climate models ----------------
def compass(deg: float) -> str:
    return DIRS[int((deg % 360) / 45 + .5) % 8]


def fetch_wind(lat: float, lon: float) -> dict:
    """Ten years (2016-2025): usual strongest gust of the day, the 10-year maximum and the main direction, by month."""
    d = _json("https://archive-api.open-meteo.com/v1/archive", {
        "latitude": round(lat, 2), "longitude": round(lon, 2), "timezone": "auto", "start_date": "2016-01-01",
        "end_date": "2025-12-31", "daily": "wind_gusts_10m_max,wind_direction_10m_dominant,precipitation_sum"}, 120)
    g, w = [[] for _ in MON], [[] for _ in MON]
    rain = [x for x in d["precipitation_sum"] if x is not None]
    for t, a, b in zip(d["time"], d["wind_gusts_10m_max"], d["wind_direction_10m_dominant"]):
        i = int(t[5:7]) - 1
        if a is not None:
            g[i].append(a)
        if b is not None:
            w[i].append(compass(b))
    if not all(g) or not all(w) or not rain:
        raise ValueError("wind history is incomplete")
    return {"gust": [round(sum(x) / len(x), 1) for x in g], "max": [round(max(x), 1) for x in g],
            "dir": [Counter(x).most_common(1)[0][0] for x in w], "wettest_day": round(max(rain), 1)}


def fetch_change(lat: float, lon: float) -> list[dict]:
    """Per climate model: warming, hot days, yearly rain and very wet days, 2031-2050 against 1991-2010."""
    per = []
    for a, b in (PAST, FUTURE):
        per.append(_json("https://climate-api.open-meteo.com/v1/climate", {
            "latitude": round(lat, 2), "longitude": round(lon, 2), "start_date": f"{a}-01-01", "end_date": f"{b}-12-31",
            "models": ",".join(MODELS), "daily": "temperature_2m_max,precipitation_sum"}, 120))
    out = []
    for m in MODELS:
        v = []
        for d in per:
            t = [x for x in d.get(f"temperature_2m_max_{m}", []) if x is not None]
            r = [x for x in d.get(f"precipitation_sum_{m}", []) if x is not None]
            if len(t) < 5000 or len(r) < 5000:
                break
            v.append({"t": sum(t) / len(t), "hot": 365.25 * sum(x >= HOT for x in t) / len(t),
                      "rain": 365.25 * sum(r) / len(r), "wet": 365.25 * sum(x >= 30 for x in r) / len(r)})
        if len(v) == 2 and v[0]["rain"] > 0:
            a, b = v
            out.append({"model": m, "warm": round(b["t"] - a["t"], 2), "hot_past": round(a["hot"], 1), "hot_future": round(b["hot"], 1),
                        "rain_pct": round(100 * (b["rain"] / a["rain"] - 1), 1), "wet_past": round(a["wet"], 1),
                        "wet_future": round(b["wet"], 1)})
    if len(out) < 3:
        raise ValueError("too few climate models answered")
    return out


def saved(lat: float, lon: float, max_deg: float = .45) -> dict | None:
    """{'name','wind','change'} of the nearest listed district."""
    try:
        db = json.loads(pathlib.Path(__file__).with_name("hazard_cache.json").read_text(encoding="utf8"))
        name, c = min(db.items(), key=lambda kv: math.hypot(kv[1]["lat"] - lat, kv[1]["lon"] - lon))
    except (OSError, ValueError):
        return None
    return {"name": name, **c} if math.hypot(c["lat"] - lat, c["lon"] - lon) <= max_deg else None


def change_summary(rows: list[dict]) -> dict:
    """Middle value, range and whether the models agree."""
    def s(vals):
        v = sorted(vals)
        n = len(v)
        return {"mid": (v[n // 2] + v[(n - 1) // 2]) / 2, "low": v[0], "high": v[-1]}
    r = [x["rain_pct"] for x in rows]
    word = ("more rain" if all(x >= 5 for x in r) else "less rain" if all(x <= -5 for x in r) else
            "little change" if all(abs(x) < 5 for x in r) else "not clear: the models do not agree")
    return {"warm": s([x["warm"] for x in rows]), "hot_past": s([x["hot_past"] for x in rows]),
            "hot_future": s([x["hot_future"] for x in rows]), "rain": s(r), "rain_word": word, "n": len(rows),
            "wet_past": s([x["wet_past"] for x in rows]), "wet_future": s([x["wet_future"] for x in rows])}


# ---------------- erosion ----------------
def erosion(rain: list[float], slope_pct: float, soil: str, cover: str, measures: list[str], length_m: float = 50) -> dict:
    """Relative score. 1 = row crop on loam, 5 % slope of 50 m, 1000 mm of rain a year, no protection."""
    def ls(s):
        th = math.atan(s / 100)
        m = .5 if s >= 5 else .4 if s >= 3.5 else .3 if s >= 1 else .2
        return (length_m / 22.13) ** m * (65.41 * math.sin(th) ** 2 + 4.56 * math.sin(th) + .065)
    base = sum(rain) / 1000 * SOILS[soil] / .030 * ls(slope_pct) / ls(5) * COVERS[cover] / .40
    now = base * protection(measures)
    return {"score": now, "level": level(now), "unprotected": base,
            "peak": [MON[i] for i in sorted(sorted(range(12), key=lambda i: -rain[i])[:3])]}


def protection(measures: list[str]) -> float:
    """Measures help each other, but together never count for more than 90 %."""
    f = 1.0
    for m in measures:
        f *= MEASURES[m]
    return max(f, .10)


def level(score: float) -> str:
    return "Low" if score < .35 else "Medium" if score < 1 else "High" if score < 2.5 else "Very high"


def order(alert_list: list[dict], ero: dict | None) -> list[str]:
    """Which action lists to show first: forecast alerts, then erosion if high, then the rest."""
    first = [a["kind"] for a in sorted(alert_list, key=lambda a: -a["level"])]
    if ero and ero["level"] in ("High", "Very high"):
        first.append("erosion")
    return list(dict.fromkeys(first + ["rain", "dry", "wind", "heat", "erosion", "climate"]))


def facts(h: dict) -> str:
    """Short text for the AI and the built-in helper."""
    out = []
    if h.get("days"):
        out.append("Alerts in the 16-day forecast: " + ("; ".join(
            f"{a['text']} ({a['dates'][0]}{' to ' + a['dates'][-1] if len(a['dates']) > 1 else ''})" for a in h["alerts"]) or "none"))
    if h.get("wind"):
        w = h["wind"]
        i = max(range(12), key=lambda k: w["gust"][k])
        out.append(f"Wind 2016-2025: windiest month {MON[i]}, usual daily gust {w['gust'][i]:.0f} km/h, mostly from the {w['dir'][i]}; "
                   f"strongest gust {max(w['max']):.0f} km/h; wettest day {w['wettest_day']:.0f} mm")
    if h.get("erosion"):
        e = h["erosion"]
        out.append(f"Soil erosion risk (simple score, not measured): {e['level']}; slope {h['slope']:g} %; ground: {h['cover']}; "
                   f"protection now: {', '.join(h['measures']) or 'none'}; highest in {', '.join(e['peak'])}")
    if h.get("change"):
        c = h["change"]
        out.append(f"Climate models, 2031-2050 against 1991-2010 ({c['n']} models, high emissions): days {c['warm']['mid']:+.1f} °C warmer; "
                   f"days of 35 °C or more from about {c['hot_past']['mid']:.0f} to {c['hot_future']['mid']:.0f} a year; "
                   f"yearly rain {c['rain']['low']:+.0f} to {c['rain']['high']:+.0f} % ({c['rain_word']})")
    return "\n".join(out)
