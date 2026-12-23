"""Should I plant this? One clear answer for one field: yes, be careful, or no. Pure functions, no screen, no internet.

It joins what the app already knows: climate and soil of the place (risk_maps), quantities and costs (crop_inputs), market prices (market_prices).
The rules are fixed and are shown on the page:
  no       the climate or soil does not fit (score below 40 of 100), or even a good harvest does not pay the costs, or rice without water
  careful  the fit is only fair or not known, or the usual harvest of a small farm would lose money, or there is not enough money for this field
  yes      nothing of this
"""
from __future__ import annotations

import datetime as dt

import crop_inputs as ci
import market_prices as mp
import risk_maps as rm

# the same crop in the budget and in the climate table; the others have no climate numbers here
CLIMATE = {"Irish potatoes": "Irish potatoes", "Maize (hybrid)": "Maize", "Beans (bush)": "Beans", "Tomato (open field)": "Tomato", "Cabbage": "Cabbage",
           "Onion (bulb)": "Onion", "Sweet potatoes": "Sweet potatoes", "Rice (lowland, transplanted)": "Rice (irrigated)", "Soybeans": "Soya beans",
           "Sorghum": "Sorghum", "Wheat": "Wheat", "Cassava": "Cassava", "Groundnuts": "Groundnuts"}
KEEPS = ("Maize (hybrid)", "Beans (bush)", "Soybeans", "Sorghum", "Wheat", "Groundnuts", "Rice (lowland, transplanted)")      # dry crops that can be stored
SOLD = .9                      # one tenth of the harvest is lost or spoiled before it is sold
FARM_GATE = {"Retail": .7, "Wholesale": .9}      # what a farmer is counted to get of the market price: a careful guess, said on the page
# Small farms in Rwanda, Season A 2025: maize 1.9 t/ha, beans 0.704 t/ha, Irish potatoes 8.7 t/ha (MINAGRI, annual report 2024-2025).
# That is 38, 47 and 43 % of the good harvest in crop_inputs. The same share is used for every crop and country: an assumption, said on the page.
USUAL = .45
RICE = "Rice (lowland, transplanted)"
FAIR, GOOD = .4, .6            # limits of the climate score (the same words as in risk_maps.FIT)
PREPARE = 14                   # days needed to prepare the land


def price(country: str, crop: str, fx: float) -> tuple[float, dict | None]:
    """(a careful price for one kg in the local currency, the market price it was compared with)."""
    typical, now = ci.BOOK[crop].price_kg * fx, mp.latest(country, crop)
    if now:
        typical = min(typical, now["price"] * FARM_GATE[mp.kind(country)])
    return (round(typical) if typical >= 20 else round(typical, 2)), now


def fit(crop: str, code: str | None, water: bool) -> list[dict] | None:
    """How the climate and soil fit for each planting month; None when the app has no numbers for this crop or place."""
    return rm.fit_by_month(CLIMATE[crop], code, water) if code and crop in CLIMATE else None


