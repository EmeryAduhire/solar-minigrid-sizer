"""A project that anyone with the link can open: only the owner makes the link, nothing private is shown, and it can be switched off."""
import pytest

import i18n
import links
import rights
import workspace
from store import FarmChanged
from test_app_roles import APP, AppTest, _has, _ok, db    # noqa: F401
from test_workspace import _go, _make, _open

CHATS = [{"id": "1", "title": "Secret chat", "messages": [{"role": "user", "text": "private"}]}]


def _project(store, pid="p1", owner="own@x.rw", **state):
    return store.save_record({"id": pid, "name": "Open farm", "owner": owner, "shared_with": ["agr@x.rw"], "updated_at": "T1",
                              "data": {"kind": "workspace", "note": "n", "state": {"ci_area": 640.0, "ai_chats": CHATS, **state}}})


def _visit(link, user=None, **q):
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["user"] = user
    for k, v in {"project": links.url(link).split("project=")[1], **q}.items():
        at.query_params[k] = v
    return _ok(at.run())


# ---------------- the rule ----------------
def test_only_the_owner_of_the_app_makes_a_link_for_an_own_project(db):    # noqa: F811
    _project(db)
    _project(db, "p2", "far@x.rw")
    rights.set_create(db, "own@x.rw", "far@x.rw", True)
    for who, pid in ((None, "p1"), ("far@x.rw", "p1"), ("adm@x.rw", "p1"), ("far@x.rw", "p2"), ("own@x.rw", "p2"), ("own@x.rw", "nothing"), ("own@x.rw", rights.ID)):
        with pytest.raises(PermissionError):
            links.make(db, who, pid, True)
    a = links.make(db, "own@x.rw", "p1", False)
    b = links.make(db, "own@x.rw", "p1", True)              # the same address, other rights
    assert a["token"] == b["token"] and len(a["token"]) >= 20 and links.get(db, "p1")["change"] is True
    with pytest.raises(PermissionError):
        links.off(db, "far@x.rw", "p1")


def test_wrong_or_closed_links_open_nothing(db):    # noqa: F811
    _project(db)
    _project(db, "p2")
    link = links.make(db, "own@x.rw", "p1", True)
    for pid, token in (("p1", ""), ("p1", "x"), ("p1", link["token"] + "x"), ("p1", "é"), ("p2", link["token"]), ("", link["token"]), ("p1&owner=eq.a", link["token"]), ("link-p1", link["token"])):
        with pytest.raises(links.Closed):
            links.open_(db, pid, token)
    links.off(db, "own@x.rw", "p1")
    with pytest.raises(links.Closed):
        links.open_(db, "p1", link["token"])
    new = links.make(db, "own@x.rw", "p1", True)
    assert new["token"] != link["token"]
    db.save_record({**db.get_project("p1"), "owner": "org:1"})                     # given away: the link stops
    with pytest.raises(links.Closed):
        links.open_(db, "p1", new["token"])


def test_the_link_stops_when_the_maker_is_no_longer_the_owner(db):    # noqa: F811
    _project(db)
    link = links.make(db, "own@x.rw", "p1", True)
    db.save_user("own@x.rw", {**db.get_user("own@x.rw"), "role": "farmer"})
    with pytest.raises(links.Closed):
        links.open_(db, "p1", link["token"])


def test_private_parts_stay_private_and_stay_there(db):    # noqa: F811
    _project(db)
    link = links.make(db, "own@x.rw", "p1", True)
    rec, change = links.open_(db, "p1", link["token"])
    assert change and rec["data"]["state"] == {"ci_area": 640.0}
    out = links.save(db, "p1", link["token"], {"ci_area": 5.0, "ai_chats": []}, rec["updated_at"])
    now = db.get_project("p1")
    assert "ai_chats" not in out["data"]["state"] and now["data"]["state"] == {"ci_area": 5.0, "ai_chats": CHATS}
    assert (now["name"], now["owner"], now["shared_with"], now["data"]["note"]) == ("Open farm", "own@x.rw", ["agr@x.rw"], "n")
    for expected in ("T1", None):                           # somebody saved meanwhile
        with pytest.raises(FarmChanged):
            links.save(db, "p1", link["token"], {"ci_area": 6.0}, expected)
    links.make(db, "own@x.rw", "p1", False)
    with pytest.raises(PermissionError):
        links.save(db, "p1", link["token"], {"ci_area": 6.0}, now["updated_at"])


