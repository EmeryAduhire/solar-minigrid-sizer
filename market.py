"""Offers of farmers and buyers, people who are interested, and the list of buyers and suppliers. No UI.

Each is one record in app_projects (data.kind = listing / interest / trader), so no new database table is needed.
Rules: a sale offer comes from a recorded harvest and never offers more than is left; example farms are never published;
other people never see an email address, a farm's position or a hidden phone number; the app never handles money.
"""
from __future__ import annotations

import datetime as dt
import re
import uuid

import farm_mgmt as fm
import farm_tables as ft

LISTING, INTEREST, TRADER = "listing", "interest", "trader"
SELL, BUY = "For sale", "Wanted"
OPEN, SOLD, CLOSED = "Open", "Sold", "Closed"
TYPES = ("Buyer", "Input supplier", "Transport", "Storage or drying", "Other")
MAX_OPEN = 30                  # open offers of one person
MAX_DAYS = 120                 # an offer ends by itself
num, d = fm.num, fm.d


class Refused(ValueError):
    """The text says what to correct."""


def _t(x, n: int) -> str:
    return ft.clean(str(x or "")).strip()[:n]


def phone_ok(x: str) -> bool:
    return bool(re.fullmatch(r"\+?[\d ()-]{7,24}", x)) and 7 <= len(re.sub(r"\D", "", x)) <= 15


def _people(store) -> set:
    return {e for e, u in store.list_users().items() if u.get("approved")}


# ---------------- what a farm can sell ----------------
def left_to_sell(book: dict, mine: list[dict] = ()) -> list[dict]:
    """For each crop plan with a harvest: harvested - lost - sold - already offered."""
    offered: dict[str, float] = {}
    for x in mine:
        if x["status"] == OPEN and x.get("plan_id"):
            offered[x["plan_id"]] = offered.get(x["plan_id"], 0) + num(x["qty_kg"])
    out = []
    for p in book["crop_plans"]:
        hv = [h for h in book["harvests"] if h.get("plan_id") == p["id"]]
        got, lost = sum(num(h.get("harvested_kg")) for h in hv), sum(num(h.get("lost_kg")) for h in hv)
        if got > 0:
            sold = sum(num(i.get("qty_kg")) for i in book["income"] if i.get("plan_id") == p["id"])
            out.append({"plan_id": p["id"], "plan": fm.plan_label(p), "crop": p.get("crop"), "harvested": got, "lost": lost, "sold": sold,
                        "offered": offered.get(p["id"], 0.0), "left": max(0.0, got - lost - sold - offered.get(p["id"], 0.0)),
                        "last": max((str(h.get("date") or "") for h in hv), default="")})
    return out


# ---------------- offers ----------------
def check(x: dict, today: dt.date) -> dict:
    """A clean offer, or Refused with what is wrong."""
    out = {"side": x.get("side"), "crop": _t(x.get("crop"), 60), "qty_kg": round(num(x.get("qty_kg")), 1), "price_kg": round(num(x.get("price_kg")), 2),
           "currency": _t(x.get("currency"), 6), "country": _t(x.get("country"), 20), "district": _t(x.get("district"), 40), "sector": _t(x.get("sector"), 40),
           "ready": str(d(x.get("ready")) or today), "until": str(d(x.get("until")) or today + dt.timedelta(days=30)), "note": _t(x.get("note"), 300),
           "name": _t(x.get("name"), 60), "phone": _t(x.get("phone"), 25), "show_phone": x.get("show_phone") is True,
           "plan_id": _t(x.get("plan_id"), 40), "status": OPEN, "created": str(x.get("created") or today)}
    if out["side"] not in (SELL, BUY) or not out["crop"]:
        raise Refused("Choose a crop.")
    if out["qty_kg"] <= 0:
        raise Refused("Write how many kg.")
    if out["price_kg"] < 0:
        raise Refused("The price cannot be below zero.")
    if not out["name"]:
        raise Refused("Write the name that people will see.")
    if out["phone"] and not phone_ok(out["phone"]):
        raise Refused("The phone number is not right. Example: +250 788 123 456.")
    if out["show_phone"] and not out["phone"]:
        raise Refused("Write the phone number, or do not show it.")
    if not today < d(out["until"]) <= today + dt.timedelta(days=MAX_DAYS):
        raise Refused(f"The last day must be after today and at most {MAX_DAYS} days ahead.")
    return out


