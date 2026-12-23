"""Farm management and planning engine: plots, seasons, crop plans, tasks, workers, stock, money, harvests.

Pure functions, no UI. Everything a farm records lives in one JSON-friendly "farm book" (dict of lists of
dicts, dates as ISO text), so it can be saved as a file, as a project in the existing store, or later in the
SQL tables of supabase_farm_management.sql. Plans reuse crop_inputs.boq (quantities, costs, calendar, water);
weather checks reuse hazards.forecast. Money is kept in USD inside the book and shown in the farm's currency.
"""
from __future__ import annotations

import datetime as dt
import math
import uuid

import crop_inputs as ci

STATUSES = ("To do", "In progress", "Done", "Cancelled")
MOVES = ("Purchase", "Use", "Adjustment")
EXPENSE_CATS = ("Seed", "Soil", "Fertiliser", "Crop protection", "Materials", "Labour", "Water",
                "Equipment", "Transport", "Rent", "Other")
STOCK_CATS = ("Seed", "Soil", "Fertiliser", "Crop protection", "Materials", "Equipment", "Other")
WATERING = ("Drip", "Sprinkler", "Furrow / flood", "Rain only (no irrigation)")

# crop families for rotation checks
FAMILY = {"Irish potatoes": "Solanaceae", "Tomato (open field)": "Solanaceae", "Sweet pepper (open field)": "Solanaceae",
          "Cabbage": "Brassica", "Kale (sukuma wiki)": "Brassica",
          "Beans (bush)": "Legume", "Soybeans": "Legume", "Groundnuts": "Legume", "Garden peas": "Legume",
          "Maize (hybrid)": "Cereal", "Sorghum": "Cereal", "Wheat": "Cereal", "Rice (lowland, transplanted)": "Cereal",
          "Onion (bulb)": "Allium", "Carrot": "Umbellifer", "Watermelon": "Cucurbit",
          "Cassava": "Cassava", "Sweet potatoes": "Sweet potato"}
HEAVY = {"Solanaceae", "Brassica", "Cereal", "Cucurbit"}           # take many nutrients
NEXT = {"Solanaceae": "beans, peas or maize", "Brassica": "beans, onion or carrot", "Cereal": "beans, soybeans or groundnuts",
        "Legume": "maize, cabbage or potatoes (they use the nitrogen left by legumes)", "Allium": "beans or a cereal",
        "Umbellifer": "beans or a cereal", "Cucurbit": "beans or a cereal", "Cassava": "beans or groundnuts",
        "Sweet potato": "a cereal or beans"}

AGROFORESTRY = [
    "Grevillea or Markhamia on boundaries: poles and firewood, little shade on crops.",
    "Calliandra or Leucaena hedges along contour lines: fodder and nitrogen, stop soil from moving.",
    "Fruit trees (avocado, mango, citrus) near the house or on terraces: income and shade.",
    "Vetiver or Napier strips across slopes every 10-20 m: erosion control and fodder.",
    "Keep or plant trees beside rivers and drains (at least 10 m): protect banks and water.",
]
WATER_SAVING = [
    "Mulch the soil with crop residue or grass: less water lost to evaporation.",
    "Water early morning or evening, never at midday.",
    "Use drip lines or watering cans at the plant base instead of flooding.",
    "Collect roof and road run-off in a tank or lined pond.",
    "Make planting basins or tied ridges so rain stays in the field.",
    "Weed on time: weeds drink the water of your crop.",
]


def _id() -> str:
    return uuid.uuid4().hex[:10]


def d(x) -> dt.date | None:
    """Date from ISO text, date or pandas timestamp."""
    if x is None or x == "" or (isinstance(x, float) and math.isnan(x)):
        return None
    if isinstance(x, dt.datetime):
        return x.date()
    if isinstance(x, dt.date):
        return x
    try:
        return dt.date.fromisoformat(str(x)[:10])
    except ValueError:
        return None


def num(x, default=0.0) -> float:
    try:
        v = float(x)
        return default if math.isnan(v) else v
    except (TypeError, ValueError):
        return default


