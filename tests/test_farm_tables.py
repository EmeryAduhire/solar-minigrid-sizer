"""Farm tables: rows match the SQL file, saving rights, old farms, totals and privacy, Supabase calls."""
import datetime as dt
import json
import pathlib
import re

import pytest

import auth
import farm_mgmt as fm
import farm_tables as ft
import store as st_mod
from store import FarmChanged, JsonStore, SupabaseStore, TablesMissing

SQL = (pathlib.Path(__file__).resolve().parents[1] / "supabase_farm_management.sql").read_text(encoding="utf8")


@pytest.fixture
def db(tmp_path):
    return JsonStore(tmp_path)


@pytest.fixture
def demo(musanze):
    lat, lon, clim = musanze
    b = fm.demo_book(clim, lat, lon, "Musanze", dt.date(2027, 2, 1))
    return b, ft.boqs_of(b, clim, lat)


def _farm(name="Farm", district="Musanze", fx=1400, income=140000):
    b = fm.new_book(name, district, -1.5, 29.6)
    b["farm"].update(currency="RWF", fx=fx)
    b["plots"] = [{"id": "p1", "name": "A", "area_m2": 10000}]
    b["income"] = [{"id": "i1", "date": "2027-05-01", "amount": income, "plan_id": ""}]
    fm.add_plan(b, "Season 2027B", "A", "Beans (bush)", 10000, dt.date(2027, 3, 1), make_tasks=False)
    return b


def _save(db, user, book, meta=None, role="farmer", **kw):
    return ft.save(db, user, role, meta or {}, book, ft.boqs_of(book), **kw)


def _sql_columns(table):
    body = re.search(rf"create table if not exists {table} \((.*?)\n\);", SQL, re.S).group(1)
    body = re.sub(r"--.*", "", body)
    parts = re.split(r",(?![^(]*\))", body)
    return {p.split()[0] for p in parts if p.split() and p.split()[0] != "primary"}


def test_rows_have_exactly_the_sql_columns(demo):
    b, boqs = demo
    for table, rs in ft.rows(b, boqs).items():
        extra = {"id", "owner_email", "updated_at"} if table == "farms" else {"farm_id"}
        spec = set(rs[0]) if rs else {"id", *ft.SPEC[table][1]}
        assert spec | extra == _sql_columns(table), table
        assert f"'{table}'" in SQL, f"{table} is not locked in the SQL file"


def test_rows_are_json_safe_and_ids_unique(demo):
    b, boqs = demo
    b["expenses"] += [{"date": "31/12/2027", "amount": float("nan")}, {"id": "z", "amount": "x"}, {"id": "z", "amount": 5}]
    rs = ft.rows(b, boqs)
    json.dumps(rs, allow_nan=False)
    for t in rs.values():
        assert len({r.get("id") for r in t}) == len(t)
    assert rs["farm_expenses"][2]["spent_on"] is None and rs["farm_expenses"][2]["amount"] is None


def test_saved_farm_opens_again_unchanged(db, demo):
    b, boqs = demo
    p = ft.save(db, "a@b.rw", "farmer", {}, b, boqs)
    assert db.get_project(p["id"])["data"]["book"] == ft.clean(b)
    again = ft.save(db, "a@b.rw", "farmer", p, b, boqs)
    assert again["id"] == p["id"] and len(db.farm_rows("farms")) == 1
    assert len(db.farm_rows("farm_tasks")) == len(b["tasks"])
    db.delete_project(p["id"])
    assert db.farm_rows("farms") == [] and db.farm_rows("farm_tasks") == []


def test_who_may_change_a_farm(db):
    b = _farm()
    p = _save(db, "a@b.rw", b, shared_with=["agro@x.rw", "coop@x.rw"])
    for user, role in [("x@y.rw", "farmer"), ("coop@x.rw", "cooperative_manager"), ("x@y.rw", "agronomist"),
                       ("boss@x.rw", "admin"), ("agro@x.rw", None)]:
        with pytest.raises(ft.NotAllowed):
            _save(db, user, b, p, role)
    p2 = _save(db, "agro@x.rw", b, p, "agronomist", shared_with=["friend@x.rw"])
    assert p2["owner"] == "a@b.rw" and p2["shared_with"] == ["agro@x.rw", "coop@x.rw"]      # only the owner shares
    p3 = _save(db, "a@b.rw", b, p2, shared_with=[])
    with pytest.raises(ft.NotAllowed):                         # sharing was stopped while the page was open
        _save(db, "agro@x.rw", b, p3, "agronomist")


def test_newer_version_is_not_overwritten(db):
    b = _farm()
    p = _save(db, "a@b.rw", b)
    _save(db, "a@b.rw", b, p)
    with pytest.raises(FarmChanged):
        _save(db, "a@b.rw", b, p)


def test_farm_list_and_old_farms(db):
    b = _farm("Old farm")
    del b["satellite"], b["disease_reports"]                   # saved before these sections existed
    old = db.save_project({"name": "Old farm", "owner": "a@b.rw", "shared_with": ["c@d.rw"],
                           "data": {"kind": "farm_book", "book": b}})
    db.save_project({"name": "Solar", "owner": "a@b.rw", "shared_with": [], "data": {}})
    assert [p["name"] for p in db.list_farms("a@b.rw")] == ["Old farm"] == [p["name"] for p in db.list_farms("c@d.rw")]
    assert "data" not in db.list_farms("a@b.rw")[0] and db.list_farms("x@y.rw") == []
    assert ft.refresh_all(db) == (1, [])
    assert db.get_project(old["id"]) == old                    # the farm itself did not change
    assert db.farm_rows("farms")[0]["district"] == "Musanze"


