"""Farm & climate module: climate risk for farmers + solar irrigation pump sizing.

All climate data comes from the free NASA POWER API (community "AG"), no key needed:
- climatology (long-term monthly averages) for the site,
- monthly values for the last years (to show how often a month was too hot / too dry),
- a regional grid around the site (for the risk map).

Crop water need: ET0 x crop coefficient Kc (FAO-56), minus effective rainfall (USDA-SCS formula). ET0 is the average of
Penman-Monteith (temperature, dew point, wind, sun of each day) and Hargreaves (temperature only). Why the average: compared with
the FAO ET0 of Open-Meteo (ERA5) for 2024 at 71 places, it was within 15 % at 67 of them and never more than 21 % away. Penman-
Monteith alone reached +33 % where the NASA square lies on a lake, Hargreaves alone -34 % at lakes and coasts. Neither is a station. Results are indicative (pre-feasibility).
"""
from __future__ import annotations

import datetime as dt
import json
import math
import pathlib
import time
from dataclasses import dataclass

import requests

BASE = "https://power.larc.nasa.gov/api/temporal"
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
          "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
MID_DOY = [15, 46, 74, 105, 135, 166, 196, 227, 258, 288, 319, 349]

# Simple risk thresholds - indicative, can be changed in the app
HEAT_MODERATE_C = 29.0      # AVERAGE daily maximum of the month (hot afternoons stress beans, potatoes)
HEAT_HIGH_C = 31.0          # many afternoons above ~33-35 C -> flowering of maize/beans damaged
HOTTER_THAN_NORMAL_C = 1.0  # a month counts as "hotter than normal" if 1 C above its average
DRY_MM = 50.0               # rain below this in a month = dry month
HEAVY_MM = 200.0            # rain above this in a month = heavy rain / erosion / flood risk

# Mid-season crop coefficient (FAO-56, simplified) - crop water need = Kc x ET0
CROPS = {
    "Maize": 1.20,
    "Beans": 1.15,
    "Irish potatoes": 1.15,
    "Vegetables (tomato, cabbage, onion)": 1.10,
    "Rice": 1.20,
    "Banana": 1.10,
    "Coffee": 0.95,
    "Fruit trees (avocado, mango)": 0.90,
    "Pasture / fodder": 0.95,
    "Tobacco": 1.15,
    "Groundnuts": 1.15,
    "Soya beans": 1.15,
    "Cotton": 1.15,
    "Sweet potatoes": 1.15,
    "Sugar cane": 1.25,
    "Tea": 1.00,
    "Cassava": 0.80,
    "Sorghum": 1.05,
}
METHODS = {"Drip": 0.90, "Sprinkler": 0.75, "Furrow / flood": 0.60}


# ---------------- NASA POWER ----------------
def _get(url: str, params: dict, timeout: int = 60) -> dict:
    """GET with 3 tries: the free NASA service is sometimes slow or busy."""
    for attempt in range(3):
        try:
            r = requests.get(url, params=params, timeout=timeout)
            if r.status_code < 500 and r.status_code != 429:
                r.raise_for_status()
                return r.json()
            err = requests.HTTPError(f"NASA service busy ({r.status_code})")
        except (requests.ConnectionError, requests.Timeout) as e:
            err = e
        if attempt < 2:
            time.sleep(1.5 * (attempt + 1))
    raise err


def saved_climate(lat: float, lon: float, max_deg: float = 0.02) -> dict | None:
    """Climate stored with the app for the nearest listed district, if within max_deg."""
    try:
        db = json.loads(pathlib.Path(__file__).with_name("climate_cache.json").read_text(encoding="utf8"))
    except (OSError, ValueError):
        return None
    name, c = min(db.items(), key=lambda kv: math.hypot(kv[1]["lat"] - lat, kv[1]["lon"] - lon))
    if max(abs(c["lat"] - lat), abs(c["lon"] - lon)) > max_deg:
        return None
    keys = ("tmax", "tmin", "tmean", "rain_mm", "psh", "day_max", "day_min", "et0")
    return {"name": name, "hottest": c["hottest"],
            "history": [{"year": r[0], "month": MONTHS[r[1]], **dict(zip(keys, r[2:]))} for r in c["rows"]]}