# ---------------- the farm book ----------------
def new_book(name: str = "My farm", district: str = "", lat: float = 0.0, lon: float = 0.0) -> dict:
    return {"version": 1, "farm": {"name": name, "owner": "", "district": district, "lat": lat, "lon": lon,
                                   "currency": "USD", "fx": 1.0, "overheads_note": ""},
            "goals": [], "plots": [], "workers": [], "seasons": [], "crop_plans": [], "tasks": [],
            "stock_items": [], "moves": [], "expenses": [], "income": [], "harvests": [], "history": [],
            "satellite": [], "land": [], "disease_reports": [], "trees": [], "practices": [], "soil_change": [],
            "watering": [], "inspections": []}


def plan_label(p: dict) -> str:
    return f"{p.get('season', '')} · {p.get('plot', '')} · {p.get('crop', '')}"


def plots_area(book: dict) -> float:
    return sum(num(p.get("area_m2")) for p in book["plots"])


def plan_boq(p: dict, clim: dict | None, lat: float, fx: float = 1.0) -> dict | None:
    """crop_inputs BOQ for one crop plan, money in the farm currency (fx per USD), or None if incomplete."""
    plant = d(p.get("plant"))
    if p.get("crop") not in ci.BOOK or not plant or num(p.get("area_m2")) <= 0:
        return None
    fx = fx or 1.0
    method = p.get("watering") if p.get("watering") in ci.METHODS else "Drip"
    y = num(p.get("yield_t_ha"), -1)
    pr = num(p.get("price_kg"), -1)
    r = ci.boq(p["crop"], num(p["area_m2"]), plant, clim, lat, method, bool(p.get("acid_soil")), {},
               0.0, y if y >= 0 else None, pr / fx if pr >= 0 else None)
    for k in ("total", "income", "profit"):
        r[k] = round(r[k] * fx, 2)
    r["by_cat"] = {k: round(v * fx, 2) for k, v in r["by_cat"].items()}
    r["cost_per_kg"] = r["cost_per_kg"] * fx if r["cost_per_kg"] else None
    for row in r["rows"]:
        row["Rate"], row["Amount"] = round(row["Rate (USD)"] * fx, 2), round(row["Amount (USD)"] * fx, 2)
    r["climate_months"] = r["water"]["months"] if r["water"] else []      # kept for climate risks even if rain-fed
    if str(p.get("watering", "")).startswith("Rain only"):
        r["water"] = None
    return r


def add_plan(book: dict, season: str, plot: str, crop: str, area_m2: float, plant: dt.date, watering: str = "Drip",
             acid_soil: bool = False, clim: dict | None = None, lat: float = 0.0, make_tasks: bool = True) -> dict:
    b = ci.BOOK[crop]
    fx = num(book["farm"].get("fx"), 1.0) or 1.0
    p = {"id": _id(), "season": season, "plot": plot, "crop": crop, "area_m2": area_m2, "plant": plant.isoformat(),
         "watering": watering, "acid_soil": acid_soil, "yield_t_ha": b.yield_t_ha, "price_kg": round(b.price_kg * fx, 2)}
    book["crop_plans"].append(p)
    if make_tasks:
        r = plan_boq(p, clim, lat, fx)
        book["tasks"] += tasks_from_boq(p, r)
        add_stock_items(book, r)
    return p


def tasks_from_boq(p: dict, r: dict) -> list[dict]:
    """One task per line of the BOQ calendar, with person-days for labour jobs and the input used."""
    ha = num(p.get("area_m2")) / 10000
    per_app = {it.name: it.qty_ha * ha for it in list(r["crop"].items) + [ci.LIME] if it.cat != ci.LABOUR}
    out = []
    for s in r["schedule"]:
        pdays = 0.0
        if s["category"] == ci.LABOUR:
            try:
                pdays = float(s["amount"].split()[1].replace(",", ""))
            except (IndexError, ValueError):
                pdays = 0.0
        it = per_app.get(s["task"]) if s["category"] not in (ci.LABOUR, "Harvest") else None
        out.append({"id": _id(), "plan_id": p["id"], "task": s["task"], "category": s["category"],
                    "due": s["date"].isoformat(), "how_much": s["amount"], "worker": "", "status": "To do",
                    "done_on": "", "person_days": round(pdays, 1), "notes": "",
                    "item": s["task"] if it is not None else "", "qty": round(it, 3) if it is not None else 0.0})
    return out


