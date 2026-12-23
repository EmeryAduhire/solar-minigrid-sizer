"""Page "My projects": each project keeps its own numbers for every page, apart from the others.

Signed in: projects are kept in the account (table app_projects, data.kind = "workspace").
Not signed in: they live during the visit and can be downloaded as a file and opened again.
New projects are made only by the owner of the app and the people the owner allows (rights.py). Everybody has the project
Test: an own one for each person, so nobody can destroy the work of another.
The owner of the app can let anyone with a link open a project, to look at it or also to change it (links.py).
A project can also belong to an organisation (owner "org:<id>"); who may read or change it is decided in customers.py.
Farm books and cooperatives stay separate records with their own pages.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import time
import uuid

import streamlit as st

import auth
import crop_inputs as ci
import customers as cu
import farm_climate as fc
import farm_map
import farm_tables
import greenhouse as gh
import i18n
import links
import places
import projects as prj
import rights
import security
from store import FarmChanged

KIND, FILE_KIND = "workspace", "farm_planner_project"
MAX_BYTES = 1_500_000
EXTRA = {"loads_src": dict, "psh": dict, "bp_sales": list, "bp_costs": list, "bp_cur": str, "ms_loaded": list, "fm_uploaded": list, "fm_source": list,
         "fm_sig": list, "ai_chats": list, "ai_open": str, "pg_book": dict}
PATTERN = re.compile(r"ci_(y|p|rates)_.+|fa_p_.+")
NOT_KEPT = {"fm_ai_ok", "fm_country", "fm_q", "f_mode"}                          # the AI consent belongs to the person, not to a project
DROP = ("bp_ed_", "bp_base_", "bp_ver", "bp_q", "ci_ms", "gh_ms", "ms_", "fm_pin", "fm_near", "fm_land", "fm_used", "fm_shapes", "fm_file", "loads_now", "ed_", "ai_img", "pg_")
CHOICES = {"ci_crop": ci.BOOK, "bp_crop": ci.BOOK, "gh_crop": gh.CROPS, "gh_house": gh.HOUSES, "gh_cooling": gh.COOLING, "fm_crop": fc.CROPS,
           "fm_method": fc.METHODS, "gv_crop": fc.CROPS, "gv_method": fc.METHODS, "f_district": places.PLACES | {places.CUSTOM: None}}
_ENV: dict = {"defaults": {}, "store": None}
LINKED = "link:"                                                                 # in place of the owner when a project was opened with a link
TEST = "test"                                                                    # id of the project Test during a visit


# ---------------- what belongs to a project ----------------
def _mine(k: str) -> bool:
    return (k in _ENV["defaults"] or k in EXTRA or bool(PATTERN.fullmatch(k))) and k not in NOT_KEPT


def setup(defaults: dict, store) -> None:
    """Every run, before the first box: which values belong to a project; values of pages that are not open are kept."""
    s = st.session_state
    _ENV.update(defaults=defaults, store=store)
    if s.pop("pj_signed_out", None):
        _empty()
        for k in ("pj", "pj_local", "pj_msg", "pj_list", "pj_links"):
            s.pop(k, None)
    for k in [k for k in s if _mine(str(k))]:
        s[k] = s[k]


def snapshot() -> dict:
    """Everything the person typed, ready for JSON."""
    s = st.session_state
    out = {k: ({"$date": s[k].isoformat()} if isinstance(s[k], dt.date) else s[k]) for k in s if _mine(str(k)) and s[k] is not None}
    out["loads_src"] = s.get("loads_now") or s.get("loads_src")
    out["ms_loaded"] = [*(s.get("ms_loaded") or []), *(s.get("ms_shapes") or [])]
    out["fm_uploaded"] = [*(s.get("fm_uploaded") or []), *(s.get("fm_shapes") or [])]
    return json.loads(json.dumps({**out, "ui_country": s.get("ui_country", "Rwanda")}, default=float))


def _empty() -> None:
    s = st.session_state
    for k in [k for k in s if _mine(str(k)) or str(k).startswith(DROP)]:
        del s[k]
    s.loads_src, s.psh, s.ed_ver = None, None, s.get("ed_ver", 0) + 1
    del s["loads_src"]
    s.f_district = places.FIRST[s.get("ui_country", "Rwanda")]
    s.f_lat, s.f_lon = places.PLACES[s.f_district]
    s.f_site = f"Farm near {s.f_district}"
    farm_map.new_place()


def _clean(state: dict) -> dict:
    """Only known names with values of the right type: a changed or old file cannot break a page."""
    out, base = {}, _ENV["defaults"]
    for k, v in state.items():
        if not _mine(k):
            continue
        if isinstance(v, dict) and set(v) == {"$date"}:
            try:
                v = dt.date.fromisoformat(str(v["$date"]))
            except ValueError:
                continue
        want = base.get(k)
        number = isinstance(v, (int, float)) and not isinstance(v, bool)
        if k in EXTRA:
            ok = isinstance(v, EXTRA[k])
        elif k in base and isinstance(want, bool):
            ok = isinstance(v, bool)
        elif k in base and isinstance(want, (int, float)):
            ok = number
            v = float(v) if ok and isinstance(want, float) else v
        elif k in base and want is not None:
            ok = isinstance(v, type(want))
        else:
            ok = number or isinstance(v, (dict, dt.date))
        if ok and (k not in CHOICES or v in CHOICES[k]):
            out[k] = v
    out["ai_chats"] = [{"id": str(c["id"])[:40], "title": str(c["title"])[:80], "messages": [
        {"role": m["role"], "text": str(m["text"])[:20000]} for m in c["messages"] if m.get("role") in ("user", "assistant") and "text" in m]}
        for c in out.get("ai_chats", []) if isinstance(c, dict) and isinstance(c.get("messages"), list) and {"id", "title"} <= set(c)]
    return out


def put(state: dict) -> None:
    """Replace everything on the pages by this project's numbers."""
    s = st.session_state
    if state.get("ui_country") in places.COUNTRIES:
        s.ui_country = state["ui_country"]
    _empty()
    new = _clean(state)
    if isinstance(new.get("fm_sig"), list):                  # lists come back from JSON; the page compares tuples
        new["fm_sig"] = tuple(tuple(x) if isinstance(x, list) else x for x in new["fm_sig"])
    if "fm_source" in new:
        new["fm_source"] = tuple(new["fm_source"])
    for k, v in new.items():
        s[k] = v
    keep = {k: s.get(k) for k in ("fm_source", "fm_sig")}
    farm_map.new_place()
    s.update(keep)
    if "bp_sales" in new:
        s.bp_ver = 1


