"""AI season outlook with a built-in honesty check.

Model (machine learning, trained per site and per month on 40+ years of data):
  rain_next_month  ~ ridge regression on [ENSO index now, site rain in the last 3 months]
  max_temp_next    ~ ridge regression on [ENSO index now, year (warming trend)]
The regression gives a central value and an error spread, so we get a CHANCE that the
month will be dry (lowest third of years), wet (highest third) or hot (hottest third).

Honesty check: every prediction is tested with leave-one-out cross-validation on all
past years and compared with simply using the long-term average (each outcome = 1/3).
  skill = 1 - Brier(model) / Brier(average)
Only when skill >= MIN_SKILL do we show the model's chance; otherwise we say there is
no reliable signal and show the normal chance (33 %).

Data (free, no key): NOAA CPC Oceanic Nino Index (ONI), NASA POWER monthly (community AG).
"""
from __future__ import annotations

from statistics import NormalDist

import requests

ONI_URL = "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt"
NASA_MONTHLY = "https://power.larc.nasa.gov/api/temporal/monthly/point"
SEASONS = ["DJF", "JFM", "FMA", "MAM", "AMJ", "MJJ", "JJA", "JAS", "ASO", "SON", "OND", "NDJ"]
MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
MIN_SKILL = 0.05
RIDGE = 2.0
_N = NormalDist()


def _idx(year: int, month: int) -> int:
    return year * 12 + (month - 1)


def _ym(i: int) -> tuple[int, int]:
    return i // 12, i % 12 + 1


def _name(i: int) -> str:
    y, m = _ym(i)
    return f"{MONTH_NAMES[m - 1]} {y}"


# ---------------- data ----------------
def fetch_oni(timeout: int = 60) -> dict[int, float]:
    """{absolute centre month: ONI anomaly}. 'SON 2026' -> centre month Oct 2026."""
    txt = requests.get(ONI_URL, timeout=timeout).text
    out = {}
    for line in txt.splitlines()[1:]:
        parts = line.split()
        if len(parts) != 4 or parts[0] not in SEASONS:
            continue
        out[_idx(int(parts[1]), SEASONS.index(parts[0]) + 1)] = float(parts[3])
    if not out:
        raise ValueError("Could not read the ENSO (ONI) index")
    return out


def fetch_site_monthly(lat: float, lon: float, start: int, end: int, timeout: int = 120) -> dict[int, dict]:
    """{absolute month: {'rain_mm', 'tmax'}} from NASA POWER (missing months left out)."""
    params = {"parameters": "PRECTOTCORR,T2M_MAX", "community": "AG",
              "latitude": round(lat, 4), "longitude": round(lon, 4),
              "start": start, "end": end, "format": "JSON"}
    r = requests.get(NASA_MONTHLY, params=params, timeout=timeout)
    r.raise_for_status()
    p = r.json()["properties"]["parameter"]
    out = {}
    for key, rain in p["PRECTOTCORR"].items():
        y, m = int(key[:4]), int(key[4:])
        t = p["T2M_MAX"].get(key, -999)
        if m == 13 or rain is None or rain < -900 or t is None or t < -900:
            continue
        out[_idx(y, m)] = {"rain_mm": rain * DAYS[m - 1], "tmax": t}
    return out


# ---------------- small maths helpers ----------------
def _mean_sd(v: list[float]) -> tuple[float, float]:
    m = sum(v) / len(v)
    sd = (sum((x - m) ** 2 for x in v) / max(len(v) - 1, 1)) ** 0.5
    return m, (sd or 1.0)


def _ridge(X: list[tuple], y: list[float], lam: float = RIDGE) -> list[float]:
    """Least squares with intercept and a small ridge penalty (solved by Gauss elimination)."""
    n = len(X[0]) + 1
    A = [[0.0] * (n + 1) for _ in range(n)]
    for xi, yi in zip(X, y):
        v = (1.0, *xi)
        for i in range(n):
            A[i][n] += v[i] * yi
            for j in range(n):
                A[i][j] += v[i] * v[j]
    for i in range(1, n):
        A[i][i] += lam
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(A[r][c]))
        A[c], A[p] = A[p], A[c]
        for r in range(n):
            if r != c and A[c][c]:
                f = A[r][c] / A[c][c]
                A[r] = [a - f * b for a, b in zip(A[r], A[c])]
    return [A[i][n] / A[i][i] for i in range(n)]


def _fit_predict(Xtr, ytr, xnew) -> tuple[float, float]:
    b = _ridge(Xtr, ytr)
    pred = lambda x: b[0] + sum(bi * xi for bi, xi in zip(b[1:], x))
    res = [yy - pred(xx) for xx, yy in zip(Xtr, ytr)]
    sd = (sum(r * r for r in res) / max(len(res) - len(b), 1)) ** 0.5 or 1.0
    return pred(xnew), sd


