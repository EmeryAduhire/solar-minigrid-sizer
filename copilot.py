"""The thinking behind the AI centre: farm facts for the AI, a check of its numbers, the risk radar, "what if" and the weekly report.

No page code and no internet here. Radar, "what if" and report are fixed rules on the farm's own records, the forecast and the saved satellite
and climate data; the AI is not used for them. A part without data says so (level None): it is never shown as safe.
"""
from __future__ import annotations

import copy
import datetime as dt
import re

import areas
import crop_inputs as ci
import farm_climate as fc
import farm_mgmt as fm
import farm_records as fr
import farm_twin
import hazards
import insight as ins
import market_prices as mp
import risk_maps as rm
from farm_records import growing, spot

LEVELS = ["No warning", "Keep an eye on it", "Act this week", "Act now"]
# key: (name, symbol, why it matters)
PARTS = {
    "weather": ("Weather", "rainy", "Heavy rain, wind or heat can break plants, wash away fertiliser and spoil a harvest in one day."),
    "water": ("Water", "water_drop", "Without enough water plants stop growing. The loss is largest when they flower."),
    "plants": ("Plants", "potted_plant", "Weak or sick plants give less, and a disease can pass to the next plot."),
    "soil": ("Soil and flood", "landslide", "Soil that is washed away does not come back, and standing water kills roots."),
    "work": ("Work", "task_alt", "Late weeding, spraying or harvesting costs more yield than most other mistakes."),
    "stock": ("Inputs in store", "inventory_2", "A task stops when the seed, fertiliser or spray is not there on the day."),
    "money": ("Money", "payments", "A plan can look good and still lose money when a price or a cost changes a little."),
    "rotation": ("Crop rotation", "autorenew", "The same crop family again and again feeds the same diseases in the soil.")}
EMPTY = {"weather": "The forecast is not answering now. Try again in a few minutes.", "water": "There is no rain and climate data for this place.",
         "plants": "No clear satellite picture and no plant check yet.", "soil": "No slope is known for the plots and there is no map data for this place.",
         "work": "Write your tasks in Farm management.", "stock": "Write what you have in store in Farm management.",
         "money": "Add a crop plan in Farm management.", "rotation": "Add the crop plans of two seasons in Farm management."}


# ---------------- facts for the AI, without names ----------------
def masked(book: dict) -> dict:
    """A copy for the AI: plots become PLOT1, PLOT2…, and the names of the farm, the owner and the workers are left out."""
    b = copy.deepcopy(book)
    code = {p.get("name"): f"PLOT{i}" for i, p in enumerate(b["plots"], 1)}
    people = sorted({str(w.get("name")).strip() for w in b["workers"] if len(str(w.get("name") or "").strip()) > 2}, key=len, reverse=True)

    def clean(x):
        for n in people:
            x = re.sub(rf"\b{re.escape(n)}\b", "a worker", str(x or ""), flags=re.I)
        return x
    b["farm"].update(name="My farm", owner="")
    for p in b["plots"]:
        p["name"], p["notes"] = code[p.get("name")], ""
    for key in ("crop_plans", "history", "disease_reports"):
        for x in b.get(key, []):
            x["plot"] = code.get(x.get("plot"), "another plot")
    for x in b.get("inspections") or []:
        x.update(plot=code.get(x.get("plot"), "another plot"), by="", note="")
    for x in b.get("watering") or []:
        x["note"] = ""
    for x in b.get("satellite", []):
        m = re.fullmatch(r"Plot (.*) (\(.*)", str(x.get("field", "")), re.S)
        x["field"] = f"Plot {code[m[1]]} {m[2]}" if m and m[1] in code else ""
    for t in b["tasks"]:
        t["task"], t["worker"], t["notes"] = clean(t.get("task")), "x" if t.get("worker") else "", ""
    b["workers"] = []
    return b


def hide(text: str, book: dict | None) -> str:
    """The person's own words, with the names of plots changed to the codes the AI knows."""
    for i, p in enumerate((book or {}).get("plots", []), 1):
        n = str(p.get("name") or "").strip()
        if n:
            text = re.sub(rf"\b{re.escape(n)}\b" if len(n) > 2 else rf"\b(?:plot|parcelle|umurima)\s+{re.escape(n)}\b", f"PLOT{i}", text, flags=re.I)
    return text


def names(text: str, book: dict | None) -> str:
    """The answer, with the codes changed back to the names of the plots."""
    plots = (book or {}).get("plots", [])

    def back(m):
        i = int(m[1])
        return f"“{plots[i - 1].get('name')}”" if 0 < i <= len(plots) else m[0]
    return re.sub(r"\bPLOT[- ]?(\d{1,3})\b", back, text) if plots else text


