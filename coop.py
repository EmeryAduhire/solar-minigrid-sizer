"""Cooperatives: members, their crops, shared inputs, produce delivered, harvest estimate and member accounts. No UI.

One cooperative is one JSON record ("coop book"), saved like a farm book: as a file, or in app_projects with
data.kind = "cooperative". Farms that members share with the cooperative's manager are read live from the farm
tables and never copied into the record: when a farmer stops sharing, the farm is gone from the next report.
"""
from __future__ import annotations

import datetime as dt
import uuid

import crop_inputs as ci
import farm_mgmt as fm
import farm_tables as ft
import projects as prj

KIND = "cooperative"
MANAGERS = ("cooperative_manager", "admin", "owner")
STATUSES = ("Active", "Left")
LANGUAGES = {"rw": "Kinyarwanda", "fr": "Français", "en": "English"}
DISTRICTS = ("Bugesera", "Burera", "Gakenke", "Gasabo", "Gatsibo", "Gicumbi", "Gisagara", "Huye", "Kamonyi", "Karongi", "Kayonza",
             "Kicukiro", "Kirehe", "Muhanga", "Musanze", "Ngoma", "Ngororero", "Nyabihu", "Nyagatare", "Nyamagabe", "Nyamasheke",
             "Nyanza", "Nyarugenge", "Nyaruguru", "Rubavu", "Ruhango", "Rulindo", "Rusizi", "Rutsiro", "Rwamagana")
OWN, APP = "Written by the cooperative", "Farm in the app"
num, d = fm.num, fm.d


def new_book(name: str = "My cooperative", district: str = "", currency: str = "RWF", fx: float = 1400.0) -> dict:
    return {"version": 1,
            "coop": {"name": name, "district": district, "sector": "", "chair": "", "phone": "", "currency": currency, "fx": fx},
            "members": [], "plantings": [], "received": [], "given": [], "deliveries": []}


def load(raw) -> dict:
    """A coop book from a file or the account, with every part present. ValueError when it is something else."""
    if not isinstance(raw, dict) or not isinstance(raw.get("coop"), dict) or "members" not in raw:
        raise ValueError("not a cooperative file")
    base = new_book()
    out = {k: raw.get(k, v) for k, v in base.items()}
    out["coop"] = {**base["coop"], **raw["coop"]}
    for k, v in base.items():
        if isinstance(v, list) and not (isinstance(out[k], list) and all(isinstance(r, dict) for r in out[k])):
            raise ValueError("not a cooperative file")
    return out


def active(book: dict) -> list[dict]:
    return [m for m in book["members"] if m.get("status") != "Left"]


def member_names(book: dict) -> dict[str, str]:
    """{member id: name}, never the same text twice (two members can have the same name)."""
    out, used = {}, set()
    for i, m in enumerate(book["members"], 1):
        lab = (m.get("name") or "").strip() or f"Member {i}"
        if lab in used and m.get("phone"):
            lab = f"{lab} ({m['phone']})"
        while lab in used:
            lab += f" #{i}"
        used.add(lab)
        out[m["id"]] = lab
    return out


def problems(book: dict) -> list[str]:
    """Mistakes that would make the totals wrong."""
    out, names = [], member_names(book)
    for f, what in (("email", "email"), ("phone", "phone number")):
        seen: dict[str, list] = {}
        for m in active(book):
            v = str(m.get(f) or "").strip().lower().replace(" ", "")
            if v:
                seen.setdefault(v, []).append(names[m["id"]])
        out += [f"Same {what} for {', '.join(n)}: is this one person written twice?" for n in seen.values() if len(n) > 1]
    lost = sum(1 for k in ("plantings", "given", "deliveries") for r in book[k] if r.get("member_id") not in names)
    if lost:
        out.append(f"{lost} lines have no member. They count in the cooperative's totals but in no member's account.")
    out += [f"{r['Item']}: more was given out ({r['Given out']:g}) than received ({r['Received']:g})."
            for r in inputs(book) if r["Left"] < -1e-9]
    return out