def season_name(day: dt.date) -> str:
    """Rwanda seasons: A = Sep-Jan (named after the year it ends), B = Feb-Jun, C = Jul-Aug (valleys)."""
    if day.month >= 9:
        return f"Season {day.year + 1}A"
    if day.month == 1:
        return f"Season {day.year}A"
    return f"Season {day.year}{'B' if day.month <= 6 else 'C'}"


def sync_task_uses(book: dict) -> int:
    """Every Done task with an input takes it out of stock once (auto 'Use' move); undone tasks give it back."""
    done = {t["id"]: t for t in book["tasks"] if t.get("status") == "Done" and t.get("item") and num(t.get("qty")) > 0}
    n = len(book["moves"])
    book["moves"] = [m for m in book["moves"] if not m.get("task_id") or m["task_id"] in done]
    changed = n - len(book["moves"])
    have = {m["task_id"] for m in book["moves"] if m.get("task_id")}
    for tid, t in done.items():
        if tid not in have:
            book["moves"].append({"date": t.get("done_on") or t.get("due"), "item": t["item"], "type": "Use",
                                  "qty": num(t["qty"]), "cost": 0.0, "plan_id": t.get("plan_id", ""),
                                  "note": "auto: task done", "task_id": tid})
            changed += 1
    return changed


def add_stock_items(book: dict, r: dict) -> None:
    have = {s["item"] for s in book["stock_items"]}
    for row in r["rows"]:
        if row["Category"] in (ci.LABOUR, "Water") or row["Item"] in have:
            continue
        book["stock_items"].append({"item": row["Item"], "category": row["Category"], "unit": row["Unit"], "min_stock": 0.0})
        have.add(row["Item"])


# ---------------- tasks and workers ----------------
def task_alerts(book: dict, today: dt.date, ahead: int = 7) -> dict:
    open_ = [t for t in book["tasks"] if t.get("status") not in ("Done", "Cancelled") and d(t.get("due"))]
    overdue = sorted((t for t in open_ if d(t["due"]) < today), key=lambda t: t["due"])
    soon = sorted((t for t in open_ if today <= d(t["due"]) <= today + dt.timedelta(days=ahead)), key=lambda t: t["due"])
    return {"overdue": overdue, "soon": soon}


def worker_stats(book: dict) -> list[dict]:
    rate = {w.get("name"): num(w.get("daily_rate")) for w in book["workers"]}
    out: dict[str, dict] = {}
    for t in book["tasks"]:
        w = (t.get("worker") or "").strip() or "Not assigned"
        o = out.setdefault(w, {"Worker": w, "Tasks given": 0, "Tasks done": 0, "Done on time": 0, "Person-days done": 0.0})
        if t.get("status") == "Cancelled":
            continue
        o["Tasks given"] += 1
        if t.get("status") == "Done":
            o["Tasks done"] += 1
            o["Person-days done"] += num(t.get("person_days"))
            if d(t.get("done_on")) and d(t.get("due")) and d(t["done_on"]) <= d(t["due"]) + dt.timedelta(days=2):
                o["Done on time"] += 1
    for o in out.values():
        o["Completion %"] = round(100 * o["Tasks done"] / o["Tasks given"]) if o["Tasks given"] else 0
        o["On time %"] = round(100 * o["Done on time"] / o["Tasks done"]) if o["Tasks done"] else 0
        o["Labour value"] = round(o["Person-days done"] * rate.get(o["Worker"], 0), 2)
        o["Person-days done"] = round(o["Person-days done"], 1)
    return sorted(out.values(), key=lambda o: -o["Tasks given"])


# ---------------- stock ----------------
def stock_levels(book: dict) -> dict[str, float]:
    lv: dict[str, float] = {}
    for m in book["moves"]:
        q = num(m.get("qty"))
        kind = m.get("type")
        lv[m.get("item")] = lv.get(m.get("item"), 0) + (q if kind == "Purchase" else -abs(q) if kind == "Use" else q)
    return lv


def needs(book: dict, today: dt.date, days: int | None = None) -> dict[str, float]:
    """Inputs that open tasks still need (late tasks included); days limits to tasks due in the coming days."""
    need: dict[str, float] = {}
    for t in book["tasks"]:
        due = d(t.get("due"))
        if t.get("status") in ("Done", "Cancelled") or not t.get("item") or not due:
            continue
        if days is not None and due > today + dt.timedelta(days=days):
            continue
        need[t["item"]] = need.get(t["item"], 0) + num(t.get("qty"))
    return need