def facts(book: dict, boqs: dict, days: list[dict], today: dt.date, code: str | None, country: str) -> str:
    """The farm in short lines for the AI. Give it a masked book."""
    cur, m = book["farm"].get("currency", "USD"), lambda v: f"{fm.num(v):,.0f}"  # noqa: E731
    out = [f"FARM BOOK of this person (today {today:%d %b %Y}, money in {cur}). PLOT1, PLOT2… are codes of plots: write them exactly like this."]
    for r in farm_twin.state(book, boqs, days, today):
        out.append(f"- {r['name']}: {r['area_m2']:,.0f} m²" + (f", soil {r['soil']}" if r["soil"] else "") + (f", slope {r['slope']:g} %" if r["slope"] else "")
                   + (f"; {r['crop']}, day {r['day']} of {r['days']}, harvest from {r['harvest']:%d %b %Y}, planned {m(r['kg'])} kg" if r["crop"] else "; no crop now")
                   + (f"; water this week {r['water_m3']:g} m³" if r["water_m3"] is not None else "") + (f"; {r['late']} late tasks" if r["late"] else ""))
    a = fm.task_alerts(book, today, 14)
    for label, rows in (("Late tasks", a["overdue"]), ("Tasks of the next 14 days", a["soon"])):
        if rows:
            out.append(f"{label} ({len(rows)}): " + "; ".join(f"{t['task']} {fm.d(t['due']):%d %b}" + (f" {t['how_much']}" if t.get("how_much") else "") for t in rows[:12]))
    for x in fr.water_state(book, boqs, today):
        if x["level"] is not None:
            out.append(f"Water log, {x['crop']} on {x['plot']}, last {x['days']} days: given {x['given']:g} m³, usual need {x['need']:g} m³")
    for x in fr.last_checks(book).values():
        got = "; ".join(f["what"] for f in fr.findings(x)) or "nothing wrong"
        out.append(f"Field check of {x['plot']} on {fm.d(x['date']):%d %b %Y}: {got}")
    mark = fr.score(book, boqs, today)
    if mark["total"] is not None:
        out.append(f"Farm score {mark['total']} of 100 (average of: " + ", ".join(f"{p['name']} {p['points']}" for p in mark["parts"] if p["points"] is not None) + ")")
    if days:
        out.append("Forecast (rain mm / highest °C / gusts km/h): " + "; ".join(f"{fm.d(x['date']):%d %b} {x['rain']:.0f}/{x['tmax']:.0f}/{x['gust']:.0f}" for x in days[:10]))
    buy = to_buy(book, today)
    if buy:
        out.append("To buy for the next 30 days: " + "; ".join(f"{r['Item']} {r['To buy now']:g} {r['Unit']}" for r in buy[:12]))
    if book["crop_plans"]:
        t = fm.totals(book, boqs)
        out.append(f"Money, whole farm: planned cost {m(t['planned_cost'])}, planned income {m(t['planned_income'])}, spent so far {m(t['actual_cost'])}, earned so far {m(t['income'])}")
        for p in book["crop_plans"][-8:]:
            r = boqs.get(p["id"])
            if r:
                out.append(f"- {p['crop']} on {p['plot']}, {p.get('season')}: planned harvest {m(r['harvest_kg'])} kg, cost {m(r['total'])}, income {m(r['income'])}, profit {m(r['profit'])}, "
                           f"price {fm.num(p.get('price_kg')):g} per kg, {p.get('watering')}")
    out.append("Risk radar by fixed rules: " + "; ".join(f"{x['name']}: {LEVELS[x['level']]}" + (f" ({x['signs'][0]['what']})" if x["signs"] else "")
                                                         for x in radar(book, boqs, days, today, code, country) if x["level"] is not None))
    return "\n".join(out)


# ---------------- are the numbers of the answer in the data? ----------------
_NUM = re.compile(r"(?<![\w.,])(\d{1,3}(?:[,\u00a0\u202f ]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)(?![\d])\s*(%|°\s?C|[A-Za-zµ]{1,7}[²³23]?)?")
_UNITS = {"kg", "g", "t", "ton", "tons", "tonne", "tonnes", "l", "litre", "litres", "liter", "liters", "ml", "m", "km", "cm", "mm", "m2", "m²", "m3", "m³", "ha", "kw", "kwp", "kwh", "%",
          "usd", "bags", "sacs", "bag"} | {c.lower() for c in ("RWF", "MWK", "KES", "UGX", "TZS", "BIF", "ETB", "SSP", "DJF", "ERN", "FRW")}


