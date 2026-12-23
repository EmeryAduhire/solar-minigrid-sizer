"""Organisations: customer A can never read or change anything of customer B. Every rule is tried on both storages:
the local files and Supabase (its web service is imitated here, with the filters the app really sends)."""
import datetime as dt
import io
import json
import re

import pytest

import auth
import customers as cu
import store as st_mod
from store import FarmChanged

TODAY = dt.date.today()


class _Web:
    """The part of the Supabase web service that the app uses."""
    def __init__(self):
        self.t = {"app_users": {}, "app_projects": {}}

    class Answer:
        def __init__(self, body):
            self.body, self.status_code, self.ok = json.loads(json.dumps(body)), 200, True

        def json(self):
            return self.body

        def raise_for_status(self):
            pass

    def _fits(self, row, params):
        for k, v in params.items():
            if k in ("select", "order", "limit", "offset"):
                continue
            path = re.split(r"->>?", k)
            x = row
            for p in path:
                x = (x or {}).get(p)
            op, _, want = str(v).partition(".")
            if not {"eq": lambda: str(x) == want, "is": lambda: x is None, "not": lambda: x is not None, "cs": lambda: set(json.loads(want)) <= set(x or [])}[op]():
                return False
        return True

    def _rows(self, url, params):
        return [r for r in self.t[url.rsplit("/", 1)[1]].values() if self._fits(r, params or {})]

    def get(self, url, headers=None, params=None, timeout=None):
        rows = sorted(self._rows(url, params), key=lambda r: str(r.get("id") or r.get("email")))
        if ".desc" in params.get("order", ""):
            rows.sort(key=lambda r: str(r.get(params["order"].split(".")[0]) or ""), reverse=True)
        rows = rows[int(params.get("offset", 0)):][:int(params.get("limit", 1000))]
        cols = params.get("select", "*")
        return self.Answer(rows if cols == "*" else [{c: r.get(c) for c in cols.split(",")} for r in rows])

    def post(self, url, headers=None, json=None, timeout=None):
        name = url.rsplit("/", 1)[1]
        self.t[name][json["email" if name == "app_users" else "id"]] = json
        return self.Answer([json])

    def patch(self, url, headers=None, params=None, json=None, timeout=None):
        got = self._rows(url, params)
        for r in got:
            self.t["app_projects"][r["id"]] = {**r, **json}
        return self.Answer([{**r, **json} for r in got])

    def delete(self, url, headers=None, params=None, timeout=None):
        for r in self._rows(url, params):
            self.t[url.rsplit("/", 1)[1]].pop(r.get("id") or r.get("email"))
        return self.Answer([])


def _people(s):
    for em, role in [("own@x.rw", "owner"), ("adm@x.rw", "admin"), ("a@a.rw", "farmer"), ("a2@a.rw", "farmer"), ("a3@a.rw", "farmer"), ("b@b.rw", "farmer"), ("agr@x.rw", "agronomist"), ("ins@x.rw", "institution")]:
        s.save_user(em, {"salt": "00", "hash": "x", "role": role, "approved": True, "created_at": "2026"})
    s.save_user("wait@x.rw", {"salt": "00", "hash": "x", "role": "farmer", "approved": False, "created_at": "2026"})


@pytest.fixture(params=["files", "supabase"])
def store(request, tmp_path, monkeypatch):
    auth._fails.clear()
    auth._locked.clear()
    if request.param == "files":
        s = st_mod.JsonStore(tmp_path)
    else:
        web = _Web()
        for k in ("get", "post", "patch", "delete"):
            monkeypatch.setattr(st_mod.requests, k, getattr(web, k))
        s = st_mod.SupabaseStore("https://x.supabase.co", "k")
    _people(s)
    return s


def _project(s, me, oid, name="Water plan", secret="potatoes"):
    return cu.save_project(s, me, {"id": f"p-{name}-{oid[:6]}", "name": name, "owner": cu.owner_of(oid), "shared_with": [], "data": {"kind": "workspace", "note": "", "state": {"x": secret}}}, None)