def when(crop: str, months: list[dict] | None, today: dt.date, water: bool = False) -> list[dt.date]:
    """The next good days to plant, soonest first, one for each good month of the coming year. Time for the land, the nursery and lime is counted."""
    lead = max(PREPARE, -min(min(it.days) for it in ci.BOOK[crop].items))
    if months and any(m["why"] == "soil too acid" for m in months):
        lead = max(lead, -min(ci.LIME.days))
    start, days, ok = today + dt.timedelta(days=lead), [], list(range(12))
    if months:
        best = max(m["score"] for m in months)
        rising = [] if water else [i for i, m in enumerate(months) if m["up"]]            # without watering, plant when the rains start
        top = max((months[i]["score"] for i in rising), default=0)
        if rising and top >= best - .2:
            ok = []
            for first in (i for i in rising if (i - 1) % 12 not in rising):                     # each rainy season by itself: a second good season counts too
                run = [first]
                while (run[-1] + 1) % 12 in rising and len(run) < 12:
                    run.append((run[-1] + 1) % 12)
                peak = max(months[i]["score"] for i in run)
                if peak >= min(GOOD, top):
                    ok += [i for i in run if months[i]["score"] >= peak - .1]
        else:
            ok = [i for i in ok if months[i]["score"] >= best - .1]
    for k in range(12):
        m = start.month - 1 + k
        d = dt.date(start.year + m // 12, m % 12 + 1, 1) if k else start
        if d.month - 1 in ok:
            days.append(d)
    return days


def decide(country: str, code: str | None, crop: str, area_m2: float, today: dt.date, fx: float, price_kg: float, water: bool = False,
           family: bool = True, money: float = 0) -> dict:
    """Everything the page, the paper and the message say. Money in the local currency; family = nobody is paid for the work."""
    book, months = ci.BOOK[crop], fit(crop, code, water)
    days = when(crop, months, today, water)
    plant = days[0]
    here = months[plant.month - 1] if months else None
    lime = bool(here) and here["why"] == "soil too acid"
    r = ci.boq(crop, area_m2, plant, None, 0.0, acid_soil=lime, price_kg=price_kg / fx)
    cost = sum(x["Amount (USD)"] for x in r["rows"] if not (family and x["Category"] == ci.LABOUR)) * fx
    kg = r["harvest_kg"]
    income = kg * SOLD * price_kg
    good, usual = income - cost, income * USUAL - cost
    short = max(cost - money, 0) if money else 0
    score = here["score"] if here else None
    dry = crop == RICE and not water
    if (score is not None and score < FAIR) or good <= 0 or dry:
        answer = "no"
    elif score is None or score < GOOD or usual < 0 or short:
        answer = "careful"
    else:
        answer = "yes"
    season = mp.season(country, crop)
    season = season if season and season["clear"] else None
    harvest = r["harvest"]
    return {"crop": crop, "area_m2": area_m2, "answer": answer, "score": score, "dry": dry, "why": here["why"] if here else "", "plant": plant, "harvest": harvest, "days": days,
            "cost": cost, "kg": kg, "price": price_kg, "income": income, "good": good, "usual": usual, "short": short,
            "can_plant_m2": area_m2 * money / cost if short else area_m2, "back_kg": cost / (price_kg * SOLD) if price_kg else None,
            "work_days": r["labour_days"], "day_pay": usual / r["labour_days"] if family and r["labour_days"] else None, "family": family, "water": water,
            "sell": None if not season else "good" if harvest.month - 1 in season["best"] else "low" if harvest.month - 1 in season["low"] else "middle",
            "best_months": season["best"] if season else [], "keeps": crop in KEEPS, "lime": lime, "rows": r["rows"], "schedule": r["schedule"], "spacing": book.spacing,
            "fits_better": next((d for d in days[1:] if here and months[d.month - 1]["score"] >= here["score"] + .15), None),
            "better_day": next((d for d in days[1:] if season and (d + dt.timedelta(days=book.season_days)).month - 1 in season["best"]), None)}


def reasons(x: dict) -> list[str]:
    """Which of the rules decided, in order of weight. Empty for a yes."""
    out = []
    if x["dry"]:
        out.append("dry")
    if x["score"] is None:
        out.append("unknown")
    elif x["score"] < GOOD:
        out.append("place")
    if x["good"] <= 0:
        out.append("loss")
    elif x["usual"] < 0:
        out.append("bad")
    if x["short"]:
        out.append("money")
    return out


def others(country: str, code: str | None, area_m2: float, today: dt.date, fx: float, water: bool, family: bool, money: float, not_this: str = "") -> list[dict]:
    """Up to three other crops for the same field, each the best in one thing: [{label, ...decide()}].
    Only crops whose climate is known and good here, that do not lose money with the usual harvest and that the farmer can pay."""
    if not code:
        return []
    pool = [x for c in CLIMATE if c != not_this
            and (x := decide(country, code, c, area_m2, today, fx, price(country, c, fx)[0], water, family, money))["answer"] == "yes"]
    out: dict[str, dict] = {}
    for label, key in (("Safest", lambda x: x["cost"] / x["income"]), ("Most money left", lambda x: -x["usual"]), ("Least money to start", lambda x: x["cost"])):
        rest = [x for x in pool if x["crop"] not in out]
        if rest:
            x = min(rest, key=key)
            out[x["crop"]] = {**x, "label": label}
    return list(out.values())


def result(x: dict, key: str) -> tuple[str, float]:
    """(name, amount) of the money left with the "usual" or the "good" harvest; a loss is called a loss, not a negative number."""
    return (f"Money left, {key} harvest" if x[key] >= 0 else f"You lose, {key} harvest"), abs(x[key])


def _verb(kind: str, day: int) -> str:
    return {"Seed": "Plant" if day >= 0 else "Sow in the nursery", "Soil": "Spread", "Fertiliser": "Give", "Crop protection": "Look for pests and disease; spray only if needed",
            "Harvest": "", ci.LABOUR: "Work"}.get(kind, "")


def steps(x: dict, n: int = 0) -> list[dict]:
    """The work of the season in order, one line for each job: [{date, do, what, amount}]."""
    out, seen = [], set()
    for s in x["schedule"]:
        if s["category"] == "Materials" or (s["task"], s["category"] == "Crop protection") in seen:
            continue
        if s["category"] == "Crop protection":
            seen.add((s["task"], True))                     # only the first spray; the rest depends on what is seen in the field
        out.append({"date": s["date"], "do": _verb(s["category"], s["day"]), "what": s["task"], "amount": s["amount"]})
    return out[:n] if n else out


def shopping(x: dict, fx: float) -> list[dict]:
    """What to buy, without work."""
    return [{"what": r["Item"], "qty": r["Quantity"], "unit": r["Unit"], "cost": r["Amount (USD)"] * fx} for r in x["rows"] if r["Category"] != ci.LABOUR]
