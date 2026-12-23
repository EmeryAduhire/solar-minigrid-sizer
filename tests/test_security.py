"""Two-step sign-in, new password, end of visits, events, backup. The rules are tried on the local files and on the imitation of Supabase."""
import base64
import datetime as dt
import io
import json
import time
import zipfile

import pytest

import auth
import backup
import customers as cu
import security as sec
import store as st_mod
from test_app_roles import _btn, _has, _ok, db  # noqa: F401
from test_customers import _doc, _project, store  # noqa: F401
from test_workspace import _open

PW, NEW = "password1", "green hills 2027"


@pytest.fixture
def people(store):  # noqa: F811
    salt, h = auth.hash_password(PW)
    for em, u in store.list_users().items():
        store.save_user(em, {**u, "salt": salt, "hash": h})
    return store


def _on(s, email, now=1_000_000_000.0):
    key = sec.new_secret()
    return key, sec.turn_on(s, email, key, sec.numbers(key, int(now // 30)), now)


# ---------------- the numbers ----------------
@pytest.mark.parametrize("t, want", [(59, "287082"), (1111111109, "081804"), (1111111111, "050471"), (1234567890, "005924"), (2000000000, "279037"), (20000000000, "353130")])
def test_numbers_are_those_of_the_standard(t, want):
    """The examples printed in RFC 6238, appendix B (last 6 of the 8 digits)."""
    assert sec.numbers(base64.b32encode(b"12345678901234567890").decode(), t // 30) == want


def test_code_works_once_and_only_near_its_time(people):
    now = 1_000_000_000.0
    key, _ = _on(people, "a@a.rw", now)
    code = lambda t: sec.numbers(key, int(t // 30))  # noqa: E731
    assert not sec.check(people, "a@a.rw", code(now), now)                    # used to switch it on
    assert sec.check(people, "a@a.rw", code(now + 60), now + 60)
    assert not sec.check(people, "a@a.rw", code(now + 60), now + 61)          # not a second time
    assert sec.check(people, "a@a.rw", code(now + 120), now + 145)            # the clock of the phone is a little late
    assert not sec.check(people, "a@a.rw", code(now + 300), now + 600)
    assert not sec.check(people, "a@a.rw", "", now + 600)


def test_wrong_code_does_not_switch_it_on(people):
    with pytest.raises(sec.Refused):
        sec.turn_on(people, "a@a.rw", sec.new_secret(), "000000 ", 5.0)
    assert not sec.two_step(people, "a@a.rw") and not sec.check(people, "a@a.rw", "123456")


def test_spare_codes_work_once_and_are_not_kept(people):
    _, spare = _on(people, "a@a.rw")
    assert len(set(spare)) == 8 and not [c for c in spare if c in json.dumps(people.every_project())]
    assert sec.check(people, "a@a.rw", spare[0].lower()) and not sec.check(people, "a@a.rw", spare[0]) and sec.spare_left(people, "a@a.rw") == 7


def test_waiting_after_five_wrong_codes(people):
    _, spare = _on(people, "a@a.rw")
    for _ in range(5):
        assert not sec.check(people, "a@a.rw", "000000")
    with pytest.raises(sec.Refused):
        sec.check(people, "a@a.rw", spare[0])


# ---------------- who may do what ----------------
@pytest.mark.parametrize("actor, target, ok", [("own@x.rw", "a@a.rw", True), ("own@x.rw", "adm@x.rw", True), ("adm@x.rw", "a@a.rw", True), ("adm@x.rw", "own@x.rw", False), ("a@a.rw", "b@b.rw", False), ("a@a.rw", "own@x.rw", False),
                                               ("wait@x.rw", "a@a.rw", False), ("nobody@x.rw", "a@a.rw", False), ("own@x.rw", "nobody@x.rw", False), ("own@x.rw", "own@x.rw", False)])
def test_who_may_help_whom(people, actor, target, ok):
    if ok:
        assert sec.make_reset(people, actor, target)
    else:
        with pytest.raises(sec.Refused):
            sec.make_reset(people, actor, target)
    if actor != target and target != "nobody@x.rw":
        _on(people, target)
        if ok:
            sec.turn_off(people, actor, target)
        else:
            with pytest.raises(sec.Refused):
                sec.turn_off(people, actor, target)
        assert sec.two_step(people, target) != ok


def test_code_for_a_new_password(people):
    code = sec.make_reset(people, "own@x.rw", "a@a.rw")
    _on(people, "a@a.rw")
    before = sec.seal(people, "a@a.rw")
    assert code not in json.dumps(people.every_project())
    for email, c in (("b@b.rw", code), ("a@a.rw", "AAAA-BBBB-CCCC"), ("nobody@x.rw", code), ("a@a.rw", "")):
        with pytest.raises(sec.Refused, match="not valid"):
            sec.use_reset(people, email, c, NEW)
    sec.use_reset(people, " A@a.rw", code.lower(), NEW)
    u = people.get_user("a@a.rw")
    assert auth.check_password(NEW, u["salt"], u["hash"]) and u["role"] == "farmer" and u["approved"]
    assert sec.two_step(people, "a@a.rw") and sec.seal(people, "a@a.rw") != before
    with pytest.raises(sec.Refused):
        sec.use_reset(people, "a@a.rw", code, NEW + "x")


def test_code_for_a_new_password_ends_after_a_day(people):
    code = sec.make_reset(people, "own@x.rw", "a@a.rw")
    rec = people.get_project(sec._id("a@a.rw"))
    rec["data"]["sec"]["reset"]["until"] = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)).isoformat()
    people.save_project(rec)
    with pytest.raises(sec.Refused):
        sec.use_reset(people, "a@a.rw", code, NEW)


def test_change_password(people):
    for old, new in (("wrong", NEW), (PW, "short"), (PW, "1234567890"), (PW, "aaaaaaaaaaaa"), (PW, "Password12")):
        with pytest.raises(sec.Refused):
            sec.change_password(people, "agr@x.rw", old, new)
    sec.change_password(people, "agr@x.rw", PW, NEW)
    assert auth.sign_in_or_up(people, "agr@x.rw", NEW, "own@x.rw")[0] == "ok"


def test_password_rules():
    sec.good_password("a@b.rw", "maize and beans")           # one letter before the @ is no reason to refuse
    for bad in ("emeryaduhire", "emery2027!!", "password12", "azerty123456"):
        with pytest.raises(sec.Refused):
            sec.good_password("emery@x.rw", bad)


def test_deleted_account_leaves_nothing_for_the_next(people):
    _on(people, "a@a.rw")
    sec.forget(people, "a@a.rw")
    assert not sec.two_step(people, "a@a.rw")


# ---------------- events ----------------
def test_events_hold_no_secret_and_are_not_for_everybody(people):
    key, spare = _on(people, "a@a.rw")
    code = sec.make_reset(people, "own@x.rw", "a@a.rw")
    sec.use_reset(people, "a@a.rw", code, NEW)
    rows = sec.events(people, "own@x.rw")
    assert [r["action"] for r in rows] == ["used", "reset", "two_on"] and set(r["action"] for r in rows) <= set(sec.ACTIONS)
    assert not [x for x in (key, code, NEW, *spare) if x in json.dumps(rows)]
    for who in ("a@a.rw", "ins@x.rw", "wait@x.rw", "", None):
        with pytest.raises(sec.Refused):
            sec.events(people, who)


def test_events_of_an_organisation_stay_inside(people):
    a = cu.create(people, "a@a.rw", "Hope NGO", "NGO", "Rwanda")["id"]
    b = cu.create(people, "b@b.rw", "Green Ltd", "Company", "Kenya")["id"]
    code = cu.invite(people, "a@a.rw", a, "a2@a.rw", "staff")
    cu.join(people, "a2@a.rw", code)
    pid = _project(people, "a@a.rw", a, "Secret well")["id"]
    cu.delete_project(people, "a@a.rw", pid)
    q = cu.make_doc(people, "own@x.rw", a, _doc())
    cu.set_state(people, "own@x.rw", q["id"], "Sent")
    text = json.dumps(sec.org_events(people, a))
    assert "Secret well" in text and "Joined: a2@a.rw" in text and "Q-" in text and code.split("/")[1] not in text
    assert "Secret well" not in json.dumps(sec.org_events(people, b)) + json.dumps(sec.events(people, "own@x.rw"))


def test_a_broken_list_of_events_stops_nobody(people, monkeypatch):
    monkeypatch.setattr(type(people), "save_record", lambda *a, **k: 1 / 0)
    sec.event(people, "a@a.rw", "in")


def test_reading_of_the_week():
    at = lambda days: (dt.datetime(2027, 1, 20, tzinfo=dt.timezone.utc) - dt.timedelta(days)).isoformat()  # noqa: E731
    row = lambda a, d: {"at": at(d), "who": "", "action": a, "about": "a@a.rw"}  # noqa: E731
    now = at(0)
    assert [x[0] for x in sec.reading([row("backup", 1)], now)] == ["good"]
    assert "No backup" in sec.reading([row("backup", 9), row("locked", 9)], now)[0][1]
    assert [x[0] for x in sec.reading([row("backup", 1), *[row("locked", 1)] * 3], now)] == ["bad"]
    assert [x[0] for x in sec.reading([row("backup", 1), row("bad2", 2), row("delete", 2)], now)] == ["look", "look"]


# ---------------- storage and backup ----------------
def test_more_than_a_thousand_records(people):
    for i in range(1100):
        people.save_record({"id": f"n{i:04d}", "name": "x", "owner": "o", "shared_with": [], "data": {"kind": "k"}, "updated_at": f"2026-01-01T00:00:{i:06d}"}) if not isinstance(people, st_mod.JsonStore) else None
    if isinstance(people, st_mod.JsonStore):
        people._write(people.projects_file, {f"n{i:04d}": {"id": f"n{i:04d}", "name": "x", "owner": "o", "shared_with": [], "data": {"kind": "k"}, "updated_at": f"2026-01-01T00:00:{i:06d}"} for i in range(1100)})
    assert len({p["id"] for p in people.every_project()}) == len({p["id"] for p in people.list_projects()}) == len(people.list_all("k")) == 1100
    assert [p["id"] for p in people.newest("k", 2)] == ["n1099", "n1098"] and people.newest("k", 5, "other") == []


def test_backup_comes_back_the_same(people, tmp_path, monkeypatch):
    monkeypatch.setattr(type(people), "get_profiles", lambda s, emails: {} if not isinstance(s, st_mod.JsonStore) else st_mod.JsonStore._read(s, s.folder / "profiles.json"))
    a = cu.create(people, "a@a.rw", "Hôpe NGO é", "NGO", "Rwanda")["id"]
    _project(people, "a@a.rw", a)
    _on(people, "a@a.rw")
    raw = backup.make(people)
    new = st_mod.JsonStore(tmp_path / "new")
    count = backup.restore(raw, new)
    assert count["users"] == len(people.list_users()) and count["projects"] == len(people.every_project())
    assert cu.projects(new, "a@a.rw", a)[0]["name"] == "Water plan" and sec.two_step(new, "a@a.rw")
    assert auth.sign_in_or_up(new, "a@a.rw", PW, "own@x.rw")[0] == "ok"
    with pytest.raises(backup.Bad, match="not empty"):
        backup.restore(raw, new)


def test_damaged_backup_is_refused(tmp_path):
    s = st_mod.JsonStore(tmp_path)
    s.save_user("a@a.rw", {"salt": "00", "hash": "x", "role": "farmer", "approved": True})
    raw = backup.make(s)
    z = zipfile.ZipFile(io.BytesIO(raw))
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as w:
        for n in z.namelist():
            w.writestr(n, z.read(n).replace(b'"farmer"', b'"owner"'))
    for bad in (b.getvalue(), raw[:-40], b"", b"hello"):
        with pytest.raises(backup.Bad):
            backup.load(bad)


def test_a_damaged_local_file_is_kept(tmp_path):
    s = st_mod.JsonStore(tmp_path)
    s.projects_file.write_bytes(b"\0" * 50)                  # what a power cut left on 23 December
    s.save_project({"name": "New", "owner": "a", "shared_with": [], "data": {}})
    assert len(s.list_projects()) == 1 and [p.read_bytes() for p in tmp_path.glob("*.damaged-*")] == [b"\0" * 50]


def test_people_who_save_at_the_same_time(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    s = st_mod.JsonStore(tmp_path)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda i: s.save_project({"id": str(i), "name": "x", "owner": "a", "shared_with": [], "data": {}}), range(60)))
    assert len(s.list_projects()) == 60


# ---------------- the page ----------------
def _sign_in(at, email, password):
    at.text_input[[t.label for t in at.text_input].index("Email")].set_value(email)
    at.text_input[[t.label for t in at.text_input].index("Password")].set_value(password)
    return _ok(_btn(at, "Sign in / create").click().run())


def test_two_steps_on_the_page(db):  # noqa: F811
    at = _open("far@x.rw", "safety")
    _ok(at.button(key="sf_show").click().run())
    key = at.session_state["sf_secret"]
    at.text_input(key="sf_code").set_value(sec.numbers(key, int(time.time() // 30)))
    _ok(_btn(at, "Switch on").click().run())
    spare = at.code[0].value.split("\n")
    assert len(spare) == 8 and sec.two_step(db, "far@x.rw") and not _ok(at.run()).code

    at = _sign_in(_open(None, "safety"), "far@x.rw", PW)
    assert at.session_state["user"] is None and not _has(at, "Change my password")      # the password alone opens nothing
    at.text_input(key="two_code").set_value("000000")
    _ok(_btn(at, "Continue").click().run())
    assert at.session_state["user"] is None
    at.text_input(key="two_code").set_value(spare[0])
    _ok(_btn(at, "Continue").click().run())
    assert at.session_state["user"] == "far@x.rw" and _has(at, "Change my password")


def test_blocked_account_cannot_skip_the_second_step(db):  # noqa: F811
    _on(db, "far@x.rw")
    db.save_user("far@x.rw", {**db.get_user("far@x.rw"), "approved": False})
    at = _sign_in(_open(None, "safety"), "far@x.rw", PW)
    db.save_user("far@x.rw", {**db.get_user("far@x.rw"), "approved": True})
    assert _ok(at.run()).session_state["user"] is None


def test_new_password_ends_the_other_visits(db):  # noqa: F811
    old, at = _open("far@x.rw", "safety"), _open("far@x.rw", "safety")
    for k, v in (("sf_old", PW), ("sf_new", NEW), ("sf_again", NEW)):
        at.text_input(key=k).set_value(v)
    _ok(next(b for b in at.button if b.label == "Change my password").click().run())
    at.session_state["seal_at"] = old.session_state["seal_at"] = 0
    assert _ok(at.run()).session_state["user"] == "far@x.rw" and _ok(old.run()).session_state["user"] is None


def test_weak_password_for_a_new_account(db):  # noqa: F811
    at = _sign_in(_open(None, "safety"), "new@x.rw", "password1")
    assert db.get_user("new@x.rw") is None and any("10 letters" in e.value for e in at.error)
    _sign_in(at, "new@x.rw", NEW)
    assert db.get_user("new@x.rw")["approved"] is False


def test_help_and_forgotten_password_on_the_page(db):  # noqa: F811
    at = _open("own@x.rw", "safety")
    at.selectbox(key="sf_who").set_value("far@x.rw").run()
    _ok(at.button(key="sf_make").click().run())
    code = at.code[0].value
    out = _open(None, "safety")
    for k, v in (("sf_r_mail", "far@x.rw"), ("sf_r_code", code), ("sf_r_new", NEW)):
        out.text_input(key=k).set_value(v)
    _ok(_btn(out, "Set the new password").click().run())
    assert any("You can sign in now" in x.value for x in out.success)
    assert _sign_in(out, "far@x.rw", NEW).session_state["user"] == "far@x.rw"


@pytest.mark.parametrize("who, tabs", [("far@x.rw", 1), ("ins@x.rw", 1), ("adm@x.rw", 3), ("own@x.rw", 5)])
def test_who_sees_which_part(db, who, tabs):  # noqa: F811
    at = _open(who, "safety")
    names = ["My account", "Help a person", "Events", "Backup", "Before the launch"]
    assert [n for n in names if any(n in t.label for t in at.tabs)] == names[:tabs]


def test_backup_and_launch_list_on_the_page(db):  # noqa: F811
    at = _open("own@x.rw", "safety")
    at.text_input(key="sf_b_pw").set_value("wrong")
    _ok(_btn(at, "Make a backup").click().run())
    assert "sf_zip" not in at.session_state
    at.text_input(key="sf_b_pw").set_value(PW)
    _ok(_btn(at, "Make a backup").click().run())
    assert backup.load(at.session_state["sf_zip"])[0]["count"]["users"] == 6 and [r["action"] for r in sec.events(db, "own@x.rw")] == ["backup"]
    at.checkbox(key="sf_l_key").check()
    _ok(next(b for b in at.button if b.label == "Save").click().run())
    import safety_tab
    assert list(safety_tab.launch_state(db)) == ["key"]


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_page_without_an_account(db, lang):  # noqa: F811
    from test_app_roles import APP, AppTest
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["for"], at.query_params["lang"] = "safety", lang
    _ok(at.run())
    assert not at.tabs


def test_memory_is_set_aside_only_a_few_times(monkeypatch):
    import gc
    import itertools

    import speed
    monkeypatch.setattr(speed, "_views", itertools.count(1))
    before = gc.get_freeze_count()
    assert [n for n in range(1, 501) if speed.settle()] == list(speed.AT) and gc.get_freeze_count() > before
    gc.unfreeze()


def test_both_kinds_of_supabase_key():
    """The new secret key goes only in apikey; the old one also in Authorization."""
    from store import SupabaseStore
    new = SupabaseStore("https://x.supabase.co", " sb_secret_test\n").h
    assert new["apikey"] == "sb_secret_test" and "Authorization" not in new
    old = SupabaseStore("https://x.supabase.co", "old").h
    assert old["apikey"] == "old" and old["Authorization"] == "Bearer old"