def _values(s: str) -> set[float]:
    """'1,234.5', '1 234,5' or '0,85': every way to read it."""
    s = re.sub(r"[\u00a0\u202f ]", "", s)
    out = set()
    for x in (s.replace(",", ""), s.replace(",", ".") if s.count(",") == 1 else ""):
        try:
            out.add(float(x))
        except ValueError:
            pass
    return out


def new_numbers(answer: str, *known: str) -> list[str] | None:
    """Numbers of the answer that are not in the known texts. None = the answer has no number worth checking.
    Small counts without a unit ("3 times") and the numbers of a list are left out."""
    have = {v for text in known for m in re.finditer(r"\d[\d,.\u00a0\u202f]*\d|\d", text) for v in _values(m[0])}
    have |= {v for text in known for m in _NUM.finditer(text) for v in _values(m[1])}
    seen, new = 0, []
    for m in _NUM.finditer(re.sub(r"(?m)^\s*\d{1,2}[.)]\s", "", answer)):
        unit = (m[2] or "").replace(" ", "")
        real = unit.lower() in _UNITS or unit.upper() == "°C"
        got = _values(m[1])
        if not real and all(v <= 12 and v == int(v) for v in got):
            continue
        seen += 1
        if not any(abs(a - b) <= max(.006 * abs(b), 1e-9) for a in got for b in have):
            new.append(m[1] + (f" {unit}" if real else ""))
    return list(dict.fromkeys(new)) if seen else None


# ---------------- risk radar ----------------
def to_buy(book: dict, today: dt.date) -> list[dict]:
    return [r for r in fm.stock_report(book, today) if r["To buy now"] > 0]


def _dates(ds: list[str]) -> str:
    a, b = fm.d(ds[0]), fm.d(ds[-1])
    return f"{a:%d %b %Y}" if a == b else f"{a:%d %b %Y} – {b:%d %b %Y}"


def words(where: list[str], tr=str) -> str:
    """The places of a sign as one text; crop and plot are translated one by one."""
    return ", ".join(" · ".join(tr(y) for y in x.split(" · ")) for x in where)


def rainfed(p: dict) -> bool:
    return str(p.get("watering", "")).startswith("Rain only")


