"""Official districts and sectors: finding a farm's sector, totals by sector and their privacy, the real page."""
import json

import pytest
from streamlit.testing.v1 import AppTest

import areas as rg
import coop
import farm_mgmt as fm
import farm_tables as ft
import manage_pdf
import places
import store as st_mod
from store import JsonStore, SupabaseStore
from test_app_roles import APP, _btn, _ok, db as app_db    # noqa: F401
from test_coop import _R


@pytest.fixture
def db(tmp_path):
    return JsonStore(tmp_path)


def _code(district, i=0):
    return list(rg.districts()[district].values())[i]


def _at(code):
    """A position well inside a sector."""
    ring = max(rg._all()[code]["polys"], key=lambda p: len(p[0]))[0]
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    pts = [(min(ys) + (max(ys) - min(ys)) * i / 12, min(xs) + (max(xs) - min(xs)) * j / 12) for i in range(1, 12) for j in range(1, 12)]
    return max((p for p in pts if (rg.locate(*p) or {}).get("code") == code), key=lambda p: rg.locate(*p)["border_m"])


def _farm(name="F", code=None, district="Musanze", kg=0, crop="Beans (bush)"):
    b = fm.new_book(name, district, -1.5, 29.63)
    if code:
        b["farm"].update(sector_code=code, place_how="hand", district=rg.info(code)["district"])
    b["plots"] = [{"id": "p", "name": "A", "area_m2": 10000}]
    pid = fm.add_plan(b, "S", "A", crop, 10000, __import__("datetime").date(2027, 3, 1), make_tasks=False)
    b["harvests"] = [{"id": "h", "date": "2027-06-01", "plan_id": b["crop_plans"][-1]["id"], "harvested_kg": kg}]
    return b


def _save(db, user, b):
    return ft.save(db, user, "farmer", {}, b, ft.boqs_of(b))


# ---------- the data ----------
def test_official_numbers():
    n = lambda c: (len({r["district"] for r in rg._all().values() if r["country"] == c}),      # noqa: E731
                   sum(r["country"] == c for r in rg._all().values()))
    assert n("Rwanda") == (30, 416) and n("Malawi") == (32, 432) and len(rg._all()) == len(rg.index()) == 3371
    assert {d for d in rg.districts() if rg.country(d) == "Rwanda"} == set(coop.DISTRICTS)
    for r in rg._all().values():
        for poly in r["polys"]:
            assert all(len(ring) >= 4 and ring[0] == ring[-1] for ring in poly)


def test_every_listed_town_is_in_its_district():
    for name, (lat, lon) in places.RWANDA.items():
        at = rg.locate(lat, lon)
        assert at and at["district"] == rg.district_name(name), (name, at)
    assert {rg.district_name(n) for n in places.RWANDA} == {d for d in rg.districts() if rg.country(d) == "Rwanda"}
    for name, pos in places.MALAWI.items():
        at = rg.locate(*pos)
        assert at and at["country"] == "Malawi", (name, at)
        own = rg.district_name(name)                        # the town can be in the separate City district
        assert own and at["district"] in (own, own.replace(" (", " City (")), (name, own, at)


def test_locate():
    at = rg.locate(-1.4996, 29.6340)
    assert at["district"] == "Musanze" and rg.info(at["code"])["sector"] == at["sector"]
    for bad in ((None, None), ("x", 1), (0, 0), (float("nan"), 29)):
        assert rg.locate(*bad) is None
    assert rg.district_name("Gasabo (Kigali)") == "Gasabo" and rg.district_name("Mangochi") == "Mangochi (Malawi)"
    assert rg.district_name("Nowhere") is None and "NISR" in rg.source(["Huye"]) and "WFP" not in rg.source(["Huye"])
    assert rg.info("nonsense") is None and rg.info(None) is None and rg.shape(None) is None


def test_sector_of_a_farm():
    b = fm.new_book("F", "Musanze", *_at(_code("Musanze")))
    assert rg.of_farm(b)["how"] == "position"
    lat, lon = _at(_code("Huye", 3))
    d = .0002
    b["plots"] = [{"area_m2": 900, "ring": [[lon - d, lat - d], [lon + d, lat - d], [lon + d, lat + d], [lon - d, lat + d], [lon - d, lat - d]]}]
    got = rg.of_farm(b)
    assert (got["code"], got["how"]) == (_code("Huye", 3), "plot")


# ---------- totals ----------
def test_totals_by_sector_and_my_farm_list(db):
    a, c = _code("Musanze"), _code("Musanze", 1)
    _save(db, "u@x.rw", _farm("One", a, kg=100))
    _save(db, "u@x.rw", _farm("Two", c, kg=50))
    _save(db, "u@x.rw", _farm("Old", None, "Gasabo (Kigali)"))
    _save(db, "u@x.rw", _farm("Bad", None))
    d = ft.totals_for(db, "u@x.rw", "farmer")
    assert [(r["District"], r["Farms"]) for r in d["districts"]] == [("Gasabo", 1), ("Musanze", 3)]
    assert {(r["District"], r["Sector"]): r["Actual harvest (kg)"] for r in d["sectors"]} == {
        ("Gasabo", "Not given"): 0, ("Musanze", rg.info(a)["sector"]): 100, ("Musanze", rg.info(c)["sector"]): 50,
        ("Musanze", "Not given"): 0}
    assert [f["Farm"] for f in d["farms"] if f["Sector"] == rg.info(a)["sector"]] == ["One"]
    assert "farms" not in ft.totals_for(db, "adm@x.rw", "admin") and "farms" not in ft.totals_for(db, "i@x.rw", "institution")