# ---------------- saving ----------------
def _person() -> str | None:
    """The signed-in, approved person."""
    u = st.session_state.get("user")
    return u if u and auth.role_of(_ENV["store"], u) else None


def _test_id(me: str) -> str:
    """The id of this person's own Test in the account."""
    return "test-" + hashlib.sha256(me.encode("utf-8")).hexdigest()[:24]


def is_test(pid: str) -> bool:
    return pid == TEST or str(pid).startswith("test-")


def _can_create() -> bool:
    """For the buttons only, asked once a minute. Saving asks again, see _store() and create()."""
    s = st.session_state
    who, got = s.get("user"), s.get("pj_right")
    if not got or got[0] != who or time.time() - got[1] > 60:
        try:
            yes = rights.may_create(_ENV["store"], who)
        except Exception as e:
            print("right to create:", repr(e))
            yes = False
        got = s.pj_right = (who, time.time(), yes)
    return got[2]


def _say(kind: str, text: str) -> None:
    st.session_state.pj_msg = (kind, text)


def _head(rec: dict) -> dict:
    return {**{k: rec.get(k) for k in ("id", "name", "owner", "shared_with", "updated_at")}, "note": (rec.get("data") or {}).get("note", "")}


def _store(rec: dict, expected: str | None) -> dict:
    """In the account when there is one, else in this visit. Raises when it could not be saved."""
    s = st.session_state
    s.pop("pj_list", None)
    local = s.setdefault("pj_local", {})
    if len(json.dumps(rec, default=float)) > MAX_BYTES:
        raise ValueError("too big")
    me = _person()
    rec = {**rec, "updated_at": farm_tables.stamp()}
    if cu.is_org(rec["owner"]):
        rec = cu.save_project(_ENV["store"], me, rec, expected)
    elif me and rec["owner"] == me and expected:             # saved before
        rec = _ENV["store"].save_record(rec, expected)
    elif not rec["owner"]:
        pid = rec["id"]
        if me and pid == TEST and _ENV["store"].get_project(_test_id(me)) is None:
            new = _test_id(me)                               # the Test of this visit becomes the Test of the account
        else:
            new = pid if me and pid != TEST and rights.may_create(_ENV["store"], me) else None
        if new:
            rec = _ENV["store"].save_record({**rec, "id": new, "owner": me}, None)
            local.pop(pid, None)
        else:
            local[pid] = rec
    else:
        raise PermissionError
    return rec