def radar(book: dict, boqs: dict, days: list[dict], today: dt.date, code: str | None, country: str) -> list[dict]:
    """[{key, name, symbol, why, level 0-3 or None, signs: [{level, what, where (list), next}]}], the most urgent first."""
    signs: dict[str, list] = {k: [] for k in PARTS}
    known = dict.fromkeys(PARTS, False)

    def add(part, level, what, where=(), then=""):
        signs[part].append({"level": level, "what": what, "where": [x for x in ([where] if isinstance(where, str) else where) if x], "next": then})
    alerts = hazards.alerts(days) if days else []
    heavy = next((a for a in alerts if a["kind"] == "rain"), None)
    dry = next((a for a in alerts if a["kind"] == "dry"), None)
    now, info = growing(book, boqs, today), areas.info(code) if code else None
    area = f"{info['sector']}, {info['district']}" if info else ""

    # weather
    known["weather"] = bool(days)
    for a in alerts:
        if a["kind"] != "dry":
            add("weather", a["level"] + 1, a["text"], _dates(a["dates"]), hazards.ACTIONS[a["kind"]][1][0])
    clash = fm.weather_task_risks(book, days, today)
    if clash:
        add("weather", 1, f"Planned tasks that do not fit the forecast: {len(clash)}.", [clash[0]["Task"], f"{fm.d(clash[0]['Due']):%d %b %Y}"], "Move these tasks to a better day in Farm management.")

    # water
    r = ins.rain(code) if code else None
    known["water"] = bool(days or r)
    only_rain = [p for p, x in now if rainfed(p) and x["harvest"] > today]
    where = list(dict.fromkeys(map(spot, only_rain[:4])))
    if dry:
        add("water", min(dry["level"] + bool(only_rain), 3), dry["text"], where or _dates(dry["dates"]), hazards.ACTIONS["dry"][1][1])
    if r and r["class"] is not None and r["class"] <= 1:
        add("water", 2 if r["class"] == 0 or only_rain else 1, f"The last three months had {r['pct']} % of the normal rain.", area, ins.READINGS["early"][3][1])
    soon = {today.strftime("%b"), (today + dt.timedelta(30)).strftime("%b")}
    for p, x in now:
        if rainfed(p) and any(line.split(":")[0] in soon and "less than half" in line for line in fm.season_climate_risks(p, x)):
            add("water", 1, "In a usual year the rain of these weeks gives less than half of the water this crop needs.", spot(p), "Mulch now and prepare a way to water the plants when they flower.")

    for x in fr.water_state(book, boqs, today, days):
        known["water"] = known["water"] or x["level"] is not None
        if x["level"]:
            add("water", x["level"], x["what"], x["name"], x["next"])

    # plants
    for x, got in fr.open_findings(book, today):
        for f in got:
            part = {"weeds": "work", "soil": "water" if x["soil"] == "Dry" else "soil"}.get(f["key"], "plants")
            add(part, f["level"], f["what"], spot(x), f["next"])
    old = fr.not_checked(book, boqs, today) if book.get("inspections") else []
    if old:
        add("plants", 1, f"Plots that nobody checked in the last two weeks: {len(old)}.", [str(p) for p, _ in old[:4]], "Walk through these plots this week and fill in the field check.")
    seen = ins.plants(code) if code else None
    plots = farm_twin.state(book, boqs, days, today)
    known["plants"] = bool(seen or any(x["sat"] and not x["old"] for x in plots) or book.get("disease_reports") or book.get("inspections"))
    for z in book.get("disease_reports", []):
        if z.get("status") == "Suspected" and fm.d(z.get("date")) and 0 <= (today - fm.d(z["date"])).days <= 21:
            add("plants", 2, f"Possible {z['problem']} seen on a photo.", spot(z), "Look at ten plants in different corners, take away sick leaves and ask the extension officer.")
    for x in plots:
        if x["sat"] and not x["old"] and x["sat"].get("level") == "watch" and x["crop"]:
            add("plants", 2, "The satellite saw something unusual on this plot.", x["name"], "Walk to the weak corner of the plot: look for pests, dry soil and standing water.")
    if seen and seen["class"] <= 1:
        add("plants", 2 if seen["class"] == 0 else 1, f"Plants around the farm are {-seen['pct']} % less green than normal.", area, ins.READINGS[ins.reading(code)[0]][3][0])

    # soil and flood
    slopes = [(p.get("name"), fm.num(p.get("slope_pct"))) for p in book["plots"] if p.get("slope_pct") not in (None, "")]
    steep = [n for n, x in slopes if x >= farm_twin.STEEP]
    risk, wet = rm.risks(code) if rm.record(code) else None, ins.flood(code) if code else None
    known["soil"] = bool(slopes or risk)
    if steep:
        add("soil", 3 if heavy else 1, "Steep plots, and heavy rain is coming." if heavy else "Steep plots lose soil in heavy rain.", steep[:4], hazards.ACTIONS["erosion"][1][1 if heavy else 0])
    elif risk and risk["erosion"][1] >= 3 and not slopes:
        add("soil", 2 if heavy else 1, "Much of the land here is steep, so rain can carry the soil away.", area, hazards.ACTIONS["erosion"][1][0])
    if wet and wet["class"] >= 2:
        add("soil", 3 if heavy else 1, f"{wet['pct']:.0f} % of the land here was under water at times between 1984 and 2020.", area, hazards.ACTIONS["rain"][1][0])

    # work
    a = fm.task_alerts(book, today)
    known["work"] = bool(book["tasks"])
    if a["overdue"]:
        old = (today - fm.d(a["overdue"][0]["due"])).days
        add("work", 3 if len(a["overdue"]) >= 5 or old >= 14 else 2, f"Late tasks: {len(a['overdue'])}. The oldest waits {old} days.", a["overdue"][0]["task"], "Do the oldest task first, or cancel it if it is no longer needed.")
    for p, x in now:
        if x["harvest"] <= today:
            add("work", 3, "The crop should be ready to harvest.", spot(p), "Check if it is ripe, harvest on a dry day and write the kilograms down.")
    nobody = [t for t in a["soon"] if not str(t.get("worker") or "").strip()]
    if nobody and book["workers"]:
        add("work", 1, f"Tasks of this week without a worker: {len(nobody)}.", nobody[0]["task"], "Give each task to a person in Farm management.")

    # inputs
    known["stock"] = bool(book["stock_items"])
    have, week = fm.stock_levels(book), fm.needs(book, today, 7)
    first = [k for k, q in week.items() if q > have.get(k, 0) + 1e-9]
    later = [x["Item"] for x in to_buy(book, today) if x["Item"] not in first]
    if first:
        add("stock", 3, f"Inputs missing for the tasks of this week: {len(first)}.", first[:3], "Buy these first. The quantities are in the list “To buy” of the weekly report.")
    if later:
        add("stock", 2 if not first else 1, f"Inputs to buy in the next 30 days: {len(later)}.", later[:3], "Ask two sellers for the price and buy together with neighbours.")
    if any(v < -1e-9 for v in have.values()):
        add("stock", 1, "The store shows less than zero for an input.", next(k for k, v in have.items() if v < -1e-9), "A purchase was not written down: correct the stock.")

    # money
    known["money"] = any(boqs.values())
    open_ = [(p, x) for p in book["crop_plans"] if (x := boqs.get(p["id"])) and x["harvest"] + dt.timedelta(45) >= today]
    for p, x in open_:
        name = spot(p)
        if x["profit"] <= 0:
            add("money", 3 if x["plant"] > today else 2, "This crop plan loses money.", name, "Change the crop, the area or the inputs before you spend more. Try it in “What if”.")
        elif x["income"] * .64 <= x["total"] * 1.1:
            add("money", 1, "One bad season would turn this plan into a loss.", name, "Look for a buyer now and keep the biggest costs low. Try it in “What if”.")
        market = mp.latest(country, p["crop"]) if mp.currency(country) == book["farm"].get("currency") else None
        if market and not mp.is_old(market["month"], today) and fm.num(p.get("price_kg")) > market["price"]:
            add("money", 2, f"You planned {fm.num(p['price_kg']):,.0f} per kg, but the market price was {market['price']:,.0f}.", name, "Lower the price in your plan, or find a buyer who pays more.")
    over = [x for x in fm.budget(book, boqs) if x["Planned"] and x["Actual"] > 1.1 * x["Planned"]]
    if over:
        top = max(over, key=lambda x: x["Difference"])
        add("money", 2, f"More money was spent than planned: {top['Used %']} % of the budget.", top["Category"], "See what cost more, and correct the plan for the rest of the season.")

    # rotation
    known["rotation"] = any(len(x) > 1 for x in fm.crop_sequence(book).values())
    planned = {(p.get("plot"), str(p.get("plant"))[:7]): x for p, x in open_}
    for x in fm.rotation_check(book):
        crop = planned.get((x["Plot"], x["When"]))
        if x["Level"] == "🟢" or not crop:                   # an old season cannot be changed any more
            continue
        if crop["plant"] <= today:
            add("rotation", 1, x["Finding"], [str(x["Plot"])], "It is already planted: look for sick plants every week, and plant another crop family here next season.")
        else:
            add("rotation", 2 if x["Level"] == "🔴" else 1, x["Finding"], [str(x["Plot"]), str(x["When"])], x["Advice"])

    out = []
    for k, (name, symbol, why) in PARTS.items():
        rows = sorted(signs[k], key=lambda x: -x["level"])
        out.append({"key": k, "name": name, "symbol": symbol, "why": why, "signs": rows, "level": rows[0]["level"] if rows else 0 if known[k] else None})
    order = list(PARTS)
    return sorted(out, key=lambda x: (-(x["level"] if x["level"] is not None else -1), order.index(x["key"])))


