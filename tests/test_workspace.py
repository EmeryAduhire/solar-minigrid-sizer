"""Projects: kept apart, nothing lost when switching, only for the right people. And the AI chat."""
import datetime as dt
import json

import pytest
import streamlit as st

import ai_chat
import farm_ai
import rights
import workspace
from test_app_roles import APP, AppTest, _btn, _ok, db    # noqa: F401


@pytest.fixture(autouse=True)
def _far_may(db):    # noqa: F811
    rights.set_create(db, "own@x.rw", "far@x.rw", True)


def _open(user=None, page="projects"):
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["for"] = page
    at.session_state["user"] = user
    return _ok(at.run())


def _make(at, name, how="Empty pages"):
    at.text_input(key="pj_name").set_value(name)
    at.radio(key="pj_how").set_value(how)
    _ok(_btn(at, "Create project").click().run())
    assert at.session_state["pj"]["name"] == name
    return at


def _go(at, slug):
    return _ok(at.button(key=f"go_{slug}").click().run())


def _switch(at, name):
    _go(at, "projects")
    pid = next(r["id"] for r in _all(at) if r["name"] == name)
    _ok(at.button(key=f"pj_open_{pid}").click().run())
    assert at.session_state["pj"]["name"] == name
    return at


def _all(at):
    u = at.session_state["user"]
    have = at.session_state["pj_local"] if "pj_local" in at.session_state else {}
    return [*have.values(), *([r for k in ("workspace", None) for r in workspace._ENV["store"].list_kind(u, k)] if u else [])]


@pytest.mark.parametrize("user", ["own@x.rw", "far@x.rw"])
def test_two_projects_keep_their_own_data(db, user):    # noqa: F811
    at = _make(_open(user), "Potatoes")
    _go(at, "boq")
    at.number_input(key="ci_area").set_value(2500.0).run()
    at.date_input(key="ci_date").set_value(dt.date(2027, 3, 1)).run()
    _go(at, "greenhouse")
    at.number_input(key="gh_area").set_value(333.0).run()
    _go(at, "plan")
    at.number_input(key="bp_loan").set_value(9000.0).run()
    _make(_go(at, "projects"), "Beans")
    assert _go(at, "boq").number_input(key="ci_area").value == 1000                # a new project starts empty
    at.number_input(key="ci_area").set_value(40.0).run()
    _switch(at, "Potatoes")
    _go(at, "boq")
    assert at.number_input(key="ci_area").value == 2500 and at.date_input(key="ci_date").value == dt.date(2027, 3, 1)
    assert _go(at, "greenhouse").number_input(key="gh_area").value == 333 and _go(at, "plan").number_input(key="bp_loan").value == 9000
    assert _go(_switch(at, "Beans"), "boq").number_input(key="ci_area").value == 40       # saved by itself when switching


@pytest.mark.parametrize("user", ["own@x.rw", "far@x.rw"])
def test_choose_and_create_from_any_page(db, user):    # noqa: F811
    at = _open(user, "boq")
    at.number_input(key="ci_area").set_value(500.0).run()
    _ok(at.button(key="pj_new_btn").click().run())
    at.text_input(key="pj_quick_name").set_value("First")
    _ok(_btn(at, "Create project").click().run())                                  # takes the typed work with it
    first = at.session_state["pj"]["id"]
    assert at.session_state["pj"]["name"] == "First" and at.number_input(key="ci_area").value == 500 and at.selectbox(key="pj_pick").value == first
    _ok(at.button(key="pj_new_btn").click().run())
    at.text_input(key="pj_quick_name").set_value("Second")
    _ok(_btn(at, "Create project").click().run())
    assert at.session_state["pj"]["name"] == "Second" and at.number_input(key="ci_area").value == 1000
    at.number_input(key="ci_area").set_value(60.0).run()
    second = at.session_state["pj"]["id"]
    _ok(at.selectbox(key="pj_pick").set_value(first).run())
    assert at.number_input(key="ci_area").value == 500
    _ok(at.selectbox(key="pj_pick").set_value(second).run())
    assert at.number_input(key="ci_area").value == 60
    _ok(at.selectbox(key="pj_pick").set_value("").run())
    assert at.session_state["pj"] is None and at.number_input(key="ci_area").value == 1000
    at.number_input(key="ci_area").set_value(70.0).run()                           # work without a project is not lost by choosing one
    _ok(at.selectbox(key="pj_pick").set_value(first).run())
    assert at.number_input(key="ci_area").value == 500 and any(o.startswith("Work without a project") for o in at.selectbox(key="pj_pick").options)
    _ok(at.button(key="go_home").click().run())
    assert at.selectbox(key="pj_pick").value == first


