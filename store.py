"""Storage for users and projects.

Two back-ends with the same interface:
- SupabaseStore: permanent online storage (used when Streamlit secrets contain [supabase]).
- JsonStore: local files in ./data (for running on a laptop; wiped on Streamlit Cloud restarts).
"""
from __future__ import annotations

import functools
import json
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests

DATA_DIR = Path(__file__).parent / "data"
FARM_COLS = ("id", "name", "owner", "shared_with", "updated_at")


class FarmChanged(Exception):
    """Somebody else saved this farm after it was opened."""


class TablesMissing(Exception):
    """supabase_farm_management.sql was not run in Supabase yet."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


_FILES = threading.RLock()


def _alone(work):
    """One change at a time: two people who save in the same second must not lose the record of the other."""
    @functools.wraps(work)
    def run(*a, **k):
        with _FILES:
            return work(*a, **k)
    return run


class JsonStore:
    kind = "local files"

    def __init__(self, folder: Path = DATA_DIR):
        self.folder = folder
        self.folder.mkdir(exist_ok=True)
        self.users_file = folder / "users.json"
        self.projects_file = folder / "projects.json"

    @_alone
    def _read(self, path: Path) -> dict:
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except ValueError:                   # damaged, for example by a power cut: put it aside, so that the next save does not destroy it
                aside = path.with_name(f"{path.stem}.damaged-{time.strftime('%Y%m%d-%H%M%S')}.json")
                path.replace(aside)
                print("damaged file kept as", aside.name)
        return {}

    @_alone
    def _write(self, path: Path, data: dict) -> None:
        tmp = path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as h:
            h.write(json.dumps(data, indent=2))
            h.flush()
            os.fsync(h.fileno())                 # really on the disk before the old file is replaced
        tmp.replace(path)

    # users: email -> {salt, hash, role, approved, created_at}
    def get_user(self, email: str) -> dict | None:
        return self._read(self.users_file).get(email)

    def list_users(self) -> dict[str, dict]:
        return self._read(self.users_file)

    @_alone
    def save_user(self, email: str, record: dict) -> None:
        users = self._read(self.users_file)
        users[email] = record
        self._write(self.users_file, users)

    @_alone
    def delete_user(self, email: str) -> None:
        users = self._read(self.users_file)
        users.pop(email, None)
        self._write(self.users_file, users)

    # projects: id -> {id, name, owner, shared_with[], data{}, updated_at}
    def list_projects(self) -> list[dict]:
        return list(self._read(self.projects_file).values())

    @_alone
    def save_project(self, project: dict) -> dict:
        projects = self._read(self.projects_file)
        project = {**project, "id": project.get("id") or str(uuid.uuid4()), "updated_at": _now()}
        projects[project["id"]] = project
        self._write(self.projects_file, projects)
        return project

    @_alone
    def delete_project(self, project_id: str) -> None:
        projects = self._read(self.projects_file)
        projects.pop(project_id, None)
        self._write(self.projects_file, projects)

    # farms: a project with data.kind = "farm_book", plus its rows for totals (see farm_tables.py)
    def get_project(self, project_id: str) -> dict | None:
        return self._read(self.projects_file).get(project_id)

    def list_farms(self, email: str) -> list[dict]:
        return self.list_kind(email, "farm_book")

    def list_kind(self, email: str, kind: str | None) -> list[dict]:
        """Own and shared records of one kind (farm_book, cooperative, workspace; None = older electricity projects), without their content."""
        out = [{k: p.get(k) for k in FARM_COLS} for p in self.list_projects()
               if (p.get("data") or {}).get("kind") == kind
               and (p.get("owner") == email or email in (p.get("shared_with") or []))]
        return sorted(out, key=lambda p: p["updated_at"] or "", reverse=True)

    def list_all(self, kind: str) -> list[dict]:
        """Every person's records of one kind, with their content. The caller decides what may be shown."""
        return [p for p in self.list_projects() if (p.get("data") or {}).get("kind") == kind]

    def every_project(self) -> list[dict]:
        """All records, for the backup."""
        return self.list_projects()

    def newest(self, kind: str, limit: int, owner: str | None = None) -> list[dict]:
        """The records of one kind that were saved last, if wanted of one owner."""
        rows = [p for p in self.list_all(kind) if owner is None or p.get("owner") == owner]
        return sorted(rows, key=lambda p: p.get("updated_at") or "", reverse=True)[:limit]

    @_alone
    def save_farm(self, project: dict, rows: dict, expected: str | None = None) -> dict:
        projects = self._read(self.projects_file)
        old = projects.get(project["id"])
        if old and expected and old.get("updated_at") != expected:
            raise FarmChanged
        projects[project["id"]] = project
        self._write(self.projects_file, projects)
        path = self.folder / "farm_tables.json"
        tables = self._read(path)
        tables[project["id"]] = {
            "farms": [{**r, "id": project["id"], "owner_email": project["owner"]} for r in rows["farms"]],
            **{t: [{**r, "farm_id": project["id"]} for r in rs] for t, rs in rows.items() if t != "farms"}}
        self._write(path, tables)
        return project

    @_alone
    def save_record(self, project: dict, expected: str | None = None) -> dict:
        """Save a record that has no tables of its own; a version saved meanwhile is not overwritten."""
        projects = self._read(self.projects_file)
        old = projects.get(project["id"])
        if expected and (not old or old.get("updated_at") != expected):
            raise FarmChanged
        projects[project["id"]] = project
        self._write(self.projects_file, projects)
        return project

    # farmer profiles: email -> {full_name, phone, language, district, sector}
    def get_profiles(self, emails: list[str]) -> dict[str, dict]:
        have = self._read(self.folder / "profiles.json")
        return {e: have[e] for e in emails if e in have}

    @_alone
    def save_profile(self, email: str, profile: dict) -> None:
        have = self._read(self.folder / "profiles.json")
        have[email] = profile
        self._write(self.folder / "profiles.json", have)

    def farm_sectors(self) -> dict[str, str]:
        """{farm id: official sector code} of the farms that have one."""
        out = {p["id"]: ((p["data"].get("book") or {}).get("farm") or {}).get("sector_code") for p in self.list_projects()
               if (p.get("data") or {}).get("kind") == "farm_book"}
        return {k: v for k, v in out.items() if v}

    def farm_rows(self, table: str) -> list[dict]:
        have = self._read(self.projects_file)
        return [r for fid, t in self._read(self.folder / "farm_tables.json").items() if fid in have for r in t.get(table, [])]