def save() -> bool:
    """Save the open project. False (with a message) when that was not possible."""
    s = st.session_state
    p = s.get("pj")
    if not p:
        return True
    rec = {"id": p["id"], "name": p["name"], "owner": p["owner"], "shared_with": p.get("shared_with") or [],
           "data": {"kind": KIND, "note": p.get("note", ""), "state": snapshot()}}
    try:
        if p.get("link"):
            if len(json.dumps(rec, default=float)) > MAX_BYTES:
                raise ValueError("too big")
            s.pj = _linked(links.save(_ENV["store"], p["id"], p["link"], rec["data"]["state"], p["updated_at"]), p["link"], True)
            _say("success", "Saved. Everybody with the link sees it.")
            return True
        s.pj = _head(_store(rec, p.get("updated_at") if p["owner"] else None))
        _say("success", "Saved." if s.pj["owner"] else "Saved for this visit only. Download the project file to keep it." if _person() else
             "Saved for this visit. Sign in, or download the project file, to keep it.")
        return True
    except FarmChanged:
        _say("error", "This project was changed somewhere else after you opened it. Make a copy to keep your version." if _can_create() else
             "This project was changed somewhere else after you opened it. Download the project file to keep your version.")
    except links.Closed:
        _say("error", CLOSED)
    except cu.Refused as e:
        _say("error", str(e))
    except (PermissionError, cu.NotAllowed):
        _say("error", "You cannot change this project here. Sign in as its owner, or make your own copy." if _can_create() else
             "You cannot change this project here. Only its owner can do that.")
    except ValueError:
        _say("error", "This project is too big to save. Delete old chats or shapes.")
    except Exception as e:
        print("save project:", repr(e))
        _say("error", "The project could not be saved right now. Try again, or download the project file.")
    return False


def _typed() -> bool:
    """Did the person change something while no project was open? (The place alone does not count.)"""
    s, base = st.session_state, _ENV["defaults"]
    book = s.get("pg_book") or {}
    return bool(s.get("ai_chats") or s.get("ms_shapes") or s.get("ms_loaded") or book.get("places") or book.get("work") or (book.get("about") or {}).get("name")) or any(
        s[k] != base[k] for k in base if _mine(k) and k in s and base[k] is not None and k not in ("f_district", "f_lat", "f_lon", "f_site"))


def _may(p: dict) -> bool:
    """May the person of this visit change this project?"""
    s = st.session_state
    if p.get("link"):
        return bool(p.get("change"))
    return not p["owner"] or p["owner"] == s.get("user") or cu.can_change(_ENV["store"], s.get("user"), p["owner"])


def _leave() -> bool:
    """Before another project opens: the open one is saved first, so nothing is lost."""
    s = st.session_state
    p = s.get("pj")
    if not p and _typed():                                   # work without a project: kept in the list for this visit
        rec = {"id": str(uuid.uuid4()), "name": i18n.tr("Work without a project"), "owner": None, "shared_with": [], "data": {"kind": KIND, "note": "", "state": snapshot()}}
        s.setdefault("pj_local", {})[rec["id"]] = {**rec, "updated_at": farm_tables.stamp()}
    if not p or not _may(p):                                 # only looked at a shared one
        return True
    return save()