def driest_months(clim: dict, n: int = 4) -> list[str]:
    """The n months in a row with least rain (one dry-season crop)."""
    rain = clim["rain_mm"]
    s = min(range(12), key=lambda i: sum(rain[(i + k) % 12] for k in range(n)))
    return [MONTHS[(s + k) % 12].title() for k in range(n)]


def daily_months(lat: float, lon: float, start: int, end: int) -> tuple[list[dict], float]:
    """Monthly values made from NASA POWER DAILY data, and the height of the NASA square (m).

    The ready-made monthly file must not be used for this: its T2M_MAX and T2M_MIN are the hottest and the coldest single
    day of the month, not the average afternoon and night, and that makes the crop water need 20-30 % too high.
    """
    params = {"parameters": "T2M_MAX,T2M_MIN,T2M,PRECTOTCORR,ALLSKY_SFC_SW_DWN,T2MDEW,WS2M", "community": "AG", "latitude": round(lat, 4),
              "longitude": round(lon, 4), "start": f"{start}0101", "end": f"{end}1231", "format": "JSON"}
    j = _get(f"{BASE}/daily/point", params)
    p, by, height, eto = j["properties"]["parameter"], {}, float(j["geometry"]["coordinates"][2]), {}
    for day in p["T2M_MAX"]:
        vals = [p[k].get(day, -999) for k in ("T2M_MAX", "T2M_MIN", "T2M", "PRECTOTCORR", "ALLSKY_SFC_SW_DWN")]
        if all(v is not None and v > -900 for v in vals):
            by.setdefault((int(day[:4]), int(day[4:6])), []).append(vals)
            dew, wind = (p.get(k, {}).get(day, -999) for k in ("T2MDEW", "WS2M"))
            if None not in (dew, wind) and min(dew, wind) > -900:
                doy = dt.date(int(day[:4]), int(day[4:6]), int(day[6:])).timetuple().tm_yday
                eto.setdefault((int(day[:4]), int(day[4:6])), []).append(et0_day(lat, height, vals[0], vals[1], dew, wind, vals[4], doy))
    rows = []
    for (year, m), days in sorted(by.items()):
        if len(days) < 25:                      # a month with gaps is left out
            continue
        hi, lo, mean, rain, sun = ([d[i] for d in days] for i in range(5))
        n = len(days)
        rows.append({"year": year, "month": MONTHS[m - 1], "tmax": sum(hi) / n, "tmin": sum(lo) / n, "tmean": sum(mean) / n,
                     "rain_mm": sum(rain) / n * DAYS[m - 1],
                     "psh": sum(sun) / n / 3.6,                   # community AG gives MJ/m2/day; 3.6 MJ = 1 kWh
                     "day_max": max(hi), "day_min": min(lo),
                     **({"et0": sum(eto[year, m]) / len(eto[year, m])} if len(eto.get((year, m), [])) >= 25 else {})})
    if not rows:
        raise ValueError("NASA POWER returned no valid data for this point")
    return rows, height


def site_history(lat: float, lon: float, start: int, end: int) -> list[dict]:
    """[{'year', 'month', 'tmax', 'tmin', 'tmean', 'rain_mm', 'psh', 'day_max', 'day_min'}, ...]
    tmax/tmin = average daily maximum/minimum of that month; day_max/day_min = its hottest and coldest day;
    et0 = average reference evapotranspiration in mm a day (Penman-Monteith), missing when wind or humidity is missing.
    """
    return daily_months(lat, lon, start, end)[0]


