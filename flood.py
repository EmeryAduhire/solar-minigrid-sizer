"""Heavy rain and floods of one catchment: design rain, runoff, hydrograph, peak flow, water for a reservoir. No screen code.

Rain in 24 hours   yearly largest day of NASA POWER × 1.13 (a day of the calendar cuts storms in two), Gumbel by moments; or measured values
Shorter storms     TRRL Laboratory Report 623 (1974) for East Africa:  I = a / (T + b)^n  ->  P(T) = P24 × T/24 × ((24 + b) / (T + b))^n
Rain over an area  TRRL Laboratory Report 706 (1976):  1 - 0.04 × T^(-1/3) × A^(1/2), for areas up to 200 km²
Runoff             SCS curve number;  hydrograph: SCS unit hydrograph;  time of concentration: Kirpich and SCS lag
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass

DAY_24H = 1.13
ZONES = {"Inland (Rwanda, Burundi, Uganda, western Kenya, inland Tanzania, Malawi)": (.33, .96), "Coast of Kenya and Tanzania": (.33, .76), "Eastern slopes of Mount Kenya and the Aberdares": (.33, .85)}
PERIODS = (2, 5, 10, 25, 50, 100)
ARF_LIMIT = 200.0                                           # km2, the size of the catchments in the report

# measured: Demaree and Van de Vyver (2013), Adv. Geosci. 35, tables 3-5: rain in 24 h (mm) for 2, 5, 10, 20, 50 years; stations of ISAR 1962-1985
STATIONS = [("Rwerere", -1.533, 29.883, {2: 50.1, 5: 57.8, 10: 62.8, 20: 67.7, 50: 74.0}),
            ("Karama", -2.283, 30.267, {2: 52.2, 5: 63.0, 10: 70.1, 20: 76.9, 50: 85.7}),
            ("Rubona", -2.483, 29.767, {2: 57.4, 5: 72.1, 10: 81.8, 20: 91.1, 50: 103.2})]

# curve numbers for the soil groups A B C D: USDA TR-55, table 2-2 (middle wetness, Ia = 0.2 S)
COVER = {"Forest, dense": (30, 55, 70, 77), "Forest, thin or grazed": (45, 66, 77, 83), "Trees with grass, coffee, fruit trees": (43, 65, 76, 82), "Grass and pasture, good": (39, 61, 74, 80),
         "Grass and pasture, poor": (68, 79, 86, 89), "Crops with terraces": (62, 71, 78, 81), "Crops in rows without terraces": (72, 81, 88, 91), "Bare soil": (77, 86, 91, 94),
         "Village, houses with gardens": (61, 75, 83, 87), "Town, roads and roofs": (89, 92, 94, 95), "Lake, pond or marsh": (98, 98, 98, 98)}
GROUPS = {"A": "Sand: water goes in fast", "B": "Loam: water goes in well", "C": "Clay loam: water goes in slowly", "D": "Clay or thin soil on rock: water goes in very slowly"}
UH = ((0, 0), (.1, .03), (.2, .1), (.3, .19), (.4, .31), (.5, .47), (.6, .66), (.7, .82), (.8, .93), (.9, .99), (1, 1), (1.1, .99), (1.2, .93), (1.3, .86), (1.4, .78), (1.5, .68), (1.6, .56), (1.7, .46),
      (1.8, .39), (1.9, .33), (2, .28), (2.2, .207), (2.4, .147), (2.6, .107), (2.8, .077), (3, .055), (3.2, .04), (3.4, .029), (3.6, .021), (3.8, .015), (4, .011), (4.5, .005), (5, 0))


class NoFlood(Exception):
    """The message says why there is no answer and what to do."""


# ---------------- rain ----------------
def yearly_max(lat: float, lon: float, start: int = 1985, end: int | None = None) -> dict[int, float]:
    """Largest day of rain (mm) of each full year, NASA POWER."""
    import datetime as dt

    import farm_climate as fc
    end = end or dt.date.today().year - 1
    j = fc._get(f"{fc.BASE}/daily/point", {"parameters": "PRECTOTCORR", "community": "AG", "latitude": round(lat, 4), "longitude": round(lon, 4), "start": f"{start}0101", "end": f"{end}1231", "format": "JSON"})
    by: dict[int, list[float]] = {}
    for d, v in j["properties"]["parameter"]["PRECTOTCORR"].items():
        if v is not None and v > -900:
            by.setdefault(int(d[:4]), []).append(float(v))
    out = {y: max(v) for y, v in by.items() if len(v) > 350}
    if len(out) < 15:
        raise ValueError("too few years of rain")
    return out


def gumbel(values: list[float], years: float) -> float:
    s = statistics.stdev(values)
    return statistics.mean(values) - math.sqrt(6) / math.pi * (.5772 + math.log(math.log(years / (years - 1)))) * s


def band(values: list[float], years: float) -> float:
    """Half width of the 90 % band that comes only from the short record (Kite 1977, Gumbel by moments)."""
    k = -math.sqrt(6) / math.pi * (.5772 + math.log(math.log(years / (years - 1))))
    return 1.645 * statistics.stdev(values) / math.sqrt(len(values)) * math.sqrt(1 + 1.1396 * k + 1.1 * k * k)


def rain24(yearly: dict[int, float], years: float) -> float:
    return DAY_24H * gumbel(list(yearly.values()), years)


def station_rain(row: dict, years: float) -> float:
    """Value for another return period on the straight Gumbel line through the 2 and 50 year values."""
    x = lambda t: -math.log(-math.log(1 - 1 / t))          # noqa: E731
    return row[2] + (row[50] - row[2]) * (x(years) - x(2)) / (x(50) - x(2))


def near_station(lat: float, lon: float, km: float = 60) -> tuple[str, float, dict] | None:
    far = [(math.hypot((la - lat) * 110.574, (lo - lon) * 111.32 * math.cos(math.radians(lat))), n, v) for n, la, lo, v in STATIONS]
    d, n, v = min(far)
    return (n, d, v) if d <= km else None


def depth(p24: float, hours: float, zone: tuple[float, float]) -> float:
    b, n = zone
    return p24 * hours / 24 * ((24 + b) / (hours + b)) ** n


def area_factor(hours: float, km2: float) -> float:
    return max(1 - .04 * max(hours, .25) ** (-1 / 3) * math.sqrt(km2), .4)


# ---------------- runoff ----------------
def curve_number(shares: dict[str, float], group: str, wet: bool = False) -> float:
    """Mean of the land covers by their share (%). wet = the soil is already wet from days of rain (SCS condition III)."""
    whole = sum(shares.values())
    if whole <= 0:
        raise NoFlood("Write how the land is used: the shares are all zero.")
    cn = sum(COVER[k][("A", "B", "C", "D").index(group)] * v for k, v in shares.items()) / whole
    return 23 * cn / (10 + .13 * cn) if wet else cn


def runoff(p: float, cn: float) -> float:
    s = 25400 / cn - 254
    return (p - .2 * s) ** 2 / (p + .8 * s) if p > .2 * s else 0.0


def tc_kirpich(length_m: float, drop_m: float) -> float:
    """Hours."""
    return .0195 * length_m ** .77 * max(drop_m / length_m, .001) ** -.385 / 60


def tc_lag(length_m: float, slope_pct: float, cn: float) -> float:
    """Hours: SCS lag equation / 0.6."""
    return (length_m / .3048) ** .8 * (1000 / cn - 9) ** .7 / (1900 * math.sqrt(max(slope_pct, .5))) / .6


def storm(p24: float, zone: tuple[float, float], step: float, factor: float = 1.0) -> list[float]:
    """24 hours of rain in steps (mm), the strongest in the middle (alternating blocks): every duration has its design rain."""
    n = max(int(round(24 / step)), 2)
    cum = [depth(p24, (i + 1) * step, zone) for i in range(n)]
    parts = sorted((b - a for a, b in zip([0.0] + cum, cum)), reverse=True)
    out, mid = [0.0] * n, n // 2
    for i, v in enumerate(parts):
        k = mid + (i + 1) // 2 * (1 if i % 2 else -1)
        out[k if 0 <= k < n else (0 if k < 0 else n - 1)] += v * factor
    return out


def _uh(t: float) -> float:
    for (a, u), (b, v) in zip(UH, UH[1:]):
        if a <= t <= b:
            return u + (v - u) * (t - a) / (b - a)
    return 0.0


@dataclass
class Case:
    area_m2: float
    length_m: float
    drop_m: float
    slope_pct: float
    p24: float
    zone: tuple[float, float]
    cn: float
    tc: float = 0.0                                         # hours; 0 = mean of the two formulas


def flood(c: Case) -> dict:
    """Hydrograph of the design storm."""
    km2 = c.area_m2 / 1e6
    kir, lag = tc_kirpich(c.length_m, c.drop_m), tc_lag(c.length_m, c.slope_pct, c.cn)
    tc = c.tc or (kir + lag) / 2
    tc = max(tc, .1)
    step = max(min(tc / 7.5, .5), 1 / 60)
    factor = area_factor(max(tc, 1.0), min(km2, ARF_LIMIT))
    rain = storm(c.p24, c.zone, step, factor)
    cum = net = 0.0
    excess = []
    for v in rain:
        cum += v
        now = runoff(cum, c.cn)
        excess.append(now - net)
        net = now
    peak_t = step / 2 + .6 * tc
    k = int(5 * peak_t / step) + 1
    u = [_uh((i + 1) * step / peak_t) for i in range(k)]
    scale = c.area_m2 / 1000 / (sum(u) * step * 3600)       # m3/s for 1 mm; the volume is exact whatever the step
    q = [0.0] * (len(rain) + k)
    for i, e in enumerate(excess):
        if e > 0:
            for j, w in enumerate(u):
                q[i + j] += e * w * scale
    top = max(range(len(q)), key=q.__getitem__)
    return {"case": c, "km2": km2, "kirpich": kir, "lag": lag, "tc": tc, "step": step, "factor": factor, "rain": rain, "excess": excess, "p": cum, "runoff": net, "q": q, "peak": q[top], "peak_at": (top + 1) * step,
            "volume": net / 1000 * c.area_m2, "share": net / cum if cum else 0.0, "special": q[top] / km2 if km2 else 0.0}


def rational(c: Case, tc: float, coef: float) -> float:
    """Peak in m3/s. Only for small catchments."""
    return coef * depth(c.p24, tc, c.zone) / tc / 3.6 * c.area_m2 / 1e6


def risk(years: float, life: float) -> float:
    return 1 - (1 - 1 / years) ** life


def spread(c: Case) -> tuple[float, float]:
    """Peak when the rain is 15 % lower or higher and the curve number 5 points lower or higher: what is not well known."""
    lo = Case(**{**c.__dict__, "p24": c.p24 * .85, "cn": max(c.cn - 5, 30)})
    hi = Case(**{**c.__dict__, "p24": c.p24 * 1.15, "cn": min(c.cn + 5, 98)})
    return flood(lo)["peak"], flood(hi)["peak"]


def steps(f: dict, years: float) -> list[tuple[str, str, str, str]]:
    """Every step with its formula and numbers."""
    c = f["case"]
    b, n = c.zone
    s = 25400 / c.cn - 254
    t = max(f["tc"], 1.0)
    return [("Rain in 24 hours", "largest day of each year × 1.13, Gumbel; or a measured value", f"return period {years:g} years", f"{c.p24:.0f} mm"),
            ("Time of concentration, Kirpich", "t = 0.0195 × L^0.77 × S^−0.385 (minutes)", f"L = {c.length_m:,.0f} m, S = {c.drop_m / c.length_m:.4f}", f"{f['kirpich']:.2f} h"),
            ("Time of concentration, SCS", "t = L^0.8 × (1000/CN − 9)^0.7 ÷ (1900 × √Y) ÷ 0.6 (L in feet)", f"L = {c.length_m / .3048:,.0f} ft, CN = {c.cn:.0f}, Y = {c.slope_pct:.1f} %", f"{f['lag']:.2f} h"),
            ("Time used", "your value" if c.tc else "mean of the two formulas", "", f"{f['tc']:.2f} h"),
            ("Point rain in this time", "P(T) = P24 × T/24 × ((24 + b) ÷ (T + b))^n", f"T = {f['tc']:.2f} h, b = {b:g}, n = {n:g}", f"{depth(c.p24, f['tc'], c.zone):.0f} mm"),
            ("Factor for the area", "1 − 0.04 × T^(−1/3) × √A", f"T = {t:.2f} h, A = {min(f['km2'], ARF_LIMIT):,.2f} km²", f"{f['factor']:.2f}"),
            ("Soil storage S", "S = 25400 ÷ CN − 254", f"CN = {c.cn:.0f}", f"{s:.0f} mm"),
            ("Runoff of the whole storm", "R = (P − 0.2 S)² ÷ (P + 0.8 S)", f"P = {f['p']:.0f} mm", f"{f['runoff']:.0f} mm"),
            ("Volume of the flood", "V = R × A", f"{f['runoff']:.1f} mm × {f['km2']:,.2f} km²", f"{f['volume']:,.0f} m³"),
            ("Peak flow", "SCS unit hydrograph, storm of 24 hours in steps", f"steps of {f['step'] * 60:.0f} minutes, time to peak {f['step'] / 2 + .6 * f['tc']:.2f} h", f"{f['peak']:,.1f} m³/s")]


# ---------------- water for a reservoir ----------------
def year_water(area_m2: float, rain_mm: float, coef: float) -> float:
    """m3 a normal year brings to the point."""
    return area_m2 * rain_mm / 1000 * coef