def _terciles(v: list[float]) -> tuple[float, float]:
    s = sorted(v)
    return s[len(s) // 3], s[2 * len(s) // 3]


# ---------------- outlook ----------------
def outlook(oni: dict, site: dict, months_ahead: int = 6) -> dict:
    c_now = max(oni)                       # latest ENSO season (centre month)
    last_now = max(site)                   # latest complete NASA month
    if c_now not in oni or any(last_now - k not in site for k in range(3)):
        raise ValueError("Not enough recent data for the outlook")
    rain3_now = sum(site[last_now - k]["rain_mm"] for k in range(3))
    rows = []
    for lead in range(months_ahead):
        t_now = c_now + 2 + lead
        cases = []                         # (enso, rain3, year, rain_target, tmax_target)
        for s in range(1, 60):
            c, last, t = c_now - 12 * s, last_now - 12 * s, t_now - 12 * s
            if c not in oni or t not in site or any(last - k not in site for k in range(3)):
                continue
            cases.append((oni[c], sum(site[last - k]["rain_mm"] for k in range(3)),
                          _ym(t)[0], site[t]["rain_mm"], site[t]["tmax"]))
        if len(cases) < 20:
            continue
        lo_r, hi_r = _terciles([x[3] for x in cases])
        _, hi_t = _terciles([x[4] for x in cases])
        m0, s0 = _mean_sd([x[0] for x in cases])
        m1, s1 = _mean_sd([x[1] for x in cases])
        m2, s2 = _mean_sd([x[2] for x in cases])
        xr = lambda e, r3: ((e - m0) / s0, (r3 - m1) / s1)
        xt = lambda e, yr: ((e - m0) / s0, (yr - m2) / s2)

        def chances(pool, enso, rain3, year):
            mr, sr = _fit_predict([xr(x[0], x[1]) for x in pool], [x[3] for x in pool], xr(enso, rain3))
            mt, st = _fit_predict([xt(x[0], x[2]) for x in pool], [x[4] for x in pool], xt(enso, year))
            return {"dry": _N.cdf((lo_r - mr) / sr), "wet": 1 - _N.cdf((hi_r - mr) / sr),
                    "hot": 1 - _N.cdf((hi_t - mt) / st)}

        # honesty check: leave-one-out cross-validation vs the long-term average
        bm = {"dry": 0.0, "wet": 0.0, "hot": 0.0}
        bc = dict(bm)
        for i, cs in enumerate(cases):
            p = chances(cases[:i] + cases[i + 1:], cs[0], cs[1], cs[2])
            obs = {"dry": cs[3] < lo_r, "wet": cs[3] > hi_r, "hot": cs[4] > hi_t}
            for k in bm:
                bm[k] += (p[k] - obs[k]) ** 2
                bc[k] += (1 / 3 - obs[k]) ** 2
        skill = {k: (1 - bm[k] / bc[k]) if bc[k] else 0.0 for k in bm}
        # never extrapolate: keep today's ocean index inside the range the model has learned from
        e_now = min(max(oni[c_now], min(x[0] for x in cases)), max(x[0] for x in cases))
        now = chances(cases, e_now, rain3_now, _ym(t_now)[0])
        row = {"month": _name(t_now), "normal_rain_mm": f"{lo_r:.0f}–{hi_r:.0f}",
               "training_years": len(cases)}
        for k, label in (("dry", "dry"), ("wet", "wet"), ("hot", "hot")):
            reliable = skill[k] >= MIN_SKILL
            row[f"chance_{label}_%"] = min(90, max(10, round(100 * now[k]))) if reliable else 33
            row[f"{label}_signal"] = (f"✅ AI signal (skill {skill[k]:.2f})" if reliable
                                      else "– no reliable signal")
        rows.append(row)
    past = [v for k, v in oni.items() if k < c_now - 12]
    return {"beyond_record": bool(past) and not min(past) <= oni[c_now] <= max(past),
            "enso_now": oni[c_now], "enso_season": f"{SEASONS[_ym(c_now)[1] - 1]} {_ym(c_now)[0]}",
            "rain_last3_mm": round(rain3_now),
            "rain_last3_months": f"{_name(last_now - 2)} – {_name(last_now)}", "rows": rows}


def enso_words(x: float) -> str:
    if x >= 1.5:
        return "strong El Niño"
    if x >= 0.5:
        return "El Niño"
    if x <= -1.5:
        return "strong La Niña"
    if x <= -0.5:
        return "La Niña"
    return "neutral (no El Niño / La Niña)"