def hottest_days(lat: float, lon: float) -> list[float]:
    """Typical hottest day of each month (NASA POWER climatology T2M_MAX), deg C."""
    params = {"parameters": "T2M_MAX", "community": "AG", "latitude": round(lat, 4),
              "longitude": round(lon, 4), "format": "JSON"}
    p = _get(f"{BASE}/climatology/point", params)["properties"]["parameter"]["T2M_MAX"]
    return [float(p[m]) for m in MONTHS]


def climate_normals(history: list[dict]) -> dict[str, list[float]]:
    """Average of each month over the years in `history` (lists of 12 values)."""
    out = {k: [] for k in ("tmax", "tmin", "tmean", "rain_mm", "psh", "day_max", "day_min")}
    for m in MONTHS:
        rows = [r for r in history if r["month"] == m]
        for k in out:
            out[k].append(sum(r.get(k, r[{"day_max": "tmax", "day_min": "tmin"}.get(k, k)]) for r in rows) / len(rows) if rows else float("nan"))
    et0 = [[r["et0"] for r in history if r["month"] == m and r.get("et0") is not None] for m in MONTHS]
    if all(et0):
        out["et0"] = [sum(v) / len(v) for v in et0]
    return out


def region_grid(lat: float, lon: float, half_deg: float = 1.0) -> list[dict]:
    """Climate grid around the site (NASA cells ~0.5 x 0.625 deg).

    Returns [{'lat', 'lon', 'tmax': [12], 'rain_mm': [12]}, ...].
    """
    box = {"latitude-min": round(lat - half_deg, 3), "latitude-max": round(lat + half_deg, 3),
           "longitude-min": round(lon - half_deg, 3), "longitude-max": round(lon + half_deg, 3)}
    cells: dict[tuple, dict] = {}
    for param, key in (("T2M_MAX", "tmax"), ("PRECTOTCORR", "rain_mm")):
        j = _get(f"{BASE}/climatology/regional",
                 {"parameters": param, "community": "AG", "format": "JSON", **box}, timeout=120)
        for f in j["features"]:
            c_lon, c_lat = f["geometry"]["coordinates"][:2]
            vals = f["properties"]["parameter"][param]
            series = [float(vals[m]) for m in MONTHS]
            if key == "rain_mm":
                series = [v * d for v, d in zip(series, DAYS)]
            cells.setdefault((c_lat, c_lon), {"lat": c_lat, "lon": c_lon})[key] = series
    return [c for c in cells.values() if "tmax" in c and "rain_mm" in c]


# ---------------- Calculations ----------------
def ra_mm_day(lat: float, doy: int) -> float:
    """Extraterrestrial radiation (FAO-56 eq. 21) expressed as mm/day of evaporation."""
    phi = math.radians(lat)
    dr = 1 + 0.033 * math.cos(2 * math.pi * doy / 365)
    delta = 0.409 * math.sin(2 * math.pi * doy / 365 - 1.39)
    ws = math.acos(max(-1.0, min(1.0, -math.tan(phi) * math.tan(delta))))
    ra_mj = (24 * 60 / math.pi) * 0.0820 * dr * (
        ws * math.sin(phi) * math.sin(delta) + math.cos(phi) * math.cos(delta) * math.sin(ws))
    return 0.408 * ra_mj