# ---------------- what if ----------------
# Ky: how strongly the harvest falls when water is missing. FAO Irrigation and Drainage Paper 56, table 24; 1.0 where FAO gives no value (as it advises).
KY = {"Irish potatoes": 1.1, "Maize (hybrid)": 1.25, "Beans (bush)": 1.15, "Tomato (open field)": 1.05, "Cabbage": .95, "Onion (bulb)": 1.1, "Soybeans": .85, "Sorghum": .9,
      "Wheat": 1.15, "Groundnuts": .7, "Garden peas": 1.15, "Sweet pepper (open field)": 1.1, "Watermelon": 1.1}
CALM = {"rain": 0, "warm": 0.0, "price": 0, "cost": 0}


def driest(code: str | None) -> tuple[int, int, int] | None:
    """(change in %, mm of the driest year, mm of the average year) at this place, 2016-2025."""
    r = rm.record(code)
    if not r:
        return None
    mean = sum(r["years"]) / len(r["years"])
    return round(100 * (min(r["years"]) / mean - 1)), round(min(r["years"])), round(mean)


def cases(code: str | None) -> dict[str, dict]:
    """Ready examples for the sliders."""
    d = driest(code)
    rain = max(d[0], -60) if d else -30
    dry = {"A year as dry as the driest of 2016–2025 here": {**CALM, "rain": rain}} if d else {"30 % less rain": {**CALM, "rain": -30}}
    return {"My own numbers": {}, **dry, "Prices fall by 20 %": {**CALM, "price": -20}, "Inputs cost 15 % more": {**CALM, "cost": 15},
            "Everything at once": {"rain": rain, "warm": 1.0, "price": -20, "cost": 15}}


def served(r: dict) -> float:
    """Share of the crop's water that comes from useful rain, 0-1."""
    need = sum(m["crop_water_mm"] for m in r["climate_months"])
    return sum(min(m["useful_rain_mm"], m["crop_water_mm"]) for m in r["climate_months"]) / need if need else 1.0


