"""Field records of a farm: water given, field checks, the farm score, and files for other programs and maps.

No page code and no internet. Everything is a fixed rule on what the farm wrote down; a part without records says so and is not counted.
New lists in the farm book: "watering" and "inspections". Old farm books without them open as before.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import zipfile
from xml.sax.saxutils import escape

import farm_mgmt as fm
import farm_twin

DAYS = 14                                      # water given and field checks are judged over two weeks
RAIN = "Rain was enough"
HOW = ("Drip", "Sprinkler", "Furrow / flood", "Watering can", RAIN)
UNITS = {"Litres": .001, "Jerrycans of 20 litres": .02, "m³": 1.0, "Hours of pumping": None}      # to m³; None = needs the flow of the pump


def spot(p: dict) -> str:
    return f"{p.get('crop') or ''} · {p.get('plot') or '–'}"


def growing(book: dict, boqs: dict, today: dt.date) -> list[tuple[dict, dict]]:
    """Crop plans in the field now."""
    done = {h.get("plan_id") for h in book["harvests"]}
    return [(p, r) for p in book["crop_plans"] if (r := boqs.get(p["id"])) and r["plant"] <= today and r["harvest"] + dt.timedelta(45) >= today and p["id"] not in done]


# ---------------- water given ----------------
def to_m3(amount: float, unit: str, litres_min: float = 0.0) -> float:
    k = UNITS[unit]
    return round(amount * 60 * litres_min / 1000 if k is None else amount * k, 3)


def add_water(book: dict, plan_id: str, day: dt.date, how: str, m3: float, note: str = "") -> dict:
    x = {"id": fm._id(), "date": day.isoformat(), "plan_id": plan_id, "how": how, "m3": 0.0 if how == RAIN else round(m3, 3), "note": note}
    book.setdefault("watering", []).append(x)
    return x


def water_state(book: dict, boqs: dict, today: dt.date, forecast: list[dict] | None = None, days: int = DAYS) -> list[dict]:
    """Water written down against the need of the last days, for every watered crop in the field.
    The need is the average climate (FAO-56 crop water minus useful rain). "Rain was enough" covers that day and the six days before."""
    wet = sum(fm.num(x["rain"]) for x in (forecast or [])[:3]) >= 15
    out = []
    for p, r in growing(book, boqs, today):
        if not r.get("water") or r["harvest"] <= today:
            continue
        first = max(r["plant"], today - dt.timedelta(days - 1))
        logs = [x for x in book.get("watering") or [] if x.get("plan_id") == p["id"] and fm.d(x.get("date")) and first <= fm.d(x["date"]) <= today]
        rained = {fm.d(x["date"]) - dt.timedelta(k) for x in logs if x.get("how") == RAIN for k in range(7)}
        need = sum(v for day, v in fm.water_days(r).items() if first <= day <= today and day not in rained)
        given = sum(fm.num(x.get("m3")) for x in logs)
        x = {"id": p["id"], "crop": p["crop"], "plot": p["plot"], "name": spot(p), "days": (today - first).days + 1, "need": round(need, 1), "given": round(given, 1),
             "times": sum(z.get("how") != RAIN for z in logs), "pct": None, "level": None}
        if not logs:
            x.update(what=f"No water is written down for the last {x['days']} days.", next="Write each watering here, and also the weeks when the rain was enough.")
        elif need < .05:
            x.update(level=0, what="By the usual climate this crop needed no extra water in these days.", next="Feel the soil at finger depth before you water.")
        else:
            pct = x["pct"] = round(100 * given / need)
            missing = max(need - given, 0)
            if pct < 85:
                x.update(level=2 if pct < 60 else 1, what=f"Only {pct} % of the water this crop needs was given.",
                         next="Rain is in the forecast: wait for it, then feel the soil before you water." if wet
                         else f"About {missing:,.1f} m³ are missing. Feel the soil at finger depth; if it is dry, give it over the next days, early in the morning.")
            elif pct <= 130:
                x.update(level=0, what=f"The crop got about the water it needs ({pct} %).", next="Go on like this, and feel the soil before each watering.")
            else:
                x.update(level=1, what=f"More water than needed was given ({pct} %).", next="Give less: too much water washes fertiliser away and makes roots rot.")
        out.append(x)
    return sorted(out, key=lambda x: -(x["level"] if x["level"] is not None else .5))


WATER_WHY = "Too little water stops the growth, most of all in the flowering weeks. Too much wastes fuel and fertiliser."

# ---------------- field check ----------------
# key: (question, answers from good to bad)
CHECKS = {"plants": ("How do the plants look?", ("Good", "Some are weak", "Many are weak")),
          "leaves": ("Spots, holes or yellow leaves?", ("None", "Some", "Many")),
          "pests": ("Insects or worms?", ("None", "Some", "Many")),
          "weeds": ("Weeds?", ("Few", "Some", "Many")),
          "soil": ("Soil at finger depth?", ("Moist", "Dry", "Standing water"))}
# key: (what for the second and the third answer, why, next, task, type of the task)
FIX = {"plants": (("Some plants are weak.", "Many plants are weak."), "Weak plants are the first sign of missing water or food, or of sick roots.",
                  "Pull out two weak plants and look at the roots, then check water and fertiliser.", "Check roots of weak plants", "Labour"),
       "leaves": (("Some leaves are sick.", "Many leaves are sick."), "A leaf disease can spread over the plot in a few wet days.",
                  "Photograph the leaves in 🩺 Plant doctor, and carry sick leaves out of the field.", "Take away sick leaves", "Crop protection"),
       "pests": (("Some insects or worms were found.", "Many insects or worms were found."), "Insects multiply fast, and many are under the leaves where nobody looks.",
                 "Look under the leaves of ten plants. Spray only when you find many, with a product allowed for this crop.", "Look for insects under the leaves", "Crop protection"),
       "weeds": (("Weeds are growing.", "Many weeds are growing."), "Weeds take the water, the light and the fertiliser you paid for.",
                 "Weed this week, before the weeds make seed.", "Weeding after the field check", "Labour"),
       "soil": (("The soil is dry.", "Water is standing in the plot."), "Roots stop working in dry soil, and they die in standing water.",
                ("Water early in the morning, if no rain is coming.", "Open the drains today."), ("Water the dry plot", "Open the drains"), "Water")}


def plot_plan(book: dict, boqs: dict, plot: str, day: dt.date) -> dict | None:
    """The crop plan that stands on this plot on this day."""
    return next((p for p, _ in reversed(growing(book, boqs, day)) if p.get("plot") == plot), None)


def add_check(book: dict, boqs: dict, plot: str, day: dt.date, answers: dict[str, str], by: str = "", note: str = "") -> dict:
    p = plot_plan(book, boqs, plot, day)
    x = {"id": fm._id(), "date": day.isoformat(), "plot": plot, "crop": p["crop"] if p else "", "plan_id": p["id"] if p else "", **answers, "by": by, "note": note}
    book.setdefault("inspections", []).append(x)
    return x


def findings(x: dict) -> list[dict]:
    """What a check found: [{key, level 1-2, what, why, next, task, category}], the worst first."""
    out = []
    for key, (_, answers) in CHECKS.items():
        i = answers.index(x[key]) if x.get(key) in answers else 0
        if i:
            what, why, nxt, task, cat = FIX[key]
            pick = lambda v: v if isinstance(v, str) else v[i - 1]  # noqa: E731
            out.append({"key": key, "level": i, "what": what[i - 1], "why": why, "next": pick(nxt), "task": pick(task), "category": cat})
    return sorted(out, key=lambda f: -f["level"])


def last_checks(book: dict) -> dict[str, dict]:
    """The newest check of each plot."""
    out: dict[str, dict] = {}
    for x in book.get("inspections") or []:
        if fm.d(x.get("date")) and str(x["date"]) >= str(out.get(x.get("plot"), {}).get("date", "")):
            out[x.get("plot")] = x
    return out


def not_checked(book: dict, boqs: dict, today: dt.date) -> list[tuple[str, int | None]]:
    """[(plot with a crop, days since the last look or None)] for plots nobody looked at in two weeks. A photo in the plant doctor counts as a look."""
    seen: dict[str, dt.date] = {}
    for x in [*(book.get("inspections") or []), *(book.get("disease_reports") or [])]:
        day = fm.d(x.get("date"))
        if day and day <= today:
            seen[x.get("plot")] = max(day, seen.get(x.get("plot"), day))
    plots = dict.fromkeys(p.get("plot") for p, _ in growing(book, boqs, today))
    out = [(p, (today - seen[p]).days if p in seen else None) for p in plots]
    return sorted((x for x in out if x[1] is None or x[1] > DAYS), key=lambda x: -(x[1] if x[1] is not None else 9999))


def open_findings(book: dict, today: dt.date) -> list[tuple[dict, list[dict]]]:
    """[(check, findings)] of the newest check of each plot, if it is not older than two weeks. A finding whose task is done is left out."""
    done = {(t.get("check_id"), t.get("check_key")) for t in book["tasks"] if t.get("check_id") and t.get("status") in ("Done", "Cancelled")}
    out = []
    for x in last_checks(book).values():
        got = [f for f in findings(x) if (x.get("id"), f["key"]) not in done]
        if got and 0 <= (today - fm.d(x["date"])).days <= DAYS:
            out.append((x, got))
    return sorted(out, key=lambda z: -z[1][0]["level"])


def make_tasks(book: dict, x: dict, today: dt.date, worker: str = "") -> int:
    """A task for each finding of a check; never twice for the same finding."""
    have = {(t.get("check_id"), t.get("check_key")) for t in book["tasks"]}
    n = 0
    for f in findings(x):
        if (x["id"], f["key"]) in have:
            continue
        book["tasks"].append({"id": fm._id(), "plan_id": x.get("plan_id") or "", "task": f["task"], "category": f["category"], "due": (today + dt.timedelta(1 if f["level"] == 2 else 4)).isoformat(),
                              "how_much": "", "worker": worker, "status": "To do", "done_on": "", "person_days": 0.0, "notes": f"{x.get('plot') or ''}", "item": "", "qty": 0.0,
                              "check_id": x["id"], "check_key": f["key"]})
        n += 1
    return n


# ---------------- farm score ----------------
MIN_PARTS = 4                                  # with fewer known parts there is no score
GRADES = ((80, "Strong"), (60, "Good"), (40, "On the way"), (0, "Start here"))
SCORE = {  # key: (name, symbol, how it is counted, how to raise it)
    "work": ("Work on time", "task_alt", "Tasks of the last 90 days that were done, at most 2 days late.", "Do the oldest late task first, and mark each task Done on the same day."),
    "checks": ("Fields checked", "search", "Plots with a crop that somebody looked at in the last 14 days.", "Walk through each plot once a week and fill in 📋 Field check."),
    "water": ("Water given", "water_drop", "Water written down in the last 14 days against the need of the crop. Too much also takes points away.", "Write each watering in 🚿 Water log and follow the weekly plan."),
    "rotation": ("Crop rotation", "autorenew", "Running crop plans that follow a crop of another family.", "Next season, choose the crop that 🌱 Crop plans suggests for each plot."),
    "soil": ("Soil protected", "landslide", "Steep plots with terraces, grass strips, trees or other land work written down.", "Protect the steepest plot first and write the work in 🌳 Trees & soil."),
    "budget": ("Money as planned", "payments", "Each percent spent above the plan of a cost group takes 2 points away.", "Look in 💰 Money which cost group is above its plan."),
    "harvest": ("Harvest as planned", "grass", "Kilograms harvested against the plan, for crops that are finished.", "Compare the weak plot with the best one: seed, water, disease or late work?"),
    "records": ("Good records", "edit_note", "Four simple things: plots drawn, soil known, costs written, harvests written.", "Fill in the missing point: it makes every other advice better.")}


def _share(ok: int, n: int) -> int:
    return round(100 * ok / n)


def score(book: dict, boqs: dict, today: dt.date) -> dict:
    """{total or None, grade, parts: [{key, name, symbol, points or None, how, fact, next}]}. The total is the plain average of the parts that have records."""
    got: dict[str, tuple[int | None, str]] = {}
    due = [t for t in book["tasks"] if t.get("status") != "Cancelled" and fm.d(t.get("due")) and today - dt.timedelta(90) < fm.d(t["due"]) <= today
           and (t.get("status") == "Done" or fm.d(t["due"]) < today - dt.timedelta(2))]
    ok = [t for t in due if t.get("status") == "Done" and (fm.d(t.get("done_on")) or fm.d(t["due"])) <= fm.d(t["due"]) + dt.timedelta(2)]
    got["work"] = (_share(len(ok), len(due)), f"{len(ok)} of {len(due)} tasks were done on time.") if len(due) >= 3 else (None, "Fewer than 3 tasks were due.")

    now = growing(book, boqs, today)
    plots, left = {p.get("plot") for p, _ in now}, not_checked(book, boqs, today)
    got["checks"] = (_share(len(plots) - len(left), len(plots)), f"{len(plots) - len(left)} of {len(plots)} plots were checked.") if plots else (None, "No crop is in the field now.")

    w = [x for x in water_state(book, boqs, today) if x["level"] is not None]
    pts = [100 if x["pct"] is None else max(0, min(x["pct"], 100) - max(x["pct"] - 130, 0)) for x in w]
    got["water"] = (round(sum(pts) / len(pts)), f"{sum(x['level'] == 0 for x in w)} of {len(w)} watered crops got about the water they need.") if w else (None, "No water is written down for a watered crop.")

    seq = fm.crop_sequence(book)
    first = {(plot, s[0][0]) for plot, s in seq.items()}
    run = [p for p in book["crop_plans"] if (r := boqs.get(p["id"])) and r["harvest"] >= today and (p.get("plot"), str(p.get("plant"))[:7]) not in first]
    bad = {(x["Plot"], x["When"]) for x in fm.rotation_check(book) if x["Level"] != "🟢"}
    good = sum((p.get("plot"), str(p.get("plant"))[:7]) not in bad for p in run)
    got["rotation"] = (_share(good, len(run)), f"{good} of {len(run)} crop plans follow another crop family.") if run else (None, "The crop before is not known for the running plans.")

    sloped = [p for p in book["plots"] if p.get("slope_pct") not in (None, "")]
    steep, work = [p.get("name") for p in sloped if fm.num(p["slope_pct"]) >= farm_twin.STEEP], {x.get("plot") for x in book.get("practices") or []}
    safe = sum(n in work for n in steep)
    got["soil"] = (None, "The slope of the plots is not known. Draw them on the map.") if not sloped else (100, "No plot is steep.") if not steep else \
        (_share(safe, len(steep)), f"{safe} of {len(steep)} steep plots are protected.")

    bud = [x for x in fm.budget(book, boqs) if x["Planned"]]
    if any(x["Actual"] for x in bud):
        over = 100 * sum(max(x["Actual"] - x["Planned"], 0) for x in bud) / sum(x["Planned"] for x in bud)
        got["budget"] = (max(0, round(100 - 2 * over)), f"{over:.0f} % of the plan was spent on top." if over >= .5 else "No cost group is above its plan.")
    else:
        got["budget"] = (None, "No costs are written down yet.")

    over_ = [x for x in fm.performance(book, boqs) if x["Yield achieved %"] is not None and boqs[x["id"]]["harvest"] + dt.timedelta(30) <= today]
    plan = sum(x["Planned harvest (kg)"] for x in over_)
    pct = round(100 * sum(x["Actual harvest (kg)"] for x in over_) / plan) if plan else None
    got["harvest"] = (min(pct, 100), f"{pct} % of the planned harvest was reached.") if pct is not None else (None, "No finished crop with a harvest yet.")

    if book["plots"]:
        ended = [p["id"] for p in book["crop_plans"] if (r := boqs.get(p["id"])) and r["harvest"] + dt.timedelta(45) < today]
        have = {h.get("plan_id") for h in book["harvests"]}
        facts = {"plots drawn": all(p.get("ring") for p in book["plots"]), "soil known": all(str(p.get("soil") or "").strip() for p in book["plots"]),
                 "costs written": bool(fm.actual_costs(book)), "harvests written": all(i in have for i in ended)}
        miss = [k for k, v in facts.items() if not v]
        got["records"] = (_share(4 - len(miss), 4), "Missing: " + ", ".join(miss) + "." if miss else "Nothing is missing.")
    else:
        got["records"] = (None, "There is no plot yet.")

    parts = [{"key": k, "name": n, "symbol": s, "points": got[k][0], "fact": got[k][1], "how": how, "next": nxt} for k, (n, s, how, nxt) in SCORE.items()]
    known = [x["points"] for x in parts if x["points"] is not None]
    total = round(sum(known) / len(known)) if len(known) >= MIN_PARTS else None
    return {"total": total, "grade": next(g for lim, g in GRADES if total >= lim) if total is not None else None, "known": len(known), "parts": parts}


def raise_score(s: dict, n: int = 3) -> list[dict]:
    """The parts with the most points to win. 'gain' = points the whole score rises when the part reaches 100."""
    low = sorted((x for x in s["parts"] if x["points"] is not None and x["points"] < 90), key=lambda x: x["points"])
    return [{**x, "gain": round((100 - x["points"]) / s["known"])} for x in low[:n]]


# ---------------- files for other programs ----------------
PEOPLE = {"workers": ("name", "phone"), "tasks": ("worker",), "inspections": ("by",), "income": ("buyer",)}
TABLES = {"plots": "plots", "seasons": "seasons", "crop_plans": "crop_plans", "tasks": "tasks", "water_given": "watering", "field_checks": "inspections", "stock_items": "stock_items",
          "stock_moves": "moves", "expenses": "expenses", "income": "income", "harvests": "harvests", "workers": "workers", "goals": "goals", "crop_history": "history",
          "plant_health": "disease_reports", "satellite": "satellite", "trees": "trees", "land_work": "practices", "soil_change": "soil_change"}


def _cell(v):
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, str) and v[:1] in "=+@-\t\r":
        try:
            float(v)
        except ValueError:
            return "'" + v                     # a text that starts like a formula must stay text in Excel
    return "" if v is None else v


def csv_files(book: dict, people: bool = False) -> dict[str, str]:
    """{file name: CSV text}, one file for each list with records. people = False leaves out names and phone numbers of people."""
    names = {p["id"]: fm.plan_label(p) for p in book["crop_plans"]}
    out = {}
    for file, key in TABLES.items():
        rows = [{k: v for k, v in r.items() if k != "ring" and (people or k not in PEOPLE.get(key, ()))} for r in book.get(key) or []]
        if not rows:
            continue
        for r in rows:
            if "plan_id" in r:
                r["crop_plan"] = names.get(r["plan_id"], "")
        buf = io.StringIO()
        w = csv.DictWriter(buf, list(dict.fromkeys(k for r in rows for k in r)), lineterminator="\r\n")
        w.writeheader()
        w.writerows({k: _cell(v) for k, v in r.items()} for r in rows)
        out[f"{file}.csv"] = buf.getvalue()
    return out


def _ring(ring) -> list[list[float]]:
    """Closed and counter-clockwise, as GeoJSON asks (RFC 7946)."""
    r = [[round(float(x), 7), round(float(y), 7)] for x, y in ring]
    if r[0] != r[-1]:
        r.append(r[0])
    return r if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:])) > 0 else r[::-1]


def features(book: dict, boqs: dict, today: dt.date) -> list[dict]:
    """Every drawn plot as a GeoJSON feature with what stands on it."""
    checks = last_checks(book)
    out = []
    for r in farm_twin.state(book, boqs, [], today):
        if len(r["ring"] or []) < 3:
            continue
        c = checks.get(r["name"])
        out.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [_ring(r["ring"])]}, "properties": {
            "plot": str(r["name"]), "area_m2": round(r["area_m2"]), "soil": r["soil"] or None, "height_m": r["height"], "slope_pct": r["slope"], "crop": r["crop"],
            "crop_day": r["day"], "harvest_from": r["harvest"].isoformat() if r["harvest"] else None, "planned_kg": r["kg"], "late_tasks": r["late"],
            "ndvi": r["sat"]["ndvi"] if r["sat"] else None, "ndvi_date": r["sat"]["date"] if r["sat"] else None, "last_check": c["date"] if c else None,
            "check_found": ", ".join(f["key"] for f in findings(c)) or None if c else None}})
    return out


def geojson(feats: list[dict], name: str) -> str:
    return json.dumps({"type": "FeatureCollection", "name": name, "features": feats}, ensure_ascii=False, default=str)


def kml(feats: list[dict], name: str) -> str:
    """The same plots for Google Earth."""
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>', f"<name>{escape(name)}</name>",
           '<Style id="p"><LineStyle><color>ff32cd32</color><width>3</width></LineStyle><PolyStyle><color>4032cd32</color></PolyStyle></Style>']
    for f in feats:
        p = f["properties"]
        data = "".join(f'<Data name="{k}"><value>{escape(str(v))}</value></Data>' for k, v in p.items() if v is not None)
        ring = " ".join(f"{x},{y}" for x, y in f["geometry"]["coordinates"][0])
        out.append(f"<Placemark><name>{escape(p['plot'])}</name><styleUrl>#p</styleUrl><ExtendedData>{data}</ExtendedData>"
                   f"<Polygon><outerBoundaryIs><LinearRing><coordinates>{ring}</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>")
    return "\n".join([*out, "</Document></kml>"])


def package(book: dict, boqs: dict, today: dt.date, people: bool = False) -> bytes:
    """One zip: every table as CSV, the plots as GeoJSON and KML, and a short explanation."""
    name, cur, feats = str(book["farm"].get("name") or "Farm"), book["farm"].get("currency", "USD"), features(book, boqs, today)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for file, text in csv_files(book, people).items():
            z.writestr(f"tables/{file}", "\ufeff" + text)                  # the mark lets Excel read accents
        if feats:
            z.writestr("map/plots.geojson", geojson(feats, name))
            z.writestr("map/plots.kml", kml(feats, name))
        z.writestr("README.txt", "\r\n".join((
            f"{name}, exported {today.isoformat()}" + (" - EXAMPLE DATA, not a real farm" if name.startswith("DEMO") else ""), "",
            "tables/*.csv: records typed by the farm. UTF-8, comma between the columns, point for decimals, dates as year-month-day.",
            f"Money in {cur}. Areas in m2, water in m3, harvest in kg, yield in tonnes per hectare.",
            "map/plots.geojson (QGIS, ArcGIS) and map/plots.kml (Google Earth): drawn plots, longitude and latitude in WGS 84 (EPSG:4326).",
            "crop_day, harvest_from and planned_kg are calculated by the app; ndvi is a satellite measurement on ndvi_date.",
            "Names and phone numbers of people are " + ("included: share this file with care." if people else "left out."))))
    return buf.getvalue()
