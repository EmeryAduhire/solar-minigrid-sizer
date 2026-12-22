"""Stage 8: trees, soil protection, carbon by the simple IPCC method with its range, impact report."""
import datetime as dt
import io

import openpyxl
import pytest

import farm_mgmt as fm
import sustain as sn
import sustain_tab
from conftest import section
from test_app_roles import APP, AppTest, _ok, db    # noqa: F401

T = dt.date(2026, 12, 23)
TEN = T - dt.timedelta(days=3652.5)
ROWS, LINE = "Rows of trees between crops", "Trees in lines on the boundary (hedge, windbreak)"
FULL, REDUCED, _ = sn.TILL
LOW, MEDIUM, HIGH, MANURE = sn.INPUT
VOLC, OLD, *_ = sn.SOILS


def _tree(**more):
    return {"id": "t", "date": TEN.isoformat(), "species": "Grevillea", "system": ROWS, "planted": 1000, "alive": 880, "area_m2": 10000, **more}


def _soil(**more):
    return {"id": "s", "start": TEN.isoformat(), "area_m2": 10000, "till0": FULL, "input0": LOW, "till1": FULL, "input1": MEDIUM, **more}


def _book(**farm):
    b = fm.new_book("Hill farm", "Musanze", -1.5, 29.63)
    b["farm"].update(ipcc_zone=sn.ZONES[1], ipcc_soil=OLD, **farm)
    b["plots"] = [{"name": "A", "area_m2": 30000, "elevation_m": 1900}]
    b["trees"], b["soil_change"] = [_tree()], [_soil()]
    b["practices"] = [{"id": "a", "practice": "Terraces", "length_m": 100, "area_m2": 500}, {"id": "b", "practice": "Terraces", "length_m": 50, "area_m2": 500}]
    return b


def test_trees_by_hand():
    c = sn.tree_carbon(_tree(), T)
    assert c["co2"] == pytest.approx((3.61 + .89) * 10 * 44 / 12, rel=1e-3)                    # 1 ha, 880 trees as in the studies, ten years
    assert c["high"] == pytest.approx(c["co2"] * (1 + 1.96 * 3.6 / 4.5)) and c["low"] == 0      # the sites differ so much that zero is possible
    assert sn.tree_carbon(_tree(alive=440), T)["co2"] == pytest.approx(c["co2"] / 2)            # half the trees: half the carbon
    assert sn.tree_carbon(_tree(planted=9000, alive=8000), T)["co2"] == pytest.approx(c["co2"])  # more trees: never more carbon
    assert sn.tree_carbon(_tree(alive=5000), T)["co2"] == pytest.approx(c["co2"])               # more alive than planted: planted counts
    assert sn.tree_carbon(_tree(date="1980-01-01"), T)["years"] == 20


@pytest.mark.parametrize("bad", [{"alive": None}, {"area_m2": 0}, {"date": ""}, {"date": "2027-05-01"}, {"system": None}])
def test_missing_facts_give_no_carbon(bad):
    b = _book()
    b["trees"], b["soil_change"] = [_tree(**bad)], []
    c = sn.carbon(b, T)
    assert c["total"]["used"] == 0 and c["total"]["co2"] == 0 and c["left_out"] == 1


def test_soil_by_hand():
    c = sn.soil_carbon(_soil(), sn.ZONES[1], OLD, T)
    assert c["year"] == pytest.approx(47 * .83 * (1 - .92) / 20 * 44 / 12) and c["co2"] == pytest.approx(c["year"] * 10, rel=1e-3)
    assert c["low"] < 0 < c["co2"] < c["high"]                                                 # the margin of the factor is bigger than the gain
    assert sn.soil_carbon(_soil(input0=MEDIUM, input1=LOW), sn.ZONES[1], OLD, T)["co2"] == pytest.approx(-c["co2"])
    assert sn.soil_carbon(_soil(input1=LOW), sn.ZONES[1], OLD, T)["high"] == 0
    big = sn.soil_carbon(_soil(till1=REDUCED, input1=MANURE), sn.ZONES[1], VOLC, T)
    assert big["capped"] and big["year"] == pytest.approx(.8 * 44 / 12)
    assert sn.soil_carbon(_soil(), "", OLD, T) is None and sn.soil_carbon(_soil(), sn.ZONES[1], "", T) is None


def test_total_range_and_survival():
    b = _book()
    b["trees"].append(_tree(id="u", planted=500, alive=None))
    c, t = sn.carbon(b, T), sn.trees(b)
    assert c["total"]["co2"] == pytest.approx(c["trees"]["co2"] + c["soil"]["co2"]) and c["left_out"] == 1
    assert c["total"]["high"] - c["total"]["co2"] < (c["trees"]["high"] - c["trees"]["co2"]) + (c["soil"]["high"] - c["soil"]["co2"])
    assert (t["planted"], t["alive"], t["survival"]) == (1500, 880, .88)                       # trees nobody counted are not called alive or dead
    b["trees"][0]["alive"], b["trees"][0]["area_m2"] = 2000, 90000
    assert len(sn.problems(b, T)) == 2
    assert sn.practices(b) == [{"Practice": "Terraces", "Records": 2, "Land (m²)": 500, "Length (m)": 150}]


def test_zone_hint_and_goal():
    assert [sn.zone_hint(*x) for x in ((800, 500), (1300, 500), (2500, 0), (800, 1900), (None, None))] == [*sn.ZONES, None]
    b = _book()
    b["goals"] = [{"goal": "x", "measure": "Trees planted", "target": 2000, "achieved": 7}]
    assert fm.goal_progress(b, {})[0]["Achieved"] == 1000
    b["trees"] = []
    assert fm.goal_progress(b, {})[0]["Achieved"] == 7                                         # no records: the typed number stays


def test_excel_and_pdf():
    b = _book()
    wb = openpyxl.load_workbook(io.BytesIO(sustain_tab.workbook(b, T)))
    text = " ".join(str(c.value) for ws in wb for r in ws.iter_rows() for c in r)
    assert "not a carbon credit" in text and "Cardinael" in text and wb.sheetnames == ["Summary", "Trees", "Soil", "Land work", "Method"]
    assert sustain_tab.build_pdf(b, T)[:4] == b"%PDF"
    b["trees"] = [_tree(id=str(i)) for i in range(70)]                                         # many lines: next page, no crash
    assert sustain_tab.build_pdf(b, T)[:4] == b"%PDF"


@pytest.mark.parametrize("lang", ["en", "fr"])
@pytest.mark.parametrize("full", [True, False])
def test_pages(db, lang, full):    # noqa: F811
    b = _book() if full else {k: v for k, v in fm.new_book("Old", "Huye", -2.6, 29.74).items() if k not in ("trees", "practices", "soil_change")}
    at = AppTest.from_file(APP, default_timeout=60)
    for k, v in {"for": "manage", "lang": lang}.items():
        at.query_params[k] = v
    at.session_state["user"] = None
    at.session_state["mg_book"] = {**fm.new_book(), **b}
    _ok(at.run())
    _ok(section(at, "🌳 Trees & soil") or at)
    if full:
        assert at.session_state["mg_book"]["trees"][0]["alive"] == 880 and at.metric[2].value.startswith("88")
    _ok(section(at, "📄 Impact report") or at)
    assert bool(at.metric) == full
    if full:
        assert any(("not a carbon credit" if lang == "en" else "pas un crédit carbone") in w.value for w in at.warning)
