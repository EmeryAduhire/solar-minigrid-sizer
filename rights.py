"""Who may create projects: the owner of the app, and the people the owner allows. Everybody else uses the project Test.

The list is one record in app_projects (no change of the database): {email: created_at of that account}.
created_at is kept so that a new account with an old address does not get the right of the deleted one.
"""
from __future__ import annotations

import auth
import farm_tables
from store import FarmChanged

ID, HOLDER, KIND = "app-create", "app:create", "rights"


class Refused(Exception):
    """The text is shown to the person."""


def _record(store) -> dict | None:
    rec = store.get_project(ID)
    return rec if rec and rec.get("owner") == HOLDER and (rec.get("data") or {}).get("kind") == KIND else None


def _people(rec: dict | None) -> dict:
    return dict(((rec or {}).get("data") or {}).get("create") or {})


def allowed(store, users: dict[str, dict]) -> set[str]:
    """The people the owner allowed, out of this list of accounts."""
    got = _people(_record(store))
    return {e for e, u in users.items() if e in got and got[e] == u.get("created_at")}


def may_create(store, me: str | None) -> bool:
    """Raises when the storage does not answer: then nothing is created."""
    role = auth.role_of(store, me)
    if role is None or role == "owner":
        return role == "owner"
    return me in allowed(store, {me: store.get_user(me) or {}})


def set_create(store, actor: str | None, email: str, yes: bool) -> None:
    if auth.role_of(store, actor) != "owner":
        raise Refused("Only the owner of the app can do this.")
    for last in (False, True):
        user, rec = store.get_user(email), _record(store)
        if yes and not user:
            raise Refused("This account does not exist any more.")
        people = _people(rec)
        people.pop(email, None)
        if yes:
            people[email] = user.get("created_at")
        new = {"id": ID, "name": "Who may create projects", "owner": HOLDER, "shared_with": [], "data": {"kind": KIND, "create": people}, "updated_at": farm_tables.stamp()}
        try:
            store.save_record(new, rec["updated_at"] if rec else None)
            return
        except FarmChanged:                                 # changed in another window at the same moment: read it again, once
            if last:
                raise