def _refused() -> bool:
    """Asked freshly each time: may this person make a new project? If not, or if nobody can tell, a message is shown."""
    try:
        if rights.may_create(_ENV["store"], st.session_state.get("user")):
            return False
        _say("error", NOT_YOU)
    except Exception as e:
        print("right to create:", repr(e))
        _say("error", "The project could not be saved right now. Try again, or download the project file.")
    return True


def create(name: str, note: str, empty: bool) -> None:
    s = st.session_state
    if _refused():
        return
    if not name.strip():
        _say("error", "Give the project a name.")
        return
    if (s.get("pj") or empty) and not _leave():              # else the typed work goes into the new project
        return
    if empty:
        _empty()
    s.pj = {"id": str(uuid.uuid4()), "name": name.strip()[:60], "note": note.strip()[:200], "owner": None, "shared_with": [], "updated_at": None}
    if save():
        s.pj_name = s.pj_note = ""


def _own_test() -> dict | None:
    """The Test this person already has: of the account, or of this visit."""
    me = _person()
    return (_ENV["store"].get_project(_test_id(me)) if me else None) or st.session_state.get("pj_local", {}).get(TEST)


def use_test() -> None:
    """Open the own project Test; the first time it starts with what was already typed."""
    s = st.session_state
    p = s.get("pj")
    if p and is_test(p["id"]):
        return
    try:
        have = _own_test()
    except Exception as e:
        print("open test:", repr(e))
        _say("error", "Your saved projects cannot be read right now. Try again in a minute.")
        return
    if have:
        open_(have["id"])
        return
    if p:
        if not _leave():
            return
        _empty()
    s.pj = {"id": TEST, "name": "Test", "note": "", "owner": None, "shared_with": [], "updated_at": None}
    save()


CLOSED = "This link does not work any more. Ask the person who sent it for a new one."


def _linked(rec: dict, token: str, change: bool) -> dict:
    return {**_head(rec), "owner": LINKED, "shared_with": [], "link": token, "change": change}


def open_link(asked: str | None) -> bool:
    """A link ?project=<id>.<token> from the address, once in a visit. True when the project was opened."""
    s = st.session_state
    if not asked or s.get("pj_link") == asked:
        return False
    s.pj_link = asked
    pid, _, token = str(asked).partition(".")
    try:
        rec, change = links.open_(_ENV["store"], pid, token)
        own = bool(_person()) and _ENV["store"].get_project(pid)["owner"] == _person()
    except links.Closed:
        s.get("pj_links", {}).pop(pid, None)
        _say("error", CLOSED)
        return False
    except Exception as e:
        print("open link:", repr(e))
        s.pj_link = None                                     # the next click tries again
        _say("error", "This project cannot be read right now. Try again in a minute.")
        return False
    if own:                                                  # the maker of the link opens the project itself
        s.get("pj_links", {}).pop(pid, None)
        open_(pid)
        return True
    if not _leave():
        return False
    put(rec["data"].get("state") or {})
    s.pj = _linked(rec, token, change)
    s.setdefault("pj_links", {})[pid] = {"id": pid, "name": rec["name"], "token": token}
    _say("success", "Opened. Every page now shows the numbers of this project.")
    return True


def open_(pid: str) -> None:
    s = st.session_state
    if pid in s.get("pj_links", {}):
        s.pj_link = None
        open_link(f"{pid}.{s.pj_links[pid]['token']}")
        return
    if not _leave():
        return
    try:
        rec = s.get("pj_local", {}).get(pid)
        if rec is None:
            me = _person()
            rec = _ENV["store"].get_project(pid) if me else None
            if rec and cu.is_org(rec.get("owner")):
                rec = cu.open_project(_ENV["store"], me, pid)
            elif not rec or not prj.visible([rec], me, ""):  # the rights may have changed since the list was made
                rec = None
    except Exception as e:
        print("open project:", repr(e))
        rec = None
    data = (rec or {}).get("data") or {}
    if rec is None or data.get("kind") not in (KIND, None):
        _say("error", "This project cannot be opened. It may have been deleted, or is no longer shared with you.")
        return
    put(data["state"] if data.get("kind") == KIND else
        {**{k: v for k, v in data.items() if k.startswith("f_")}, "loads_src": data.get("loads"), "psh": data.get("monthly_psh")})      # older electricity projects
    s.pj = _head(rec)
    _say("success", "Opened. Every page now shows the numbers of this project.")