# ---------------- harvest estimate ----------------
def links(store, user: str, book: dict) -> dict:
    """{member id: [farms]} for farms that members shared with this user. Example farms are left out."""
    by_mail: dict[str, str] = {}
    for m in active(book):
        by_mail.setdefault(str(m.get("email") or "").strip().lower(), m["id"])
    by_mail.pop("", None)
    mine = {p["id"] for p in store.list_farms(user) if p.get("owner") in by_mail}
    if not mine:
        return {}
    farms = {f["id"]: {**f, "plans": []} for f in store.farm_rows("farms") if f["id"] in mine and not f.get("is_demo")}
    for p in store.farm_rows("farm_performance"):
        if p.get("farm_id") in farms:
            farms[p["farm_id"]]["plans"].append(p)
    out: dict[str, list] = {}
    for f in farms.values():
        out.setdefault(by_mail[f["owner_email"]], []).append(f)
    return out


def typical_yield(crop: str) -> float | None:
    b = ci.BOOK.get(crop)
    return b.yield_t_ha if b else None


def estimate(book: dict, linked: dict | None = None) -> list[dict]:
    """One row per member and crop. A member's own farm record counts instead of what the cooperative wrote."""
    linked, names, out = linked or {}, member_names(book), []
    from_app = {mid for mid, fs in linked.items() if any(f["plans"] for f in fs)}
    here = {m["id"] for m in active(book)}
    for mid in from_app & here:
        for f in linked[mid]:
            for p in f["plans"]:
                out.append({"member_id": mid, "Member": names[mid], "Crop": p.get("crop") or "?", "Season": p.get("season") or "",
                            "Area (ha)": num(p.get("area_m2")) / 1e4, "Expected (kg)": num(p.get("planned_kg")), "From": APP})
    for p in book["plantings"]:
        mid = p.get("member_id")
        if mid in from_app or (mid in names and mid not in here):
            continue
        ha, crop = num(p.get("area_ha")), p.get("crop") or "?"
        y = num(p.get("yield_t_ha")) or typical_yield(crop) or 0.0
        out.append({"member_id": mid, "Member": names.get(mid, "No member"), "Crop": crop, "Season": p.get("season") or "",
                    "Area (ha)": ha, "Expected (kg)": ha * y * 1000, "From": OWN})
    return sorted(out, key=lambda r: (r["Member"], r["Crop"]))


def replaced(book: dict, linked: dict | None) -> int:
    """How many written crop lines are not counted because the member's own farm record is used."""
    from_app = {mid for mid, fs in (linked or {}).items() if any(f["plans"] for f in fs)}
    return sum(1 for p in book["plantings"] if p.get("member_id") in from_app)


def by_crop(book: dict, est: list[dict]) -> list[dict]:
    out = {}
    blank = lambda: {"who": set(), "ha": 0.0, "kg": 0.0, "got": 0.0}          # noqa: E731
    for r in est:
        c = out.setdefault((r["Season"], r["Crop"]), blank())
        c["who"].add(r["member_id"])
        c["ha"] += r["Area (ha)"]
        c["kg"] += r["Expected (kg)"]
    for x in book["deliveries"]:
        out.setdefault((x.get("season") or "", x.get("crop") or "?"), blank())["got"] += num(x.get("qty_kg"))
    return [{"Season": s or "Not given", "Crop": k, "Members": len(c["who"]), "Area (ha)": round(c["ha"], 2),
             "Expected (kg)": round(c["kg"]), "Delivered (kg)": round(c["got"]),
             "Delivered %": round(100 * c["got"] / c["kg"]) if c["kg"] else None} for (s, k), c in sorted(out.items())]