def stock_report(book: dict, today: dt.date) -> list[dict]:
    lv, need30, need_all = stock_levels(book), needs(book, today, 30), needs(book, today)
    rows = []
    for s in book["stock_items"]:
        item = s["item"]
        have = round(lv.get(item, 0), 2)
        n30, nall = round(need30.get(item, 0), 2), round(need_all.get(item, 0), 2)
        mn = num(s.get("min_stock"))
        if have < 0:
            state = "❌ Negative: check records"
        elif n30 > have:
            state = "🔴 Buy now (needed in 30 days)"
        elif mn and have < mn:
            state = "🟠 Below minimum"
        elif nall > have:
            state = "🟡 Buy before later tasks"
        else:
            state = "🟢 OK"
        rows.append({"Item": item, "Category": s.get("category", ""), "Unit": s.get("unit", ""), "In stock": have,
                     "Needed next 30 days": n30, "Needed until harvest": nall, "Minimum": mn,
                     "To buy now": round(max(n30 - have, (mn - have) if mn else 0, 0), 2), "Status": state})
    return rows


# ---------------- money ----------------
def actual_costs(book: dict) -> list[dict]:
    """Expenses plus stock purchases (each with plan_id or '' for whole-farm costs)."""
    out = [{"date": e.get("date"), "category": e.get("category") or "Other", "amount": num(e.get("amount")),
            "plan_id": e.get("plan_id") or "", "what": e.get("item", "")} for e in book["expenses"]]
    cat = {s["item"]: s.get("category") or "Other" for s in book["stock_items"]}
    for m in book["moves"]:
        if m.get("type") == "Purchase" and num(m.get("cost")):
            out.append({"date": m.get("date"), "category": cat.get(m.get("item"), "Other"), "amount": num(m.get("cost")),
                        "plan_id": m.get("plan_id") or "", "what": m.get("item")})
    return out


def performance(book: dict, boqs: dict[str, dict]) -> list[dict]:
    """Planned against actual for each crop plan (farm currency)."""
    costs = actual_costs(book)
    rows = []
    for p in book["crop_plans"]:
        r = boqs.get(p["id"])
        hv = [h for h in book["harvests"] if h.get("plan_id") == p["id"]]
        harvested = sum(num(h.get("harvested_kg")) for h in hv)
        lost = sum(num(h.get("lost_kg")) for h in hv)
        inc = sum(num(i.get("amount")) for i in book["income"] if i.get("plan_id") == p["id"])
        spent = sum(c["amount"] for c in costs if c["plan_id"] == p["id"])
        ha = num(p.get("area_m2")) / 10000
        planned_kg = r["harvest_kg"] if r else 0
        rows.append({"id": p["id"], "Crop plan": plan_label(p), "Crop": p.get("crop"), "Season": p.get("season"),
                     "Area (ha)": round(ha, 3), "Planned harvest (kg)": planned_kg, "Actual harvest (kg)": round(harvested),
                     "Yield achieved %": round(100 * harvested / planned_kg) if planned_kg and hv else None,
                     "Post-harvest loss %": round(100 * lost / harvested, 1) if harvested else None,
                     "Planned cost": r["total"] if r else 0, "Actual cost": round(spent, 2),
                     "Planned income": r["income"] if r else 0, "Actual income": round(inc, 2),
                     "Gross profit": round(inc - spent, 2),
                     "Cost per ha (actual)": round(spent / ha, 2) if ha else None,
                     "Cost per kg (actual)": round(spent / harvested, 3) if harvested else None,
                     "Water planned (m³)": r["water"]["total_m3"] if r and r["water"] else 0})
    return rows


def budget(book: dict, boqs: dict[str, dict]) -> list[dict]:
    """Planned (from BOQ) and actual cost per category, whole farm."""
    plan: dict[str, float] = {}
    for r in boqs.values():
        if r:
            for k, v in r["by_cat"].items():
                plan[k] = plan.get(k, 0) + v
    act: dict[str, float] = {}
    for c in actual_costs(book):
        act[c["category"]] = act.get(c["category"], 0) + c["amount"]
    rows = []
    for k in sorted(set(plan) | set(act)):
        p_, a_ = round(plan.get(k, 0), 2), round(act.get(k, 0), 2)
        rows.append({"Category": k, "Planned": p_, "Actual": a_, "Difference": round(a_ - p_, 2),
                     "Used %": round(100 * a_ / p_) if p_ else None})
    return rows


