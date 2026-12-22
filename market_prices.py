"""Market prices: real retail prices collected by the World Food Programme (WFP), kept in prices.json.gz. No UI, no internet.

Every number is a middle value (median) of prices that were really written down; a month without prices stays empty.
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import math
import pathlib
from functools import lru_cache
from statistics import median

FILE = pathlib.Path(__file__).with_name("prices.json.gz")
SOURCE = "World Food Programme (WFP) food prices, published on data.humdata.org (CC BY-IGO)"
INPUTS = ("NPK (50 kg)", "Urea (50 kg)")
FRESH = 6                      # months: an older price is not shown as the price of a market
MIN_YEARS = 5                  # years needed before we speak of good and bad months
SWING = .15                    # the best and the worst month must differ at least this much


@lru_cache(maxsize=1)
def _all() -> dict:
    return json.loads(gzip.decompress(FILE.read_bytes()))["countries"]


def day(m: int) -> dt.date:
    return dt.date(m // 12, m % 12 + 1, 1)


def month(d: dt.date) -> int:
    return d.year * 12 + d.month - 1


def currency(country: str) -> str:
    return _all()[country]["currency"]


def crops(country: str) -> list[str]:
    return sorted(k for k in _all()[country]["products"] if k not in INPUTS)


def inputs(country: str) -> list[str]:
    return [k for k in INPUTS if k in _all()[country]["products"]]


def _data(country: str, crop: str) -> dict:
    return (_all().get(country, {}).get("products", {}).get(crop) or {}).get("data", {})


@lru_cache(maxsize=128)
def series(country: str, crop: str) -> tuple:
    """((month, middle price, number of markets), ...) for the whole country, oldest first."""
    by: dict[int, list] = {}
    for rows in _data(country, crop).values():
        for m, p in rows:
            by.setdefault(m, []).append(p)
    return tuple((m, median(v), len(v)) for m, v in sorted(by.items()))


def latest(country: str, crop: str) -> dict | None:
    """Newest month with at least 3 markets, and the change since the same month one year before."""
    s = [x for x in series(country, crop) if x[2] >= 3]
    if not s:
        return None
    m, p, n = s[-1]
    before = next((x for x in s if x[0] == m - 12), None)
    prices = sorted(v for rows in _data(country, crop).values() for k, v in rows if k == m)
    return {"month": day(m), "price": p, "markets": n, "low": prices[len(prices) // 4], "high": prices[(3 * len(prices)) // 4 if len(prices) > 3 else -1],
            "year_change": p / before[1] - 1 if before else None}


def is_old(when: dt.date, today: dt.date) -> bool:
    """A price that may no longer be true: more than FRESH months ago."""
    return month(today) - month(when) > FRESH


def km(a: float, b: float, c: float, d: float) -> float:
    x = math.radians(d - b) * math.cos(math.radians((a + c) / 2))
    return 6371 * math.hypot(x, math.radians(c - a))


def markets(country: str, crop: str, lat: float | None = None, lon: float | None = None) -> list[dict]:
    """Each market's newest price, if it is at most FRESH months older than the newest price of the country. Nearest first."""
    last = max((rows[-1][0] for rows in _data(country, crop).values()), default=None)
    out = []
    for k, rows in _data(country, crop).items():
        if last - rows[-1][0] <= FRESH:
            name, district, y, x = _all()[country]["markets"][k]
            out.append({"market": name, "district": district, "lat": y, "lon": x, "month": day(rows[-1][0]), "price": rows[-1][1],
                        "km": km(lat, lon, y, x) if lat is not None else None})
    return sorted(out, key=lambda r: (r["km"] or 0, r["market"]))


def season(country: str, crop: str) -> dict | None:
    """In which months the price is usually above or below the middle of its year. From past years: not a forecast."""
    s = {m: p for m, p, n in series(country, crop) if n >= 3}
    by: dict[int, list] = {}
    for m, p in s.items():
        around = [s[k] for k in range(m - 6, m + 7) if k in s]
        if len(around) >= 10:                                   # else one half of the year weighs too much
            by.setdefault(m % 12, []).append(p / (sum(around) / len(around)))
    if len(by) < 12 or min(map(len, by.values())) < MIN_YEARS:
        return None
    index = [median(by[i]) for i in range(12)]
    order = sorted(range(12), key=lambda i: index[i])
    return {"index": index, "years": min(map(len, by.values())), "best": sorted(order[-3:]), "low": sorted(order[:3]),
            "clear": index[order[-1]] - index[order[0]] >= SWING}
