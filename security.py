"""Safety of accounts: two-step sign-in, new password, sign-out everywhere, and the list of events. No screen code.

Two-step sign-in is the open standard of the authenticator apps (TOTP, RFC 6238): 6 numbers, new every 30 seconds.
Everything is kept in the table app_projects as records with the owner "sec:<email>" or "log:<...>", so no page that looks for the records of a
person can find them, and no change of the database is needed. Codes for one use are kept only as a hash.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import re
import secrets
import struct
import time
import urllib.parse
import uuid

import auth
from farm_tables import stamp

SEC, LOG = "security", "event"
STEP, SPARE, RESET_HOURS = 30, 8, 24
LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
APP = "Solar Mini-Grid Sizer"
ACTIONS = {"in": "Signed in", "new": "New account", "locked": "Too many wrong passwords", "bad2": "Wrong two-step code", "password": "Changed the password", "reset": "Made a code for a new password",
           "used": "Set a new password with a code", "two_on": "Two-step sign-in on", "two_off": "Two-step sign-in off", "role": "Changed a role", "approve": "Approved an account", "block": "Blocked an account", "may": "Allowed to create projects", "maynot": "No longer allowed to create projects", "link": "Opened a project to anyone with a link", "unlink": "Switched off the link of a project", "delete": "Deleted an account",
           "backup": "Made a backup", "org": "Changed an organisation", "doc": "Changed a quotation or invoice", "drop": "Deleted a project of an organisation"}
WARN = ("locked", "bad2", "two_off", "delete", "reset", "drop")


class Refused(Exception):
    """A rule says no; the text is for the person."""


# ---------------- the record of one person ----------------
def _id(email: str) -> str:
    return "sec-" + hashlib.sha256(email.encode()).hexdigest()[:40]


def _get(store, email: str) -> dict:
    rec = store.get_project(_id(email))
    ok = rec and rec.get("owner") == "sec:" + email and (rec.get("data") or {}).get("kind") == SEC
    return dict(rec["data"]["sec"]) if ok else {}


def _put(store, email: str, sec: dict) -> None:
    store.save_project({"id": _id(email), "name": "Security", "owner": "sec:" + email, "shared_with": [], "data": {"kind": SEC, "sec": sec}})


def _hash(email: str, code: str) -> str:
    return hashlib.sha256(f"{email}|{re.sub(r'[^A-Z0-9]', '', str(code).upper())}".encode()).hexdigest()


def _code(groups: int) -> str:
    return "-".join("".join(secrets.choice(LETTERS) for _ in range(4)) for _ in range(groups))


# ---------------- two-step sign-in ----------------
def numbers(secret: str, counter: int) -> str:
    """The 6 numbers of one time step (RFC 4226 and 6238)."""
    d = hmac.new(base64.b32decode(secret + "=" * (-len(secret) % 8)), struct.pack(">Q", counter), hashlib.sha1).digest()
    at = d[-1] & 15
    return f"{(struct.unpack('>I', d[at:at + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def _match(secret: str, code: str, after: int, now: float) -> int | None:
    """The time step this code belongs to: now, or one step earlier or later (clocks differ). A step that was used does not work again."""
    code = re.sub(r"\s", "", str(code))
    step = int(now // STEP)
    return next((c for c in (step, step - 1, step + 1) if c > after and hmac.compare_digest(numbers(secret, c).encode(), code.encode())), None)


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def link(email: str, secret: str) -> str:
    """Opens the authenticator app when it is touched on a phone."""
    q = urllib.parse.quote
    return f"otpauth://totp/{q(APP)}:{q(email)}?secret={secret}&issuer={q(APP)}"


def two_step(store, email: str) -> bool:
    return bool(_get(store, email).get("totp"))


def turn_on(store, email: str, secret: str, code: str, now: float | None = None) -> list[str]:
    """Only after the person has shown that the app on the phone works. Returns the spare codes; they are shown once."""
    step = _match(secret, code, 0, time.time() if now is None else now)
    if step is None:
        raise Refused("This code is not right. Check that the clock of your phone is set by itself, and try the newest code.")
    spare = [_code(2) for _ in range(SPARE)]
    _put(store, email, {**_get(store, email), "totp": secret, "last": step, "spare": [_hash(email, c) for c in spare]})
    event(store, email, "two_on")
    return spare


def turn_off(store, actor: str, email: str) -> None:
    """By the person (after the password), or by somebody who may manage this account."""
    if actor != email and not auth.can_manage(auth.role_of(store, actor), (store.get_user(email) or {}).get("role")):
        raise Refused("You may not do this.")
    _put(store, email, {k: v for k, v in _get(store, email).items() if k not in ("totp", "last", "spare")})
    event(store, actor, "two_off", email)


def check(store, email: str, code: str, now: float | None = None) -> bool:
    """The second step. After 5 wrong codes the account waits 15 minutes, as with a wrong password."""
    key = "two:" + email
    if auth.locked_for(key):
        raise Refused("Too many wrong codes. Try again in 15 minutes.")
    sec = _get(store, email)
    if not sec.get("totp"):
        return False                                        # fails closed: the caller asks for this step only when it is on
    step = _match(sec["totp"], code, sec.get("last", 0), time.time() if now is None else now)
    if step is not None:
        _put(store, email, {**sec, "last": step})
    elif _hash(email, code) in sec.get("spare", []):
        _put(store, email, {**sec, "spare": [h for h in sec["spare"] if h != _hash(email, code)]})
    else:
        auth._failed(key)
        event(store, email, "bad2")
        return False
    auth._succeeded(key)
    return True


def spare_left(store, email: str) -> int:
    return len(_get(store, email).get("spare", []))


# ---------------- passwords ----------------
def good_password(email: str, new: str) -> None:
    if len(new) < 10:
        raise Refused("Use at least 10 letters or numbers. A short sentence is easy to remember and hard to guess.")
    if len(new) > 200:
        raise Refused("This password is too long.")
    name = email.split("@")[0]
    if len(set(new.lower())) < 5 or new.lower() in email or (len(name) > 3 and name in new.lower()) or re.fullmatch(r"(?i)(password|motdepasse|qwerty\w*|azerty\w*|abcdefg\w*|12345\w*)\W*\d*", new):
        raise Refused("This password is easy to guess. Choose another one.")


def _set(store, email: str, new: str) -> None:
    salt, digest = auth.hash_password(new)
    store.save_user(email, {**store.get_user(email), "salt": salt, "hash": digest})


def change_password(store, email: str, old: str, new: str) -> None:
    right_password(store, email, old)
    good_password(email, new)
    if old == new:
        raise Refused("The new password is the same as the old one.")
    _set(store, email, new)
    event(store, email, "password")


def right_password(store, email: str, password: str) -> None:
    """Asks for the password again before something important."""
    if auth.locked_for(email):
        raise Refused("Too many wrong passwords. Try again in 15 minutes.")
    u = store.get_user(email)
    if not u or not auth.check_password(password, u["salt"], u["hash"]):
        auth._failed(email)
        raise Refused("Wrong password.")
    auth._succeeded(email)


def make_reset(store, actor: str, email: str) -> str:
    """The app sends no email yet, so a person who may manage this account makes the code, and first checks by phone who is asking."""
    u = store.get_user(email)
    if actor == email or not u or not auth.can_manage(auth.role_of(store, actor), u.get("role")):
        raise Refused("You may not do this.")
    code = _code(3)
    _put(store, email, {**_get(store, email), "reset": {"hash": _hash(email, code), "until": (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=RESET_HOURS)).isoformat()}})
    event(store, actor, "reset", email)
    return code


def use_reset(store, email: str, code: str, new: str) -> None:
    """A new password with the code. Two-step sign-in stays on. The answer is the same for a wrong code and an unknown account."""
    email = auth.normalise(email)
    key = "reset:" + email
    if auth.locked_for(key):
        raise Refused("Too many wrong codes. Try again in 15 minutes.")
    good_password(email, new)
    sec, u = _get(store, email), store.get_user(email)
    r = sec.get("reset")
    if not u or not r or dt.datetime.fromisoformat(r["until"]) < dt.datetime.now(dt.timezone.utc) or not hmac.compare_digest(r["hash"], _hash(email, code)):
        auth._failed(key)
        raise Refused("This code is not valid. Check the email and the code, or ask for a new one.")
    _put(store, email, {k: v for k, v in sec.items() if k != "reset"})      # first: works only once, also when the next step fails
    _set(store, email, new)
    auth._succeeded(email)
    event(store, email, "used")


# ---------------- the visit ----------------
def seal(store, email: str) -> str | None:
    """Changes with the password: a visit that was opened with the old password ends."""
    u = store.get_user(email)
    return hashlib.sha256(("visit|" + u["hash"]).encode()).hexdigest()[:24] if u else None


def forget(store, email: str) -> None:
    """The account was deleted: a new account with the same address starts from zero."""
    if store.get_project(_id(email)):
        store.delete_project(_id(email))


# ---------------- events ----------------
def event(store, who: str | None, action: str, about: str = "", org: str = "") -> None:
    """Who did what and when. Never passwords or codes. A problem here never stops the work of the person."""
    try:
        at = stamp()
        store.save_record({"id": "log-" + str(uuid.uuid4()), "name": action, "owner": "log:" + (org or "app"), "shared_with": [], "updated_at": at, "data": {"kind": LOG, "log": {"at": at, "who": who or "", "action": action, "about": str(about)[:120]}}})
    except Exception as e:
        print("event:", action, repr(e))


def events(store, me: str, limit: int = 1000) -> list[dict]:
    """The newest events of accounts, for the owner and admins. What happens inside an organisation is only for its own managers."""
    if auth.role_of(store, me) not in ("owner", "admin"):
        raise Refused("You may not do this.")
    return [r["data"]["log"] for r in store.newest(LOG, limit, "log:app")]


def org_events(store, oid: str, limit: int = 50) -> list[dict]:
    """The caller (customers.py) has checked that this person is a manager of the organisation."""
    return [r["data"]["log"] for r in store.newest(LOG, limit, "log:" + oid)]


def reading(rows: list[dict], now: str | None = None) -> list[tuple[str, str, str]]:
    """What the events of the last 7 days tell: (state, what, what next)."""
    since = (dt.datetime.fromisoformat(now) if now else dt.datetime.now(dt.timezone.utc)) - dt.timedelta(7)
    new = [r for r in rows if dt.datetime.fromisoformat(r["at"]) >= since]
    count = lambda a: [r for r in new if r["action"] == a]                                                  # noqa: E731
    out = []
    if x := count("locked"):
        names = sorted({r["about"] or r["who"] for r in x})
        out.append(("bad" if len(x) >= 3 else "look", f"Accounts locked after wrong passwords, in 7 days: {len(x)} ({', '.join(names[:3])})", "Ask these people if it was them. If not, let them choose a new password and switch on two-step sign-in."))
    if x := count("bad2"):
        out.append(("bad" if len(x) >= 3 else "look", f"Wrong two-step codes in 7 days: {len(x)}", "Somebody may know a password. Ask the person, and change the password when it was not them."))
    if x := [r for r in new if r["action"] in ("delete", "two_off")]:
        out.append(("look", f"Accounts deleted or without two-step sign-in any more, in 7 days: {len(x)}", "Check in the list that you know why."))
    if not any(r["action"] == "backup" and dt.datetime.fromisoformat(r["at"]) >= since for r in rows):
        out.append(("look", "No backup was made in the last 7 days", "Make one under “Backup” and keep it on a disk that is not this computer."))
    return out or [("good", "Nothing unusual in the last 7 days", "Look here once a week.")]