def totals(book: dict, boqs: dict[str, dict]) -> dict:
    perf = performance(book, boqs)
    costs = actual_costs(book)
    direct = sum(c["amount"] for c in costs if c["plan_id"])
    overhead = sum(c["amount"] for c in costs if not c["plan_id"])
    income = sum(num(i.get("amount")) for i in book["income"])
    return {"planned_cost": round(sum(r["Planned cost"] for r in perf), 2),
            "planned_income": round(sum(r["Planned income"] for r in perf), 2),
            "actual_cost": round(direct + overhead, 2), "direct_cost": round(direct, 2), "overheads": round(overhead, 2),
            "income": round(income, 2), "gross_profit": round(income - direct, 2), "net_profit": round(income - direct - overhead, 2),
            "planned_kg": sum(r["Planned harvest (kg)"] for r in perf), "actual_kg": sum(r["Actual harvest (kg)"] for r in perf)}


# ---------------- land, rotation ----------------
def land_use(book: dict) -> list[dict]:
    total = plots_area(book)
    out = []
    for s in book["seasons"]:
        used = sum(num(p.get("area_m2")) for p in book["crop_plans"] if p.get("season") == s.get("name"))
        out.append({"Season": s.get("name"), "Land planted (m²)": round(used), "Farm land (m²)": round(total),
                    "Land used %": round(100 * used / total) if total else None})
    return out


def plot_overuse(book: dict) -> list[str]:
    area = {p.get("name"): num(p.get("area_m2")) for p in book["plots"]}
    out, used = [], {}
    for p in book["crop_plans"]:
        k = (p.get("season"), p.get("plot"))
        used[k] = used.get(k, 0) + num(p.get("area_m2"))
    for (season, plot), u in used.items():
        if plot in area and area[plot] and u > area[plot] * 1.001:
            out.append(f"{season}: crops on plot {plot} use {u:,.0f} m² but the plot is {area[plot]:,.0f} m².")
        if plot not in area:
            out.append(f"{season}: plot '{plot}' is not in the list of plots.")
    return out


def crop_sequence(book: dict) -> dict[str, list[tuple[str, str]]]:
    """Per plot: [(when, crop)] oldest first, from history and plans."""
    seq: dict[str, list] = {}
    for h in book["history"]:
        seq.setdefault(h.get("plot"), []).append((str(h.get("season") or ""), h.get("crop")))
    for p in sorted(book["crop_plans"], key=lambda p: str(p.get("plant"))):
        seq.setdefault(p.get("plot"), []).append((str(p.get("plant"))[:7], p.get("crop")))
    return seq


def rotation_check(book: dict) -> list[dict]:
    out = []
    for plot, seq in crop_sequence(book).items():
        for i in range(1, len(seq)):
            when, crop = seq[i]
            f, prev = FAMILY.get(crop), FAMILY.get(seq[i - 1][1])
            back2 = [FAMILY.get(c) for _, c in seq[max(0, i - 2):i]]
            if f and f == prev:
                lvl = "🔴" if f in ("Solanaceae", "Brassica") else "🟠"
                why = {"Solanaceae": "bacterial wilt, late blight and nematodes build up in the soil",
                       "Brassica": "club root and black rot build up", "Cereal": "stem borers, striga and nitrogen loss build up",
                       "Legume": "root rots and bean fly build up"}.get(f, "pests and diseases of this family build up")
                out.append({"Plot": plot, "When": when, "Level": lvl,
                            "Finding": f"{crop} after {seq[i - 1][1]} (same family: {f}): {why}.",
                            "Advice": f"Plant {NEXT.get(f, 'a crop of another family')} here instead."})
            elif f == "Solanaceae" and "Solanaceae" in back2:
                out.append({"Plot": plot, "When": when, "Level": "🟠",
                            "Finding": f"{crop} within 2 seasons of another potato/tomato/pepper crop.",
                            "Advice": "Wait at least 2 seasons (3 is better) between these crops on the same plot."})
            elif f == "Legume" and prev in HEAVY:
                out.append({"Plot": plot, "When": when, "Level": "🟢",
                            "Finding": f"{crop} after {seq[i - 1][1]}: good rotation.",
                            "Advice": "Legumes give back nitrogen; the next crop can be a cereal or vegetable."})
    return out