def close() -> None:
    if _leave():
        st.session_state.pj = None
        _empty()


def copy() -> None:
    s = st.session_state
    if _refused():
        return
    s.pj = {"id": str(uuid.uuid4()), "name": f"{s.pj['name'][:52]} (copy)", "note": s.pj["note"], "owner": None, "shared_with": [], "updated_at": None}
    save()


def delete() -> None:
    s = st.session_state
    p = s.pj
    try:
        if cu.is_org(p["owner"]):
            cu.delete_project(_ENV["store"], _person(), p["id"])
        elif p["owner"]:
            if _person() != p["owner"]:
                raise PermissionError
            _ENV["store"].delete_project(p["id"])
            if links.get(_ENV["store"], p["id"]):
                links.off(_ENV["store"], _person(), p["id"])
        s.get("pj_local", {}).pop(p["id"], None)
        s.pop("pj_list", None)
    except Exception as e:
        print("delete project:", repr(e))
        _say("error", "Only a manager of the organisation can delete its projects." if isinstance(e, cu.NotAllowed) else "The project could not be deleted.")
        return
    s.pj = None
    _empty()
    _say("success", "Deleted.")


def _rename() -> None:
    s = st.session_state
    if is_test(s.pj["id"]) or s.pj.get("link"):              # Test keeps its name and belongs to one person
        return
    emails = sorted({auth.normalise(e) for e in s.get("pj_share", "").split(",") if auth.valid_email(auth.normalise(e))})
    s.pj = {**s.pj, "name": s.pj_new.strip()[:60] or s.pj["name"], "note": s.pj_new_note.strip()[:200], **({"shared_with": emails} if s.pj["owner"] and not cu.is_org(s.pj["owner"]) else {})}
    save()


def file_text() -> str:
    p = st.session_state.pj
    return json.dumps({"kind": FILE_KIND, "name": p["name"], "note": p["note"], "state": snapshot()}, ensure_ascii=False)


def _open_file() -> None:
    s = st.session_state
    up = s.get("pj_file")
    if up is None:
        return
    try:
        if up.size > MAX_BYTES:
            raise ValueError
        d = json.loads(up.getvalue().decode("utf-8"))
        if d["kind"] != FILE_KIND or not isinstance(d["state"], dict):
            raise ValueError
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        _say("error", "This is not a project file from this app.")
        return
    try:
        test = None if rights.may_create(_ENV["store"], s.get("user")) else (_own_test() or {"id": TEST, "name": "Test", "owner": None})
    except Exception as e:
        print("open file:", repr(e))
        _say("error", "Your saved projects cannot be read right now. Try again in a minute.")
        return
    if not _leave():
        return
    if test:                                                 # the file goes into the project Test
        test = _own_test() or test                           # _leave() may just have saved it
        put(d["state"])
        s.pj = _head(test)
        save()
    else:
        put(d["state"])
        s.pj = {"id": str(uuid.uuid4()), "name": str(d.get("name") or "Project")[:60], "note": str(d.get("note") or "")[:200], "owner": None,
                "shared_with": [], "updated_at": None}
        save()


# ---------------- screen ----------------
def message() -> None:
    got = st.session_state.pop("pj_msg", None)
    if got:
        getattr(st, got[0])(got[1])


def sidebar() -> None:
    """The open project, on every page."""
    p = st.session_state.get("pj")
    if p:
        st.caption(f"📁 **{p['name']}**")
        st.button("💾 Save the project", key="pj_save_side", on_click=save, use_container_width=True, disabled=bool(p.get("link")) and not p["change"])


NOT_YOU = "Only the owner of this app creates new projects, or a person the owner allows. Everybody can use the project Test."