@pytest.fixture
def two(store):
    a = cu.create(store, "a@a.rw", "Hope NGO", "NGO", "Rwanda")["id"]
    b = cu.create(store, "b@b.rw", "Green Ltd", "Company", "Kenya")["id"]
    return store, a, b, _project(store, "a@a.rw", a, secret="secret of A"), _project(store, "b@b.rw", b, secret="secret of B")


def _doc(**more):
    return {"type": cu.QUOTE, "lines": [{"what": "Training", "unit": "day", "qty": 2, "price": 100_000}], "currency": "RWF", "tax": 18, "date": TODAY.isoformat(), "due": (TODAY + dt.timedelta(30)).isoformat(), "seller": "Me", "buyer": "You", "note": "", **more}


# ---------------- customers are kept apart ----------------
STRANGERS = ["a@a.rw", "agr@x.rw", "ins@x.rw", "wait@x.rw", "nobody@x.rw", "", None, "adm@x.rw", "own@x.rw"]


@pytest.mark.parametrize("who", STRANGERS)
def test_nobody_outside_reads_or_changes_customer_b(two, who):
    s, a, b, pa, pb = two
    before = json.dumps([s.get_project(b), s.get_project(pb["id"])], sort_keys=True)
    assert b not in [o["id"] for o in cu.mine(s, who)]
    assert cu.open_project(s, who, pb["id"]) is None and cu.role(s, who, b) is None and not cu.can_change(s, who, cu.owner_of(b))
    for work in (lambda: cu.view(s, who, b), lambda: cu.projects(s, who, b), lambda: cu.usage(s, who, b), lambda: cu.documents(s, who, b), lambda: cu.rename(s, who, b, "X", "NGO", "Rwanda"),
                 lambda: cu.invite(s, who, b, "evil@x.rw", "manager"), lambda: cu.change_role(s, who, b, "b@b.rw", "reader"), lambda: cu.remove(s, who, b, "b@b.rw"), lambda: cu.delete_project(s, who, pb["id"]),
                 lambda: cu.save_project(s, who, {**pb, "name": "Stolen"}, pb["updated_at"]), lambda: cu.save_project(s, who, {**pb, "id": "new"}, None)):
        with pytest.raises(cu.NotAllowed):
            work()
    assert json.dumps([s.get_project(b), s.get_project(pb["id"])], sort_keys=True) == before


def test_a_member_of_a_cannot_take_records_of_b(two):
    s, a, b, pa, pb = two
    for expected in (None, pb["updated_at"]):               # the id of B with the name of A as owner
        with pytest.raises(cu.NotAllowed):
            cu.save_project(s, "a@a.rw", {**pb, "owner": cu.owner_of(a)}, expected)
    with pytest.raises(cu.NotAllowed):
        cu.give(s, "a@a.rw", pb["id"], a)
    s.save_project({"id": "farm", "name": "Farm of B", "owner": "b@b.rw", "shared_with": [], "data": {"kind": "farm_book"}})
    with pytest.raises(cu.NotAllowed):
        cu.save_project(s, "a@a.rw", {**pa, "id": "farm"}, None)
    assert s.get_project(pb["id"])["data"]["state"]["x"] == "secret of B" and s.get_project("farm")["owner"] == "b@b.rw"


def test_the_other_pages_never_list_records_of_an_organisation(two):
    s, a, b, *_ = two
    for who in ("a@a.rw", "b@b.rw", "agr@x.rw", "own@x.rw"):
        for kind in ("workspace", "farm_book", "cooperative", None):
            assert s.list_kind(who, kind) == []
    assert not auth.valid_email(cu.owner_of(a))             # so nobody can make an account with the name of an organisation


def test_a_forged_organisation_is_not_one(store):
    """A person writes a record that looks like an organisation, but the owner is a person."""
    store.save_project({"id": "fake", "name": "Fake", "owner": "a@a.rw", "shared_with": ["b@b.rw"], "data": {"kind": cu.ORG, "org": {"members": {"a@a.rw": {"role": "manager"}}}}})
    assert cu.role(store, "a@a.rw", "fake") is None and cu.mine(store, "a@a.rw") == []


