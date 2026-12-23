"""A project that anyone with the link can open, without an account. Only the owner of the app makes such links, for own projects.

The link is one record beside the project (no change of the database): {project, token, change, by}. The project itself stays as it is.
A link works only as long as the record is there and the project still belongs to the person who made the link.
"""
from __future__ import annotations

import hmac
import re
import secrets as pysecrets

import auth
import farm_tables

HOLDER, KIND, PROJECT = "app:link", "link", "workspace"
SITE = "https://solar-minigrid-sizer.streamlit.app/"
PRIVATE = ("ai_chats", "ai_open")                           # never shown to people with the link


class Closed(Exception):
    """The link was switched off, or never existed."""


def _id(pid: str) -> str:
    return "link-" + pid


def get(store, pid: str) -> dict | None:
    rec = store.get_project(_id(pid))
    data = (rec or {}).get("data") or {}
    return data if rec and rec.get("owner") == HOLDER and data.get("kind") == KIND and data.get("project") == pid and data.get("token") else None


def url(link: dict) -> str:
    return f"{SITE}?project={link['project']}.{link['token']}"


def _mine(store, me: str | None, pid: str) -> dict:
    rec = store.get_project(pid)
    if auth.role_of(store, me) != "owner" or not rec or rec.get("owner") != me or (rec.get("data") or {}).get("kind") != PROJECT or pid.startswith("test-"):
        raise PermissionError
    return rec


def make(store, me: str | None, pid: str, change: bool) -> dict:
    """Make the link, or change what people may do with the one there is."""
    _mine(store, me, pid)
    old, rec = get(store, pid), store.get_project(_id(pid))
    data = {"kind": KIND, "project": pid, "token": old["token"] if old else pysecrets.token_urlsafe(18), "change": bool(change), "by": me}
    store.save_record({"id": _id(pid), "name": "Link", "owner": HOLDER, "shared_with": [], "data": data, "updated_at": farm_tables.stamp()}, rec["updated_at"] if rec else None)
    return data


def off(store, me: str | None, pid: str) -> None:
    """The old link never works again; a new one gets another address."""
    if auth.role_of(store, me) != "owner":
        raise PermissionError
    store.delete_project(_id(pid))


def _valid(store, pid: str, token: str) -> tuple[dict, dict]:
    if not re.fullmatch(r"[\w-]{1,64}", pid or "", re.ASCII) or not token:
        raise Closed
    link = get(store, pid)
    if not link or not hmac.compare_digest(str(link["token"]).encode(), token.encode("utf-8")):
        raise Closed
    rec = store.get_project(pid)
    if not rec or rec.get("owner") != link["by"] or (rec.get("data") or {}).get("kind") != PROJECT or auth.role_of(store, link["by"]) != "owner":
        raise Closed
    return rec, link


def _shown(rec: dict) -> dict:
    data = rec["data"]
    return {**rec, "data": {**data, "state": {k: v for k, v in (data.get("state") or {}).items() if k not in PRIVATE}}}


def open_(store, pid: str, token: str) -> tuple[dict, bool]:
    """(the project without the private parts, may it be changed)"""
    rec, link = _valid(store, pid, token)
    return _shown(rec), bool(link["change"])


def save(store, pid: str, token: str, state: dict, expected: str | None) -> dict:
    """Only the numbers of the pages change: name, note, owner, sharing and the private parts stay as they are."""
    rec, link = _valid(store, pid, token)
    if not link["change"]:
        raise PermissionError
    old = rec["data"].get("state") or {}
    new = {**{k: v for k, v in state.items() if k not in PRIVATE}, **{k: old[k] for k in PRIVATE if k in old}}
    return _shown(store.save_record({**rec, "data": {**rec["data"], "state": new}, "updated_at": farm_tables.stamp()}, expected or "-"))