# ---------------- the pages ----------------
def test_a_visitor_opens_the_link_and_only_looks(db):    # noqa: F811
    _project(db)
    at = _visit(links.make(db, "own@x.rw", "p1", False))
    assert at.title[0].value == "📁 My projects" and at.session_state["pj"]["name"] == "Open farm"
    seen = " ".join(str(x.value) for x in [*at.caption, *at.markdown, *at.info, *at.subheader])
    assert "own@x.rw" not in seen and "Secret chat" not in str(at.session_state["ai_chats"] if "ai_chats" in at.session_state else "")
    assert at.button(key="pj_save").disabled and at.button(key="pj_save_side").disabled and not [t for t in at.text_input if t.key == "pj_new"]
    assert not [e for e in at.expander if "anyone with a link" in e.label]
    _go(at, "boq")
    assert at.number_input(key="ci_area").value == 640
    at.number_input(key="ci_area").set_value(1.0).run()
    _ok(at.button(key="pj_test_btn").click().run())                                # goes away to Test: nothing is written into the project
    assert db.get_project("p1")["data"]["state"]["ci_area"] == 640
    _ok(at.selectbox(key="pj_pick").set_value("p1").run())                         # and comes back
    assert at.session_state["pj"]["id"] == "p1" and at.number_input(key="ci_area").value == 640


def test_a_visitor_changes_the_project_when_allowed(db):    # noqa: F811
    _project(db)
    link = links.make(db, "own@x.rw", "p1", True)
    a, b = _visit(link, **{"for": "boq"}), _visit(link, **{"for": "boq"})
    a.number_input(key="ci_area").set_value(55.0).run()
    _ok(a.button(key="pj_save_side").click().run())
    assert db.get_project("p1")["data"]["state"]["ci_area"] == 55 and any("Everybody with the link" in x.value for x in a.success)
    b.number_input(key="ci_area").set_value(66.0).run()                            # not over the work of the other one
    _ok(b.button(key="pj_save_side").click().run())
    assert db.get_project("p1")["data"]["state"]["ci_area"] == 55 and any("changed somewhere else" in e.value for e in b.error)
    links.off(db, "own@x.rw", "p1")
    _ok(a.button(key="pj_save_side").click().run())
    assert any("does not work any more" in e.value for e in a.error)


def test_a_dead_link_says_so(db):    # noqa: F811
    _project(db)
    link = links.make(db, "own@x.rw", "p1", True)
    links.off(db, "own@x.rw", "p1")
    at = _visit(link)
    assert any("does not work any more" in e.value for e in at.error) and not ("pj" in at.session_state and at.session_state["pj"])


def test_the_owner_makes_and_closes_the_link_on_the_page(db):    # noqa: F811
    at = _make(_open("own@x.rw"), "Demo")
    pid = at.session_state["pj"]["id"]
    _ok(at.button(key="pj_lk_on").click().run())
    link = links.get(db, pid)
    assert link["change"] is False and at.code[0].value == links.url(link)
    _ok(at.radio(key=f"pj_lk_{pid}").set_value(workspace.CHANGE).run())
    assert links.get(db, pid)["change"] is True and links.get(db, pid)["token"] == link["token"]
    _go(at, "boq").number_input(key="ci_area").set_value(9.0).run()                # saving the project keeps the link
    _ok(at.button(key="pj_save_side").click().run())
    assert _go(_visit(link), "boq").number_input(key="ci_area").value == 9
    mine = _visit(link, "own@x.rw")                                                # the owner gets the project itself
    assert mine.session_state["pj"]["owner"] == "own@x.rw" and not mine.button(key="pj_save").disabled
    _go(at, "projects")
    _ok(at.button(key="pj_lk_off").click().run())
    assert links.get(db, pid) is None and not at.code
    _ok(at.button(key="pj_lk_on").click().run())
    _ok(at.checkbox(key=f"pj_sure_{pid}").check().run())
    _ok(at.button(key="pj_delete").click().run())
    assert db.get_project(pid) is None and links.get(db, pid) is None


def test_others_have_no_link_box(db):    # noqa: F811
    rights.set_create(db, "own@x.rw", "far@x.rw", True)
    at = _make(_open("far@x.rw"), "Mine")
    assert not _has(at, "Make the link")


def test_french():
    for text in (workspace.CLOSED, workspace.LOOK, workspace.CHANGE, "🔗 Make the link", "Switch the link off", "The link works now."):
        assert i18n.translate(text, "fr") != text
