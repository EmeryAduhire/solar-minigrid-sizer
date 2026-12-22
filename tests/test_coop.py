"""Cooperatives: estimate, accounts, member farms, rights, saving, profiles, reports, and the real page."""
import datetime as dt
import io
import json

import openpyxl
import pytest

import coop
import coop_pdf
import coop_tab
import farm_mgmt as fm
import farm_tables as ft
import store as st_mod
from store import FarmChanged, JsonStore, SupabaseStore, TablesMissing
from test_app_roles import APP, _btn, _has, _ok, db as app_db    # noqa: F401
from streamlit.testing.v1 import AppTest

TODAY = dt.date(2027, 2, 1)
BOSS = "coo@x.rw"


@pytest.fixture
def db(tmp_path):
    return JsonStore(tmp_path)


def _book():
    b = coop.new_book("Abahuje", "Musanze")
    b["members"] = [{"id": "m1", "name": "Ann", "phone": "0780", "email": "ann@x.rw", "status": "Active"},
                    {"id": "m2", "name": "Ann", "phone": "0781", "email": "", "status": "Active"},
                    {"id": "m3", "name": "Bob", "phone": "", "email": "bob@x.rw", "status": "Left"}]
    b["plantings"] = [{"id": "p1", "member_id": "m1", "season": "S1", "crop": "Cabbage", "area_ha": 1, "yield_t_ha": 20},
                      {"id": "p2", "member_id": "m2", "season": "S1", "crop": "Cabbage", "area_ha": 0.5, "yield_t_ha": None},
                      {"id": "p3", "member_id": "m3", "season": "S1", "crop": "Cabbage", "area_ha": 9, "yield_t_ha": 20}]
    return b


def _farm(db, owner, share, name="Farm", crop="Beans (bush)"):
    f = fm.new_book(name, "Musanze", -1.5, 29.6)
    f["plots"] = [{"id": "p", "name": "A", "area_m2": 10000}]
    fm.add_plan(f, "Season 2027B", "A", crop, 10000, dt.date(2027, 3, 1), make_tasks=False)
    return ft.save(db, owner, "farmer", {}, f, ft.boqs_of(f), shared_with=share)


def test_estimate_and_members_who_left():
    b = _book()
    est = coop.estimate(b)
    typ = coop.typical_yield("Cabbage")
    assert [r["Expected (kg)"] for r in est] == [20000, 0.5 * typ * 1000]
    assert [r["Member"] for r in est] == ["Ann", "Ann (0781)"]              # same name, still two people
    b["deliveries"] = [{"id": "d", "member_id": "m1", "season": "S1", "crop": "Cabbage", "qty_kg": 5000}]
    (row,) = coop.by_crop(b, est)
    assert row["Members"] == 2 and row["Area (ha)"] == 1.5 and row["Delivered (kg)"] == 5000


def test_member_farm_is_used_once_and_only_when_shared(db):
    b = _book()
    _farm(db, "ann@x.rw", [])                                               # not shared
    _farm(db, "stranger@x.rw", [BOSS])                                      # shared, but not a member
    _farm(db, "ann@x.rw", [BOSS], name="DEMO farm")                         # example data
    _farm(db, "bob@x.rw", [BOSS])                                           # left the cooperative
    assert coop.links(db, BOSS, b) == {}
    p = _farm(db, "ann@x.rw", [BOSS])
    linked = coop.links(db, BOSS, b)
    assert list(linked) == ["m1"] and len(linked["m1"]) == 1
    est = coop.estimate(b, linked)
    ann = [r for r in est if r["member_id"] == "m1"]
    assert [r["Crop"] for r in ann] == ["Beans (bush)"] and ann[0]["Area (ha)"] == 1 and ann[0]["From"] == coop.APP
    assert coop.replaced(b, linked) == 1
    db.save_farm({**p, "shared_with": []}, ft.rows(p["data"]["book"], ft.boqs_of(p["data"]["book"])))
    assert coop.links(db, BOSS, b) == {}                                    # sharing stopped


def test_accounts_and_store():
    b = _book()
    b["received"] = [{"id": "r", "item": "Urea", "qty": 100, "unit": "kg", "cost": 90000}]
    b["given"] = [{"id": "g1", "member_id": "m1", "item": "Urea", "qty": 80, "value": 80000, "repaid": 30000},
                  {"id": "g2", "member_id": "m3", "item": "Urea", "qty": 30, "value": 30000, "repaid": None}]
    b["deliveries"] = [{"id": "d1", "member_id": "m1", "crop": "Cabbage", "qty_kg": 1000, "price_kg": 100, "paid": 20000},
                       {"id": "d2", "member_id": None, "crop": "Cabbage", "qty_kg": 10, "price_kg": 100, "paid": 0}]
    acc = {r["Member"]: r for r in coop.accounts(b)}
    assert acc["Ann"]["Balance"] == 80000 - 50000 and acc["Ann"]["Meaning"] == "Cooperative owes member"
    assert acc["Bob"]["Balance"] == -30000                                  # left, but still owes
    assert acc["Ann (0781)"]["Meaning"] == "Settled"
    assert coop.inputs(b)[0]["Left"] == -10
    text = " ".join(coop.problems(b))
    assert "more was given out" in text and "1 lines have no member" in text
    t = coop.totals(b, coop.estimate(b))
    assert (t["members"], t["coop_owes"], t["members_owe"], t["delivered_kg"]) == (2, 30000, 30000, 1010)