def rotation_advice(book: dict) -> list[dict]:
    out = []
    for plot, seq in crop_sequence(book).items():
        if seq:
            last = seq[-1][1]
            out.append({"Plot": plot, "Last crop": last, "Next season, plant": NEXT.get(FAMILY.get(last), "a crop of another family")})
    return out


# ---------------- climate-smart planning ----------------
def planting_windows(crop: str, clim: dict, lat: float, year: int) -> list[dict]:
    """For each month: share of the crop's water that average rain gives, if planted on the 15th."""
    b = ci.BOOK[crop]
    out = []
    for m in range(1, 13):
        w = ci._water(b, 10000, dt.date(year, m, 15), clim, lat, "Drip")
        need = sum(x["crop_water_mm"] for x in w["months"])
        rain = sum(min(x["useful_rain_mm"], x["crop_water_mm"]) for x in w["months"])
        share = round(100 * rain / need) if need else 0
        wet = max(x["useful_rain_mm"] / max(x["days"], 1) * 30 for x in w["months"])
        out.append({"Plant in": dt.date(year, m, 15).strftime("%b"), "Rain covers %": share,
                    "Irrigation if planted then (mm)": round(w["total_m3"] / 10), "Wettest month rain (mm)": round(wet),
                    "Verdict": ("🟢 Good for rain-fed" if share >= 75 else "🟡 Needs some irrigation" if share >= 45
                                else "🔴 Needs full irrigation")})
    return out


def season_climate_risks(p: dict, r: dict | None) -> list[str]:
    """Months of this crop's season where average rain is far too little or very much (NASA POWER average year)."""
    out = []
    for m in (r or {}).get("climate_months", []):
        if m["crop_water_mm"] and m["useful_rain_mm"] < 0.5 * m["crop_water_mm"]:
            out.append(f"{m['month']}: average rain gives less than half the water the crop needs: dry-spell risk, "
                       "plan irrigation, mulch and water storage.")
        if m["useful_rain_mm"] / max(m["days"], 1) * 30 > 180:
            out.append(f"{m['month']}: very wet month: open drains, plant on ridges, watch for fungal disease.")
    return out


def water_days(r: dict) -> dict[dt.date, float]:
    """Water to give on each day of the crop, m³, from the average climate."""
    out: dict[dt.date, float] = {}
    k = 0
    for m in r["water"]["months"]:
        for _ in range(m["days"]):
            out[r["plant"] + dt.timedelta(days=k)] = m["irrigation_m3"] / m["days"]
            k += 1
    return out


def irrigation_schedule(r: dict, forecast: list[dict] | None, today: dt.date) -> list[dict]:
    """Week-by-week irrigation from the average climate; the next 2 weeks are corrected with the forecast rain."""
    if not r or not r.get("water"):
        return []
    eff = ci.METHODS.get(r["water"]["method"], 0.9)
    per_day, day0 = water_days(r), r["plant"]
    rain = {d(f["date"]): num(f["rain"]) for f in (forecast or [])}
    rows = []
    start = max(day0, today - dt.timedelta(days=today.weekday()))
    end = r["harvest"]
    wk = start
    while wk < end:
        days = [wk + dt.timedelta(days=i) for i in range(7) if wk + dt.timedelta(days=i) < end]
        avg = sum(per_day.get(x, 0) for x in days)
        fc_days = [x for x in days if x in rain]
        adj, src = avg, "average climate"
        if fc_days:
            # forecast rain above 5 mm/day replaces the average useful rain for those days
            extra = sum(max(rain[x] - 5, 0) * 0.8 for x in fc_days) * r["area_m2"] / 1000 / eff
            dry = sum(1 for x in fc_days if rain[x] < 1)
            adj = max(avg - extra, 0) * (1.1 if dry == len(fc_days) else 1.0)
            src = "forecast rain used"
        rows.append({"Week from": wk.isoformat(), "Water (m³)": round(adj, 1),
                     "Litres per m²": round(1000 * adj / r["area_m2"], 1) if r["area_m2"] else 0,
                     "Watering days": 0 if adj < 0.05 else (2 if adj / max(len(days), 1) * 1000 / r["area_m2"] < 3 else 3),
                     "Based on": src})
        wk += dt.timedelta(days=7)
    return rows


