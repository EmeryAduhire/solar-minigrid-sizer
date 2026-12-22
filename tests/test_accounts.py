"""Accounts, sign-in lockout, local store and project rights."""
import pytest

import auth
import projects as prj
from store import JsonStore


@pytest.fixture
def store(tmp_path):
    auth._fails.clear()
    auth._locked.clear()
    return JsonStore(tmp_path)


def test_signup_needs_approval_and_owner_code(store):
    assert auth.sign_in_or_up(store, "a@b.rw", "password1", "owner@x.rw")[0] == "pending"
    assert auth.role_of(store, "a@b.rw") is None
    assert auth.sign_in_or_up(store, "owner@x.rw", "password1", "owner@x.rw", "CODE", "")[0] == "need_code"
    assert auth.sign_in_or_up(store, "owner@x.rw", "password1", "owner@x.rw", "CODE", "bad")[0] == "error"
    assert auth.sign_in_or_up(store, "owner@x.rw", "password1", "owner@x.rw", "CODE", "CODE")[0] == "ok"
    assert auth.role_of(store, "owner@x.rw") == "owner"


def test_password_is_hashed(store):
    auth.sign_in_or_up(store, "a@b.rw", "password1", "owner@x.rw")
    u = store.get_user("a@b.rw")
    assert "password1" not in str(u) and len(u["hash"]) == 64


def test_lockout_after_five_wrong_passwords(store):
    auth.sign_in_or_up(store, "owner@x.rw", "rightpass", "owner@x.rw")
    for _ in range(auth.MAX_FAILS):
        assert auth.sign_in_or_up(store, "owner@x.rw", "wrongpass", "owner@x.rw")[1] == "Wrong password."
    status, msg = auth.sign_in_or_up(store, "owner@x.rw", "rightpass", "owner@x.rw")
    assert status == "error" and "Too many" in msg          # even the right password waits
    auth._locked["owner@x.rw"] = 0                           # time passes
    assert auth.sign_in_or_up(store, "owner@x.rw", "rightpass", "owner@x.rw")[0] == "ok"


def test_success_resets_the_counter(store):
    auth.sign_in_or_up(store, "owner@x.rw", "rightpass", "owner@x.rw")
    for _ in range(auth.MAX_FAILS - 1):
        auth.sign_in_or_up(store, "owner@x.rw", "wrongpass", "owner@x.rw")
    assert auth.sign_in_or_up(store, "owner@x.rw", "rightpass", "owner@x.rw")[0] == "ok"
    assert auth.sign_in_or_up(store, "owner@x.rw", "wrongpass", "owner@x.rw")[0] == "error"
    assert auth.locked_for("owner@x.rw") == 0


def test_projects_visibility(store):
    p = store.save_project({"name": "Farm", "owner": "a@b.rw", "shared_with": ["c@d.rw"], "data": {}})
    allp = store.list_projects()
    assert prj.visible(allp, "c@d.rw", "user") == [p]
    assert prj.visible(allp, "x@y.rw", "user") == []
    assert prj.can_edit(p, "a@b.rw", "user") and not prj.can_edit(p, "c@d.rw", "user")