# ---------- totals ----------
def test_totals_and_privacy(db, demo):
    for i in range(5):
        _save(db, f"u{i}@x.rw", _farm(f"F{i}"))
    for i in range(5):
        _save(db, "same@x.rw", _farm(f"G{i}", "Huye", income=1400 * 999))        # 5 farms, 1 person
    ft.save(db, "u0@x.rw", "farmer", {}, *demo)
    al = ft.totals_for(db, "o@x.rw", "admin")
    assert al["total"]["Farms"] == 10 and [r["District"] for r in al["districts"]] == ["Huye", "Musanze"]
    assert al["districts"][1]["Income (USD)"] == 500 and al["districts"][1]["Land (ha)"] == 5
    ins = ft.totals_for(db, "i@x.rw", "institution")
    assert [r["District"] for r in ins["districts"]] == ["Musanze"] and ins["hidden"] == 1
    assert ins["total"]["Farms"] == 5 and ins["total"]["Income (USD)"] == 500                # Huye cannot be subtracted
    assert "@" not in json.dumps(ins) and "F1" not in json.dumps(ins)
    mine = ft.totals_for(db, "u1@x.rw", "farmer")
    assert mine["total"]["Farms"] == 1 and mine["hidden"] == 0
    assert ft.totals_for(db, "new@x.rw", "farmer")["total"] == {}
    with pytest.raises(ft.NotAllowed):
        ft.totals_for(db, "x@x.rw", None)


# ---------- roles ----------
def test_old_and_unknown_roles_are_farmers(db):
    db.save_user("a@b.rw", {"approved": True, "role": "user"})
    db.save_user("b@b.rw", {"approved": True, "role": "root"})
    assert auth.role_of(db, "a@b.rw") == auth.role_of(db, "b@b.rw") == "farmer"
    assert ft.scope("farmer") == ft.scope(None) == ft.scope("root") == "mine"


def test_admins_cannot_make_or_touch_admins():
    assert auth.can_manage("owner", "admin", "owner") and auth.can_manage("admin", "farmer", "agronomist")
    assert auth.can_manage("admin", "user")
    for args in [("admin", "farmer", "admin"), ("admin", "farmer", "owner"), ("admin", "owner"), ("admin", "admin", "farmer"),
                 ("agronomist", "farmer"), ("institution", "farmer"), (None, "farmer")]:
        assert not auth.can_manage(*args), args


# ---------- Supabase calls ----------
class _R:
    def __init__(self, code, body):
        self.status_code, self.ok, self._b = code, code < 400, body

    def json(self):
        return self._b

    def raise_for_status(self):
        if not self.ok:
            raise st_mod.requests.HTTPError(str(self.status_code), response=self)


def test_supabase_save_and_before_the_sql_was_run(monkeypatch):
    s, posts, answer = SupabaseStore("https://x.supabase.co/", "k"), [], {}
    p = {"id": "f1", "owner": "a@b.rw", "updated_at": "T2"}

    def post(url, **kw):
        posts.append((url.rsplit("/v1/")[1], kw["json"]))
        return answer.get(url.rsplit("/v1/")[1], _R(201, None))
    monkeypatch.setattr(st_mod.requests, "post", post)
    monkeypatch.setattr(st_mod.requests, "get", lambda url, **kw: _R(200, [{**p, "updated_at": "T1"}]))

    answer["rpc/save_farm"] = _R(200, {**p, "name": "ok"})
    assert s.save_farm(p, {"farms": []}, "T1")["name"] == "ok"
    assert posts == [("rpc/save_farm", {"p_project": p, "p_rows": {"farms": []}, "p_expected": "T1"})]
    answer["rpc/save_farm"] = _R(400, {"code": "P0001", "message": "farm_changed"})
    with pytest.raises(FarmChanged):
        s.save_farm(p, {}, "T1")
    answer["rpc/save_farm"] = _R(400, {"code": "22007", "message": "bad date"})
    with pytest.raises(st_mod.requests.HTTPError):
        s.save_farm(p, {}, "T1")
    posts.clear()
    answer["rpc/save_farm"] = _R(404, {"code": "PGRST202", "message": "no function"})
    assert s.save_farm(p, {}, "T1") == p and posts[-1] == ("app_projects", p)
    with pytest.raises(FarmChanged):
        s.save_farm(p, {}, "T0")


def test_supabase_reads(monkeypatch):
    s, asked = SupabaseStore("https://x.supabase.co", "k"), []

    def get(url, params, **kw):
        asked.append(params)
        if url.endswith("/farms"):
            return _R(404, {"code": "PGRST205"})
        if url.endswith("/farm_performance"):
            return _R(200, [{"id": i} for i in range(params["offset"], min(params["offset"] + params["limit"], 2300))])
        return _R(200, [{"id": "f1"}])
    monkeypatch.setattr(st_mod.requests, "get", get)
    assert len({r["id"] for r in s.farm_rows("farm_performance")}) == 2300
    with pytest.raises(TablesMissing):
        s.farm_rows("farms")
    asked.clear()
    assert s.list_farms("a@b.rw") == [{"id": "f1"}]
    assert asked[0]["owner"] == "eq.a@b.rw" and asked[1]["shared_with"] == 'cs.["a@b.rw"]'
    assert all(q["data->>kind"] == "eq.farm_book" for q in asked)