# ---------------- people and roles ----------------
def test_invitation_needs_the_code_and_the_right_person(two):
    s, a, b, *_ = two
    code = cu.invite(s, "a@a.rw", a, "A2@a.rw ", "staff")
    assert code.split("/")[1].replace("-", "") not in json.dumps(s.get_project(a)) and cu.role(s, "a2@a.rw", a) is None
    for who, x in (("a3@a.rw", code), ("a2@a.rw", a + "/AAAA-BBBB-CCCC"), ("a2@a.rw", b + "/" + code.split("/")[1]), ("a2@a.rw", ""), ("a2@a.rw", "nonsense")):
        with pytest.raises(cu.Refused):
            cu.join(s, who, x)
    org, letters = code.split("/")
    assert cu.join(s, "a2@a.rw", f" {org}/{letters.lower().replace('-', ' ')} ") == a             # small letters and spaces do not matter
    assert cu.role(s, "a2@a.rw", a) == "staff"
    with pytest.raises(cu.Refused):
        cu.join(s, "a2@a.rw", code)                         # works once


def test_old_invitation_and_many_wrong_codes(two):
    s, a, *_ = two
    code = cu.invite(s, "a@a.rw", a, "a2@a.rw", "staff")
    rec = s.get_project(a)
    rec["data"]["org"]["invites"]["a2@a.rw"]["until"] = (TODAY - dt.timedelta(1)).isoformat()
    s.save_project(rec)
    with pytest.raises(cu.Refused):
        cu.join(s, "a2@a.rw", code)
    good = cu.invite(s, "a@a.rw", a, "a3@a.rw", "staff")
    for _ in range(5):
        with pytest.raises(cu.Refused):
            cu.join(s, "a3@a.rw", a + "/WRONG")
    with pytest.raises(cu.Refused, match="Too many"):
        cu.join(s, "a3@a.rw", good)


def test_what_each_role_may_do(two):
    s, a, b, pa, _ = two
    cu.join(s, "a2@a.rw", cu.invite(s, "a@a.rw", a, "a2@a.rw", "staff"))
    cu.join(s, "a3@a.rw", cu.invite(s, "a@a.rw", a, "a3@a.rw", "reader"))
    for who in ("a@a.rw", "a2@a.rw", "a3@a.rw"):
        assert cu.open_project(s, who, pa["id"])["data"]["state"]["x"] == "secret of A" and len(cu.projects(s, who, a)) == 1
    assert cu.view(s, "a2@a.rw", a)["invites"] == {}
    new = cu.save_project(s, "a2@a.rw", {**pa, "name": "Better"}, pa["updated_at"])
    assert new["name"] == "Better" and new["data"]["by"] == "a2@a.rw" and new["owner"] == cu.owner_of(a)
    with pytest.raises(cu.NotAllowed):
        cu.save_project(s, "a3@a.rw", {**new, "name": "No"}, new["updated_at"])
    for who in ("a2@a.rw", "a3@a.rw"):
        for work in (lambda: cu.invite(s, who, a, "x@x.rw", "reader"), lambda: cu.change_role(s, who, a, who, "manager"), lambda: cu.remove(s, who, a, "a@a.rw"), lambda: cu.delete_project(s, who, pa["id"]), lambda: cu.documents(s, who, a)):
            with pytest.raises(cu.NotAllowed):
                work()
    cu.remove(s, "a@a.rw", a, "a2@a.rw")                    # out of the team: nothing works any more, at once
    assert cu.open_project(s, "a2@a.rw", pa["id"]) is None and cu.mine(s, "a2@a.rw") == []
    with pytest.raises(cu.NotAllowed):
        cu.save_project(s, "a2@a.rw", {**new, "name": "Later"}, new["updated_at"])
    cu.remove(s, "a3@a.rw", a, "a3@a.rw")                   # everybody may leave
    assert cu.role(s, "a3@a.rw", a) is None


def test_a_blocked_or_deleted_account_gets_nothing(two):
    s, a, _, pa, _ = two
    s.save_user("a@a.rw", {**s.get_user("a@a.rw"), "approved": False})
    assert cu.open_project(s, "a@a.rw", pa["id"]) is None
    s.save_user("a@a.rw", {**s.get_user("a@a.rw"), "approved": True})
    assert cu.open_project(s, "a@a.rw", pa["id"])
    s.delete_user("a@a.rw")
    assert cu.forget(s, "a@a.rw") == ["Hope NGO"]
    s.save_user("a@a.rw", {"salt": "1", "hash": "y", "role": "farmer", "approved": True, "created_at": "2027"})      # the same address again
    assert cu.mine(s, "a@a.rw") == [] and cu.open_project(s, "a@a.rw", pa["id"]) is None