def et0_day(lat: float, height: float, tmax: float, tmin: float, dew: float, wind2: float, sun_mj: float, doy: int) -> float:
    """Reference evapotranspiration of one day in mm: FAO-56 Penman-Monteith (eq. 6), soil heat = 0 for a day.
    dew = dew point (°C, eq. 14), wind2 = wind at 2 m (m/s, at least 0.5 as FAO advises), sun_mj = sunshine on flat ground (MJ/m²)."""
    e = lambda t: 0.6108 * math.exp(17.27 * t / (t + 237.3))                    # noqa: E731  vapour pressure, eq. 11
    t, wind2 = (tmax + tmin) / 2, max(wind2, 0.5)
    es, ea = (e(tmax) + e(tmin)) / 2, min(e(dew), (e(tmax) + e(tmin)) / 2)
    slope = 4098 * e(t) / (t + 237.3) ** 2                                      # eq. 13
    gamma = 0.665e-3 * 101.3 * ((293 - 0.0065 * height) / 293) ** 5.26          # eq. 7 and 8
    clear = (0.75 + 2e-5 * height) * ra_mm_day(lat, doy) / 0.408                # eq. 37
    out = 4.903e-9 * ((tmax + 273.16) ** 4 + (tmin + 273.16) ** 4) / 2 * (0.34 - 0.14 * math.sqrt(ea)) * (1.35 * min(sun_mj / clear, 1) - 0.35)
    net = 0.77 * sun_mj - out                                                   # eq. 38 to 40
    return max((0.408 * slope * net + gamma * 900 / (t + 273) * wind2 * (es - ea)) / (slope + gamma * (1 + 0.34 * wind2)), 0.0)


def month_et0(clim: dict, lat: float, i: int) -> float:
    """Reference evapotranspiration of month i (0 = January) in mm/month. ALL pages take it from here."""
    simple = et0_month(lat, clim["tmax"][i], clim["tmin"][i], clim["tmean"][i], i)
    return (clim["et0"][i] * DAYS[i] + simple) / 2 if clim.get("et0") else simple


def et0_name(clim: dict) -> str:
    return "average of Penman-Monteith and Hargreaves" if clim.get("et0") else "Hargreaves"


def changed(clim: dict, lat: float, rain: float = 0, warm: float = 0) -> dict:
    """The same climate with rain changed by rain % and warm °C warmer. The extra water use follows the Hargreaves ratio."""
    new = {**clim, "rain_mm": [x * (1 + rain / 100) for x in clim["rain_mm"]], **{k: [x + warm for x in clim[k]] for k in ("tmax", "tmin", "tmean")}}
    if clim.get("et0") and warm:
        h = lambda c, i: et0_month(lat, c["tmax"][i], c["tmin"][i], c["tmean"][i], i)       # noqa: E731
        new["et0"] = [v * h(new, i) / h(clim, i) if h(clim, i) else v for i, v in enumerate(clim["et0"])]
    return new


def et0_month(lat: float, tmax: float, tmin: float, tmean: float, month_index: int) -> float:
    """Reference evapotranspiration, Hargreaves (mm/month): one half of month_et0, and the reserve when wind or humidity is missing."""
    ra = ra_mm_day(lat, MID_DOY[month_index])
    et0_day = 0.0023 * ra * (tmean + 17.8) * math.sqrt(max(tmax - tmin, 0.0))
    return et0_day * DAYS[month_index]


def effective_rain(rain_mm: float) -> float:
    """USDA-SCS simplified effective rainfall (mm/month)."""
    if rain_mm <= 75:
        return max(0.0, 0.6 * rain_mm - 10)
    return 0.8 * rain_mm - 25


def risk_table(lat: float, clim: dict, hottest: list[float] | None = None,
               heat_mod=HEAT_MODERATE_C, heat_high=HEAT_HIGH_C,
               dry_mm=DRY_MM, heavy_mm=HEAVY_MM) -> list[dict]:
    rows = []
    for i, m in enumerate(MONTHS):
        tmax, rain = clim["tmax"][i], clim["rain_mm"][i]
        hot_day = hottest[i] if hottest else tmax
        et0 = month_et0(clim, lat, i)
        if tmax >= heat_high:
            heat = "🔴 High"
        elif tmax >= heat_mod:
            heat = "🟠 Moderate"
        else:
            heat = "🟢 Low"
        if rain < dry_mm:
            water = "🔴 Dry"
        elif rain < 0.5 * et0:
            water = "🟠 Water stress"
        elif rain > heavy_mm:
            water = "🔵 Heavy rain"
        else:
            water = "🟢 OK"
        rows.append({"month": m.title(), "avg_max_temp_C": round(tmax, 1),
                     "hottest_day_C": round(hot_day, 1), "rain_mm": round(rain),
                     "crop_water_ET0_mm": round(et0), "heat_risk": heat, "water_risk": water})
    return rows


