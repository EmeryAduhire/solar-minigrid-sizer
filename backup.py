"""Backup of the database: accounts, all records (projects, farms, organisations, documents, security, events) and farmer profiles, in one zip file.

The farm tables are not in the file: they are made from the farm books, and Farm management → "Fill the tables" makes them again.
The file contains everything, also private data and the hashes of the passwords: keep it like the key of the house.

Every week by itself, on the own computer (Windows Task Scheduler). It only reads the database named in .streamlit/secrets.toml:
    python backup.py make FOLDER                   writes FOLDER/backup_<date and time>.zip and checks it

Test of a backup, on the own computer (nothing online is touched):
    python backup.py check backup.zip              counts and checksums
    python backup.py restore backup.zip FOLDER     puts it into a new, empty folder with the local storage, reads it again and compares
Putting a backup back into the online database is done on purpose only by hand, with restore() and an empty new database.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import sys
import zipfile

from store import TablesMissing

PARTS = ("users", "projects", "profiles")
VERSION = 1


class Bad(Exception):
    """This is not a complete backup."""


def read(store) -> dict[str, dict]:
    users = store.list_users()
    try:
        profiles = store.get_profiles(list(users))
    except TablesMissing:                                   # the table of the profiles was never made: there are none
        profiles = {}
    return {"users": users, "projects": {p["id"]: p for p in store.every_project()}, "profiles": profiles}


def make(store) -> bytes:
    data = read(store)
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        files = {k: json.dumps(data[k], ensure_ascii=False, sort_keys=True).encode("utf-8") for k in PARTS}
        for k, v in files.items():
            z.writestr(k + ".json", v)
        z.writestr("about.json", json.dumps({"version": VERSION, "made": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "count": {k: len(data[k]) for k in PARTS},
                                             "sha256": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}}, indent=2))
    return b.getvalue()


def load(raw: bytes) -> tuple[dict, dict]:
    """(about, data); Bad when a part is missing or was changed."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            about = json.loads(z.read("about.json"))
            files = {k: z.read(k + ".json") for k in PARTS}
            if about["version"] != VERSION or any(hashlib.sha256(v).hexdigest() != about["sha256"][k] for k, v in files.items()):
                raise Bad("The file was changed or is damaged.")
            data = {k: json.loads(v) for k, v in files.items()}
    except (zipfile.BadZipFile, KeyError, TypeError, ValueError) as e:
        raise Bad("This is not a complete backup.") from e
    if any(len(data[k]) != about["count"][k] for k in PARTS):
        raise Bad("The file was changed or is damaged.")
    return about, data


def restore(raw: bytes, store) -> dict:
    """Into an EMPTY storage only, so that nothing can be overwritten. Afterwards everything is read again and compared."""
    about, data = load(raw)
    if store.list_users() or store.every_project():
        raise Bad("The new storage is not empty. Nothing was changed.")
    for email, u in data["users"].items():
        store.save_user(email, u)
    for p in data["projects"].values():
        store.save_record(p)
    for email, p in data["profiles"].items():
        store.save_profile(email, {k: v for k, v in p.items() if k not in ("email", "updated_at")})
    new = read(store)
    same = {"users": new["users"] == data["users"], "projects": new["projects"] == data["projects"], "profiles": set(new["profiles"]) == set(data["profiles"])}
    if not all(same.values()):
        raise Bad("Not everything came back the same: " + ", ".join(k for k, ok in same.items() if not ok))
    return about["count"]


if __name__ == "__main__":
    import pathlib

    from store import JsonStore, get_store
    if len(sys.argv) < 3 or sys.argv[1] not in ("make", "check", "restore") or (sys.argv[1] == "restore" and len(sys.argv) < 4):
        sys.exit(__doc__)
    if sys.argv[1] == "make":
        import tomllib
        here = pathlib.Path(__file__).parent / ".streamlit" / "secrets.toml"
        db = get_store(tomllib.loads(here.read_text(encoding="utf-8-sig")) if here.exists() else {})
        out = make(db)
        count = load(out)[0]["count"]
        folder = pathlib.Path(sys.argv[2])
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"backup_{dt.datetime.now():%Y-%m-%d_%H%M%S}.zip"
        with open(target, "xb") as h:                       # x: never over an older backup
            h.write(out)
        sys.exit(print(f"{target} from {db.kind}: {count}"))
    file = pathlib.Path(sys.argv[2]).read_bytes()
    try:
        if sys.argv[1] == "check":
            print("The backup is complete:", load(file)[0]["count"], "made", load(file)[0]["made"])
        else:
            folder = pathlib.Path(sys.argv[3])
            if folder.exists() and any(folder.iterdir()):
                sys.exit("Choose a new, empty folder. Nothing was changed.")
            folder.mkdir(parents=True, exist_ok=True)
            print("Restored and compared, everything is the same:", restore(file, JsonStore(folder)))
    except Bad as e:
        sys.exit(str(e))
