"""The real app, clicked through as different people (Streamlit's own test runner, local store, no internet)."""
import pathlib

import pytest
from streamlit.testing.v1 import AppTest

import auth
import farm_mgmt as fm
import farm_tables as ft
import hazards
import store as st_mod

APP = str(pathlib.Path(__file__).resolve().parents[1] / "app.py")


@pytest.fixture
def db(tmp_path, monkeypatch):
    s = st_mod.JsonStore(tmp_path)
    monkeypatch.setattr(st_mod, "get_store", lambda secrets: s)
    monkeypatch.setattr(hazards, "forecast", lambda lat, lon: [])
    salt, h = auth.hash_password("password1")
    for em, role in [("own@x.rw", "owner"), ("adm@x.rw", "admin"), ("far@x.rw", "user"), ("agr@x.rw", "agronomist"),
                     ("coo@x.rw", "cooperative_manager"), ("ins@x.rw", "institution")]:
        s.save_user(em, {"salt": salt, "hash": h, "role": role, "approved": True, "created_at": "2026"})
    return s


def _open(user=None, book=None):
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["for"], at.query_params["place"] = "manage", "Musanze"
    at.session_state["user"] = user
    if book:
        at.session_state["mg_book"] = book
    return _ok(at.run())


def _ok(at):
    assert not at.exception, at.exception
    assert not [e.value for e in at.error if "went wrong" in e.value]
    return at


def _btn(at, text):
    return next(b for b in at.button if text in b.label)


def _has(at, text):
    return any(text in b.label for b in at.button)


def _farm(musanze, name="Hill farm"):
    lat, lon, _ = musanze
    b = fm.new_book(name, "Musanze", lat, lon)
    b["plots"] = [{"id": "p1", "name": "A", "area_m2": 1000}]
    return b


def test_sign_in_on_the_farm_page(db):
    at = _open()
    assert not _has(at, "People") and not at.selectbox(key="f_district").disabled
    at.text_input[[t.label for t in at.text_input].index("Email")].set_value("far@x.rw")
    at.text_input[[t.label for t in at.text_input].index("Password")].set_value("password1")
    _ok(_btn(at, "Sign in").click().run())
    assert at.session_state["user"] == "far@x.rw" and any("Farmer" in s.value for s in at.success)
    _ok(_btn(at, "Sign out").click().run())
    assert at.session_state["user"] is None


def test_save_share_and_open_as_others(db, musanze):
    at = _ok(_btn(_open("far@x.rw", _farm(musanze)), "Save to my account").click().run())
    assert any("Saved" in s.value for s in at.success)
    pid = db.list_farms("far@x.rw")[0]["id"]
    at.run()
    at.text_area[0].set_value("AGR@x.rw\ncoo@x.rw")
    _ok(_btn(at, "Save sharing").click().run())
    assert db.get_project(pid)["shared_with"] == ["agr@x.rw", "coo@x.rw"]

    agr = _open("agr@x.rw")
    agr = _ok(next(b for b in agr.button if b.label == "Open").click().run())
    assert _has(agr, "Save this shared farm")
    _ok(_btn(agr, "Save this shared farm").click().run())
    assert db.get_project(pid)["owner"] == "far@x.rw"

    coo = _open("coo@x.rw")
    coo = _ok(next(b for b in coo.button if b.label == "Open").click().run())
    assert coo.session_state["mg_book"]["farm"]["name"] == "Hill farm"
    assert not _has(coo, "Save to my account") and not _has(coo, "shared farm") and not coo.text_area

    # the farmer's page is now older than the agronomist's version
    _ok(_btn(at, "Save to my account").click().run())
    assert any("Somebody else saved" in e.value for e in at.error)
    # signing out closes the farm
    _ok(_btn(coo, "Sign out").click().run())
    assert "mg_book" not in coo.session_state


def test_stranger_sees_no_farm(db, musanze):
    ft.save(db, "far@x.rw", "farmer", {}, _farm(musanze), {})
    at = _open("ins@x.rw")
    assert not [b for b in at.button if b.label == "Open"]
    _ok(_btn(at, "Show totals").click().run())
    assert any("1 districts" in c.value for c in at.caption) and not at.dataframe


def test_people_panel(db):
    assert not [e for e in _open("agr@x.rw").expander if "People" in e.label]
    adm = _open("adm@x.rw")
    keys = {s.key for s in adm.selectbox}
    assert "ro_far@x.rw" in keys and "ro_own@x.rw" not in keys and "ro_adm@x.rw" not in keys
    assert "Admin" not in adm.selectbox(key="ro_far@x.rw").options
    own = _open("own@x.rw")
    _ok(own.selectbox(key="ro_far@x.rw").select("agronomist").run())
    assert db.get_user("far@x.rw")["role"] == "user"            # nothing changes before the button is pressed
    _ok(own.button(key="rs_far@x.rw").click().run())
    assert db.get_user("far@x.rw")["role"] == "agronomist"
    _ok(own.button(key="ap_far@x.rw").click().run())
    assert auth.role_of(db, "far@x.rw") is None                 # blocked


def test_owner_fills_tables(db, musanze):
    db.save_project({"name": "Old", "owner": "far@x.rw", "shared_with": [], "data": {"kind": "farm_book", "book": _farm(musanze)}})
    at = _ok(_btn(_open("own@x.rw"), "Fill the tables").click().run())
    assert any("1 farms" in s.value for s in at.success)
    _ok(_btn(at, "Show totals").click().run())
    assert at.dataframe


def test_solar_page_still_works(db):
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["for"] = "power"
    at.session_state["user"] = "own@x.rw"
    _ok(at.run())
    assert any("People" in e.label for e in at.expander)