def what_if(book: dict, clim: dict | None, lat: float, today: dt.date, rain: float = 0, warm: float = 0, price: float = 0, cost: float = 0) -> dict:
    """Every crop plan that is not finished, as planned and with the changes (rain, price, cost in %, warm in °C).
    Rain-fed crops lose harvest with FAO's yield response; watered crops keep their harvest but need more water."""
    fx = fm.num(book["farm"].get("fx"), 1.0) or 1.0
    other = fc.changed(clim, lat, rain, warm) if clim else None
    rows = []
    done = {h.get("plan_id") for h in book["harvests"]}
    for p in book["crop_plans"]:
        a = fm.plan_boq(p, clim, lat, fx)
        if not a or p["id"] in done or a["harvest"] < today:
            continue
        b, keep, short = fm.plan_boq(p, other, lat, fx), 1.0, None
        if clim and rainfed(p):
            ky = KY.get(p["crop"], 1.0)
            before, after = (max(1 - ky * (1 - served(x)), 0) for x in (a, b))
            short = round(100 * served(b))
            keep = min(after / before, 1.0) if before > .05 else 1.0 if after >= before else 0.0
        inc, out = a["income"] * keep * (1 + price / 100), a["total"] * (1 + cost / 100)
        rows.append({"crop": p["crop"], "plot": p["plot"], "rainfed": rainfed(p), "kg": a["harvest_kg"], "kg2": round(a["harvest_kg"] * keep), "income": a["income"], "income2": round(inc),
                     "cost": round(a["total"]), "cost2": round(out), "profit": round(a["income"] - a["total"]), "profit2": round(inc - out), "served": round(100 * served(a)) if clim else None,
                     "served2": short, "water": a["water"]["total_m3"] if a["water"] else 0, "water2": b["water"]["total_m3"] if b["water"] else 0})
    t = {k: sum(r[k] for r in rows) for k in ("kg", "kg2", "income", "income2", "cost", "cost2", "profit", "profit2", "water", "water2")}
    return {"rows": rows, "total": t, "room": round(100 * (1 - t["cost2"] / t["income2"])) if t["income2"] > 0 else None}


def meaning(w: dict, cur: str) -> list[tuple[str, str]]:
    """[(title, sentence)]: what happens, where, why, what next."""
    t, rows = w["total"], w["rows"]
    worst = min(rows, key=lambda r: r["profit2"] - r["profit"])
    lost = worst["profit2"] - worst["profit"]
    if t["profit2"] < 0:
        what = f"The farm would lose {cur} {-t['profit2']:,.0f}."
    else:
        what = f"The farm would earn {cur} {t['profit2']:,.0f} instead of {cur} {t['profit']:,.0f}." if t["profit2"] != t["profit"] else "The profit stays the same."
    out = [("What happens", what)]
    if lost < 0:
        out.append(("Where", f"{worst['crop']} ({worst['plot']}) loses the most: {cur} {-lost:,.0f}."))
    dry = [r for r in rows if r["rainfed"] and r["kg2"] < r["kg"]]
    more = t["water2"] - t["water"]
    if dry:
        r = min(dry, key=lambda r: r["kg2"] / max(r["kg"], 1))
        out.append(("Why", f"{r['crop']} has only rain. Useful rain would give {r['served2']} % of its water, so about {100 - 100 * r['kg2'] / max(r['kg'], 1):.0f} % of the harvest is lost."))
    elif more >= 1:
        out.append(("Why", f"The watered crops need {more:,.0f} m³ more water. The harvest stays only if you can give it."))
    elif lost < 0:
        out.append(("Why", "Lower prices or higher costs take the money, not the field."))
    if t["profit2"] <= 0:
        nxt = "Do not start with the full area. Plant the crop that still earns, and agree on a price with a buyer first."
    elif dry:
        nxt = "Plan water for the flowering weeks: a small tank, mulch, or an earlier variety. Compare it on the page “Water for a farm”."
    elif more >= 1:
        nxt = "Check if your well, tank and pump can give this extra water in the driest month."
    elif w["room"] is not None and w["room"] < 20:
        nxt = "There is little room left. Look for a buyer now and cut the biggest cost."
    else:
        nxt = "The plan can carry this. Keep some money aside and look again when the season starts."
    return [*out, ("What to do next", nxt)]