def test_same_person_twice_is_flagged():
    b = _book()
    b["members"][1].update(phone="07 80", email="ANN@x.rw")
    assert len([p for p in coop.problems(b) if "written twice" in p]) == 2


def test_files():
    b = coop.demo_book("Huye", TODAY)
    assert coop.load(json.loads(json.dumps(b))) == b
    assert coop.load({"coop": {"name": "X"}, "members": []})["given"] == []
    for bad in ([], {}, {"farm": {}}, {"coop": {}, "members": "x"}, {"coop": {}, "members": [1]}):
        with pytest.raises(ValueError):
            coop.load(bad)


def test_who_may_save_and_open(db):
    b = _book()
    for role in ("farmer", "agronomist", "institution", None):
        with pytest.raises(ft.NotAllowed):
            coop.save(db, "x@x.rw", role, {}, b)
    p = coop.save(db, BOSS, "cooperative_manager", {}, b, shared_with=["two@x.rw", "far@x.rw"])
    assert db.list_farms(BOSS) == [] and [x["id"] for x in db.list_kind("two@x.rw", coop.KIND)] == [p["id"]]
    assert coop.load(coop.open_saved(db, "two@x.rw", "cooperative_manager", p["id"])["data"]["book"]) == ft.clean(b)
    for user, role in (("three@x.rw", "cooperative_manager"), ("far@x.rw", "farmer"), ("own@x.rw", "owner")):
        with pytest.raises(ft.NotAllowed):
            coop.open_saved(db, user, role, p["id"])
        with pytest.raises(ft.NotAllowed):
            coop.save(db, user, role, p, b)
    p2 = coop.save(db, "two@x.rw", "cooperative_manager", p, b, shared_with=[])
    assert p2["owner"] == BOSS and p2["shared_with"] == p["shared_with"]   # only the owner changes sharing
    with pytest.raises(FarmChanged):
        coop.save(db, BOSS, "cooperative_manager", p, b)
    f = _farm(db, BOSS, [])
    with pytest.raises(ft.NotAllowed):                                      # a farm is never overwritten by a cooperative
        coop.save(db, BOSS, "cooperative_manager", f, b)


def test_profiles(db):
    db.save_profile("ann@x.rw", coop.clean_profile({"full_name": " Ann U ", "phone": "0999", "sector": "Muhoza", "language": "xx"}))
    assert db.get_profiles(["ann@x.rw", "no@x.rw"]) == {"ann@x.rw": {"full_name": "Ann U", "phone": "0999", "district": None,
                                                                    "sector": "Muhoza", "language": None}}
    b, prof = _book(), db.get_profiles(["ann@x.rw"])
    assert coop.fill_from_profiles(b, {}, prof) == 0                        # no shared farm: nothing is copied
    assert coop.fill_from_profiles(b, {"m1": []}, prof) == 1
    assert b["members"][0]["sector"] == "Muhoza" and b["members"][0]["phone"] == "0780"
    assert len(set(coop.DISTRICTS)) == 30


def _pdf_text(monkeypatch, book, names):
    """All text drawn in the PDF."""
    seen = []
    from matplotlib.figure import Figure
    real = Figure.text
    monkeypatch.setattr(Figure, "text", lambda self, x, y, s, *a, **k: (seen.append(str(s)), real(self, x, y, s, *a, **k))[1])
    data = coop_pdf.build(book, coop.estimate(book), {}, TODAY, names)
    assert data[:4] == b"%PDF"
    return " ".join(seen)


def test_pdf_hides_names_unless_asked(monkeypatch):
    b = coop.demo_book("Musanze", TODAY)
    assert "Example member" not in _pdf_text(monkeypatch, b, False)
    full = _pdf_text(monkeypatch, b, True)
    assert "Example member A" in full and "DEMO" in full
    big = coop.new_book("Big $ coop")
    big["members"] = [{"id": f"m{i}", "name": f"Member {i} $x^", "status": "Active"} for i in range(150)]
    _pdf_text(monkeypatch, big, True)
    _pdf_text(monkeypatch, coop.new_book(), True)