def _names() -> dict[str, str]:
    """{id: name} of the projects of this person. Asked from the account once a minute, not at every click."""
    s = st.session_state
    who, got = s.get("user"), s.get("pj_list")
    if not got or got[0] != who or time.time() - got[1] > 60:
        got = s.pj_list = (who, time.time(), [_head(r) for r in _list(_person(), quiet=True) if r["where"] in ("account", "org")] if who else [])
    recs = [*([s.pj] if s.get("pj") else []), *s.get("pj_local", {}).values(), *got[2], *s.get("pj_links", {}).values()]
    out: dict[str, str] = {}
    if not any(is_test(r["id"]) for r in recs):              # everybody can choose Test, also before it exists
        recs.append({"id": TEST, "name": "Test"})
    for r in recs:
        if r["id"] not in out:
            out[r["id"]] = r["name"] if r["name"] not in out.values() else f"{r['name']} · {str(r.get('updated_at') or '')[:16].replace('T', ' ')}"
    return out


def _picked() -> None:
    pid = st.session_state.pj_pick
    if pid == TEST and TEST not in st.session_state.get("pj_local", {}):
        use_test()
    elif pid:
        open_(pid)
    else:
        close()


def bar() -> None:
    """Choose a project or make a new one, at the top of every page."""
    s = st.session_state
    names = {"": i18n.tr("No project"), **_names()}
    s.pj_pick = s.pj["id"] if s.get("pj") else ""
    a, b = st.columns([3, 2], vertical_alignment="bottom")
    a.selectbox("📁 Choose a project", list(names), format_func=lambda k: names.get(k, "–"), key="pj_pick", on_change=_picked)
    if not _can_create():
        b.button("🧪 Use the project Test", key="pj_test_btn", on_click=use_test, disabled=bool(s.get("pj")) and is_test(s.pj["id"]), help=NOT_YOU, use_container_width=True)
    elif b.button("➕ New project", key="pj_new_btn", use_container_width=True):
        st.dialog(i18n.tr("➕ New project"))(_new)()


def strip() -> None:
    """The dashboard: which project is active, choose another and activate it, or create one."""
    s = st.session_state
    names = {"": i18n.tr("No project"), **_names()}
    now = s.pj["id"] if s.get("pj") else ""
    if s.get("pj_strip") != now or s.get("pj_pick") not in names:          # after a change; otherwise the choice waits for the button
        s.pj_pick, s.pj_strip = now, now
    a, b, c, d = st.columns([1.7, 2.2, 1.2, 1.2], vertical_alignment="center")
    a.markdown(f"🟢 {i18n.tr('Active project')}: **{names[now].replace('*', '')}**" if now else f"⚪ {i18n.tr('No project is active')}")
    pick = b.selectbox("📁 Choose a project", list(names), format_func=lambda k: names.get(k, "–"), key="pj_pick", label_visibility="collapsed")
    c.button("Activate project" if pick or not now else "Close project", icon=":material/check_circle:", key="pj_activate", on_click=_picked, disabled=pick == now, use_container_width=True)
    if not _can_create():
        d.button("Use Test", icon=":material/science:", key="pj_test_btn", type="primary", on_click=use_test, disabled=bool(now) and is_test(now), help=NOT_YOU, use_container_width=True)
    elif d.button("Create project", icon=":material/add:", key="pj_new_btn", type="primary", use_container_width=True):
        st.dialog(i18n.tr("➕ New project"))(_new)()


def _quick() -> None:
    s = st.session_state
    s.pj_todo = (s.pj_quick_name, "", bool(s.get("pj")))


def _new() -> None:
    """The small window behind "New project"; it closes by itself when the project is made."""
    s = st.session_state
    with st.form("pj_quick", border=False):
        st.text_input("Name", key="pj_quick_name", max_chars=60, placeholder="e.g. Potatoes in Musanze, season A")
        st.caption("The open project is saved first. The new one starts with empty pages." if s.get("pj") else
                   "What you already typed goes into the new project.")
        if st.form_submit_button("Create project", type="primary", on_click=_quick):
            st.rerun()


