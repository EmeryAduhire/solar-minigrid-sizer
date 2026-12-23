"""A programme of an NGO or a government office: places, activities, budget, results, field visits, photos. No screen code.

Privacy: people are only counted. Names, phone numbers, e-mails and ID numbers are refused (see private()), and a photo loses its hidden data.
Every total can be checked by hand from the tables; nothing is estimated without saying so.
"""
from __future__ import annotations

import base64
import datetime as dt
import io
import math
import re

import areas

ADD, NEWEST = "Add up all reports", "Newest value of each place"
STATES = ("Reached", "On the way", "Behind", "Not measured yet")
MOST = {"places": 60, "work": 200, "budget": 60, "spent": 1000, "targets": 40, "visits": 1500, "photos": 12}
PHOTO_KB = 45
TEXT = {"places": ("name", "code"), "work": ("what", "place", "start", "end", "line"), "budget": ("line",), "spent": ("date", "line", "note"),
        "targets": ("name", "unit", "kind"), "visits": ("date", "place", "work", "target", "seen", "next"), "photos": ("date", "place", "words", "jpg")}
NUMBER = {"places": ("lat", "lon"), "work": ("done",), "budget": ("plan",), "spent": ("amount",), "targets": ("base", "goal"),
          "visits": ("women", "men", "young", "disabled", "value"), "photos": ("lat", "lon")}
ABOUT = ("name", "goal", "owner", "donor", "start", "end", "money", "story")
FORM = {"date": "Date", "place": "Place", "work": "Activity", "women": "Women", "men": "Men", "young": "Of them under 30", "disabled": "Of them with a disability",
        "target": "Result measured", "value": "Value", "seen": "What did you see?", "next": "What must be done next?"}


class BadFile(Exception):
    """The message says what is wrong and what to do."""


def empty() -> dict:
    return {"about": dict.fromkeys(ABOUT, "") | {"example": False}, **{k: [] for k in MOST}}


