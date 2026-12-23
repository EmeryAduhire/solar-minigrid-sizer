"""Where to start: the places of a country in order, for people who cannot help everywhere at once. No screen, no internet.

A class such as "high" does not help when nearly every place is high. Here every place is compared with all the other places of its country:
"worse than 92 %" means that 92 of 100 places have a smaller problem. "All risks together" is the plain average of the five comparisons.
"""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter
from functools import lru_cache
from statistics import median

import areas
import insight as ins
import risk_maps as rm

ALL, NOW = "All risks together", "Weak plants or little rain now"
# question: (key, unit, where the first actions are in hazards.ACTIONS)
QUESTIONS = {ALL: None, "Soil erosion": "erosion", "Drought": "drought", "Heavy rain": "rain", "Heat": "heat", "Land under water at times": "flood", NOW: "now"}
NAMES = {k: q for q, k in QUESTIONS.items() if k and k != "now"}
ACTION = {"erosion": "erosion", "drought": "dry", "rain": "rain", "heat": "heat", "flood": "rain"}
STRONG = 80                    # worse than this share of the places: written as a reason


def value(code: str, key: str) -> float | None:
    """The measured or estimated number itself."""
    if key == "flood":
        f = ins.flood(code)
        return f and f["pct"]
    return rm.value(rm.record(code), key)


def text(key: str, v: float) -> str:
    if key == "flood":
        return f"{v:.1f} % of the land"
    return f"{v:,g} {rm.RISKS[key][2]}".strip()


@lru_cache(maxsize=16)
def compared(country: str) -> dict[str, dict[str, float]]:
    """{code: {risk: share of the other places with a smaller problem, 0-100}}"""
    codes, out = rm.codes(country), {c: {} for c in rm.codes(country)}
    for k in NAMES:
        bad = {c: (-v if k == "drought" else v) for c in codes if (v := value(c, k)) is not None}      # little rain is worse
        order = sorted(bad.values())
        for c, v in bad.items():
            out[c][k] = 100 * bisect_left(order, v) / max(len(order) - 1, 1)
    return out


def score(code: str, key: str | None, country: str) -> float | None:
    got = compared(country)[code]
    return got.get(key) if key else sum(got.values()) / len(got) if got else None


def rank(country: str, question: str, codes: list[str] | None = None) -> list[dict]:
    """[{code, score, value, also: other risks where this place is among the worst}], the place to start with first."""
    key, codes = QUESTIONS[question], codes or list(rm.codes(country))
    if key == "now":
        return [{"code": c, "score": 100 * ins.reading(c)[1] / 3, "value": None, "also": []} for c in ins.ranked(country) if c in set(codes) and ins.reading(c)[1]]
    got, out = compared(country), []
    for c in codes:
        x = score(c, key, country)
        if x is not None:
            also = sorted((k for k, v in got[c].items() if v >= STRONG and k != key), key=lambda k: -got[c][k])
            out.append({"code": c, "score": x, "value": value(c, key) if key else None, "also": also})
    return sorted(out, key=lambda r: (-r["score"], r["code"]))


def close(rows: list[dict], n: int, key: str | None) -> int:
    """How many places after the cut are nearly the same as the last chosen one. The app must not hide that."""
    if n >= len(rows) or key == "now":
        return 0
    last = rows[n - 1]
    if key:
        return sum(abs(r["value"] - last["value"]) <= .03 * abs(last["value"]) for r in rows[n:])
    return sum(last["score"] - r["score"] <= 1 for r in rows[n:])


def middle(country: str, key: str) -> float:
    return median(v for c in rm.codes(country) if (v := value(c, key)) is not None)


def main_key(row: dict, key: str | None, country: str) -> str:
    """The risk whose actions come first in this place."""
    return key or max(compared(country)[row["code"]].items(), key=lambda x: x[1])[0]


def districts(rows: list[dict]) -> list[tuple[str, int]]:
    return Counter(areas.info(r["code"])["district"].split(" (")[0] for r in rows).most_common()