def _list(me: str | None, quiet: bool = False) -> list[dict]:
    out = [{**r, "where": "visit"} for r in st.session_state.get("pj_local", {}).values()]
    out += [{"id": r["id"], "name": r["name"], "where": "link"} for r in st.session_state.get("pj_links", {}).values()]
    if me:
        try:
            out += [{**r, "where": w} for w, kind in (("account", KIND), ("electricity", None)) for r in _ENV["store"].list_kind(me, kind)]
            for o in cu.mine(_ENV["store"], me):
                out += [{**r, "where": "org", "org": o["name"]} for r in cu.projects(_ENV["store"], me, o["id"])]
        except Exception as e:
            print("list projects:", repr(e))
            if not quiet:
                st.warning("Your saved projects cannot be read right now. Try again in a minute.")
    return sorted(out, key=lambda r: r.get("updated_at") or "", reverse=True)


LOOK, CHANGE = "Only look", "Look and change"


def _set_link(me: str, p: dict, on: bool) -> None:
    s = st.session_state
    try:
        if on:
            links.make(_ENV["store"], me, p["id"], s.get(f"pj_lk_{p['id']}") == CHANGE)
        else:
            links.off(_ENV["store"], me, p["id"])
        security.event(_ENV["store"], me, "link" if on else "unlink", p["name"])
        _say("success", "The link works now." if on else "The link is switched off. Nobody can open the project with it any more.")
    except Exception as e:
        print("link:", repr(e))
        _say("error", "The link could not be changed right now. Try again in a minute.")


def _link_box(me: str, p: dict) -> None:
    """Only for the owner of the app: anyone with the link opens this project, without an account."""
    with st.expander("🔗 Open to anyone with a link"):
        try:
            link = links.get(_ENV["store"], p["id"])
        except Exception as e:
            print("read link:", repr(e))
            st.error("Your saved projects cannot be read right now. Try again in a minute.")
            return
        st.caption("People need no account. They see everything in this project, except your AI chats: do not write names or phone numbers of people in it.")
        key = f"pj_lk_{p['id']}"
        if key not in st.session_state:
            st.session_state[key] = CHANGE if link and link["change"] else LOOK
        st.radio("What may people with the link do?", [LOOK, CHANGE], key=key, horizontal=True, on_change=_set_link if link else None, args=(me, p, True) if link else None)
        if link:
            st.markdown("**Send this link:**")
            st.code(links.url(link), language=None, wrap_lines=True)
            st.button("Switch the link off", key="pj_lk_off", on_click=_set_link, args=(me, p, False))
        else:
            st.button("🔗 Make the link", key="pj_lk_on", type="primary", on_click=_set_link, args=(me, p, True))


