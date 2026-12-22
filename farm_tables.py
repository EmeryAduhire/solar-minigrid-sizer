"""Farm books <-> database tables: clean rows for supabase_farm_management.sql, saving with rights, totals.

The farm book (JSON) stays the complete record; the tables are refreshed from it at every save, so that many
farms can be added up. No UI here.
"""
from __future__ import annotations

import datetime as dt
import math
import uuid

import farm_mgmt as fm
import projects as prj

MIN_PEOPLE = 5            # institutions never see a group with fewer farm owners than this


class NotAllowed(Exception):
    """The signed-in person may not change this farm."""


# ---------------- cleaning ----------------
def clean(x):
    """JSON-safe copy: dates as ISO text, no NaN or infinity, no NUL characters (Postgres refuses them)."""
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if x is None or isinstance(x, (bool, int)):
        return x
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, str):
        return x.replace("\x00", "")
    if hasattr(x, "item"):                        # numpy number
        return clean(x.item())
    if isinstance(x, (dt.date, dt.datetime)):     # also pandas timestamps (NaT gives "NaT")
        t = x.isoformat()
        return None if t == "NaT" else t
    return str(x)


def _n(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _d(x) -> str | None:
    v = fm.d(x)
    return v.isoformat() if v else None


def _t(x) -> str | None:
    return None if x is None or x == "" or (isinstance(x, float) and math.isnan(x)) else str(x).replace("\x00", "")


def _b(x) -> bool:
    return x is True or str(x).lower() == "true"


# table -> (list in the farm book, {column: (field in the book, converter)})
SPEC = {
    "seasonal_plans": ("seasons", {"name": ("name", _t), "start_date": ("start", _d), "end_date": ("end", _d),
                                   "notes": ("notes", _t)}),
    "farm_goals": ("goals", {"goal": ("goal", _t), "measure": ("measure", _t), "target": ("target", _n),
                             "achieved": ("achieved", _n), "due_date": ("by", _d)}),
    "crop_history": ("history", {"plot": ("plot", _t), "season": ("season", _t), "crop": ("crop", _t)}),
    "farm_workers": ("workers", {"name": ("name", _t), "role": ("role", _t), "phone": ("phone", _t),
                                 "daily_rate": ("daily_rate", _n)}),
    "farm_tasks": ("tasks", {"crop_plan_id": ("plan_id", _t), "task": ("task", _t), "category": ("category", _t),
                             "due_date": ("due", _d), "status": ("status", _t), "done_on": ("done_on", _d),
                             "worker": ("worker", _t), "person_days": ("person_days", _n), "input_item": ("item", _t),
                             "input_qty": ("qty", _n), "notes": ("notes", _t)}),
    "inventory": ("stock_items", {"item": ("item", _t), "category": ("category", _t), "unit": ("unit", _t),
                                  "min_stock": ("min_stock", _n)}),
    "inventory_transactions": ("moves", {"tx_date": ("date", _d), "item": ("item", _t), "tx_type": ("type", _t),
                                         "qty": ("qty", _n), "cost": ("cost", _n), "crop_plan_id": ("plan_id", _t),
                                         "task_id": ("task_id", _t), "note": ("note", _t)}),
    "farm_expenses": ("expenses", {"crop_plan_id": ("plan_id", _t), "spent_on": ("date", _d), "category": ("category", _t),
                                   "item": ("item", _t), "amount": ("amount", _n), "note": ("note", _t)}),
    "farm_income": ("income", {"crop_plan_id": ("plan_id", _t), "received_on": ("date", _d), "buyer": ("buyer", _t),
                               "qty_kg": ("qty_kg", _n), "amount": ("amount", _n)}),
    "harvest_records": ("harvests", {"crop_plan_id": ("plan_id", _t), "harvested_on": ("date", _d),
                                     "harvested_kg": ("harvested_kg", _n), "lost_kg": ("lost_kg", _n),
                                     "stored_kg": ("stored_kg", _n), "note": ("note", _t)}),
    "plant_health_reports": ("disease_reports", {"seen_on": ("date", _d), "plot": ("plot", _t), "crop": ("crop", _t),
                                                 "method": ("method", _t), "problem": ("problem", _t),
                                                 "problem_type": ("type", _t), "score_pct": ("score_pct", _n),
                                                 "status": ("status", _t)}),
    "satellite_readings": ("satellite", {"field": ("field", _t), "image_date": ("date", _d), "ndvi": ("ndvi", _n),
                                         "ndmi": ("ndmi", _n), "ndwi": ("ndwi", _n), "clear_pct": ("clear_pct", _n),
                                         "level": ("level", _t), "source": ("source", _t)}),
    "farm_plots": ("plots", {"name": ("name", _t), "area_m2": ("area_m2", _n), "soil": ("soil", _t),
                             "elevation_m": ("elevation_m", _n), "slope_pct": ("slope_pct", _n), "notes": ("notes", _t)}),
}


def _ids(recs: list[dict], prefix: str) -> list[str]:
    """Each record's own id, or its place in the list; never the same id twice in one farm."""
    seen, out = set(), []
    for i, r in enumerate(recs):
        k = str(r.get("id") or f"{prefix}-{i + 1}")
        while k in seen:
            k += "x"
        seen.add(k)
        out.append(k)
    return out


def boqs_of(book: dict, clim: dict | None = None, lat: float = 0.0) -> dict:
    fx = fm.num(book["farm"].get("fx"), 1.0) or 1.0
    return {p["id"]: fm.plan_boq(p, clim, lat, fx) for p in book["crop_plans"]}


def rows(book: dict, boqs: dict) -> dict[str, list[dict]]:
    """Every table's rows for one farm (farm_id is added by the database function)."""
    out = {}
    for table, (key, cols) in SPEC.items():
        recs = book.get(key) or []
        out[table] = [{"id": i, **{c: conv(r.get(f)) for c, (f, conv) in cols.items()}}
                      for i, r in zip(_ids(recs, key), recs)]
    for row, p in zip(out["farm_plots"], book["plots"]):
        ring = [[_n(x), _n(y)] for x, y in (p.get("ring") or [])]
        if len(ring) >= 3 and ring[0] != ring[-1]:
            ring.append(ring[0])
        row["boundary"] = {"type": "Polygon", "coordinates": [ring]} if len(ring) >= 4 else None

    plans = book["crop_plans"]
    ids = _ids(plans, "plan")
    perf = fm.performance(book, boqs)
    out["crop_plans"], out["farm_performance"] = [], []
    for i, p, f in zip(ids, plans, perf):
        r = boqs.get(p["id"])
        out["crop_plans"].append({
            "id": i, "season": _t(p.get("season")), "plot": _t(p.get("plot")), "crop": _t(p.get("crop")),
            "area_m2": _n(p.get("area_m2")), "planting_date": _d(p.get("plant")),
            "harvest_date": _d(r["harvest"]) if r else None, "watering": _t(p.get("watering")),
            "acid_soil": _b(p.get("acid_soil")), "yield_t_ha": _n(p.get("yield_t_ha")), "price_per_kg": _n(p.get("price_kg"))})
        out["farm_performance"].append({
            "id": i, "crop": _t(p.get("crop")), "season": _t(p.get("season")), "area_m2": _n(p.get("area_m2")),
            "planned_kg": _n(f["Planned harvest (kg)"]), "actual_kg": _n(f["Actual harvest (kg)"]),
            "planned_cost": _n(f["Planned cost"]), "actual_cost": _n(f["Actual cost"]),
            "planned_income": _n(f["Planned income"]), "income": _n(f["Actual income"]),
            "water_m3": _n(f["Water planned (m³)"])})

    fa, t = book["farm"], fm.totals(book, boqs)
    fx = _n(fa.get("fx"))
    out["farms"] = [{
        "name": _t(fa.get("name")) or "Farm", "holder_name": _t(fa.get("owner")), "district": _t(fa.get("district")),
        "lat": _n(fa.get("lat")), "lon": _n(fa.get("lon")), "currency": _t(fa.get("currency")) or "USD",
        "usd_rate": fx if fx and fx > 0 else 1.0, "is_demo": str(fa.get("name") or "").startswith("DEMO"),
        "land_m2": _n(fm.plots_area(book)) or 0.0, "planned_cost": _n(t["planned_cost"]) or 0.0,
        "actual_cost": _n(t["actual_cost"]) or 0.0, "income": _n(t["income"]) or 0.0,
        "net_profit": _n(t["net_profit"]) or 0.0, "planned_kg": _n(t["planned_kg"]) or 0.0,
        "actual_kg": _n(t["actual_kg"]) or 0.0}]
    return out


# ---------------- saving ----------------
def stamp() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="microseconds")