def test_there_is_always_a_manager(two):
    s, a, *_ = two
    for work in (lambda: cu.remove(s, "a@a.rw", a, "a@a.rw"), lambda: cu.change_role(s, "a@a.rw", a, "a@a.rw", "reader")):
        with pytest.raises(cu.Refused):
            work()
    cu.join(s, "a2@a.rw", cu.invite(s, "a@a.rw", a, "a2@a.rw", "reader"))
    with pytest.raises(cu.NotAllowed):
        cu.appoint(s, "own@x.rw", a, "a2@a.rw")             # there is still a manager
    cu.forget(s, "a@a.rw")
    cu.appoint(s, "own@x.rw", a, "a2@a.rw")
    assert cu.role(s, "a2@a.rw", a) == "manager"


# ---------------- plan ----------------
def test_limits_and_end_of_the_plan(two):
    s, a, _, pa, _ = two
    cu.set_plan(s, "own@x.rw", a, "Team", 2, 2, TODAY.isoformat())
    cu.join(s, "a2@a.rw", cu.invite(s, "a@a.rw", a, "a2@a.rw", "staff"))
    with pytest.raises(cu.Refused):
        cu.invite(s, "a@a.rw", a, "a3@a.rw", "staff")
    _project(s, "a2@a.rw", a, "Second")
    with pytest.raises(cu.Refused):
        _project(s, "a2@a.rw", a, "Third")
    cu.set_plan(s, "adm@x.rw", a, "Team", 9, 9, (TODAY - dt.timedelta(1)).isoformat())
    assert cu.open_project(s, "a2@a.rw", pa["id"]) and not cu.can_change(s, "a2@a.rw", cu.owner_of(a))
    with pytest.raises(cu.Refused):
        cu.save_project(s, "a2@a.rw", pa, pa["updated_at"])
    assert cu.advice(cu.usage(s, "a@a.rw", a))[0][0] == "bad"
    for who in ("a@a.rw", "agr@x.rw", None):                # nobody gives himself a plan
        with pytest.raises(cu.NotAllowed):
            cu.set_plan(s, who, a, "Organisation", 50, 50, "2099-01-01")


def test_two_people_at_the_same_time(two):
    s, a, _, pa, _ = two
    old = pa["updated_at"]
    s.save_project({**s.get_project(pa["id"]), "name": "Changed by somebody"})
    if s.get_project(pa["id"])["updated_at"] == old:        # the clock of this storage counts seconds
        s.save_record({**s.get_project(pa["id"]), "updated_at": "2099"}, old)
    with pytest.raises(FarmChanged):
        cu.save_project(s, "a@a.rw", {**pa, "name": "Mine"}, old)


def test_give_an_own_project(two):
    s, a, b, *_ = two
    s.save_record({"id": "mine", "name": "Mine", "owner": "a@a.rw", "shared_with": ["b@b.rw"], "data": {"kind": "workspace", "state": {}}, "updated_at": "T1"})
    with pytest.raises(cu.NotAllowed):
        cu.give(s, "b@b.rw", "mine", b)                     # shared with B, but not a project of B
    with pytest.raises(cu.NotAllowed):
        cu.give(s, "a@a.rw", "mine", b)
    got = cu.give(s, "a@a.rw", "mine", a)
    assert got["owner"] == cu.owner_of(a) and got["shared_with"] == [] and s.list_kind("b@b.rw", "workspace") == []


# ---------------- quotations and invoices ----------------
def test_an_address_keeps_its_lines():
    assert cu.check_doc(_doc(buyer=" Hope  NGO\r\n\n Huye "))["buyer"] == "Hope NGO\nHuye"