def test_saved_in_the_account_and_seen_only_by_the_right_people(db):    # noqa: F811
    at = _make(_open("far@x.rw"), "Mine")
    _go(at, "boq").number_input(key="ci_area").set_value(77.0).run()
    _ok(at.button(key="pj_save_side").click().run())
    later = _switch(_open("far@x.rw"), "Mine")                                     # another visit
    assert _go(later, "boq").number_input(key="ci_area").value == 77
    other = _open("agr@x.rw")
    assert not _all(other)
    pid = at.session_state["pj"]["id"]
    db.save_project({**db.get_project(pid), "shared_with": ["agr@x.rw"]})
    other = _switch(_open("agr@x.rw"), "Mine")
    assert other.button(key="pj_save").disabled and other.button(key="pj_copy").disabled      # a copy is a new project
    rights.set_create(db, "own@x.rw", "agr@x.rw", True)
    other = _switch(_open("agr@x.rw"), "Mine")
    _ok(other.button(key="pj_copy").click().run())
    assert other.session_state["pj"]["owner"] == "agr@x.rw" and db.get_project(pid)["owner"] == "far@x.rw"
    _ok(at.button(key="pj_save_side").click().run())                               # changed elsewhere meanwhile: not overwritten
    assert at.session_state["pj"]["id"] == pid and any("changed somewhere else" in e.value for e in at.error)


def test_sign_out_clears_the_project(db):    # noqa: F811
    at = _make(_open("far@x.rw"), "Secret")
    _go(at, "boq").number_input(key="ci_area").set_value(77.0).run()
    _go(at, "projects")
    _ok(_btn(at, "Sign out").click().run())
    assert "pj" not in at.session_state and not any("Secret" in x.value for x in [*at.markdown, *at.caption, *at.subheader])
    assert _go(at, "boq").number_input(key="ci_area").value == 1000


def test_old_electricity_project_opens(db):    # noqa: F811
    loads = {"School": [["Lights", 100.0, 5.0, 3]]}
    db.save_project({"name": "Old village", "owner": "far@x.rw", "shared_with": [], "data": {"f_lat": -1.7, "f_lon": 29.3, "f_district": "Rubavu", "f_cnt_School": 4, "loads": loads}})
    at = _go(_switch(_open("far@x.rw"), "Old village"), "power")
    assert at.number_input(key="f_cnt_School").value == 4 and at.session_state["loads_now"]["School"] == [["Lights", 100.0, 5.0, 3]]


def test_delete_needs_a_tick(db):    # noqa: F811
    at = _make(_open("far@x.rw"), "Gone")
    pid = at.session_state["pj"]["id"]
    assert at.button(key="pj_delete").disabled
    _ok(at.checkbox(key=f"pj_sure_{pid}").check().run())
    _ok(at.button(key="pj_delete").click().run())
    assert db.get_project(pid) is None and at.session_state["pj"] is None


def test_a_changed_file_cannot_break_the_pages():
    workspace._ENV["defaults"] = {"ci_area": 1000.0, "ci_crop": "Maize", "ci_acid": False, "ci_date": dt.date.today(), "f_mode": "x"}
    got = workspace._clean({"ci_area": "x", "ci_crop": "No such crop", "ci_acid": 1, "ci_date": {"$date": "bad"}, "f_mode": "y", "user": "own@x.rw", "mg_book": {},
                            "ai_chats": [1, {"id": 1}, {"id": 1, "title": "t", "messages": [{"role": "system", "text": "x"}, {"role": "user", "text": "hi"}]}]})
    assert got == {"ai_chats": [{"id": "1", "title": "t", "messages": [{"role": "user", "text": "hi"}]}]}


