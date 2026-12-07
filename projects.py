"""Project helpers: who can see, edit, share, delete."""
from __future__ import annotations


def visible(projects: list[dict], email: str, role: str) -> list[dict]:
    if role == "owner":
        return projects
    return [p for p in projects
            if p.get("owner") == email or email in (p.get("shared_with") or [])]


def can_edit(project: dict, email: str, role: str) -> bool:
    return role == "owner" or project.get("owner") == email


def label(p: dict, email: str) -> str:
    who = "mine" if p.get("owner") == email else f"shared by {p.get('owner')}"
    return f"{p.get('name')}  ·  {who}"