def test_sums_by_hand():
    d = cu.check_doc(_doc(lines=[{"what": "A", "qty": 3, "price": 33.335}, {"what": "B", "qty": 1, "price": 0.005}, {"what": "", "qty": 0, "price": 0}], currency="USD", tax=18))
    t = cu.total(d)                                         # 100.005 -> 100.01 and 0.005 -> 0.01; 18 % of 100.02 = 18.0036
    assert t == {"lines": [100.01, 0.01], "net": 100.02, "tax": 18.0, "all": 118.02}
    assert cu.total(cu.check_doc(_doc())) == {"lines": [200_000], "net": 200_000, "tax": 36_000, "all": 236_000}
    assert cu.total(cu.check_doc(_doc(lines=[{"what": "A", "qty": 1, "price": 2.5}], tax=0)))["all"] == 3          # whole francs, half goes up


@pytest.mark.parametrize("bad", [{"lines": []}, {"lines": [{"what": "", "qty": 1, "price": 5}]}, {"lines": [{"what": "A", "qty": -1, "price": 5}]}, {"lines": [{"what": "A", "qty": 1, "price": "x"}]}, {"lines": [{"what": "A", "qty": float("nan"), "price": 1}]},
                                 {"currency": "XXX"}, {"tax": 80}, {"date": "x"}, {"due": "2020-01-01"}, {"type": "Letter"}])
def test_wrong_documents_are_refused(bad):
    with pytest.raises(cu.Refused):
        cu.check_doc(_doc(**bad))


def test_numbers_states_and_who_sees_them(two):
    s, a, b, *_ = two
    for who in ("a@a.rw", "agr@x.rw"):
        with pytest.raises(cu.NotAllowed):
            cu.make_doc(s, who, a, _doc())
    q1, q2 = cu.make_doc(s, "own@x.rw", a, _doc()), cu.make_doc(s, "own@x.rw", b, _doc())
    assert cu.documents(s, "a@a.rw", a) == []               # a draft is not shown
    with pytest.raises(cu.Refused):
        cu.set_state(s, "own@x.rw", q1["id"], "Accepted")   # not sent yet
    cu.set_state(s, "own@x.rw", q1["id"], "Sent")
    cu.set_state(s, "own@x.rw", q2["id"], "Sent")
    y = TODAY.year
    assert [d["number"] for d in cu.documents(s, "a@a.rw", a)] == [f"Q-{y}-001"] and [d["number"] for d in cu.documents(s, "b@b.rw", b)] == [f"Q-{y}-002"]
    with pytest.raises(cu.NotAllowed):
        cu.set_state(s, "b@b.rw", q1["id"], "Accepted")     # B answers a quotation of A
    cu.set_state(s, "a@a.rw", q1["id"], "Accepted")
    with pytest.raises(cu.Refused):
        cu.set_state(s, "a@a.rw", q1["id"], "Refused")
    i = cu.make_doc(s, "own@x.rw", a, _doc(type=cu.INVOICE))
    cu.set_state(s, "own@x.rw", i["id"], "Sent")
    with pytest.raises(cu.NotAllowed):
        cu.set_state(s, "a@a.rw", i["id"], "Paid")          # the customer cannot say "paid"
    assert [x[1:] for x in s.get_project(q1["id"])["data"]["doc"]["log"]] == [["Draft", "own@x.rw"], ["Sent", "own@x.rw"], ["Accepted", "a@a.rw"]]          # who did what
    assert cu.owed(cu.all_documents(s, "own@x.rw"))["RWF"] == {"sent": 236_000, "late": 0, "paid": 0}
    cu.set_state(s, "own@x.rw", i["id"], "Paid")
    assert cu.owed(cu.all_documents(s, "own@x.rw"))["RWF"]["paid"] == 236_000 and s.get_project(i["id"])["name"] == f"INV-{y}-001"
    with pytest.raises(cu.NotAllowed):
        cu.all_documents(s, "a@a.rw")


def test_the_owner_of_the_app_sees_numbers_not_projects(two):
    s, a, b, pa, _ = two
    rows = cu.customers(s, "own@x.rw")
    assert {r["name"] for r in rows} == {"Hope NGO", "Green Ltd"} and "secret" not in json.dumps(rows)
    assert cu.open_project(s, "own@x.rw", pa["id"]) is None
    with pytest.raises(cu.NotAllowed):
        cu.customers(s, "a@a.rw")