def test_excel_has_no_formulas():
    b = _book()
    b["members"][0]["name"] = '=HYPERLINK("http://x")'
    wb = openpyxl.load_workbook(io.BytesIO(coop_tab._excel(b, coop.estimate(b))))
    cells = [c for ws in wb for row in ws.iter_rows() for c in row]
    assert not [c for c in cells if c.data_type == "f"] and any(str(c.value).startswith("=HYP") for c in cells)
    coop_tab._excel(coop.new_book(), [])


# ---------- Supabase calls ----------
class _R:
    def __init__(self, code, body):
        self.status_code, self.ok, self._b = code, code < 400, body

    def json(self):
        return self._b

    def raise_for_status(self):
        if not self.ok:
            raise st_mod.requests.HTTPError(str(self.status_code), response=self)


def test_supabase_record_and_profiles(monkeypatch):
    s, calls, ans = SupabaseStore("https://x.supabase.co", "k"), [], {}

    def call(kind):
        def f(url, **kw):
            calls.append((kind, url.rsplit("/v1/")[1], kw))
            return ans[kind]
        return f
    for k in ("get", "post", "patch"):
        monkeypatch.setattr(st_mod.requests, k, call(k))
    p = {"id": "c1", "updated_at": "T2"}
    ans.update(post=_R(201, [p]), patch=_R(200, [p]), get=_R(200, [{"email": "a@b.rw", "phone": "1"}]))
    assert s.save_record(p) == p and calls[-1][0] == "post"
    assert s.save_record(p, "T1") == p and calls[-1][2]["params"] == {"id": "eq.c1", "updated_at": "eq.T1"}
    ans["patch"] = _R(200, [])                                              # nobody has version T1 any more
    with pytest.raises(FarmChanged):
        s.save_record(p, "T1")
    assert s.get_profiles(["a@b.rw"])["a@b.rw"]["phone"] == "1" and calls[-1][2]["params"]["email"] == 'in.("a@b.rw")'
    assert s.get_profiles([]) == {}
    s.save_profile("a@b.rw", {"phone": "2"})
    assert calls[-1][1] == "farmer_profiles" and calls[-1][2]["json"]["email"] == "a@b.rw"
    ans.update(post=_R(404, {}), get=_R(404, {}))
    for f in (lambda: s.save_profile("a@b.rw", {}), lambda: s.get_profiles(["a@b.rw"])):
        with pytest.raises(TablesMissing):
            f()


# ---------- the real page ----------
def _page(user=None, book=None):
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["for"] = "coop"
    at.session_state["user"] = user
    if book:
        at.session_state["co_book"] = book
    return _ok(at.run())


def test_page_for_a_visitor(app_db):    # noqa: F811
    at = _ok(_btn(_page(), "Open the DEMO cooperative").click().run())
    for sec in coop_tab.SECTIONS:
        _ok(at.radio(key="co_sec").set_value(sec).run())
        assert at.session_state["co_book"]["members"][0]["name"] == "Example member A"
    assert not _has(at, "Save to my account")
    same = lambda b: {k: v if k in ("coop", "version") else [{f: x or None for f, x in r.items()} for r in v]     # noqa: E731
                      for k, v in b.items()}                                # an empty cell may be "" or None
    assert same(at.session_state["co_book"]) == same(coop.demo_book("Huye", dt.date.today()))    # looking changes nothing


def test_page_save_open_and_rights(app_db):    # noqa: F811
    at = _ok(_btn(_page(BOSS, _book()), "Save to my account").click().run())
    assert any("Saved" in x.value for x in at.success)
    again = _page(BOSS)
    _ok(next(b for b in again.button if b.label == "Open").click().run())
    assert again.session_state["co_book"]["coop"]["name"] == "Abahuje"
    _ok(_btn(again, "Sign out").click().run())
    assert "co_book" not in again.session_state and "co_project" not in again.session_state
    for user in ("far@x.rw", "own@x.rw"):
        assert not [b for b in _page(user).button if b.label == "Open"]
    assert not _has(_page("far@x.rw", _book()), "Save to my account")


def test_page_uses_shared_farm(app_db):    # noqa: F811
    _farm(app_db, "ann@x.rw", [BOSS])
    at = _page(BOSS, _book())
    assert any("1 with a farm in the app" in str(m.delta) for m in at.metric)


def test_profile_box(app_db):    # noqa: F811
    at = _ok(_btn(_page("far@x.rw"), "Show my profile").click().run())
    next(t for t in at.text_input if t.label == "Full name").set_value("Farmer One")
    _ok(_btn(at, "Save profile").click().run())
    assert app_db.get_profiles(["far@x.rw"])["far@x.rw"]["full_name"] == "Farmer One"