def _all(store) -> list[dict]:
    return [{**r["data"]["listing"], "id": r["id"], "owner": r["owner"], "updated_at": r.get("updated_at")} for r in store.list_all(LISTING)
            if isinstance((r.get("data") or {}).get("listing"), dict)]


def my_offers(store, user: str) -> list[dict]:
    return sorted((x for x in _all(store) if x["owner"] == user), key=lambda x: (x["status"] != OPEN, x["until"]))


def publish(store, user: str | None, role: str | None, x: dict, today: dt.date, book: dict | None = None) -> dict:
    """Save a new offer. A sale needs the farm book: the harvest must be written there."""
    if not user or not role:
        raise ft.NotAllowed
    x, mine = check(x, today), my_offers(store, user)
    if x["side"] == SELL:
        if not book or book["farm"]["name"].startswith("DEMO"):
            raise Refused("An example farm cannot sell. Open your own farm.")
        have = next((r for r in left_to_sell(book, mine) if r["plan_id"] == x["plan_id"] and r["crop"] == x["crop"]), None)
        if not have or x["qty_kg"] > have["left"] + .05:
            raise Refused(f"Only {have['left'] if have else 0:,.0f} kg of this harvest are left to sell.")
    else:
        x["plan_id"] = ""
    if sum(m["status"] == OPEN and d(m["until"]) >= today for m in mine) >= MAX_OPEN:
        raise Refused(f"You already have {MAX_OPEN} open offers. Close one first.")
    return store.save_record({"id": str(uuid.uuid4()), "name": f"{x['side']}: {x['crop']}", "owner": user, "shared_with": [],
                              "data": {"kind": LISTING, "listing": x}, "updated_at": ft.stamp()})


def close(store, user: str, role: str | None, lid: str, status: str = CLOSED, qty_sold: float | None = None) -> None:
    """The person who made the offer closes it, or an admin removes it. A part can be sold: the rest stays open."""
    p = store.get_project(lid)
    if not p or (p.get("data") or {}).get("kind") != LISTING or not role or (p["owner"] != user and role not in ("admin", "owner")):
        raise ft.NotAllowed
    x = dict(p["data"]["listing"])
    rest = round(num(x["qty_kg"]) - (qty_sold if qty_sold is not None else num(x["qty_kg"])), 1)
    x.update({"qty_kg": rest} if status == SOLD and rest > 0 else {"status": status})
    store.save_record({**p, "data": {"kind": LISTING, "listing": x}, "updated_at": ft.stamp()}, p.get("updated_at"))


def offers(store, user: str, country: str, today: dt.date) -> list[dict]:
    """Open offers of approved people, without what must stay private."""
    ok, out = _people(store), []
    for x in _all(store):
        if x["status"] == OPEN and x.get("country") == country and d(x["until"]) >= today and x["owner"] in ok:
            out.append({**{k: x.get(k) for k in ("id", "side", "crop", "qty_kg", "price_kg", "currency", "district", "sector", "ready", "until", "note",
                                                 "name", "created")},
                        "phone": x["phone"] if x.get("show_phone") else "", "mine": x["owner"] == user})
    return sorted(out, key=lambda x: x["created"], reverse=True)