def test_pdf_of_a_long_document():
    import customers_pdf
    pypdfium2 = pytest.importorskip("pypdfium2")
    d = {**cu.check_doc(_doc(type=cu.INVOICE, lines=[{"what": f"Work number {i} " + "with many words " * 6, "unit": "day", "qty": 1.5, "price": 1000} for i in range(30)])), "state": "Sent", "number": "INV-2026-001"}
    pdf = pypdfium2.PdfDocument(io.BytesIO(customers_pdf.build(d)))
    text = " ".join(p.get_textpage().get_text_range() for p in pdf)
    assert len(pdf) == 4 and "INV-2026-001" in text and "53,100" in text and "EBM" in text and all(f"Work number {i} " in text for i in range(30))                # 3 lines of text each, 24 on a page


# ---------------- the page ----------------
import rights    # noqa: E402
from test_app_roles import _btn, _ok, db    # noqa: E402, F401
from test_workspace import _go, _make, _open    # noqa: E402


def test_a_team_works_on_the_page(db):    # noqa: F811
    for who in ("far@x.rw", "agr@x.rw"):
        rights.set_create(db, "own@x.rw", who, True)
    at = _open("far@x.rw", "org")
    at.text_input(key="or_new_name").set_value("Hope NGO")
    _ok(_btn(at, "Make the organisation").click().run())
    assert any("Hope NGO" in x.value for x in at.subheader)
    at.text_input(key="or_inv_mail").set_value("agr@x.rw")
    at.selectbox(key="or_inv_role").set_value("reader")
    _ok(_btn(at, "Make an invitation code").click().run())
    code = at.code[0].value
    assert not _ok(at.run()).code                           # shown once
    _make(_go(at, "projects"), "Wells")
    pid = at.session_state["pj"]["id"]
    _ok(at.checkbox(key=f"pj_give_sure_{pid}").check().run())
    _ok(at.button(key="pj_give").click().run())
    assert cu.is_org(db.get_project(pid)["owner"]) and cu.is_org(at.session_state["pj"]["owner"])
    _go(at, "boq").number_input(key="ci_area").set_value(321.0).run()
    _ok(at.button(key="pj_save_side").click().run())
    assert db.get_project(pid)["data"]["state"]["ci_area"] == 321 and cu.is_org(db.get_project(pid)["owner"])

    out = _open("coo@x.rw", "projects")                     # not in the team
    assert not [b for b in out.button if "pj_open" in str(b.key)] and list(_go(out, "boq").selectbox(key="pj_pick").options) == ["No project", "Test"]
    agr = _open("agr@x.rw", "org")
    agr.text_input(key="or_join_code").set_value(code)
    _ok(_btn(agr, "Join the organisation").click().run())
    _ok(agr.button(key=f"or_open_{pid}").click().run())
    assert _go(agr, "boq").number_input(key="ci_area").value == 321
    _go(agr, "projects")
    assert agr.button(key="pj_save").disabled
    _ok(agr.button(key="pj_save_side").click().run())
    assert any("cannot change this project" in e.value for e in agr.error)
    _ok(agr.button(key="pj_copy").click().run())
    assert agr.session_state["pj"]["owner"] == "agr@x.rw"


def test_the_owner_makes_a_quotation_on_the_page(db):    # noqa: F811
    oid = cu.create(db, "far@x.rw", "Hope NGO", "NGO", "Rwanda")["id"]
    cu.make_doc(db, "own@x.rw", oid, _doc())
    at = _open("own@x.rw", "org")
    _ok(at.radio(key="or_part").set_value("All customers").run())
    did = cu.all_documents(db, "own@x.rw")[0]["id"]
    _ok(at.button(key=f"or_hSent_{did}").click().run())
    far = _open("far@x.rw", "org")
    _ok(far.button(key=f"or_Accepted_{did}").click().run())
    assert cu.documents(db, "far@x.rw", oid)[0]["state"] == "Accepted"
    assert "or_part" not in far.session_state


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_page_without_an_account(db, lang):    # noqa: F811
    from test_app_roles import APP, AppTest
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["for"], at.query_params["lang"] = "org", lang
    _ok(at.run())
    assert not [t for t in at.text_input if str(t.key).startswith("or_")]
