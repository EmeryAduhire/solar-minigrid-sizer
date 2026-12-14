"""Accounts: sign in / first-time sign-up, owner approval, roles."""
from __future__ import annotations

import hashlib
import hmac
import secrets as pysecrets
from datetime import datetime, timezone

DEFAULT_OWNER = "aduhireemery@gmail.com"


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
    user = store.get_user(email)
    if user is None:
        is_owner = email == owner
        if is_owner and owner_setup_code:
            if not provided_code:
                return "need_code", "First owner sign-in: enter the owner setup code."
            if not hmac.compare_digest(provided_code.strip(), owner_setup_code):
                return "error", "Wrong owner setup code."
        salt, digest = hash_password(password)
        store.save_user(email, {
            "salt": salt, "hash": digest,
            "role": "owner" if is_owner else "user",
            "approved": is_owner,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        })
        if is_owner:
            return "ok", "Owner account created."
        return "pending", ("Account created. The owner must approve it before you can use the "
                           "full tool – you will get access as soon as it is approved.")
    if not check_password(password, user["salt"], user["hash"]):
        return "error", "Wrong password."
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
    return u.get("role", "user")