def num(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def day(x) -> dt.date | None:
    if isinstance(x, dt.datetime):
        return x.date()
    if isinstance(x, dt.date):
        return x
    try:
        return dt.date.fromisoformat(str(x)[:10])
    except ValueError:
        return None


def clean(d: dict) -> dict:
    """A saved programme with only known names and right types, so an old or changed file cannot break a page."""
    out = empty()
    a = d.get("about") if isinstance(d.get("about"), dict) else {}
    out["about"] |= {k: str(a.get(k) or "")[:2500 if k == "story" else 400] for k in ABOUT} | {"example": bool(a.get("example"))}
    for t, most in MOST.items():
        for r in (d.get(t) if isinstance(d.get(t), list) else [])[:most]:
            if isinstance(r, dict):
                row = {k: str(r.get(k) or "")[:90_000 if k == "jpg" else 400] for k in TEXT[t]} | {k: num(r.get(k)) for k in NUMBER[t]}
                if t == "places":
                    row["exact"] = bool(r.get("exact"))
                if t == "photos" and not _picture(row["jpg"]):
                    continue
                out[t].append(row)
    return out


# ---------------- privacy ----------------
def private(text) -> str | None:
    """Why this text may not be kept, or None. Finds e-mails, phone numbers and ID numbers; it cannot find names."""
    t = str(text or "")
    if re.search(r"[\w.+-]+@[\w-]+\.\w{2,}", t):
        return "an e-mail address"
    for m in re.finditer(r"\+?\d[\d\s().-]{7,}\d", t):
        digits = re.sub(r"\D", "", m.group())
        if re.fullmatch(r"\s*(\d{4}-\d\d-\d\d|\d\d[./-]\d\d[./-]\d{4})\s*", m.group()) or re.fullmatch(r"-?\d+\.\d+", m.group().strip()):
            continue                                        # a date or a decimal number
        if len(digits) >= 14:
            return "an ID number"
        if len(digits) >= 9 and (m.group().startswith(("+", "0")) or len(digits) >= 11):
            return "a phone number"
    return None


def private_in(book: dict) -> list[tuple[str, str]]:
    """[(table, what)] of all private data found."""
    out = [("about", w) for k in ("name", "goal", "owner", "donor", "story") if (w := private(book["about"][k]))]
    return out + [(t, w) for t in MOST for r in book[t] for k in TEXT[t] if k not in ("jpg", "code", "date", "start", "end") and (w := private(r[k]))]


def until(book: dict, last: dt.date) -> dict:
    """The same programme with only the visits, payments and photos up to this day."""
    return {**book, **{t: [r for r in book[t] if not r["date"] or r["date"] <= last.isoformat()] for t in ("visits", "spent", "photos")}}


# ---------------- sums ----------------
def people(book: dict) -> dict:
    """Seats taken (the same person can come twice) and how many different people at least and at most."""
    v = [r for r in book["visits"] if (r["women"] or 0) + (r["men"] or 0) > 0]
    women, men = sum(r["women"] or 0 for r in v), sum(r["men"] or 0 for r in v)
    largest: dict[str, float] = {}
    rows: dict[str, dict] = {}
    for r in v:
        n = (r["women"] or 0) + (r["men"] or 0)
        largest[r["place"]] = max(largest.get(r["place"], 0), n)
        o = rows.setdefault(r["place"], {"place": r["place"], "meetings": 0, "women": 0, "men": 0})
        o["meetings"] += 1
        o["women"] += r["women"] or 0
        o["men"] += r["men"] or 0
    return {"seats": women + men, "women": women, "men": men, "young": sum(r["young"] or 0 for r in v), "disabled": sum(r["disabled"] or 0 for r in v), "least": sum(largest.values()),
            "share": women / (women + men) if women + men else None, "meetings": len(v), "by_place": [{**o, "least": largest[p]} for p, o in rows.items()]}


def time_share(book: dict, today: dt.date) -> float | None:
    a, b = day(book["about"]["start"]), day(book["about"]["end"])
    return min(max((today - a).days / (b - a).days, 0.0), 1.0) if a and b and b > a else None


def results(book: dict, today: dt.date) -> list[dict]:
    """Each target: value now, share of the way, state. A straight line in time is the only comparison: many results come late, the page says so."""
    t, out = time_share(book, today), []
    for x in book["targets"]:
        got = sorted((r for r in book["visits"] if r["target"] == x["name"] and r["value"] is not None), key=lambda r: r["date"])
        base, goal, now = x["base"] or 0.0, x["goal"], None
        if got and x["kind"] == NEWEST:
            last = {r["place"]: r["value"] for r in got}
            now = sum(last.values()) / len(last)
        elif got:
            now = base + sum(r["value"] for r in got)
        share = (now - base) / (goal - base) if now is not None and goal is not None and goal != base else None
        state = STATES[3] if now is None or share is None else STATES[0] if share >= 1 - 1e-9 else STATES[1] if t is None or share >= t - .1 else STATES[2]
        out.append({**x, "now": now, "share": share, "state": state, "reports": len(got), "last": got[-1]["date"] if got else ""})
    return out


def money(book: dict, today: dt.date) -> dict:
    """Planned, spent and left for each line, and where the spending goes at this speed."""
    lines = {b["line"]: {"line": b["line"], "plan": b["plan"] or 0.0, "spent": 0.0} for b in book["budget"] if b["line"]}
    other = 0.0
    for x in book["spent"]:
        if x["line"] in lines:
            lines[x["line"]]["spent"] += x["amount"] or 0
        else:
            other += x["amount"] or 0
    rows = [{**r, "left": r["plan"] - r["spent"], "share": r["spent"] / r["plan"] if r["plan"] else None} for r in lines.values()]
    plan, spent = sum(r["plan"] for r in rows), sum(r["spent"] for r in rows) + other
    t = time_share(book, today)
    return {"rows": rows, "plan": plan, "spent": spent, "other": other, "left": plan - spent, "share": spent / plan if plan else None, "end": spent / t if t and t >= .1 and spent else None}


def work(book: dict, today: dt.date) -> list[dict]:
    out = []
    for x in book["work"]:
        done, a, b = min(max(x["done"] or 0, 0), 100), day(x["start"]), day(x["end"])
        state = "Done" if done >= 100 else "Late" if b and b < today else "Should have started" if a and a < today and not done else "Running" if done or (a and a <= today) else "Planned"
        out.append({**x, "done": done, "state": state, "late": (today - b).days if state == "Late" else 0})
    return out


def work_share(book: dict) -> float | None:
    """How much of the work is done: activities count with their budget line, or equally when no budget is linked."""
    plan = {b["line"]: b["plan"] or 0.0 for b in book["budget"]}
    same = [x["line"] for x in book["work"]]
    rows = [(min(max(x["done"] or 0, 0), 100) / 100, plan.get(x["line"], 0.0) / max(same.count(x["line"]), 1)) for x in book["work"]]
    if not rows:
        return None
    if all(w > 0 for _, w in rows):
        return sum(a * w for a, w in rows) / sum(w for _, w in rows)
    return sum(a for a, _ in rows) / len(rows)


def distance_km(a: dict, b: dict) -> float:
    p, q = math.radians(a["lat"]), math.radians(b["lat"])
    h = math.sin((q - p) / 2) ** 2 + math.cos(p) * math.cos(q) * math.sin(math.radians(b["lon"] - a["lon"]) / 2) ** 2
    return 6371 * 2 * math.asin(min(1, math.sqrt(h)))


# ---------------- what needs attention ----------------
def _names(rows, key="what", most: int = 3) -> str:
    got = [r[key] for r in rows]
    return ", ".join(got[:most]) + (f" +{len(got) - most}" if len(got) > most else "")


def checks(book: dict, today: dt.date) -> list[tuple[str, str, str, str]]:
    """(state, what and where, why it matters, what next); state = good, look, bad"""
    out = []
    w, m, res, p, t, ws = work(book, today), money(book, today), results(book, today), people(book), time_share(book, today), work_share(book)
    late = sorted((x for x in w if x["state"] == "Late"), key=lambda x: -x["late"])
    if late:
        out.append(("bad", f"Late activities: {_names(late)}", f"The longest delay is {late[0]['late']} days. Later work often depends on it.", "Ask why, write a new date, and tell the donor before the report is due."))
    wait = [x for x in w if x["state"] == "Should have started"]
    if wait:
        out.append(("look", f"Activities that should have started: {_names(wait)}", "Their first day has passed and nothing is done yet.", "Start them, or change the plan and write why."))
    over = [r for r in m["rows"] if r["spent"] > r["plan"]]
    if over:
        out.append(("bad", f"Budget lines spent over their plan: {_names(over, 'line')}", "Many donors refuse costs over the line without a written yes.", "Ask the donor for a budget change before you spend more."))
    if m["other"]:
        out.append(("look", f"Money without a budget line: {m['other']:,.0f}", "An auditor will ask what it was for.", "Choose a budget line for each payment."))
    if m["share"] is not None and ws is not None and m["share"] > ws + .15:
        out.append(("bad", f"{100 * m['share']:.0f} % of the money is spent, but {100 * ws:.0f} % of the work is done", "At this speed the money ends before the work.", "Compare prices and quantities with the plan, and update how much of each activity is done."))
    elif m["share"] is not None and t is not None and m["share"] < t - .25:
        out.append(("look", f"{100 * t:.0f} % of the time has passed, but only {100 * m['share']:.0f} % of the money is spent", "The donor may take back money that is not used.", "Check if payments are missing in the table, or plan the work again."))
    behind = [r for r in res if r["state"] == STATES[2]]
    if behind:
        out.append(("look", f"Results behind the plan: {_names(behind, 'name')}", "They are more than 10 points under a straight line from start to end. Some results, like a harvest, only come late.", "Look at each one: is it late, or does it come at the end?"))
    blank = [r for r in res if r["state"] == STATES[3]]
    if blank:
        out.append(("look", f"Results without a measurement: {_names(blank, 'name')}", "A result nobody measured cannot be reported.", "Measure it at the next field visit."))
    if p["share"] is not None and p["share"] < .4:
        out.append(("look", f"Women are {100 * p['share']:.0f} % of the people counted", "Much of the farm work is done by women. If they are not there, the training may not reach the field.", "Ask women which day, hour and place suit them."))
    last: dict[str, str] = {}
    for v in book["visits"]:
        last[v["place"]] = max(last.get(v["place"], ""), v["date"])
    running = t is None or 0 < t < 1
    old = [x for x in book["places"] if running and (not last.get(x["name"]) or (day(last[x["name"]]) and (today - day(last[x["name"]])).days > 90))]
    if old:
        out.append(("look", f"Places without a visit in the last 90 days: {_names(old, 'name')}", "Problems there are not seen in time.", "Plan a visit and fill in the field form."))
    at = {x["name"]: x for x in book["places"] if x["lat"] is not None and x["exact"]}
    far = [f for f in book["photos"] if f["lat"] is not None and f["place"] in at and distance_km(f, at[f["place"]]) > 5]
    if far:
        out.append(("look", f"Photos taken more than 5 km from their place: {_names(far, 'place')}", "A reader of the report may doubt the photo.", "Check the place of the photo or the position of the place."))
    todo = sorted((v for v in book["visits"] if v["next"]), key=lambda v: v["date"], reverse=True)
    if todo:
        out.append(("look", f"Newest task from the field, {todo[0]['place'] or '–'}, {todo[0]['date']}: {todo[0]['next'][:120]}", (todo[0]["seen"] or "–")[:160], "Say who does it and until when."))
    if not out and (w or res):
        out.append(("good", "Nothing needs attention now", "Work, money and results are on their way.", "Fill in the field form at the next visit."))
    return sorted(out, key=lambda c: ("bad", "look", "good").index(c[0]))


def problems(book: dict) -> list[str]:
    """Mistakes in the tables that make the sums wrong."""
    out, a, b = [], day(book["about"]["start"]), day(book["about"]["end"])
    if a and b and b <= a:
        out.append("The programme ends before it starts.")
    for i, x in enumerate(book["work"], 1):
        p, q = day(x["start"]), day(x["end"])
        if p and q and q < p:
            out.append(f"Activities, line {i}: the end is before the start.")
    for t, key, name in (("work", "what", "Activities"), ("budget", "line", "Budget"), ("targets", "name", "Results"), ("places", "name", "Places")):
        got = [r[key] for r in book[t] if r[key]]
        if t != "work" and len(set(got)) < len(got):
            out.append(f"{name}: two lines have the same name.")
    for i, v in enumerate(book["visits"], 1):
        n = (v["women"] or 0) + (v["men"] or 0)
        if (v["young"] or 0) > n or (v["disabled"] or 0) > n:
            out.append(f"Field visits, line {i}: more young or disabled people than people in all.")
        if any((v[k] or 0) < 0 for k in ("women", "men", "young", "disabled")):
            out.append(f"Field visits, line {i}: a number of people is below zero.")
    for x in book["targets"]:
        if x["goal"] is not None and x["goal"] == (x["base"] or 0):
            out.append(f"Result {x['name']}: the goal is the same as the value at the start.")
    return out


# ---------------- field form without internet ----------------
def template(book: dict) -> dict:
    """Tables of an Excel file that the field team fills in without internet."""
    import pandas as pd
    lists = {"Place": [x["name"] for x in book["places"]], "Activity": [x["what"] for x in book["work"]], "Result measured": [x["name"] for x in book["targets"]]}
    n = max([len(v) for v in lists.values()] + [1])
    return {"Visits": pd.DataFrame([{v: "" for v in FORM.values()}]), "Names to use": pd.DataFrame({k: v + [""] * (n - len(v)) for k, v in lists.items()}),
            "Help": pd.DataFrame({"How to fill it in": ["One line for each visit. Date as 2026-12-31. Write places, activities and results exactly as in the sheet 'Names to use'.",
                                                        "Only count people. Do not write names, phone numbers or ID numbers."]})}


def read_visits(data: bytes, book: dict) -> tuple[list[dict], list[str]]:
    """(good lines, messages about lines left out) of a filled Excel or CSV file."""
    import pandas as pd
    try:
        t = pd.read_excel(io.BytesIO(data), sheet_name=0) if data[:2] == b"PK" else pd.read_csv(io.BytesIO(data), sep=None, engine="python", encoding="utf-8-sig")
    except Exception as e:
        print("visits file:", repr(e))
        raise BadFile("This file could not be read. Use the Excel form from this page.") from None
    back = {v.lower(): k for k, v in FORM.items()} | {_fr(v).lower(): k for k, v in FORM.items()}
    t = t.rename(columns=lambda c: back.get(str(c).strip().lower(), str(c)))
    if not {"date", "place"} <= set(t.columns):
        raise BadFile("The first line must have the names of the form: Date, Place, Activity, Women, Men and so on. Use the Excel form from this page.")
    good, bad = [], []
    known = {"place": {x["name"] for x in book["places"]}, "work": {x["what"] for x in book["work"]}, "target": {x["name"] for x in book["targets"]}}
    for i, r in enumerate(t.to_dict("records")[:MOST["visits"]], 2):
        r = {k: "" if v is None or v != v else v for k, v in r.items()}
        if not any(str(r.get(k, "")).strip() for k in FORM):
            continue
        row = {k: str(r.get(k, "")).strip()[:400] for k in TEXT["visits"]} | {k: num(r.get(k)) for k in NUMBER["visits"]}
        d = day(r.get("date"))
        wrong = [k for k in ("place", "work", "target") if row[k] and row[k] not in known[k]]
        if not d:
            bad.append(f"Line {i}: the date is not right. Write it as 2026-12-31.")
        elif not row["place"] or wrong:
            bad.append(f"Line {i}: this name is not in the programme: {row[wrong[0]] if wrong else '–'}")
        elif why := next((w for k in ("seen", "next") if (w := private(row[k]))), None):
            bad.append(f"Line {i}: it contains {why}. Take it out.")
        else:
            good.append({**row, "date": d.isoformat()})
    return good, bad


def _fr(x: str) -> str:
    import i18n
    return i18n.translate(x, "fr")


# ---------------- photos ----------------
def _picture(text: str) -> bool:
    try:
        return base64.b64decode(text, validate=True)[:3] == b"\xff\xd8\xff"
    except (ValueError, TypeError):
        return False


def photo(data: bytes) -> dict:
    """{'jpg', 'lat', 'lon', 'date'} of a camera picture: small, and without its hidden data (camera, owner, position)."""
    from PIL import Image, ImageOps
    try:
        im = Image.open(io.BytesIO(data))
        if im.width * im.height > 120_000_000:
            raise ValueError
        ex = im.getexif()
        gps, more = ex.get_ifd(0x8825), ex.get_ifd(0x8769)
        im = ImageOps.exif_transpose(im).convert("RGB")
    except Exception as e:
        print("photo:", repr(e))
        raise BadFile("This picture could not be read. Use a JPG or PNG file.") from None

    def angle(k, sign):
        try:
            a, b, c = (float(v) for v in gps[k])
            v = (a + b / 60 + c / 3600) * (-1 if str(gps.get(k - 1, "")).upper().startswith(sign) else 1)
            return round(v, 6) if math.isfinite(v) else None
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            return None
    lat, lon = angle(2, "S"), angle(4, "W")
    if lat is None or lon is None or abs(lat) > 90 or abs(lon) > 180 or (lat == 0 and lon == 0):
        lat = lon = None
    when = day(str(more.get(0x9003) or ex.get(0x0132) or "")[:10].replace(":", "-"))
    size, quality = 640, 70
    while True:
        small = im.copy()
        small.thumbnail((size, size))
        b = io.BytesIO()
        Image.frombytes("RGB", small.size, small.tobytes()).save(b, "JPEG", quality=quality, optimize=True)      # only the points of the picture are kept
        if b.tell() <= PHOTO_KB * 1024 or size <= 240:
            return {"jpg": base64.b64encode(b.getvalue()).decode(), "lat": lat, "lon": lon, "date": when.isoformat() if when else ""}
        size, quality = int(size * .85), max(quality - 8, 45)


# ---------------- satellite and maps ----------------
def codes(book: dict) -> list[str]:
    return list(dict.fromkeys(x["code"] for x in book["places"] if areas.info(x["code"])))


def satellite(book: dict) -> dict | None:
    """Greenness of the places before and after the start against similar places (insight.impact), or None."""
    import insight as ins
    got, a = codes(book), day(book["about"]["start"])
    if not got or not a:
        return None
    country = areas.info(got[0])["country"]
    got = [c for c in got if areas.info(c)["country"] == country]
    home = {areas.info(c)["district"] for c in got}
    others = [c for c in ins.similar(got, country, 80) if areas.info(c)["district"] not in home][:20]
    x = ins.impact(got, others, country, a.year)
    return x and x | {"country": country, "year": a.year}


def layers(book: dict) -> dict:
    """Places and photos for a GIS program."""
    p = people(book)
    by = {r["place"]: r for r in p["by_place"]}
    out = {"places": [{"type": "Point", "xy": [(x["lon"], x["lat"])], "props": {"name": x["name"], "exact": "yes" if x["exact"] else "middle of the area", "seats": (by.get(x["name"]) or {}).get("women", 0) + (by.get(x["name"]) or {}).get("men", 0),
                                                                              "meetings": (by.get(x["name"]) or {}).get("meetings", 0)}} for x in book["places"] if x["lat"] is not None],
           "photos": [{"type": "Point", "xy": [(x["lon"], x["lat"])], "props": {"place": x["place"], "date": x["date"], "words": x["words"]}} for x in book["photos"] if x["lat"] is not None]}
    return {k: v for k, v in out.items() if v}


# ---------------- example ----------------
def example(country: str, district: str, today: dt.date, currency: str) -> dict:
    """A programme with invented numbers, to learn the page. It says so everywhere."""
    by = areas.districts()
    d = areas.district_name(district) or next(x for x, s in by.items() if areas.country(x) == country)
    got = list(by[d].items())[:3]
    a = today - dt.timedelta(days=240)

    def on(n):
        return (a + dt.timedelta(days=n)).isoformat()
    names = [n for n, _ in got]
    b = empty()
    b["about"] = {"name": "Example: water and vegetables", "goal": "Farm families grow vegetables in the dry season with little water.", "owner": "Example organisation", "donor": "Example donor",
                  "start": on(0), "end": on(720), "money": currency, "story": "", "example": True}
    b["places"] = [{"name": n, "code": c, "lat": areas.index()[c]["at"][0], "lon": areas.index()[c]["at"][1], "exact": False} for n, c in got]
    b["budget"] = [{"line": "Training", "plan": 4_000_000.0}, {"line": "Irrigation kits", "plan": 12_000_000.0}, {"line": "Staff and transport", "plan": 6_000_000.0}]
    b["work"] = [{"what": "Training in water saving", "place": "", "start": on(10), "end": on(200), "done": 80.0, "line": "Training"}, {"what": "Install drip kits", "place": names[0], "start": on(60), "end": on(300), "done": 45.0, "line": "Irrigation kits"},
                 {"what": "Follow the farms", "place": "", "start": on(120), "end": on(700), "done": 15.0, "line": "Staff and transport"}]
    b["spent"] = [{"date": on(40), "line": "Training", "amount": 2_900_000.0, "note": "4 trainings"}, {"date": on(90), "line": "Irrigation kits", "amount": 5_100_000.0, "note": "First 30 kits"}, {"date": on(200), "line": "Staff and transport", "amount": 1_700_000.0, "note": ""}]
    b["targets"] = [{"name": "Farm families with a drip kit", "unit": "families", "kind": ADD, "base": 0.0, "goal": 120.0}, {"name": "Water used on one hectare", "unit": "m³ in a week", "kind": NEWEST, "base": 350.0, "goal": 220.0},
                    {"name": "Income from vegetables", "unit": f"{currency} in a season", "kind": NEWEST, "base": 90_000.0, "goal": 180_000.0}]

    def visit(n, place, act, women, men, young, target="", value=None, seen="", nxt=""):
        return {"date": on(n), "place": place, "work": act, "women": women, "men": men, "young": young, "disabled": 1.0, "target": target, "value": value, "seen": seen, "next": nxt}
    t, k = b["targets"][0]["name"], b["targets"][1]["name"]
    b["visits"] = [visit(20, names[0], b["work"][0]["what"], 22.0, 13.0, 9.0), visit(35, names[1 % len(names)], b["work"][0]["what"], 18.0, 16.0, 8.0), visit(70, names[0], b["work"][1]["what"], 10.0, 6.0, 4.0, t, 16.0),
                   visit(130, names[1 % len(names)], b["work"][1]["what"], 9.0, 5.0, 3.0, t, 14.0), visit(180, names[0], b["work"][2]["what"], 12.0, 7.0, 5.0, k, 290.0, "Two filters are blocked by sand.", "Show the farmers how to wash the filter every week.")]
    return clean(b)
