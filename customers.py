"""Customers: organisations, their people, shared projects, plan, usage, quotations and invoices. No screen code.

How customers are kept apart: every record of an organisation has the owner "org:<id>", never the email of a person. The other pages look for
records by email, so they cannot find them. Only the functions here read them, and each one first looks up, in the saved organisation itself,
whether this person is a member NOW and what the role allows. A wrong or old id gives the same answer as an id that does not exist.
The records are in the table app_projects (kinds "organisation" and "org_document"), so no change of the database is needed.
Payments are not taken here: an invoice is only a document, and its state is changed by hand.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import re
import secrets
import uuid

import auth
import security as sec
from farm_tables import stamp
from store import FarmChanged  # noqa: F401  (raised by save_record when somebody else saved first)

ORG, DOC, PROJECT = "organisation", "org_document", "workspace"
PREFIX = "org:"
ROLES = {"manager": ("Manager", "People, plan, documents and all projects of the organisation."),
         "staff": ("Staff", "Makes and changes the projects of the organisation."),
         "reader": ("Reader", "Looks at the projects and can copy them; changes nothing.")}
TYPES = ("NGO", "Cooperative", "Company", "Government", "University or research", "Other")
# Starting values. The owner of the app can change people, projects and the end date for each customer. No prices here: they are agreed in a quotation.
PLANS = {"Trial": {"people": 3, "projects": 5, "days": 30}, "Team": {"people": 10, "projects": 50, "days": 365}, "Organisation": {"people": 50, "projects": 500, "days": 365}}
QUOTE, INVOICE = "Quotation", "Invoice"
SHORT = {QUOTE: "Q", INVOICE: "INV"}
STATES = {QUOTE: ("Draft", "Sent", "Accepted", "Refused", "Cancelled"), INVOICE: ("Draft", "Sent", "Paid", "Cancelled")}
NEXT = {QUOTE: {"Draft": ("Sent", "Cancelled"), "Sent": ("Accepted", "Refused", "Cancelled")}, INVOICE: {"Draft": ("Sent", "Cancelled"), "Sent": ("Paid", "Cancelled")}}
CURRENCIES = ("RWF", "USD", "EUR", "KES", "UGX", "TZS", "MWK", "BIF", "ETB")
WHOLE = ("RWF", "UGX", "BIF")                               # money without cents
INVITE_DAYS, CODE_LETTERS = 14, "ABCDEFGHJKMNPQRSTUVWXYZ23456789"          # without 0 O 1 I L
MAX_LINES, MAX_AMOUNT = 30, 1e12


class NotAllowed(Exception):
    """This person may not do this, or the organisation does not exist (the same answer, so that nobody can guess ids)."""


class Refused(Exception):
    """A rule says no; the text is for the person."""


def owner_of(oid: str) -> str:
    return PREFIX + oid


def is_org(owner) -> bool:
    return str(owner or "").startswith(PREFIX)


def today() -> str:
    return dt.date.today().isoformat()


# ---------------- reading ----------------
def _load(store, oid: str) -> dict | None:
    rec = store.get_project(str(oid or "")) if oid else None
    return rec if rec and (rec.get("data") or {}).get("kind") == ORG and rec.get("owner") == owner_of(rec["id"]) else None


def _member(rec: dict | None, me: str | None) -> str | None:
    """The role of this person in this organisation, or None."""
    got = ((rec or {}).get("data") or {}).get("org", {}).get("members", {}).get(me or "")
    return got["role"] if got and got.get("role") in ROLES else None


def role(store, me: str | None, oid: str) -> str | None:
    return _member(_load(store, oid), me) if me else None


def _need(store, me: str | None, oid: str, *roles: str) -> dict:
    """The organisation, only when this person has one of these roles in it now and the account is approved."""
    rec = _load(store, oid) if me and auth.role_of(store, me) else None
    if _member(rec, me) not in (roles or tuple(ROLES)):
        raise NotAllowed
    return rec


def _host(store, me: str | None) -> None:
    """The people who run the app: they make plans and documents, but they are not members and do not read projects here."""
    if not me or auth.role_of(store, me) not in ("owner", "admin"):
        raise NotAllowed


def mine(store, me: str | None) -> list[dict]:
    """[{id, name, role}] of the organisations of this person."""
    out = []
    for head in store.list_kind(me, ORG) if me else []:
        rec = _load(store, head["id"])
        if r := _member(rec, me):
            out.append({"id": rec["id"], "name": rec["name"], "role": r, "open": active(rec)})
    return sorted(out, key=lambda o: o["name"].lower())


def view(store, me: str, oid: str) -> dict:
    """What a member may see of the organisation. Invitations and codes only for a manager (the codes are never kept, only their hash)."""
    rec = _need(store, me, oid)
    org, r = rec["data"]["org"], _member(rec, me)
    return {"id": rec["id"], "name": rec["name"], "role": r, "type": org["type"], "country": org["country"], "members": org["members"], "plan": org["plan"], "open": active(rec), "updated_at": rec["updated_at"],
            "invites": {e: {"role": i["role"], "until": i["until"]} for e, i in org["invites"].items()} if r == "manager" else {}}


def active(rec: dict) -> bool:
    return rec["data"]["org"]["plan"]["until"] >= today()


# ---------------- changing the organisation ----------------
def _save(store, rec: dict, org: dict, name: str | None = None) -> dict:
    """The list "shared_with" follows the members: it is only used to find the organisations of a person quickly, the rights come from "members"."""
    return store.save_record({**rec, "name": name or rec["name"], "shared_with": sorted(org["members"]), "data": {"kind": ORG, "org": org}, "updated_at": stamp()}, rec["updated_at"])


def _text(x, n: int) -> str:
    return re.sub(r"\s+", " ", str(x or "")).strip()[:n]


def _block(x, n: int) -> str:
    """A text of several lines, such as an address."""
    return "\n".join(y for y in (_text(y, n) for y in str(x or "").splitlines()) if y)[:n]


def create(store, me: str, name: str, kind: str, country: str) -> dict:
    if not auth.role_of(store, me):
        raise NotAllowed
    name = _text(name, 80)
    if not name:
        raise Refused("Give the organisation a name.")
    if sum(o["role"] == "manager" for o in mine(store, me)) >= 5:
        raise Refused("You already manage 5 organisations. Ask the owner of the app if you need more.")
    oid = str(uuid.uuid4())
    plan = {"name": "Trial", "people": PLANS["Trial"]["people"], "projects": PLANS["Trial"]["projects"], "until": (dt.date.today() + dt.timedelta(PLANS["Trial"]["days"])).isoformat()}
    org = {"type": kind if kind in TYPES else TYPES[-1], "country": _text(country, 40), "members": {me: {"role": "manager", "since": today()}}, "invites": {}, "plan": plan}
    rec = store.save_record({"id": oid, "name": name, "owner": owner_of(oid), "shared_with": [me], "data": {"kind": ORG, "org": org}, "updated_at": stamp()})
    sec.event(store, me, "org", "Organisation made", oid)
    return rec


def rename(store, me: str, oid: str, name: str, kind: str, country: str) -> dict:
    rec = _need(store, me, oid, "manager")
    if not _text(name, 80):
        raise Refused("Give the organisation a name.")
    new = _save(store, rec, {**rec["data"]["org"], "type": kind if kind in TYPES else TYPES[-1], "country": _text(country, 40)}, _text(name, 80))
    sec.event(store, me, "org", "Name or kind changed", oid)
    return new


def _hash(oid: str, email: str, code: str) -> str:
    return hashlib.sha256(f"{oid}|{email}|{re.sub(r'[^A-Z0-9]', '', code.upper())}".encode()).hexdigest()


def invite(store, me: str, oid: str, email: str, r: str) -> str:
    """Returns the code. It is shown once; the manager gives it to the person by a safe way. An email address alone is not enough,
    because the app does not check yet that an address really belongs to the person who types it."""
    rec = _need(store, me, oid, "manager")
    org, email = rec["data"]["org"], auth.normalise(email)
    if r not in ROLES or not auth.valid_email(email):
        raise Refused("Please enter a valid email.")
    if email in org["members"]:
        raise Refused("This person is already a member.")
    waiting = {e: i for e, i in org["invites"].items() if i["until"] >= today() and e != email}
    if len(org["members"]) + len(waiting) >= org["plan"]["people"]:
        raise Refused("Your plan has no free place. Remove somebody, or ask for a larger plan.")
    code = "".join(secrets.choice(CODE_LETTERS) for _ in range(12))
    _save(store, rec, {**org, "invites": {**waiting, email: {"role": r, "hash": _hash(oid, email, code), "until": (dt.date.today() + dt.timedelta(INVITE_DAYS)).isoformat()}}})
    sec.event(store, me, "org", f"Invited: {email}", oid)
    return f"{oid}/{code[:4]}-{code[4:8]}-{code[8:]}"


def join(store, me: str, code: str) -> str:
    """Use an invitation. Returns the id of the organisation. Every reason to refuse gives the same text."""
    bad = Refused("This invitation is not valid. Check the code and the email you signed in with, or ask for a new one.")
    wait = auth.locked_for("join:" + str(me))
    if wait:
        raise Refused("Too many wrong codes. Try again later.")
    if not auth.role_of(store, me):
        raise NotAllowed
    oid, _, secret = str(code or "").strip().partition("/")
    rec = _load(store, oid)
    got = rec["data"]["org"]["invites"].get(me) if rec else None
    if not got or got["until"] < today() or not hmac.compare_digest(got["hash"], _hash(oid, me, secret)):
        auth._failed("join:" + str(me))
        raise bad
    org = rec["data"]["org"]
    if len(org["members"]) >= org["plan"]["people"]:
        raise Refused("Your plan has no free place. Remove somebody, or ask for a larger plan.")
    _save(store, rec, {**org, "members": {**org["members"], me: {"role": got["role"], "since": today()}}, "invites": {e: i for e, i in org["invites"].items() if e != me}})
    sec.event(store, me, "org", f"Joined: {me}", oid)
    return oid


def _managers(org: dict) -> list[str]:
    return [e for e, m in org["members"].items() if m["role"] == "manager"]


def change_role(store, me: str, oid: str, email: str, r: str) -> None:
    rec = _need(store, me, oid, "manager")
    org = rec["data"]["org"]
    if email not in org["members"] or r not in ROLES:
        raise NotAllowed
    if r != "manager" and _managers(org) == [email]:
        raise Refused("An organisation needs at least one manager. Give this role to somebody else first.")
    _save(store, rec, {**org, "members": {**org["members"], email: {**org["members"][email], "role": r}}})
    sec.event(store, me, "org", f"New role: {email} ({r})", oid)


def remove(store, me: str, oid: str, email: str) -> None:
    """A manager removes a person or an invitation; everybody may leave."""
    rec = _need(store, me, oid) if email == me else _need(store, me, oid, "manager")
    org = rec["data"]["org"]
    if _managers(org) == [email]:
        raise Refused("An organisation needs at least one manager. Give this role to somebody else first.")
    _save(store, rec, {**org, "members": {e: m for e, m in org["members"].items() if e != email}, "invites": {e: i for e, i in org["invites"].items() if e != email}})
    sec.event(store, me, "org", f"Removed: {email}", oid)


def forget(store, email: str) -> list[str]:
    """When an account is deleted: out of every organisation, so that a new account with the same address gets nothing.
    Returns the organisations that lost their last manager (the owner of the app must help them)."""
    alone = []
    for rec in store.list_all(ORG):
        org = rec["data"]["org"]
        if email in org["members"] or email in org["invites"]:
            left = {**org, "members": {e: m for e, m in org["members"].items() if e != email}, "invites": {e: i for e, i in org["invites"].items() if e != email}}
            _save(store, rec, left)
            if not _managers(left):
                alone.append(rec["name"])
    return alone


# ---------------- projects ----------------
def projects(store, me: str, oid: str) -> list[dict]:
    _need(store, me, oid)
    return store.list_kind(owner_of(oid), PROJECT)


def open_project(store, me: str | None, pid: str) -> dict | None:
    """One project of an organisation with its content, or None when this person may not see it (or it does not exist)."""
    rec = store.get_project(pid)
    if not rec or not is_org(rec.get("owner")) or (rec.get("data") or {}).get("kind") != PROJECT:
        return None
    try:
        _need(store, me, rec["owner"][len(PREFIX):])
    except NotAllowed:
        return None
    return rec


def can_change(store, me: str | None, owner: str) -> bool:
    org = _load(store, owner[len(PREFIX):]) if me and is_org(owner) and auth.role_of(store, me) else None
    return bool(org) and _member(org, me) in ("manager", "staff") and active(org)


def save_project(store, me: str, rec: dict, expected: str | None) -> dict:
    """Save a project of an organisation. The saved record decides who owns it, not the one that came from the page."""
    oid = str(rec.get("owner") or "")[len(PREFIX):] if is_org(rec.get("owner")) else ""
    org = _need(store, me, oid, "manager", "staff")
    if not active(org):
        raise Refused("The plan of this organisation has ended. Its projects can be read and copied, but not changed.")
    old = store.get_project(rec["id"])
    if old and (old.get("owner") != rec["owner"] or (old.get("data") or {}).get("kind") != PROJECT):
        raise NotAllowed                                    # never take over a record of somebody else
    if not old:
        if expected:
            raise FarmChanged
        if len(store.list_kind(rec["owner"], PROJECT)) >= org["data"]["org"]["plan"]["projects"]:
            raise Refused("Your plan has no room for another project. Delete one, or ask for a larger plan.")
    return store.save_record({**rec, "shared_with": [], "data": {**rec["data"], "kind": PROJECT, "by": me}, "updated_at": stamp()}, (expected or old["updated_at"]) if old else None)


def delete_project(store, me: str, pid: str) -> None:
    rec = store.get_project(pid)
    if not rec or not is_org(rec.get("owner")) or (rec.get("data") or {}).get("kind") != PROJECT:
        raise NotAllowed
    _need(store, me, rec["owner"][len(PREFIX):], "manager")
    store.delete_project(pid)
    sec.event(store, me, "drop", rec["name"], rec["owner"][len(PREFIX):])


def give(store, me: str, pid: str, oid: str) -> dict:
    """The owner gives an own project to an organisation. From then on it belongs to the organisation; people it was shared with lose it."""
    org = _need(store, me, oid, "manager", "staff")
    rec = store.get_project(pid)
    if not rec or rec.get("owner") != me or (rec.get("data") or {}).get("kind") != PROJECT or str(pid).startswith("test-"):
        raise NotAllowed                                    # Test stays with its person, or it would be a way to make new projects
    if not active(org):
        raise Refused("The plan of this organisation has ended. Its projects can be read and copied, but not changed.")
    if len(store.list_kind(owner_of(oid), PROJECT)) >= org["data"]["org"]["plan"]["projects"]:
        raise Refused("Your plan has no room for another project. Delete one, or ask for a larger plan.")
    new = store.save_record({**rec, "owner": owner_of(oid), "shared_with": [], "data": {**rec["data"], "by": me}, "updated_at": stamp()}, rec["updated_at"])
    sec.event(store, me, "org", f"Project given: {rec['name']}", oid)
    return new


# ---------------- usage ----------------
def _usage(store, rec: dict) -> dict:
    plan, rows = rec["data"]["org"]["plan"], store.list_kind(rec["owner"], PROJECT)
    since = (dt.date.today() - dt.timedelta(30)).isoformat()
    return {"people": len(rec["data"]["org"]["members"]), "people_max": plan["people"], "projects": len(rows), "projects_max": plan["projects"],
            "changed": sum(str(r.get("updated_at") or "")[:10] >= since for r in rows), "last": max((str(r.get("updated_at") or "")[:10] for r in rows), default=""),
            "days_left": (dt.date.fromisoformat(plan["until"]) - dt.date.today()).days}


def usage(store, me: str, oid: str) -> dict:
    return _usage(store, _need(store, me, oid))


def advice(u: dict) -> list[tuple[str, str, str]]:
    """(state, what, what next)"""
    out = []
    if u["days_left"] < 0:
        out.append(("bad", "The plan has ended: projects can be read, not changed", "Ask for a quotation, or accept the one that was sent."))
    elif u["days_left"] <= 14:
        out.append(("look", f"The plan ends in {u['days_left']} days", "Ask for a quotation now, so that the work does not stop."))
    if u["people"] >= u["people_max"]:
        out.append(("look", "All places for people are used", "Remove people who left, or ask for a larger plan."))
    if u["projects"] >= .8 * u["projects_max"]:
        out.append(("look", f"{u['projects']} of {u['projects_max']} projects are used", "Delete old projects after downloading their file, or ask for a larger plan."))
    if not u["projects"]:
        out.append(("look", "There is no project yet", "A person who may create projects makes one in My projects and gives it to this organisation."))
    elif not u["changed"]:
        out.append(("look", "No project was changed in the last 30 days", "Is the work still going on? Ask the team what stops them."))
    return out or [("good", "Everything is in order", "Keep the list of people up to date: remove a person on the day they leave.")]


# ---------------- for the people who run the app ----------------
def customers(store, me: str) -> list[dict]:
    """All organisations with plan and usage: names and numbers, not the content of projects."""
    _host(store, me)
    return sorted(({"id": r["id"], "name": r["name"], "type": r["data"]["org"]["type"], "country": r["data"]["org"]["country"], "managers": _managers(r["data"]["org"]), "plan": r["data"]["org"]["plan"], "open": active(r), **_usage(store, r)}
                   for r in store.list_all(ORG)), key=lambda r: r["days_left"])


def set_plan(store, me: str, oid: str, name: str, people: int, projects_: int, until: str) -> None:
    _host(store, me)
    rec = _load(store, oid)
    if not rec:
        raise NotAllowed
    if name not in PLANS or not 1 <= int(people) <= 10_000 or not 1 <= int(projects_) <= 100_000:
        raise Refused("Check the numbers of the plan.")
    _save(store, rec, {**rec["data"]["org"], "plan": {"name": name, "people": int(people), "projects": int(projects_), "until": dt.date.fromisoformat(until).isoformat()}})
    sec.event(store, me, "org", f"Plan: {name}, {int(people)} / {int(projects_)}, {until}", oid)


def appoint(store, me: str, oid: str, email: str) -> None:
    """For an organisation that has no manager any more: one of its members becomes manager."""
    _host(store, me)
    rec = _load(store, oid)
    org = rec["data"]["org"] if rec else None
    if not org or _managers(org) or email not in org["members"]:
        raise NotAllowed
    _save(store, rec, {**org, "members": {**org["members"], email: {**org["members"][email], "role": "manager"}}})
    sec.event(store, me, "org", f"New role: {email} (manager)", oid)


# ---------------- quotations and invoices ----------------
def _money(x: float, currency: str) -> float:
    """Rounded half up, as on paper: whole francs, or cents."""
    from decimal import ROUND_HALF_UP, Decimal
    return float(Decimal(str(x)).quantize(Decimal(1) if currency in WHOLE else Decimal("0.01"), ROUND_HALF_UP))


def total(doc: dict) -> dict:
    """{lines: [amount of each line], net, tax, all}; every amount is rounded first, so the sum on paper is right."""
    c = doc["currency"]
    lines = [_money(x["qty"] * x["price"], c) for x in doc["lines"]]
    net = _money(sum(lines), c)
    tax = _money(net * doc["tax"] / 100, c)
    return {"lines": lines, "net": net, "tax": tax, "all": _money(net + tax, c)}


def check_doc(d: dict) -> dict:
    """The document with clean values; Refused with a clear text when something is missing."""
    lines = []
    for n, x in enumerate(d.get("lines") or [], 1):
        what = _text(x.get("what"), 140)
        try:
            qty, price = float(x.get("qty") or 0), float(x.get("price") or 0)
        except (TypeError, ValueError):
            qty = price = float("nan")
        if not what and not qty and not price:
            continue
        if not what or not (0 < qty <= MAX_AMOUNT) or not (0 <= price <= MAX_AMOUNT) or qty * price > MAX_AMOUNT:
            raise Refused(f"Line {n}: write what it is, a quantity above zero and a price.")
        lines.append({"what": what, "unit": _text(x.get("unit"), 20), "qty": qty, "price": price})
    tax = float(d.get("tax") or 0)
    if not lines or len(lines) > MAX_LINES:
        raise Refused(f"Write between 1 and {MAX_LINES} lines.")
    if d.get("type") not in SHORT or d.get("currency") not in CURRENCIES or not 0 <= tax <= 50:
        raise Refused("Check the currency and the tax.")
    try:
        day, due = dt.date.fromisoformat(d["date"]), dt.date.fromisoformat(d["due"])
    except (KeyError, TypeError, ValueError):
        raise Refused("Check the dates.") from None
    if due < day:
        raise Refused("The last day is before the date of the document.")
    return {"type": d["type"], "lines": lines, "currency": d["currency"], "tax": tax, "date": day.isoformat(), "due": due.isoformat(), "note": _block(d.get("note"), 500), "seller": _block(d.get("seller"), 200), "buyer": _block(d.get("buyer"), 200)}


def make_doc(store, me: str, oid: str, d: dict) -> dict:
    """A new draft. It gets its number when it is sent, so numbers have no holes from drafts that were thrown away."""
    _host(store, me)
    if not _load(store, oid):
        raise NotAllowed
    doc = {**check_doc(d), "state": "Draft", "number": "", "from": _text(d.get("from"), 30), "log": [[today(), "Draft", me]]}
    return store.save_record({"id": str(uuid.uuid4()), "name": doc["type"], "owner": owner_of(oid), "shared_with": [], "data": {"kind": DOC, "doc": doc}, "updated_at": stamp()})


def _next_number(store, kind: str) -> str:
    year = dt.date.today().year
    used = [int(m[1]) for r in store.list_all(DOC) if (m := re.fullmatch(rf"{SHORT[kind]}-{year}-(\d+)", r["data"]["doc"]["number"]))]
    return f"{SHORT[kind]}-{year}-{max(used, default=0) + 1:03d}"


def set_state(store, me: str, did: str, state: str) -> dict:
    """Draft → sent → accepted or paid. A document that was sent is never changed any more, only its state."""
    rec = store.get_project(did)
    doc = ((rec or {}).get("data") or {}).get("doc")
    if not doc or not is_org(rec["owner"]):
        raise NotAllowed
    if state in ("Accepted", "Refused") and auth.role_of(store, me) not in ("owner", "admin"):
        _need(store, me, rec["owner"][len(PREFIX):], "manager")         # the customer answers a quotation that was sent
    else:
        _host(store, me)
    if state not in NEXT[doc["type"]].get(doc["state"], ()):
        raise Refused(f"A document with the state {doc['state']} cannot become {state}.")
    new = {**doc, "state": state, "log": [*doc["log"], [today(), state, me]]}
    if state == "Sent":
        new["number"] = _next_number(store, doc["type"])
    out = store.save_record({**rec, "name": new["number"] or doc["type"], "data": {"kind": DOC, "doc": new}, "updated_at": stamp()}, rec["updated_at"])
    if new["number"]:                                       # drafts are not for the customer
        sec.event(store, me, "doc", f"{new['number']}: {state}", rec["owner"][len(PREFIX):])
    return out


def _doc(rec: dict) -> dict:
    d = rec["data"]["doc"]
    return {**d, "id": rec["id"], "org": rec["owner"][len(PREFIX):], "total": total(d)["all"], "late": d["state"] == "Sent" and d["due"] < today()}


def documents(store, me: str, oid: str) -> list[dict]:
    """For a manager of the organisation: everything that was sent. Drafts stay with the seller."""
    _need(store, me, oid, "manager")
    return sorted((_doc(r) for h in store.list_kind(owner_of(oid), DOC) if (r := store.get_project(h["id"])) and r["data"]["doc"]["state"] != "Draft" and r["data"]["doc"]["number"]), key=lambda d: d["number"], reverse=True)


def all_documents(store, me: str) -> list[dict]:
    _host(store, me)
    return sorted((_doc(r) for r in store.list_all(DOC)), key=lambda d: (d["number"] != "", d["number"], d["date"]), reverse=True)


def owed(docs: list[dict]) -> dict[str, dict]:
    """{currency: {sent, late, paid}} of the invoices."""
    out: dict[str, dict] = {}
    for d in docs:
        if d["type"] == INVOICE and d["state"] in ("Sent", "Paid"):
            x = out.setdefault(d["currency"], {"sent": 0.0, "late": 0.0, "paid": 0.0})
            x["paid" if d["state"] == "Paid" else "sent"] += d["total"]
            x["late"] += d["total"] if d["late"] else 0
    return out