def weather_task_risks(book: dict, forecast: list[dict] | None, today: dt.date) -> list[dict]:
    if not forecast:
        return []
    fc = {d(f["date"]): f for f in forecast}
    out = []
    for t in book["tasks"]:
        due = d(t.get("due"))
        if t.get("status") in ("Done", "Cancelled") or not due or due not in fc:
            continue
        f, cat, name = fc[due], t.get("category"), t.get("task", "")
        rain, chance, gust, tmax = num(f["rain"]), num(f.get("chance")), num(f["gust"]), num(f["tmax"])
        why = None
        if cat == "Crop protection" and (rain >= 5 or chance >= 70):
            why = f"rain {rain:.0f} mm ({chance:.0f}% chance): spray would wash off. Spray on a dry day."
        elif cat == "Crop protection" and gust >= 30:
            why = f"wind gusts {gust:.0f} km/h: spray drifts. Spray early morning when calm."
        elif cat in ("Fertiliser", "Soil") and rain >= 20:
            why = f"heavy rain {rain:.0f} mm: fertiliser can wash away. Apply 1-2 days after, on moist soil."
        elif cat == "Harvest" and rain >= 10:
            why = f"rain {rain:.0f} mm: harvest before, or dry the crop well after."
        elif "Planting" in name or "Transplanting" in name or "Sowing" in name:
            dry_next = sum(1 for k in range(7) if num(fc.get(due + dt.timedelta(days=k), {}).get("rain", 0)) < 1)
            if dry_next >= 6 and len(fc) > 7:
                why = "almost no rain in the week after: plant only if you can water."
        if tmax >= 35 and not why:
            why = f"very hot ({tmax:.0f} °C): work early morning, water transplants."
        if why:
            out.append({"Due": due.isoformat(), "Task": name, "Category": cat, "Weather risk": why})
    return sorted(out, key=lambda r: r["Due"])


def risk_plan(book: dict, boqs: dict, alerts: list[dict] | None) -> dict:
    """Drought and flood preparedness lists, with the specific months and current alerts."""
    import hazards
    dry, wet = [], []
    for p in book["crop_plans"]:
        for line in season_climate_risks(p, boqs.get(p["id"])):
            (dry if "dry" in line else wet).append(f"{plan_label(p)} – {line}")
    return {"alerts": alerts or [], "dry_months": dry, "wet_months": wet,
            "drought": hazards.ACTIONS["dry"][1], "flood": hazards.ACTIONS["rain"][1],
            "erosion": hazards.ACTIONS["erosion"][1], "water_saving": WATER_SAVING, "trees": AGROFORESTRY}


# ---------------- goals and dashboard ----------------
def goal_progress(book: dict, boqs: dict) -> list[dict]:
    t = totals(book, boqs)
    actual = {"Income": t["income"], "Net profit": t["net_profit"], "Harvest (kg)": t["actual_kg"],
              "Land planted (m²)": sum(num(p.get("area_m2")) for p in book["crop_plans"]),
              "Trees planted": sum(num(t.get("planted")) for t in book.get("trees") or []) or None}
    out = []
    for g in book["goals"]:
        target = num(g.get("target"))
        kind = g.get("measure")
        val = num(g.get("achieved")) if kind not in actual or actual[kind] is None else actual[kind]
        out.append({"Goal": g.get("goal"), "Measure": kind, "Target": target, "Achieved": round(val, 1),
                    "Progress %": round(100 * val / target) if target else None, "By": g.get("by")})
    return out


GOAL_MEASURES = ("Income", "Net profit", "Harvest (kg)", "Land planted (m²)", "Trees planted", "Other (type achieved)")