# ---------------- the week ----------------
def week(book: dict, boqs: dict, days: list[dict], today: dt.date, code: str | None, country: str) -> dict:
    """Everything for the weekly report: the last 7 days and the next 7 days."""
    ago = today - dt.timedelta(7)

    def last(x):
        return bool(fm.d(x)) and ago < fm.d(x) <= today
    a, w = fm.task_alerts(book, today), days[:7]
    stock, need = fm.stock_levels(book), fm.needs(book, today, 7)
    return {"from": today, "to": today + dt.timedelta(6), "radar": radar(book, boqs, days, today, code, country),
            "done": [t for t in book["tasks"] if t.get("status") == "Done" and last(t.get("done_on"))], "late": a["overdue"], "jobs": [t for t in a["soon"] if fm.d(t["due"]) < today + dt.timedelta(7)],
            "clash": [x for x in fm.weather_task_risks(book, w, today)],
            "rain": sum(x["rain"] for x in w) if w else None, "days": w, "wettest": max(w, key=lambda x: x["rain"]) if w else None, "hottest": max(w, key=lambda x: x["tmax"]) if w else None,
            "water": [(r["name"], r["crop"], r["water_m3"]) for r in farm_twin.state(book, boqs, days, today) if r["water_m3"]],
            "buy": to_buy(book, today), "buy_now": {k for k, q in need.items() if q > stock.get(k, 0) + 1e-9},
            "earned": sum(fm.num(x.get("amount")) for x in book["income"] if last(x.get("date"))), "spent": sum(x["amount"] for x in fm.actual_costs(book) if last(x["date"])),
            "harvest": sum(fm.num(x.get("harvested_kg")) for x in book["harvests"] if last(x.get("date"))), "currency": book["farm"].get("currency", "USD")}


def first_jobs(w: dict, n: int = 3) -> list[dict]:
    """The most urgent signs of the radar, one for each part."""
    return [{**x["signs"][0], "part": x["name"], "why": x["why"]} for x in w["radar"] if x["level"]][:n]


def week_tables(w: dict, name: str, period: str, tr=str) -> dict[str, list[dict]]:
    """{sheet: rows} of the weekly report for Excel. Dates are real dates, amounts are numbers."""
    cur, state = w["currency"], lambda lv: "No data" if lv is None else LEVELS[lv]
    late = {id(t) for t in w["late"]}
    top = [{"No.": i, "Part": x["part"], "What": x["what"], "About": words(x["where"], tr), "Why it matters": x["why"], "What to do next": x["next"]} for i, x in enumerate(first_jobs(w), 1)]
    summary = [("Farm", name), ("Week", period), ("Late tasks", len(w["late"])), ("Tasks this week", len(w["jobs"])), ("Tasks done in the last 7 days", len(w["done"])),
               ("Rain, next 7 days (forecast), mm", round(w["rain"], 1) if w["rain"] is not None else "No data"), ("Inputs to buy", len(w["buy"])),
               (f"Earned in the last 7 days ({cur})", round(w["earned"], 2)), (f"Spent in the last 7 days ({cur})", round(w["spent"], 2)), ("Harvest in the last 7 days (kg)", round(w["harvest"], 1))]
    return {"Summary": [{"Item": a, "Value": b} for a, b in summary], "First things": top,
            "Risk radar": [{"Part": x["name"], "State": state(x["level"]), "Sign": z["what"], "About": words(z["where"], tr), "What to do next": z["next"]}
                           for x in w["radar"] for z in (x["signs"] or [{"what": EMPTY[x["key"]] if x["level"] is None else "–", "where": [], "next": ""}])],
            "Tasks": [{"Date": fm.d(t["due"]), "Task": t["task"], "How much": t.get("how_much") or "", "Worker": t.get("worker") or "", "State": "Late" if id(t) in late else "This week"}
                     for t in [*w["late"], *w["jobs"]]],
            "Water": [{"Plot": p, "Crop": c, "Water this week (m³)": v} for p, c, v in w["water"]],
            "To buy": [{"Item": r["Item"], "Quantity": r["To buy now"], "Unit": r["Unit"], "In stock": r["In stock"], "When": "This week" if r["Item"] in w["buy_now"] else "Later"} for r in w["buy"]],
            "Weather": [{"Date": fm.d(x["date"]), "Rain (mm)": round(x["rain"], 1), "Highest temperature (°C)": round(x["tmax"], 1), "Strongest gust (km/h)": round(x["gust"])} for x in w["days"]],
            "Weather and tasks": [{"Date": fm.d(x["Due"]), "Task": x["Task"], "Weather risk": x["Weather risk"]} for x in w["clash"]]}