def save(store, user: str, role: str | None, meta: dict, book: dict, boqs: dict,
         shared_with: list[str] | None = None) -> dict:
    """Save a farm to the account. Rights are checked against what is stored now, not against the open page.

    meta: {id, updated_at} of the farm that was opened, or {} for a new farm. shared_with: only the farm's owner
    can change it. Raises NotAllowed, or store.FarmChanged when somebody saved the farm after it was opened.
    """
    if not (user and role):
        raise NotAllowed
    old = store.get_project(meta["id"]) if meta.get("id") else None
    if meta.get("id") and old is None:
        meta = {}                                    # it was deleted meanwhile: save as a new farm
    if old and not prj.can_edit_farm(old, user, role):
        raise NotAllowed
    owner = old["owner"] if old else user
    share = (old or {}).get("shared_with") or []
    if shared_with is not None and owner == user:
        share = shared_with
    book = clean(book)
    project = {"id": old["id"] if old else str(uuid.uuid4()), "name": str(book["farm"].get("name") or "Farm"), "owner": owner,
               "shared_with": share, "data": {"kind": "farm_book", "book": book}, "updated_at": stamp()}
    return store.save_farm(project, rows(book, boqs), meta.get("updated_at") if old else None)


def refresh_all(store) -> tuple[int, list[str]]:
    """Fill the tables from every farm saved before the tables existed. The farms themselves do not change."""
    done, failed = 0, []
    for p in store.list_projects():
        data = p.get("data") or {}
        if data.get("kind") != "farm_book":
            continue
        try:
            book = {**fm.new_book(), **clean(data["book"])}
            store.save_farm({**p, "updated_at": p.get("updated_at") or stamp()}, rows(book, boqs_of(book)),
                            p.get("updated_at"))
            done += 1
        except Exception as e:
            print("refresh farm tables:", p.get("id"), repr(e))
            failed.append(str(p.get("name")))
    return done, failed