def history_odds(history: list[dict], dry_mm=DRY_MM, heavy_mm=HEAVY_MM,
                 hotter=HOTTER_THAN_NORMAL_C) -> list[dict]:
    """For each month: share of past years that were hotter than normal / dry / very wet.

    This is the simple 'chance' a farmer can plan with (frequency in past years).
    """
    out = []
    for m in MONTHS:
        rows = [r for r in history if r["month"] == m]
        n = len(rows)
        if not n:
            continue
        normal_t = sum(r["tmax"] for r in rows) / n
        hot = sum(r["tmax"] >= normal_t + hotter for r in rows)
        dry = sum(r["rain_mm"] < dry_mm for r in rows)
        wet = sum(r["rain_mm"] > heavy_mm for r in rows)
        out.append({"month": m.title(), "years": n,
                    "chance_hotter_than_normal_%": round(100 * hot / n),
                    "chance_dry_%": round(100 * dry / n),
                    "chance_heavy_rain_%": round(100 * wet / n),
                    "driest_year_rain_mm": round(min(r["rain_mm"] for r in rows)),
                    "wettest_year_rain_mm": round(max(r["rain_mm"] for r in rows))})
    return out


def warming_trend(history: list[dict]) -> float | None:
    """Average max temperature: last 5 years minus first 5 years (deg C)."""
    years = sorted({r["year"] for r in history})
    if len(years) < 8:
        return None
    first, last = set(years[:5]), set(years[-5:])
    a = [r["tmax"] for r in history if r["year"] in first]
    b = [r["tmax"] for r in history if r["year"] in last]
    return round(sum(b) / len(b) - sum(a) / len(a), 2)


@dataclass
class PumpInputs:
    area_ha: float
    crop: str
    method: str
    months: list[str]           # months the farmer wants to irrigate (e.g. dry season)
    head_m: float               # total lift: water level to field + pipe losses
    pump_eff: float = 0.45      # solar pump + motor + controller (wire to water)
    pr: float = 0.80            # PV losses (heat, dust, wiring)
    cost_pv_kwp: float = 500.0
    cost_pump_kw: float = 900.0
    cost_tank_m3: float = 50.0
    storage_days: float = 0.5   # water tank / lined pond size, in days of pumping
    diesel_price: float = 1.4
    years: int = 15