class SupabaseStore:
    """Uses the Supabase REST API (PostgREST). Tables are created with supabase_setup.sql."""
    kind = "Supabase (online database)"

    def __init__(self, url: str, key: str):
        self.base = url.rstrip("/") + "/rest/v1"
        key = key.strip()
        self.h = {"apikey": key, "Content-Type": "application/json"}
        if not key.startswith("sb_"):                  # new keys (sb_secret_...) are no JWT: Supabase wants them only in apikey
            self.h["Authorization"] = f"Bearer {key}"

    def _get(self, table: str, params: dict) -> list[dict]:
        r = requests.get(f"{self.base}/{table}", headers=self.h, params=params, timeout=20)
        r.raise_for_status()
        return r.json()

    def _pages(self, table: str, params: dict) -> list[dict]:
        """Every row: Supabase answers at most 1000 rows at a time. params needs an order that is the same for every page."""
        out, page = [], 1000
        while True:
            got = self._get(table, {**params, "limit": page, "offset": len(out)})
            out += got
            if len(got) < page:
                return out

    def get_user(self, email: str) -> dict | None:
        rows = self._get("app_users", {"email": f"eq.{email}", "select": "*"})
        return rows[0] if rows else None

    def list_users(self) -> dict[str, dict]:
        return {r["email"]: r for r in self._pages("app_users", {"select": "*", "order": "created_at,email"})}

    def save_user(self, email: str, record: dict) -> None:
        row = {**record, "email": email}
        r = requests.post(f"{self.base}/app_users", headers={**self.h,
                          "Prefer": "resolution=merge-duplicates"}, json=row, timeout=20)
        r.raise_for_status()

    def delete_user(self, email: str) -> None:
        requests.delete(f"{self.base}/app_users", headers=self.h,
                        params={"email": f"eq.{email}"}, timeout=20).raise_for_status()

    def list_projects(self) -> list[dict]:
        return self._pages("app_projects", {"select": "*", "order": "updated_at.desc,id"})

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

    # farms (tables and save_farm() come from supabase_farm_management.sql)
    def get_project(self, project_id: str) -> dict | None:
        rows = self._get("app_projects", {"id": f"eq.{project_id}", "select": "*"})
        return rows[0] if rows else None

    def list_farms(self, email: str) -> list[dict]:
        return self.list_kind(email, "farm_book")

    def list_kind(self, email: str, kind: str | None) -> list[dict]:
        """Own and shared records of one kind (farm_book, cooperative, workspace; None = older electricity projects), without their content."""
        base = {"select": ",".join(FARM_COLS), "data->>kind": f"eq.{kind}" if kind else "is.null", "order": "updated_at.desc"}
        found = (self._get("app_projects", {**base, "owner": f"eq.{email}"})
                 + self._get("app_projects", {**base, "shared_with": f"cs.{json.dumps([email])}"}))
        return list({p["id"]: p for p in found}.values())

    def list_all(self, kind: str) -> list[dict]:
        """Every person's records of one kind, with their content. The caller decides what may be shown."""
        return self._pages("app_projects", {"select": "id,name,owner,shared_with,data,updated_at", "data->>kind": f"eq.{kind}", "order": "id"})

    def every_project(self) -> list[dict]:
        """All records, for the backup."""
        return self._pages("app_projects", {"select": "*", "order": "id"})

    def newest(self, kind: str, limit: int, owner: str | None = None) -> list[dict]:
        """The records of one kind that were saved last, if wanted of one owner."""
        return self._get("app_projects", {"select": "*", "data->>kind": f"eq.{kind}", "order": "updated_at.desc", "limit": limit, **({"owner": f"eq.{owner}"} if owner else {})})

    def save_farm(self, project: dict, rows: dict, expected: str | None = None) -> dict:
        r = requests.post(f"{self.base}/rpc/save_farm", headers=self.h, timeout=30,
                          json={"p_project": project, "p_rows": rows, "p_expected": expected})
        if r.ok:
            return r.json()
        try:
            err = r.json()
        except ValueError:
            err = {}
        if err.get("message") == "farm_changed":
            raise FarmChanged
        if err.get("code") != "PGRST202":        # PGRST202 = no such function yet: save without the tables
            print("save_farm:", r.status_code, err.get("code"), err.get("message"))
            r.raise_for_status()
        old = self.get_project(project["id"])
        if old and expected and old.get("updated_at") != expected:
            raise FarmChanged
        r = requests.post(f"{self.base}/app_projects", headers={**self.h, "Prefer": "resolution=merge-duplicates"},
                          json=project, timeout=20)
        r.raise_for_status()
        return project

    def save_record(self, project: dict, expected: str | None = None) -> dict:
        """Save a record that has no tables of its own; a version saved meanwhile is not overwritten."""
        h = {**self.h, "Prefer": "return=representation"}
        if expected:                             # one request, so nobody can save between a check and the write
            r = requests.patch(f"{self.base}/app_projects", headers=h, json=project, timeout=20,
                               params={"id": f"eq.{project['id']}", "updated_at": f"eq.{expected}"})
        else:
            r = requests.post(f"{self.base}/app_projects", headers=h, json=project, timeout=20)
        r.raise_for_status()
        got = r.json()
        if not got:
            raise FarmChanged
        return got[0]

    # farmer profiles (table from supabase_farm_management.sql)
    def get_profiles(self, emails: list[str]) -> dict[str, dict]:
        out = {}
        for i in range(0, len(emails), 50):      # short addresses: many emails do not fit in one request
            part = ",".join(json.dumps(e) for e in emails[i:i + 50])
            try:
                out |= {r["email"]: r for r in self._get("farmer_profiles", {"select": "*", "email": f"in.({part})"})}
            except requests.HTTPError as e:
                if e.response is not None and e.response.status_code == 404:
                    raise TablesMissing from e
                raise
        return out

    def save_profile(self, email: str, profile: dict) -> None:
        r = requests.post(f"{self.base}/farmer_profiles", timeout=20,
                          headers={**self.h, "Prefer": "resolution=merge-duplicates"},
                          json={**profile, "email": email, "updated_at": _now()})
        if r.status_code == 404:
            raise TablesMissing
        r.raise_for_status()

    def farm_sectors(self) -> dict[str, str]:
        """{farm id: official sector code} of the farms that have one."""
        field, out, page = "data->book->farm->>sector_code", {}, 1000
        while True:
            got = self._get("app_projects", {"select": f"id,code:{field}", "data->>kind": "eq.farm_book", field: "not.is.null",
                                             "order": "id", "limit": page, "offset": len(out)})
            out |= {r["id"]: r["code"] for r in got}
            if len(got) < page:
                return out

    def farm_rows(self, table: str) -> list[dict]:
        out, page = [], 1000                      # Supabase answers at most 1000 rows at a time
        while True:
            try:
                got = self._get(table, {"select": "*", "limit": page, "offset": len(out),
                                        "order": "id" if table == "farms" else "farm_id,id"})
            except requests.HTTPError as e:
                if e.response is not None and e.response.status_code == 404:
                    raise TablesMissing from e
                raise
            out += got
            if len(got) < page:
                return out


def get_store(secrets) -> JsonStore | SupabaseStore:
    try:
        sb = secrets["supabase"]
        return SupabaseStore(sb["url"], sb["key"])
    except Exception:
        return JsonStore()