# ---------------- inputs and accounts ----------------
def inputs(book: dict) -> list[dict]:
    """Each input: received, given to members, left in the store."""
    out: dict[str, dict] = {}
    for r in book["received"]:
        if r.get("item"):
            o = out.setdefault(r["item"], {"unit": "", "in": 0.0, "out": 0.0, "cost": 0.0, "who": set()})
            o["unit"] = o["unit"] or r.get("unit") or ""
            o["in"] += num(r.get("qty"))
            o["cost"] += num(r.get("cost"))
    for r in book["given"]:
        if r.get("item"):
            o = out.setdefault(r["item"], {"unit": "", "in": 0.0, "out": 0.0, "cost": 0.0, "who": set()})
            o["out"] += num(r.get("qty"))
            o["who"].add(r.get("member_id"))
    return [{"Item": k, "Unit": o["unit"], "Received": round(o["in"], 3), "Given out": round(o["out"], 3),
             "Left": round(o["in"] - o["out"], 3), "Members served": len(o["who"]), "Cost paid": round(o["cost"])}
            for k, o in sorted(out.items())]


def accounts(book: dict) -> list[dict]:
    """What each member and the cooperative owe each other. A member who left is kept while money is open."""
    names = member_names(book)
    acc = {mid: dict.fromkeys(("inputs", "repaid", "kg", "value", "paid"), 0.0) for mid in names}
    for r in book["given"]:
        if r.get("member_id") in acc:
            acc[r["member_id"]]["inputs"] += num(r.get("value"))
            acc[r["member_id"]]["repaid"] += num(r.get("repaid"))
    for r in book["deliveries"]:
        if r.get("member_id") in acc:
            a = acc[r["member_id"]]
            a["kg"] += num(r.get("qty_kg"))
            a["value"] += num(r.get("qty_kg")) * num(r.get("price_kg"))
            a["paid"] += num(r.get("paid"))
    here = {m["id"] for m in active(book)}
    out = []
    for mid, a in acc.items():
        bal = (a["value"] - a["paid"]) - (a["inputs"] - a["repaid"])
        if mid in here or abs(bal) >= .5:
            out.append({"Member": names[mid], "Inputs taken": round(a["inputs"]), "Inputs repaid": round(a["repaid"]),
                        "Delivered (kg)": round(a["kg"]), "Produce value": round(a["value"]), "Paid to member": round(a["paid"]),
                        "Balance": round(bal),
                        "Meaning": "Cooperative owes member" if bal >= .5 else "Member owes cooperative" if bal <= -.5 else "Settled"})
    return out


def totals(book: dict, est: list[dict], linked: dict | None = None) -> dict:
    acc, act = accounts(book), active(book)
    return {"members": len(act), "linked": len(linked or {}), "growing": len({r["member_id"] for r in est if r["member_id"]}),
            "ha": sum(r["Area (ha)"] for r in est), "expected_kg": sum(r["Expected (kg)"] for r in est),
            "delivered_kg": sum(num(r.get("qty_kg")) for r in book["deliveries"]),
            "inputs_cost": sum(num(r.get("cost")) for r in book["received"]),
            "coop_owes": sum(r["Balance"] for r in acc if r["Balance"] > 0),
            "members_owe": -sum(r["Balance"] for r in acc if r["Balance"] < 0)}


# ---------------- saving ----------------
def can_edit(project: dict, user: str, role: str | None) -> bool:
    """The person who made the record, or another cooperative manager they shared it with."""
    return role in MANAGERS and (project.get("owner") == user or user in (project.get("shared_with") or []))