def size_pump(lat: float, clim: dict, inp: PumpInputs) -> dict:
    kc = CROPS[inp.crop]
    eff = METHODS[inp.method]
    months = [m.upper() for m in inp.months] or MONTHS
    table, worst = [], None
    for i, m in enumerate(MONTHS):
        et0 = month_et0(clim, lat, i)
        need = kc * et0
        net = max(0.0, need - effective_rain(clim["rain_mm"][i]))
        gross = net / eff
        vol_day = gross / DAYS[i] * 10 * inp.area_ha          # m3/day (1 mm on 1 ha = 10 m3)
        hyd_kwh = 0.002725 * vol_day * inp.head_m               # rho*g*V*H / 3.6e6
        psh = clim["psh"][i]
        pv_kwp = hyd_kwh / (inp.pump_eff * psh * inp.pr) if psh > 0 else 0.0
        row = {"month": m.title(), "irrigate": m in months, "crop_need_mm": round(need),
               "effective_rain_mm": round(effective_rain(clim["rain_mm"][i])),
               "irrigation_mm": round(gross), "water_m3_per_day": round(vol_day, 1),
               "pump_energy_kWh_day": round(hyd_kwh / inp.pump_eff, 2),
               "sun_hours": round(psh, 2), "pv_needed_kWp": round(pv_kwp, 2)}
        table.append(row)
        if m in months and (worst is None or pv_kwp > worst["pv_needed_kWp"]):
            worst = row
    if worst is None or worst["water_m3_per_day"] <= 0:
        return {"table": table, "needed": False}
    pv = worst["pv_needed_kWp"]
    pump_kw = pv / 1.3
    tank = worst["water_m3_per_day"] * inp.storage_days
    capex = {"Solar panels": pv * inp.cost_pv_kwp, "Pump + controller": pump_kw * inp.cost_pump_kw,
             "Water storage": tank * inp.cost_tank_m3}
    capex = {k: round(v) for k, v in capex.items()}
    capex["Total"] = sum(capex.values())
    # Small diesel/petrol pump: ~1 kWh of water-lifting energy per litre (~10% overall efficiency)
    season_hyd = sum(r["water_m3_per_day"] * 0.002725 * inp.head_m * DAYS[MONTHS.index(r["month"].upper())]
                     for r in table if r["irrigate"])
    litres = season_hyd / 1.0
    diesel_total = (litres * inp.diesel_price * inp.years          # fuel
                    + 600 * math.ceil(inp.years / 5)               # engine pump replaced every 5 years
                    + 100 * inp.years)                             # oil, filters, repairs
    solar_total = capex["Total"] + 0.02 * capex["Total"] * inp.years   # + 2%/yr O&M
    return {"table": table, "needed": True, "design_month": worst["month"], "pv_kwp": round(pv, 2),
            "pump_kw": round(pump_kw, 2), "tank_m3": round(tank, 1),
            "water_m3_day": worst["water_m3_per_day"], "capex": capex,
            "diesel_litres_season": round(litres), "diesel_total_usd": round(diesel_total),
            "solar_total_usd": round(solar_total), "co2_tonnes": round(litres * inp.years * 2.68 / 1000, 1),
            "years": inp.years}


def water_calendar(result: dict, inp: PumpInputs) -> list[dict]:
    """Water to give in each irrigated month, and how long the chosen pump must run each day."""
    worst = next(r for r in result["table"] if r["month"] == result["design_month"])
    flow = worst["water_m3_per_day"] / worst["sun_hours"]           # m3 per sun hour of the chosen pump
    out = []
    for i, r in enumerate(result["table"]):
        if r["irrigate"]:
            v = r["water_m3_per_day"]
            out.append({"month": r["month"], "day_m3": v, "week_m3": v * 7, "month_m3": v * DAYS[i],
                        "litres_m2": v / (inp.area_ha * 10), "hours": v / flow})
    return out


def week_forecast(lat: float, lon: float) -> list[dict]:
    """Next 7 days: rain, highest temperature and reference crop water use (Open-Meteo, FAO ET0)."""
    r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=20, params={
        "latitude": round(lat, 2), "longitude": round(lon, 2), "timezone": "auto", "forecast_days": 7,
        "daily": "precipitation_sum,precipitation_probability_max,temperature_2m_max,et0_fao_evapotranspiration"})
    r.raise_for_status()
    d = r.json()["daily"]
    return [{"date": t, "rain": float(a or 0), "chance": b, "tmax": c, "et0": float(e or 0)} for t, a, b, c, e in zip(
        d["time"], d["precipitation_sum"], d["precipitation_probability_max"], d["temperature_2m_max"],
        d["et0_fao_evapotranspiration"])]


def water_next_days(days: list[dict], inp: PumpInputs) -> list[float]:
    """m3 to give each day to a full-grown crop. Rain left over after a wet day is used on the next days."""
    left, out = 0.0, []
    for x in days:
        need = CROPS[inp.crop] * x["et0"]
        left = min(left + 0.8 * x["rain"], 30.0)         # soil keeps about 30 mm of useful rain
        used = min(left, need)
        left -= used
        out.append((need - used) / METHODS[inp.method] * 10 * inp.area_ha)
    return out