def test_one_farmer_cannot_be_found_by_subtracting(db):
    a, c, e = (_code("Musanze", i) for i in range(3))
    for i in range(6):
        _save(db, f"a{i}@x.rw", _farm("A", a, kg=10))
    for i in range(5):
        _save(db, f"c{i}@x.rw", _farm("C", c, kg=10))
    _save(db, "alone@x.rw", _farm("E", e, kg=777, crop="Carrot"))
    d = ft.totals_for(db, "i@x.rw", "institution")
    assert d["total"]["Actual harvest (kg)"] == 887
    # showing both big sectors would give 887 - 60 - 50 = 777, the one farmer's harvest
    assert [r["Sector"] for r in d["sectors"]] == [rg.info(a)["sector"]] and d["sectors_hidden"] == 2
    # the same for crops: beans alone would give the carrots away
    assert d["crops"] == [] and d["crops_hidden"] == 2
    assert len(ft.totals_for(db, "adm@x.rw", "admin")["sectors"]) == 3


def test_crops_count_the_same_farms_as_the_total(db):
    for i in range(5):
        _save(db, f"a{i}@x.rw", _farm("A", _code("Musanze"), kg=10))
    _save(db, "alone@x.rw", _farm("H", _code("Huye"), kg=777))             # Huye is hidden: one owner
    d = ft.totals_for(db, "i@x.rw", "institution")
    assert d["hidden"] == 1 and d["total"]["Actual harvest (kg)"] == 50 == d["crops"][0]["Actual harvest (kg)"]


def test_supabase_reads_sector_codes(monkeypatch):
    asked = []

    def get(url, params, **kw):
        asked.append((url, params))
        return _R(200, [{"id": f"f{i}", "code": "X"} for i in range(params["offset"], min(params["offset"] + 1000, 1200))])
    monkeypatch.setattr(st_mod.requests, "get", get)
    assert len(SupabaseStore("https://x.supabase.co", "k").farm_sectors()) == 1200
    assert asked[0][1]["select"] == "id,code:data->book->farm->>sector_code" and len(asked) == 2


# ---------- pages ----------
def _page(book=None, user=None):
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["for"], at.query_params["place"] = "manage", "Musanze"
    at.session_state["user"] = user
    if book:
        at.session_state["mg_book"], at.session_state["mg_sec"] = book, "🗺️ Plots & seasons"
    return _ok(at.run())


def test_choose_a_sector_on_the_page(app_db):    # noqa: F811
    at = _page(_farm())
    assert any("Not set yet" in i.value for i in at.info)
    key = next(s.key for s in at.selectbox if str(s.key).startswith("mg_loc_s_"))
    name, code = list(rg.districts()["Musanze"].items())[2]
    _ok(at.selectbox(key=key).set_value(name).run())
    _ok(_btn(at, "Use it").click().run())
    f = at.session_state["mg_book"]["farm"]
    assert (f["sector_code"], f["place_how"], f["district"]) == (code, "hand", "Musanze")
    assert any(name in s.value for s in at.success)


def test_drawn_plot_sets_the_sector_but_not_over_my_choice(app_db):    # noqa: F811
    lat, lon = _at(_code("Musanze", 4))
    ring = [[lon, lat], [lon + .0003, lat], [lon, lat + .0003], [lon, lat]]
    b = _farm()
    b["plots"][0]["ring"] = ring
    assert _page(b).session_state["mg_book"]["farm"]["sector_code"] == _code("Musanze", 4)
    b = _farm("F", _code("Huye"))
    b["plots"][0]["ring"] = ring
    at = _page(b)
    assert at.session_state["mg_book"]["farm"]["sector_code"] == _code("Huye")
    assert any("not in the one you chose" in w.value for w in at.warning)


def test_box_in_every_country_of_the_app_but_not_elsewhere(app_db):    # noqa: F811
    b = _farm()
    b["farm"].update(lat=-14.48, lon=35.26, district="Mangochi (Malawi)")
    at = _page(b)
    assert [s for s in at.subheader if "Official sector" in s.value]
    assert next(s for s in at.selectbox if str(s.key).startswith("mg_loc_d_")).value == "Mangochi (Malawi)"
    b = _farm()
    b["farm"].update(lat=-0.3, lon=36.07, district="Nakuru (Kenya)")
    at = _page(b)
    assert next(s for s in at.selectbox if str(s.key).startswith("mg_loc_d_")).value == "Nakuru (Kenya)"
    b = _farm()
    b["farm"].update(lat=5.6, lon=-0.2, district="Custom location")                 # Accra
    assert not [s for s in _page(b).subheader if "Official sector" in s.value]


def test_totals_page_with_map(app_db):    # noqa: F811
    _save(app_db, "far@x.rw", _farm("One", _code("Musanze"), kg=5))
    at = _ok(_btn(_page(user="far@x.rw"), "Show totals").click().run())
    assert any("By sector or area" in m.value for m in at.markdown)
    _ok(at.selectbox(key="mg_tot_d").set_value("Musanze").run())
    _ok(at.selectbox(key="mg_tot_m").set_value("Actual harvest (kg)").run())
    assert "NISR" in json.dumps([c.value for c in at.caption])


def test_pdf_with_sector(musanze):
    b = _farm("F", _code("Musanze"))
    assert manage_pdf.build(b, ft.boqs_of(b), [], __import__("datetime").date(2027, 2, 1))[:4] == b"%PDF"
