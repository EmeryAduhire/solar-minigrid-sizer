"""Business plan arithmetic: does what the farmer plans bring income or loss? No screen code here.

A plan: {'sales': [{'what', 'qty', 'unit', 'price', 'lost' (%), 'month'}], 'costs': [{'what', 'amount', 'month'}],
         'months', 'equipment', 'equipment_years', 'own_days', 'day_wage', 'cash', 'loan', 'loan_rate' (% a year)}
Months count from the start of the plan (1 = first month). One currency for everything.
"""
from __future__ import annotations

import datetime as dt
import math

import crop_inputs as ci

BAD = {"price": .8, "qty": .8, "cost": 1.1}                  # the bad season used for the answer: said on the page
STEPS = (.7, .8, .9, 1.0, 1.1, 1.2)
MAX_MONTHS = 36


def num(x, default: float = 0.0) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) else default


def month(x, months: int) -> int:
    return int(min(max(num(x, months), 1), months))


def result(p: dict, price: float = 1.0, qty: float = 1.0, cost: float = 1.0) -> dict:
    """Income, costs and profit; the three factors are for "what if". Equipment, interest and own work do not change with them."""
    n = int(p["months"])
    income = sum(max(num(s["qty"]), 0) * qty * (1 - min(max(num(s.get("lost")), 0), 100) / 100) * max(num(s["price"]), 0) * price for s in p["sales"])
    costs = sum(max(num(c["amount"]), 0) for c in p["costs"]) * cost
    wear = num(p["equipment"]) / max(num(p["equipment_years"], 1), 1) * n / 12
    interest = num(p["loan"]) * num(p["loan_rate"]) / 100 * n / 12
    own = num(p["own_days"]) * num(p["day_wage"])
    spent = costs + wear + interest
    return {"income": income, "costs": costs, "wear": wear, "interest": interest, "own": own, "spent": spent,
            "profit": income - spent, "after_own": income - spent - own}


def verdict(p: dict) -> str:
    """'empty', 'loss', 'risky' (a bad season turns it into a loss) or 'good'. Own unpaid work is not in it."""
    r = result(p)
    if not r["income"] and not r["spent"]:
        return "empty"
    if r["profit"] <= 0:
        return "loss"
    return "good" if result(p, **BAD)["profit"] > 0 else "risky"


def break_even(p: dict) -> dict:
    """How far the income can fall before the plan loses money, and for each product the price that only pays the costs."""
    r = result(p)
    if not r["income"]:
        return {"share": None, "rows": []}
    k = r["spent"] / r["income"]
    rows = [{"what": s["what"], "unit": s["unit"], "price": num(s["price"]), "min_price": num(s["price"]) * k, "min_qty": num(s["qty"]) * k, "qty": num(s["qty"])}
            for s in p["sales"] if num(s["qty"]) > 0 and num(s["price"]) > 0]
    return {"share": 1 - k, "rows": rows}


def grid(p: dict) -> list[list[float]]:
    """Profit for every price (columns) and harvest (rows) in STEPS."""
    return [[result(p, price=a, qty=b)["profit"] for a in STEPS] for b in STEPS]


def cash(p: dict) -> list[dict]:
    """Money in hand at the end of each month. Equipment is paid in month 1; the loan and its interest at the end."""
    n = int(p["months"])
    inn, out = [0.0] * (n + 1), [0.0] * (n + 1)
    for s in p["sales"]:
        one = {**p, "sales": [s]}
        inn[month(s.get("month"), n)] += result(one)["income"]
    for c in p["costs"]:
        out[month(c.get("month"), n)] += max(num(c["amount"]), 0)
    out[1] += num(p["equipment"])
    hand, rows = num(p["cash"]) + num(p["loan"]), []
    for m in range(1, n + 1):
        low = hand - out[m]                                 # costs come before the sales of the same month
        hand = low + inn[m]
        back = num(p["loan"]) + result(p)["interest"] if m == n else 0.0
        hand -= back
        rows.append({"month": m, "in": inn[m], "out": out[m] + back, "hand": hand, "low": min(low, hand)})
    return rows


def short_of(p: dict) -> tuple[float, int] | None:
    """(money missing, month) when the cash is not enough, else None."""
    worst = min(cash(p), key=lambda r: r["low"])
    return (-worst["low"], worst["month"]) if worst["low"] < -.5 else None


def from_crop(crop: str, area_m2: float, fx: float) -> dict:
    """Sales, costs and length of a plan from the crop budget (typical quantities and prices, in the local currency)."""
    b = ci.BOOK[crop]
    r = ci.boq(crop, area_m2, dt.date(2026, 1, 1), None, 0.0)
    first = min(min(it.days) for it in b.items)

    def at(day: int) -> int:
        return (day - first) // 30 + 1
    n = min(at(b.season_days), MAX_MONTHS)
    costs = [{"what": cat, "amount": float(round(v * fx)), "month": min(n, at(min(min(it.days) for it in b.items if it.cat == cat)))}
             for cat, v in r["by_cat"].items()]
    return {"sales": [{"what": crop, "qty": float(r["harvest_kg"]), "unit": "kg", "price": round(b.price_kg * fx, 2), "lost": 10.0, "month": n}],
            "costs": costs, "months": n}