def demo_book(clim: dict | None, lat: float, lon: float, district: str, today: dt.date) -> dict:
    """Example farm, clearly named DEMO, to show how the module works."""
    b = new_book("DEMO farm (example data)", district, lat, lon)
    b["farm"]["owner"] = "Example cooperative"
    b["plots"] = [{"name": "A", "area_m2": 2000, "soil": "Loam", "notes": "Near the house"},
                  {"name": "B", "area_m2": 1500, "soil": "Clay loam", "notes": "Valley side"},
                  {"name": "C", "area_m2": 1000, "soil": "Sandy loam", "notes": "Slope, terraces"}]
    b["workers"] = [{"name": "Worker 1", "role": "Farm lead", "phone": "", "daily_rate": 2.5},
                    {"name": "Worker 2", "role": "Casual", "phone": "", "daily_rate": 2.0}]
    start = today - dt.timedelta(days=20)
    s_name = season_name(start)
    b["seasons"] = [{"name": s_name, "start": start.isoformat(), "end": (start + dt.timedelta(days=150)).isoformat(),
                     "notes": ""}]
    b["history"] = [{"plot": "A", "season": "Last season", "crop": "Maize (hybrid)"},
                    {"plot": "B", "season": "Last season", "crop": "Irish potatoes"},
                    {"plot": "C", "season": "Last season", "crop": "Beans (bush)"}]
    add_plan(b, s_name, "A", "Beans (bush)", 2000, start, "Rain only (no irrigation)", False, clim, lat)
    add_plan(b, s_name, "B", "Irish potatoes", 1500, start + dt.timedelta(days=10), "Drip", True, clim, lat)
    add_plan(b, s_name, "C", "Cabbage", 1000, start + dt.timedelta(days=5), "Drip", False, clim, lat)
    for i, t in enumerate(sorted(b["tasks"], key=lambda t: t["due"])):
        t["worker"] = "Worker 1" if i % 2 else "Worker 2"
        if d(t["due"]) < today - dt.timedelta(days=2):
            t["status"], t["done_on"] = "Done", t["due"]
    sync_task_uses(b)
    # example purchases: a little more than the finished tasks used, at the typical BOQ prices
    rate = {it.name: it.rate for bk in ci.BOOK.values() for it in bk.items} | {ci.LIME.name: ci.LIME.rate}
    used: dict[tuple, float] = {}
    for m in b["moves"]:
        if m["type"] == "Use":
            used[(m["item"], m["plan_id"])] = used.get((m["item"], m["plan_id"]), 0) + m["qty"]
    buys = []
    for (item, pid), q in used.items():
        q = math.ceil(q * 1.1 * 100) / 100
        buys.append({"date": (start - dt.timedelta(days=15)).isoformat(), "item": item, "type": "Purchase", "qty": q,
                     "cost": round(q * rate.get(item, 0), 2), "plan_id": pid, "note": "example", "task_id": ""})
    b["moves"] = buys + b["moves"]
    b["expenses"] = [{"date": start.isoformat(), "category": "Labour", "item": "Land preparation", "amount": 60,
                      "plan_id": "", "note": "All plots"},
                     {"date": start.isoformat(), "category": "Transport", "item": "Inputs to farm", "amount": 8, "plan_id": "", "note": ""}]
    potato, cabbage = b["crop_plans"][1], b["crop_plans"][2]
    for p, share, ago in ((potato, .5, 6), (potato, .5, 2), (cabbage, .3, 9), (cabbage, .25, 3)):          # potatoes got enough water, the cabbage too little
        r = plan_boq(p, clim, lat)
        need = sum(v for day, v in water_days(r).items() if today - dt.timedelta(days=13) <= day <= today) if r and r["water"] else 0
        b["watering"].append({"id": _id(), "date": (today - dt.timedelta(days=ago)).isoformat(), "plan_id": p["id"], "how": "Drip" if need > .1 else "Rain was enough", "m3": round(need * share, 2) if need > .1 else 0.0,
                              "note": "example"})
    b["inspections"] = [{"id": _id(), "date": (today - dt.timedelta(days=3)).isoformat(), "plot": "B", "crop": potato["crop"], "plan_id": potato["id"], "plants": "Good", "leaves": "Some",
                         "pests": "None", "weeds": "Few", "soil": "Moist", "by": "Worker 1", "note": "example"}]
    b["goals"] = [{"goal": "Earn from this season", "measure": "Income", "target": 1500, "achieved": 0, "by": b["seasons"][0]["end"]},
                  {"goal": "Plant boundary trees", "measure": "Trees planted", "target": 100, "achieved": 30, "by": b["seasons"][0]["end"]}]
    return b