# ---------------- interested people ----------------
def show_interest(store, user: str | None, role: str | None, lid: str, name: str, phone: str, text: str, today: dt.date) -> None:
    """The person who made the offer gets the name and phone number. Asking again replaces the first message."""
    name, phone, text = _t(name, 60), _t(phone, 25), _t(text, 300)
    if not user or not role:
        raise ft.NotAllowed
    x = next((x for x in _all(store) if x["id"] == lid), None)
    if not x or x["status"] != OPEN or d(x["until"]) < today:
        raise Refused("This offer is no longer open.")
    if x["owner"] == user:
        raise Refused("This is your own offer.")
    if not name or not phone_ok(phone):
        raise Refused("Write your name and a phone number, for example +250 788 123 456.")
    old = next((r for r in store.list_all(INTEREST) if r["owner"] == user and r["data"].get("listing_id") == lid), None)
    store.save_record({"id": old["id"] if old else str(uuid.uuid4()), "name": "Interest", "owner": user, "shared_with": [x["owner"]],
                       "data": {"kind": INTEREST, "listing_id": lid, "name": name, "phone": phone, "text": text, "date": today.isoformat()},
                       "updated_at": ft.stamp()}, old["updated_at"] if old else None)


def interested(store, user: str) -> dict[str, list[dict]]:
    """{my offer: people who are interested}."""
    ids, ok, out = {x["id"] for x in _all(store) if x["owner"] == user}, _people(store), {}
    for r in store.list_all(INTEREST):
        i = r["data"]
        if i.get("listing_id") in ids and r["owner"] in ok:
            out.setdefault(i["listing_id"], []).append({k: i.get(k) for k in ("name", "phone", "text", "date")})
    return out


# ---------------- buyers and suppliers ----------------
def traders(store, user: str, country: str) -> list[dict]:
    ok = _people(store)
    out = [{**r["data"]["trader"], "id": r["id"], "mine": r["owner"] == user} for r in store.list_all(TRADER) if r["owner"] in ok]
    return sorted((t for t in out if t.get("country") == country), key=lambda t: (not t.get("checked"), t["name"].lower()))


def my_trader(store, user: str) -> dict | None:
    return next((r for r in store.list_all(TRADER) if r["owner"] == user), None)


def save_trader(store, user: str | None, role: str | None, t: dict) -> None:
    """One entry for each person. After a change an admin has to check it again."""
    if not user or not role:
        raise ft.NotAllowed
    x = {"type": t.get("type") if t.get("type") in TYPES else "Other", "name": _t(t.get("name"), 80), "products": _t(t.get("products"), 200),
         "country": _t(t.get("country"), 20), "district": _t(t.get("district"), 40), "phone": _t(t.get("phone"), 25), "about": _t(t.get("about"), 400), "checked": ""}
    if not x["name"] or not x["products"]:
        raise Refused("Write the name and what you buy or sell.")
    if not phone_ok(x["phone"]):
        raise Refused("The phone number is not right. Example: +250 788 123 456.")
    old = my_trader(store, user)
    if old and {**old["data"]["trader"], "checked": ""} == x:
        return
    store.save_record({"id": old["id"] if old else str(uuid.uuid4()), "name": x["name"], "owner": user, "shared_with": [],
                       "data": {"kind": TRADER, "trader": x}, "updated_at": ft.stamp()}, old["updated_at"] if old else None)


def check_trader(store, role: str | None, tid: str, today: dt.date, good: bool = True) -> None:
    """An admin writes that they called or visited this business, or takes that back."""
    p = store.get_project(tid)
    if role not in ("admin", "owner") or not p or (p.get("data") or {}).get("kind") != TRADER:
        raise ft.NotAllowed
    t = {**p["data"]["trader"], "checked": today.isoformat() if good else ""}
    store.save_record({**p, "data": {"kind": TRADER, "trader": t}, "updated_at": ft.stamp()}, p.get("updated_at"))


def remove_trader(store, user: str, role: str | None, tid: str) -> None:
    p = store.get_project(tid)
    if not role or not p or (p.get("data") or {}).get("kind") != TRADER or (p["owner"] != user and role not in ("admin", "owner")):
        raise ft.NotAllowed
    store.delete_project(tid)