def render() -> None:
    s = st.session_state
    me, p, makes = _person(), s.get("pj"), _can_create()
    st.title("📁 My projects")
    st.caption("Make one project for each farm, client or idea. Every project keeps its own place, budgets, plans, drawings and AI chats, apart from the others." if makes else
               "Every project keeps its own place, budgets, plans, drawings and AI chats, apart from the others.")
    if not me:
        st.info("Without an account your project Test stays only during this visit: download the project file to keep it. "
                "Sign in on the left to keep it online.")
    elif auth.role_of(_ENV["store"], me) == "owner":
        st.info("You are the owner: only you can create projects. To let another person create projects, open “People and roles” above and tick “May create projects”.")
    if p:
        with st.container(border=True):
            st.subheader(f"📂 {p['name']}")
            st.caption(" · ".join(x for x in (p["note"], "Open now", f"saved {str(p['updated_at'] or '')[:16].replace('T', ' ')} UTC") if x))
            org = cu.is_org(p["owner"])
            theirs = not _may(p)
            a, b, c, d = st.columns(4)
            a.button("💾 Save", key="pj_save", on_click=save, use_container_width=True, type="primary", disabled=theirs)
            b.button("📄 Make a copy", key="pj_copy", on_click=copy, use_container_width=True, disabled=not makes)
            c.download_button("⬇️ Project file", file_text(), "project.json", "application/json", use_container_width=True)
            d.button("✖️ Close", key="pj_close", on_click=close, use_container_width=True, help="Saves the project and starts with empty pages.")
            if p.get("link"):
                st.caption("🔗 Opened with a link. You can change it; everybody with the link sees what you save." if p["change"] else
                           "🔗 Opened with a link. You can look at everything and try other numbers, but they are not saved in this project.")
            elif theirs:
                if makes:
                    st.caption("This project belongs to an organisation. You can look at it; make a copy to change it." if org else f"Shared by {p['owner']}. You can look at it; make a copy to change it.")
                else:
                    st.caption("This project belongs to an organisation. You can look at it, but not change it." if org else f"Shared by {p['owner']}. You can look at it, but not change it.")
            elif is_test(p["id"]):
                st.caption("Everybody has an own project Test. Try everything here; other people do not see it.")
                sure = st.checkbox("Yes, empty the project Test", key=f"pj_sure_{p['id']}")
                st.button("🧹 Start Test again", key="pj_delete", on_click=delete, disabled=not sure)
            else:
                with st.expander("✏️ Rename, share or delete"):
                    with st.form("pj_edit", border=False):
                        st.text_input("Name", value=p["name"], key="pj_new", max_chars=60)
                        st.text_input("What is it about? (optional)", value=p["note"], key="pj_new_note", max_chars=200)
                        if p["owner"] and not org:
                            st.text_input("Share with (emails, comma separated)", value=", ".join(p.get("shared_with") or []), key="pj_share")
                        st.form_submit_button("Save changes", on_click=_rename)
                    sure = st.checkbox("Yes, delete this project for ever", key=f"pj_sure_{p['id']}")
                    st.button("🗑️ Delete project", key="pj_delete", on_click=delete, disabled=not sure)
                    if me and p["owner"] == me:
                        import customers_tab                 # here, because that page uses this file
                        customers_tab.give_box(_ENV["store"], me, p)
                if me and p["owner"] == me and auth.role_of(_ENV["store"], me) == "owner":
                    _link_box(me, p)
    mine = [r for r in _list(me) if not p or r["id"] != p["id"]]
    if makes:
        with st.expander("➕ New project", expanded=not p and not mine):
            with st.form("pj_make", border=False):
                st.text_input("Name", key="pj_name", max_chars=60, placeholder="e.g. Potatoes in Musanze, season A")
                st.text_input("What is it about? (optional)", key="pj_note", max_chars=200)
                how = st.radio("Start with", ["Empty pages", "What I already typed in the app"], key="pj_how", horizontal=True, index=0 if p else 1)
                go = st.form_submit_button("Create project", type="primary")
            if go:                                           # not a callback: the choices of the form are read first
                s.pj_todo = (s.pj_name, s.pj_note, how == "Empty pages")
                st.rerun()
    else:
        with st.container(border=True):
            st.markdown("**🧪 Test**")
            st.caption(NOT_YOU)
            st.button("🧪 Use the project Test", key="pj_test_page", on_click=use_test, disabled=bool(p) and is_test(p["id"]))
    if mine:
        st.subheader("My other projects" if p else "Open a project")
        cols = st.columns(3)
        for i, r in enumerate(mine):
            with cols[i % 3].container(border=True):
                st.markdown(f"**{r['name']}**")
                st.caption(" · ".join(x for x in (
                    {"visit": "only this visit", "link": "🔗 Opened with a link", "electricity": "⚡ Electricity for a village", "org": f"🏢 {r.get('org', '')}"}.get(r["where"], ""),
                    f"shared by {r['owner']}" if r.get("owner") and r["owner"] != me and r["where"] != "org" else "", str(r.get("updated_at") or "")[:10]) if x) or "–")
                st.button("Open", key=f"pj_open_{r['id']}", on_click=open_, args=(r["id"],), use_container_width=True)
    with st.expander("📂 Open a project file"):
        st.file_uploader("Project file (.json)", type=["json"], key="pj_file", on_change=_open_file)
        if not makes:
            st.caption("The file opens in your project Test and replaces what is in it.")
    st.caption("When you open another project, the one you had open is saved first. Farm books (🧑‍🌾 Farm management) and cooperatives are saved on their own pages.")


def todo() -> None:
    """A project asked for with the form is made at the start of the next run, before any box is drawn."""
    got = st.session_state.pop("pj_todo", None)
    if got:
        create(*got)
