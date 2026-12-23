"""Only the owner creates projects, approves people and lets others create; everybody has an own project Test."""
import io
import json

import pytest

import customers as cu
import rights
import workspace
from test_app_roles import _btn, _has, _ok, db    # noqa: F401
from test_workspace import _all, _go, _open


def _projects(store, name=None):
    return [p for p in store.list_projects() if p["data"].get("kind") == "workspace" and name in (None, p["name"])]


# ---------------- the rule ----------------
def test_only_the_owner_and_the_allowed_may_create(db):    # noqa: F811
    assert rights.may_create(db, "own@x.rw")
    assert not any(rights.may_create(db, w) for w in (None, "", "nobody@x.rw", "adm@x.rw", "far@x.rw", "agr@x.rw", "coo@x.rw", "ins@x.rw"))
    rights.set_create(db, "own@x.rw", "far@x.rw", True)
    rights.set_create(db, "own@x.rw", "agr@x.rw", True)
    assert rights.may_create(db, "far@x.rw") and rights.may_create(db, "agr@x.rw") and not rights.may_create(db, "adm@x.rw")
    assert rights.allowed(db, db.list_users()) == {"far@x.rw", "agr@x.rw"}
    rights.set_create(db, "own@x.rw", "far@x.rw", False)
    assert not rights.may_create(db, "far@x.rw") and rights.may_create(db, "agr@x.rw")


def test_nobody_else_can_give_the_right(db):    # noqa: F811
    rights.set_create(db, "own@x.rw", "agr@x.rw", True)
    for who in (None, "adm@x.rw", "far@x.rw", "agr@x.rw"):
        with pytest.raises(rights.Refused):
            rights.set_create(db, who, "far@x.rw", True)
    with pytest.raises(rights.Refused):
        rights.set_create(db, "own@x.rw", "nobody@x.rw", True)
    db.save_project({"id": "x", "name": "Fake", "owner": "far@x.rw", "shared_with": [], "data": {"kind": rights.KIND, "create": {"far@x.rw": "2026"}}})
    assert not rights.may_create(db, "far@x.rw")


def test_blocked_or_new_account_with_the_same_address_has_no_right(db):    # noqa: F811
    rights.set_create(db, "own@x.rw", "far@x.rw", True)
    u = db.get_user("far@x.rw")
    db.save_user("far@x.rw", {**u, "approved": False})
    assert not rights.may_create(db, "far@x.rw")
    db.save_user("far@x.rw", {**u, "created_at": "2027"})
    assert not rights.may_create(db, "far@x.rw") and rights.allowed(db, db.list_users()) == set()


# ---------------- the pages ----------------
@pytest.mark.parametrize("user", [None, "far@x.rw", "adm@x.rw"])
def test_no_button_and_no_back_door(db, user):    # noqa: F811
    at = _open(user)
    assert not _has(at, "Create project") and not _has(at, "New project") and not any(e.label == "➕ New project" for e in at.expander)
    at.session_state["pj_todo"] = ("Sneaky", "", True)                             # a form that was still open when the right was taken away
    _ok(at.run())
    assert not _projects(db) and not _all(at) and any("Only the owner of this app" in e.value for e in at.error)
    home = _open(user, "home")
    assert not [b for b in home.button if b.key == "pj_new_btn"] and home.button(key="pj_test_btn").label == "Use Test"


@pytest.mark.parametrize("user", ["far@x.rw", "own@x.rw"])
def test_test_is_saved_for_each_person_apart(db, user):    # noqa: F811
    at = _open(user, "boq")
    at.number_input(key="ci_area").set_value(500.0).run()
    _ok(at.selectbox(key="pj_pick").set_value(workspace.TEST).run())
    assert at.session_state["pj"]["name"] == "Test" and at.number_input(key="ci_area").value == 500         # takes the typed work with it
    at.number_input(key="ci_area").set_value(640.0).run()
    _ok(at.button(key="pj_save_side").click().run())
    assert [p["owner"] for p in _projects(db, "Test")] == [user]
    agr = _open("agr@x.rw", "boq")
    _ok(agr.button(key="pj_test_btn").click().run())
    assert agr.number_input(key="ci_area").value == 1000                           # not the numbers of the other person
    agr.number_input(key="ci_area").set_value(20.0).run()
    _ok(agr.button(key="pj_save_side").click().run())
    later = _open(user, "boq")
    names = list(later.selectbox(key="pj_pick").options)
    assert names.count("Test") == 1 and len([n for n in names if n.startswith("Test")]) == 1
    _ok(later.selectbox(key="pj_pick").set_value(workspace._test_id(user)).run())
    assert later.number_input(key="ci_area").value == 640 and len(_projects(db, "Test")) == 2