def week_text(w: dict, name: str, period: str, tr=str) -> str:
    """Short text for a WhatsApp group."""
    day = lambda x: tr(f"{fm.d(x):%d %b %Y}")  # noqa: E731
    out = [f"*{name}*", period]
    top = first_jobs(w)
    if top:
        out += ["", f"*{tr('First things this week')}*", *(f"{i}. {tr(x['what'])} {tr(x['next'])}" for i, x in enumerate(top, 1))]
    if w["late"] or w["jobs"]:
        out += ["", f"*{tr('Tasks')}*", *(f"- {tr('Late')}: {tr(t['task'])}" for t in w["late"][:4]), *(f"- {day(t['due'])}: {tr(t['task'])}" for t in w["jobs"][:8])]
    if w["rain"] is not None:
        out += ["", f"{tr('Rain, next 7 days (forecast)')}: {w['rain']:.0f} mm"]
    if w["water"]:
        out.append(f"{tr('Water to give this week')}: " + ", ".join(f"{p} {v:,.1f} m³" for p, _, v in w["water"]))
    need = [r for r in w["buy"] if r["Item"] in w["buy_now"]]
    if need:
        out.append(f"{tr('Buy this week')}: " + ", ".join(f"{tr(r['Item'])} {r['To buy now']:g} {tr(r['Unit'])}" for r in need[:6]))
    return "\n".join(out)


# ---------------- answers without AI ----------------
QUICK = {"What must I do this week?": "week", "Where is the biggest risk?": "risk", "Will I earn money this season?": "money", "What must I buy now?": "buy"}
_WORDS = {"buy": r"\b(buy|purchase|stock|store|acheter|achat|kugura)\b", "money": r"\b(money|profit|earn|income|loss|cost|argent|b[ée]n[ée]fice|gagner|perte|amafaranga|inyungu)\b",
          "risk": r"\b(risks?|danger|problems?|risques?|probl[èe]mes?|ibyago)\b", "week": r"\b(week|today|tasks?|jobs?|late|semaine|aujourd|t[âa]ches?|icyumweru|uyu munsi)\b"}


def about(question: str) -> str | None:
    """Which of the four farm answers fits a typed question, when there is no AI."""
    return next((k for k, w in _WORDS.items() if re.search(w, question.lower())), None)


def answer(kind: str, book: dict, boqs: dict, days: list[dict], today: dt.date, code: str | None, country: str, tr=str) -> str:
    """Exact answer from the farm book. tr = translation of one sentence."""
    w, cur = week(book, boqs, days, today, code, country), book["farm"].get("currency", "USD")
    say = lambda *x: "\n".join(x)  # noqa: E731
    if kind == "week":
        rows = [f"- {tr('Late')}: **{tr(t['task'])}**, {tr(format(fm.d(t['due']), '%d %b %Y'))}" for t in w["late"][:5]]
        rows += [f"- {tr(format(fm.d(t['due']), '%d %b %Y'))}: **{tr(t['task'])}** {tr(t.get('how_much') or '')}".rstrip() for t in w["jobs"][:8]]
        rows += [f"- {tr('Weather')}: {tr(x['Task'])}, {tr(x['Weather risk'])}" for x in w["clash"][:3]]
        return say(tr(f"Tasks this week: {len(w['jobs'])}. Late: {len(w['late'])}."), "", *rows) if rows else tr("There is no task for this week in your farm book.")
    if kind == "risk":
        top = first_jobs(w)
        if not top:
            return tr("No warning now. The parts without data are shown in the risk radar.")
        return say(*(f"{i}. **{tr(x['part'])}**: {tr(x['what'])}" + (f" ({words(x['where'], tr)})" if x["where"] else "") + f"\n   {tr('What to do next')}: {tr(x['next'])}" for i, x in enumerate(top, 1)))
    if kind == "buy":
        rows = [f"- **{tr(r['Item'])}**: {r['To buy now']:g} {tr(r['Unit'])}" + (f" ({tr('needed this week')})" if r["Item"] in w["buy_now"] else "") for r in w["buy"][:12]]
        return say(tr("For the tasks of the next 30 days:"), "", *rows) if rows else tr("Nothing to buy for the next 30 days.")
    t = fm.totals(book, boqs)
    if not t["planned_income"] and not t["income"]:
        return tr("There is no crop plan with a price yet. Add one in Farm management.")
    plan = t["planned_income"] - t["planned_cost"]
    return say(tr(f"By your plan: {'profit' if plan >= 0 else 'loss'} of {cur} {abs(plan):,.0f}."), "",
               f"- {tr('Planned income')}: {cur} {t['planned_income']:,.0f}", f"- {tr('Planned cost')}: {cur} {t['planned_cost']:,.0f}",
               f"- {tr('Earned so far')}: {cur} {t['income']:,.0f}", f"- {tr('Spent so far')}: {cur} {t['actual_cost']:,.0f}", "",
               tr("It is a plan, not a promise: prices and harvests change. Try “What if” to see a bad season."))