# ---------------- totals over many farms ----------------
def scope(role: str | None) -> str:
    """all = every farm; groups = every farm but only big enough groups; mine = own and shared farms."""
    return {"owner": "all", "admin": "all", "institution": "groups"}.get(role or "", "mine")


def summary(farms: list[dict], perf: list[dict], min_people: int = 1) -> dict:
    """Totals by district and by crop (money in USD at each farm's own rate). Example farms are never counted.

    With min_people > 1, a district or crop with fewer different owners is left out everywhere, also from the
    overall total, so that nobody can find it again by subtracting.
    """
    farms = [f for f in farms if not f.get("is_demo")]
    n = lambda r, k: _n(r.get(k)) or 0.0                                       # noqa: E731
    usd = lambda f, k: n(f, k) / (n(f, "usd_rate") or 1.0)                    # noqa: E731
    by: dict[str, list] = {}
    for f in farms:
        by.setdefault(f.get("district") or "Not given", []).append(f)
    shown, hidden = [], 0
    for name, fs in sorted(by.items()):
        if len({f["owner_email"] for f in fs}) < min_people:
            hidden += 1
            continue
        shown.append({"District": name, "Farms": len(fs), "Land (ha)": round(sum(n(f, "land_m2") for f in fs) / 1e4, 2),
                      "Planned harvest (kg)": round(sum(n(f, "planned_kg") for f in fs)),
                      "Actual harvest (kg)": round(sum(n(f, "actual_kg") for f in fs)),
                      "Cost (USD)": round(sum(usd(f, "actual_cost") for f in fs)),
                      "Income (USD)": round(sum(usd(f, "income") for f in fs))})
    total = {k: round(sum(r[k] for r in shown), 2) for k in shown[0] if k != "District"} if shown else {}

    known = {f["id"]: f for f in farms}
    crops: dict[str, list] = {}
    for p in perf:
        if p.get("farm_id") in known and p.get("crop"):
            crops.setdefault(p["crop"], []).append(p)
    crop_rows, crops_hidden = [], 0
    for name, ps in sorted(crops.items()):
        if len({known[p["farm_id"]]["owner_email"] for p in ps}) < min_people:
            crops_hidden += 1
            continue
        crop_rows.append({"Crop": name, "Farms": len({p["farm_id"] for p in ps}),
                          "Area (ha)": round(sum(n(p, "area_m2") for p in ps) / 1e4, 2),
                          "Planned harvest (kg)": round(sum(n(p, "planned_kg") for p in ps)),
                          "Actual harvest (kg)": round(sum(n(p, "actual_kg") for p in ps))})
    return {"total": total, "districts": shown, "crops": crop_rows, "hidden": hidden, "crops_hidden": crops_hidden}


def totals_for(store, user: str, role: str | None) -> dict:
    """Totals this person may see."""
    if not (user and role):
        raise NotAllowed
    farms = store.farm_rows("farms")
    sc = scope(role)
    if sc == "mine":
        mine = {p["id"] for p in store.list_farms(user)}
        farms = [f for f in farms if f["id"] in mine]
    return summary(farms, store.farm_rows("farm_performance"), MIN_PEOPLE if sc == "groups" else 1)
