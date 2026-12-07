"""Storage for users and projects.

Two back-ends with the same interface:
- SupabaseStore: permanent online storage (used when Streamlit secrets contain [supabase]).
- JsonStore: local files in ./data (for running on a laptop; wiped on Streamlit Cloud restarts).
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests

DATA_DIR = Path(__file__).parent / "data"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class JsonStore:
    kind = "local files"

    def __init__(self, folder: Path = DATA_DIR):
        self.folder = folder
        self.folder.mkdir(exist_ok=True)
        self.users_file = folder / "users.json"
        self.projects_file = folder / "projects.json"

    def _read(self, path: Path) -> dict:
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                return {}
        return {}

    def _write(self, path: Path, data: dict) -> None:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(path)

    # users: email -> {salt, hash, role, approved, created_at}
    def get_user(self, email: str) -> dict | None:
        return self._read(self.users_file).get(email)

    def list_users(self) -> dict[str, dict]:
        return self._read(self.users_file)

    def save_user(self, email: str, record: dict) -> None:
        users = self._read(self.users_file)
        users[email] = record
        self._write(self.users_file, users)

    def delete_user(self, email: str) -> None:
        users = self._read(self.users_file)
        users.pop(email, None)
        self._write(self.users_file, users)

    # projects: id -> {id, name, owner, shared_with[], data{}, updated_at}
    def list_projects(self) -> list[dict]:
        return list(self._read(self.projects_file).values())

    def save_project(self, project: dict) -> dict:
        projects = self._read(self.projects_file)
        project = {**project, "id": project.get("id") or str(uuid.uuid4()), "updated_at": _now()}
        projects[project["id"]] = project
        self._write(self.projects_file, projects)
        return project

    def delete_project(self, project_id: str) -> None:
        projects = self._read(self.projects_file)
        projects.pop(project_id, None)
        self._write(self.projects_file, projects)


class SupabaseStore:
    """Uses the Supabase REST API (PostgREST). Tables are created with supabase_setup.sql."""
    kind = "Supabase (online database)"

    def __init__(self, url: str, key: str):
        self.base = url.rstrip("/") + "/rest/v1"
        self.h = {"apikey": key, "Authorization": f"Bearer {key}",
                  "Content-Type": "application/json"}

    def _get(self, table: str, params: dict) -> list[dict]:
        r = requests.get(f"{self.base}/{table}", headers=self.h, params=params, timeout=20)
        r.raise_for_status()
        return r.json()

    def get_user(self, email: str) -> dict | None:
        rows = self._get("app_users", {"email": f"eq.{email}", "select": "*"})
        return rows[0] if rows else None

    def list_users(self) -> dict[str, dict]:
        return {r["email"]: r for r in self._get("app_users", {"select": "*", "order": "created_at"})}

    def save_user(self, email: str, record: dict) -> None:
        row = {**record, "email": email}
        r = requests.post(f"{self.base}/app_users", headers={**self.h,
                          "Prefer": "resolution=merge-duplicates"}, json=row, timeout=20)
        r.raise_for_status()

    def delete_user(self, email: str) -> None:
        requests.delete(f"{self.base}/app_users", headers=self.h,
                        params={"email": f"eq.{email}"}, timeout=20).raise_for_status()

    def list_projects(self) -> list[dict]:
        return self._get("app_projects", {"select": "*", "order": "updated_at.desc"})

    def save_project(self, project: dict) -> dict:
        row = {**project, "id": project.get("id") or str(uuid.uuid4()), "updated_at": _now()}
        r = requests.post(f"{self.base}/app_projects", headers={**self.h,
                          "Prefer": "resolution=merge-duplicates,return=representation"},
                          json=row, timeout=20)
        r.raise_for_status()
        return r.json()[0] if r.json() else row

    def delete_project(self, project_id: str) -> None:
        requests.delete(f"{self.base}/app_projects", headers=self.h,
                        params={"id": f"eq.{project_id}"}, timeout=20).raise_for_status()


def get_store(secrets) -> JsonStore | SupabaseStore:
    try:
        sb = secrets["supabase"]
        return SupabaseStore(sb["url"], sb["key"])
    except Exception:
        return JsonStore()