# ---------------- chat ----------------
def _ai(monkeypatch, answer="Water early."):
    seen = []

    def stream(msgs, cfg, tokens=0, effort=""):
        seen.append((msgs, tokens))
        if isinstance(answer, Exception):
            raise answer
        yield from answer.split(" ")
    monkeypatch.setattr(farm_ai, "config", lambda: {"key": "k" * 39})
    monkeypatch.setattr(farm_ai, "_stream", stream)
    monkeypatch.setattr(farm_ai, "_take_one", lambda cfg: True)
    box = getattr(st.chat_input, "real", st.chat_input)

    def plain(*x, accept_file=False, file_type=None, **k):   # the test tool cannot imitate a chat box that takes photos
        return box(*x, **k)
    plain.real = box
    monkeypatch.setattr(st, "chat_input", plain)
    return seen


def test_chat_without_a_question_limit(db, monkeypatch):    # noqa: F811
    seen = _ai(monkeypatch)
    at = _open(page="ai")
    _ok(at.checkbox(key="fm_ai_ok").check().run())
    for i in range(20):                                                            # the old limit was 15
        _ok(at.chat_input(key="ai_box").set_value(f"Question {i}").run())
    chat = at.session_state["ai_chats"][0]
    assert len(seen) == 20 and len(chat["messages"]) == 40 and chat["title"] == "Question 0"
    assert seen[-1][0][-1]["content"] == "Question 19" and "Question 18" in str(seen[-1][0]) and "FARM DATA" in seen[-1][0][0]["content"]
    assert "farming only" not in seen[-1][0][0]["content"]
    at.radio(key="ai_len").set_value("📚 Detailed").run()
    at.toggle(key="ai_data").set_value(False).run()
    _ok(at.chat_input(key="ai_box").set_value("More").run())
    assert seen[-1][1] == 5000 and "\nFARM DATA\n" not in seen[-1][0][0]["content"]
    _ok(at.button(key="ai_new").click().run())
    _ok(at.chat_input(key="ai_box").set_value("Other subject").run())
    assert [c["title"] for c in at.session_state["ai_chats"]] == ["Other subject", "Question 0"] and "Question 1" not in str(seen[-1][0])


def test_chat_when_google_is_busy(db, monkeypatch):    # noqa: F811
    _ai(monkeypatch, RuntimeError("status 429"))

    def busy(*a, **k):
        raise RuntimeError("The free AI is busy or has reached its limit.")
    monkeypatch.setattr(farm_ai, "_send", busy)
    at = _open(page="ai")
    _ok(at.checkbox(key="fm_ai_ok").check().run())
    _ok(at.chat_input(key="ai_box").set_value("Hello").run())
    assert any("busy" in w.value for w in at.warning)
    _ai(monkeypatch)
    _ok(at.run())
    _ok(at.button(key="ai_again").click().run())
    assert [m["role"] for m in at.session_state["ai_chats"][0]["messages"]] == ["user", "assistant"]


def test_chat_without_a_key_uses_the_built_in_helper(db, monkeypatch):    # noqa: F811
    monkeypatch.setattr(farm_ai, "config", lambda: None)
    at = _open(page="ai")
    _ok(at.chat_input(key="ai_box").set_value("How much water do I need?").run())
    assert len(at.session_state["ai_chats"][0]["messages"][1]["text"]) > 20


def test_photo_is_sent_and_nothing_private(monkeypatch):
    seen = _ai(monkeypatch)
    msgs = [{"role": "user", "text": "Look", "photo": "a"}]
    assert "".join(farm_ai.chat_stream(msgs, {"a": b"jpeg"}, "", {"key": "k"}, "⚡ Short", "🌍 Anything")) == "Waterearly."
    assert seen[0][0][1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,") and json.dumps(seen[0][0])
    assert ai_chat.DEFAULTS["ai_len"] in farm_ai.LENGTH and ai_chat.DEFAULTS["ai_topic"] in farm_ai.TOPIC
