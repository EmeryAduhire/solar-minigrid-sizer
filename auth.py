"""Accounts: sign in / first-time sign-up, owner approval, roles."""
from __future__ import annotations

import hashlib
import hmac
import secrets as pysecrets
import threading
import time
from datetime import datetime, timezone

DEFAULT_OWNER = "aduhireemery@gmail.com"     # public contact address; the real owner is set in Secrets (owner_email)
# role -> (name, what it allows). Accounts from before roles are stored as "user": they are farmers.
ROLES = {
    "farmer": ("Farmer", "Own farms, and the project Test; can share a farm with others."),
    "agronomist": ("Agronomist", "Also changes farms that farmers share with them."),
    "cooperative_manager": ("Cooperative manager", "Also keeps a cooperative (members, inputs, harvest) and reads farms shared with them."),
    "institution": ("Institution", "Sees totals only, for groups of 5 or more farm owners; no names."),
    "admin": ("Admin", "Gives roles, blocks people, sees all totals."),
    "owner": ("Owner", "Everything. Only the owner approves people and decides who may create projects."),
}
MAX_FAILS, WINDOW_S, LOCK_S = 5, 15 * 60, 15 * 60
_fails: dict[str, list[float]] = {}           # email -> times of recent wrong passwords (this server)
_locked: dict[str, float] = {}                # email -> locked until
_lock = threading.Lock()


def locked_for(email: str, now: float | None = None) -> int:
    """Seconds this email must still wait, 0 if it may try."""
    now = time.time() if now is None else now
    with _lock:
        until = _locked.get(email, 0)
        if until <= now:
            _locked.pop(email, None)
            return 0
        return int(until - now) + 1


def _failed(email: str, now: float | None = None) -> None:
    now = time.time() if now is None else now
    with _lock:
        recent = [t for t in _fails.get(email, []) if now - t < WINDOW_S] + [now]
        _fails[email] = recent
        if len(recent) >= MAX_FAILS:
            _locked[email] = now + LOCK_S
            _fails[email] = []


def _succeeded(email: str) -> None:
    with _lock:
        _fails.pop(email, None)
        _locked.pop(email, None)


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or pysecrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                 bytes.fromhex(salt), 200_000).hex()
    return salt, digest


def check_password(password: str, salt: str, digest: str) -> bool:
    return hmac.compare_digest(hash_password(password, salt)[1], digest)


def normalise(email: str) -> str:
    return email.strip().lower()


def valid_email(email: str) -> bool:
    return "@" in email and "." in email.split("@")[-1] and " " not in email


def sign_in_or_up(store, email: str, password: str, owner: str,
                  owner_setup_code: str | None = None, provided_code: str = "") -> tuple[str, str]:
    """Return (status, message). status: ok | pending | error | need_code.

    The owner account can only be created with the secret owner_setup_code (from Streamlit
    secrets), so nobody else can register the owner's email first. If no code is configured
    (running locally), the owner account is created directly.
    """
    email = normalise(email)
    if not valid_email(email):
        return "error", "Please enter a valid email."
    if len(password) < 8:
        return "error", "Password must be at least 8 characters."
    wait = locked_for(email)
    if wait:
        return "error", f"Too many wrong passwords. Try again in {max(1, round(wait / 60))} minutes."
    user = store.get_user(email)
    if user is None:
        is_owner = email == owner
        if is_owner and owner_setup_code:
            if not provided_code:
                return "need_code", "First owner sign-in: enter the owner setup code."
            if not hmac.compare_digest(provided_code.strip(), owner_setup_code):
                _failed(email)
                return "error", "Wrong owner setup code."
        salt, digest = hash_password(password)
        store.save_user(email, {
            "salt": salt, "hash": digest,
            "role": "owner" if is_owner else "farmer",
            "approved": is_owner,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        })
        if is_owner:
            return "ok", "Owner account created."
        return "pending", ("Account created. The owner must approve it before you can use the "
                           "full tool – you will get access as soon as it is approved.")
    if not check_password(password, user["salt"], user["hash"]):
        _failed(email)
        return "error", "Wrong password."
    _succeeded(email)
    if not user.get("approved"):
        return "pending", "Your account is waiting for the owner's approval."
    return "ok", "Signed in."


def role_of(store, email: str | None) -> str | None:
    if not email:
        return None
    try:
        u = store.get_user(email)
    except Exception:
        return None
    if not u or not u.get("approved"):
        return None
    return clean_role(u.get("role"))


def clean_role(role: str | None) -> str:
    return role if role in ROLES else "farmer"


def can_manage(actor: str | None, target: str | None, new: str | None = None) -> bool:
    """May this role approve, block, delete or change that account? Admins never touch admins and owners."""
    if actor == "owner":
        return True
    return actor == "admin" and clean_role(target) not in ("admin", "owner") and new not in ("admin", "owner")