def save(store, user: str, role: str | None, meta: dict, book: dict, shared_with: list[str] | None = None) -> dict:
    """Same rules as farm_tables.save: rights are checked on what is stored now, newer versions are not overwritten."""
    if not user or role not in MANAGERS:
        raise ft.NotAllowed
    old = store.get_project(meta["id"]) if meta.get("id") else None
    if old and ((old.get("data") or {}).get("kind") != KIND or not can_edit(old, user, role)):
        raise ft.NotAllowed
    owner = old["owner"] if old else user
    share = (old or {}).get("shared_with") or []
    if shared_with is not None and owner == user:
        share = shared_with
    book = ft.clean(book)
    return store.save_record({"id": old["id"] if old else str(uuid.uuid4()), "name": str(book["coop"].get("name") or "Cooperative"),
                              "owner": owner, "shared_with": share, "data": {"kind": KIND, "book": book},
                              "updated_at": ft.stamp()}, meta.get("updated_at") if old else None)


def open_saved(store, user: str, role: str | None, pid: str) -> dict:
    """The stored project, if this person may open it now."""
    p = store.get_project(pid)
    if not p or (p.get("data") or {}).get("kind") != KIND or role not in MANAGERS or not prj.visible([p], user, ""):
        raise ft.NotAllowed
    return p


def clean_profile(p: dict) -> dict:
    t = lambda k, n: ft.clean(str(p.get(k) or "")).strip()[:n] or None        # noqa: E731
    return {"full_name": t("full_name", 80), "phone": t("phone", 25), "district": t("district", 40), "sector": t("sector", 40),
            "language": p.get("language") if p.get("language") in LANGUAGES else None}


def fill_from_profiles(book: dict, linked: dict, profiles: dict[str, dict]) -> int:
    """Copy missing contact details from the profiles of members who share a farm. Never replaces what is written."""
    n = 0
    for m in book["members"]:
        p = profiles.get(str(m.get("email") or "").strip().lower()) if m["id"] in linked else None
        for mine, theirs in (("phone", "phone"), ("sector", "sector"), ("language", "language"), ("name", "full_name")):
            if p and not m.get(mine) and p.get(theirs):
                m[mine] = LANGUAGES.get(p[theirs], p[theirs]) if mine == "language" else p[theirs]
                n += 1
    return n


# ---------------- example ----------------
def demo_book(district: str, today: dt.date) -> dict:
    b = new_book("DEMO cooperative (example data)", district or "Musanze")
    b["coop"].update(sector="Example sector", chair="Example chairperson")
    season = fm.season_name(today)
    day = lambda n: (today - dt.timedelta(days=n)).isoformat()                 # noqa: E731
    who = [("Example member A", 0.4, "Irish potatoes"), ("Example member B", 0.25, "Irish potatoes"),
           ("Example member C", 0.6, "Beans (bush)"), ("Example member D", 0.3, "Beans (bush)"),
           ("Example member E", 0.5, "Irish potatoes"), ("Example member F", 0.2, "Cabbage")]
    for i, (n, ha, crop) in enumerate(who):
        m = f"m{i + 1}"
        b["members"].append({"id": m, "name": n, "phone": "", "language": "Kinyarwanda", "sector": "", "email": "",
                             "joined": day(400 - 20 * i), "status": "Active"})
        b["plantings"].append({"id": f"p{i + 1}", "member_id": m, "season": season, "crop": crop, "area_ha": ha, "yield_t_ha": None})
        b["given"].append({"id": f"g{i + 1}", "date": day(40), "member_id": m, "item": "NPK 17-17-17", "qty": round(ha * 250),
                           "value": round(ha * 250) * 1100, "repaid": 20000 if i % 2 else 0})
    b["received"] = [{"id": "r1", "date": day(45), "item": "NPK 17-17-17", "qty": 600, "unit": "kg", "cost": 600000,
                      "supplier": "Example supplier"}]
    b["deliveries"] = [{"id": "d1", "date": day(5), "member_id": "m1", "season": season, "crop": "Irish potatoes", "qty_kg": 1500,
                        "price_kg": 350, "paid": 300000},
                       {"id": "d2", "date": day(3), "member_id": "m3", "season": season, "crop": "Beans (bush)", "qty_kg": 420,
                        "price_kg": 900, "paid": 0}]
    return b