def test_visitor_uses_test_for_the_visit(db):    # noqa: F811
    at = _open(None, "boq")
    _ok(at.button(key="pj_test_btn").click().run())
    at.number_input(key="ci_area").set_value(77.0).run()
    _go(at, "projects")
    assert at.button(key="pj_copy").disabled and not [t for t in at.text_input if t.key == "pj_new"]
    _ok(at.button(key="pj_save").click().run())
    assert not _projects(db) and at.session_state["pj_local"][workspace.TEST]["data"]["state"]["ci_area"] == 77
    at.checkbox(key="pj_sure_test").check().run()
    _ok(at.button(key="pj_delete").click().run())
    assert _go(at, "boq").number_input(key="ci_area").value == 1000 and "Test" in at.selectbox(key="pj_pick").options


def test_a_file_opens_in_test_when_the_person_may_not_create(db, monkeypatch):    # noqa: F811
    at = _open("far@x.rw", "boq")
    _ok(at.button(key="pj_test_btn").click().run())
    text = json.dumps({"kind": workspace.FILE_KIND, "name": "From a file", "state": {"ci_area": 31.0}}).encode()
    file = io.BytesIO(text)
    file.size = len(text)
    s = {"pj_file": file, "user": "far@x.rw", "pj": dict(at.session_state["pj"]), "ui_country": "Rwanda", "f_district": "Musanze", "f_lat": -1.5, "f_lon": 29.6}

    class State(dict):
        __getattr__, __setattr__, __delattr__ = dict.__getitem__, dict.__setitem__, dict.__delitem__
    monkeypatch.setattr(workspace.st, "session_state", State(s))
    workspace._open_file()
    got = _projects(db)
    assert workspace.st.session_state["pj_msg"][0] == "success"
    assert [(p["name"], p["owner"], p["data"]["state"]["ci_area"]) for p in got] == [("Test", "far@x.rw", 31.0)]


def test_test_cannot_be_given_to_an_organisation(db):    # noqa: F811
    oid = cu.create(db, "far@x.rw", "Hope NGO", "NGO", "Rwanda")["id"]
    _ok(_open("far@x.rw", "boq").button(key="pj_test_btn").click().run())
    with pytest.raises(cu.NotAllowed):
        cu.give(db, "far@x.rw", workspace._test_id("far@x.rw"), oid)


def test_older_projects_can_still_be_changed_without_the_right(db):    # noqa: F811
    rights.set_create(db, "own@x.rw", "far@x.rw", True)
    at = _open("far@x.rw")
    at.text_input(key="pj_name").set_value("Wells")
    _ok(_btn(at, "Create project").click().run())
    rights.set_create(db, "own@x.rw", "far@x.rw", False)
    _go(at, "boq").number_input(key="ci_area").set_value(55.0).run()
    _ok(at.button(key="pj_save_side").click().run())
    assert _projects(db, "Wells")[0]["data"]["state"]["ci_area"] == 55


def test_the_owner_lets_a_person_create_and_takes_it_back(db):    # noqa: F811
    own = _open("own@x.rw")
    assert any("You are the owner" in i.value for i in own.info) and _has(own, "Create project")
    _ok(own.checkbox(key="mk_far@x.rw_False").check().run())
    assert rights.may_create(db, "far@x.rw") and _has(_open("far@x.rw"), "Create project")
    _ok(own.checkbox(key="mk_far@x.rw_True").uncheck().run())
    assert not rights.may_create(db, "far@x.rw") and not _has(_open("far@x.rw"), "Create project")


def test_only_the_owner_approves_people(db):    # noqa: F811
    db.save_user("wait@x.rw", {"salt": "00", "hash": "x", "role": "farmer", "approved": False, "created_at": "2026"})
    adm = _open("adm@x.rw")
    assert not [b for b in adm.button if b.key == "ap_wait@x.rw"] and any(c.value == "The owner approves" for c in adm.caption)
    assert not [c for c in adm.checkbox if str(c.key).startswith("mk_")] and adm.button(key="ap_far@x.rw").label == "Block"
    own = _open("own@x.rw")
    assert not [c for c in own.checkbox if c.key == "mk_wait@x.rw_False"]           # first approve, then allow
    _ok(own.button(key="ap_wait@x.rw").click().run())
    assert db.get_user("wait@x.rw")["approved"] is True
