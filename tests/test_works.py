"""Canals, roads and earthworks. Compared with worked examples of FAO and with volumes counted by hand. No internet."""
import math
import pathlib

import numpy as np
import pytest
from test_terrain import RIVER, _valley, _words

import canal as ca
import earthwork as ew
import flood as fl
import gis_files as gf
import terrain as te
import works as wk

OFFS = np.arange(-20, 20.1, 2)


def _flat(n=3, high=100.0, across=0.0):
    return high + np.tile(OFFS * across, (n, 1))


# ---------------- water ----------------
def test_the_two_worked_examples_of_fao():
    c = ca.flow(.5, .4, 1.5, .03, .003)                     # answer of FAO: .300 m³/s at .68 m/s
    assert c["q"] == pytest.approx(.300, rel=.01) and c["v"] == pytest.approx(.68, rel=.01)
    c = ca.depth(1.5, .51, 1.5, .025, .002)                 # answer of FAO: .84 m deep, 1.0 m/s
    assert c["y"] == pytest.approx(.84, abs=.01) and c["v"] == pytest.approx(1.0, abs=.02)
    assert ca.slope_for(1.5, .51, 1.5, .025, 1.0) == pytest.approx(.002, rel=.03)


@pytest.mark.parametrize("d", [.6, 1.0, 1.5])
def test_pipes_agree_with_the_other_formula_of_hds5(d):
    """Form 1 (critical depth) at the flow of the submerged formula must give nearly the same water in front."""
    q, a, lo, hi = ca.pipe_flow(d), math.pi * d * d / 4, .01 * d, .9999 * d

    def part(y):
        t = 2 * math.acos(1 - 2 * y / d)
        return d * d / 8 * (t - math.sin(t)), d * math.sin(t / 2)
    for _ in range(60):
        m = (lo + hi) / 2
        A, T = part(m)
        lo, hi = (m, hi) if A ** 3 / T < q * q / 9.81 else (lo, m)
    A, _ = part(lo)
    front = (lo + (q / A) ** 2 / 19.62) / d + .0098 * (ca.KU * q / a / math.sqrt(d)) ** 2
    assert front == pytest.approx(1.2, abs=.02)


def test_pipes_are_enough_and_not_too_many():
    assert ca.pipes(.1) == (1, .6)
    for q in (1, 3, 8):
        n, d = ca.pipes(q)
        assert n * ca.pipe_flow(d) >= q
    assert ca.pipes(100) is None


def test_fast_and_slow_water_is_told():
    fast = ca.depth(1, 1, 1.5, .025, .01)
    slow = ca.depth(.02, .5, 1.5, .04, .0002)
    assert ca.checks(fast, .5, None)[0][0] == "bad" and ca.checks(slow, 1.0, None)[0][0] == "look"
    assert any("lost" in c[1] for c in ca.checks(slow, 1.0, .015))


# ---------------- volumes by hand ----------------
def test_trench_of_600_m3():
    q = ew.sections(OFFS, _flat(), np.full(3, 98.0), [(0, 0), (.5, 0)], 1, 1.5)          # 2 m deep, 1 m wide, sides 1:1 → (1 + 5) ÷ 2 × 2 = 6 m²
    v = ew.volumes(np.array([0, 50, 100.0]), q["cut"], q["fill"])
    assert v["cut_m3"] == pytest.approx(600, rel=1e-3) and v["fill_m3"] == 0
    assert q["width"] == pytest.approx([5, 5, 5], abs=.11)


def test_dam_of_1800_m3():
    q = ew.sections(OFFS, _flat(), np.full(3, 102.0), [(0, 0), (3, 0)], 1, 1.5)          # 6 m wide, 2 m high, 1.5:1 → (6 + 12) ÷ 2 × 2 = 18 m²
    assert ew.volumes(np.array([0, 50, 100.0]), q["cut"], q["fill"])["fill_m3"] == pytest.approx(1800, rel=1e-3)


def test_road_on_a_hillside():
    q = ew.sections(OFFS, _flat(across=.2), np.full(3, 100.0), [(0, 0), (3, 0)], 1, 1.5)  # two triangles: ½ × 3 × .6 ÷ (1 − .2 × slope)
    assert q["cut"][0] == pytest.approx(.9 / .8, rel=.01) and q["fill"][0] == pytest.approx(.9 / .7, rel=.01)
    assert not q["open"]


def test_a_hill_as_steep_as_the_fill_is_told():
    assert ew.sections(OFFS, _flat(across=.7), np.full(3, 100.0), [(0, 0), (3, 0)], 1, 1.5)["open"]


def test_earth_balance():
    v = ew.volumes(np.array([0, 100.0]), np.array([10, 10.0]), np.array([4, 4.0]), 1.1, .8)
    assert (v["borrow"], v["spoil"]) == (0, pytest.approx(1000 * .8 - 440 + 200))
    assert ew.volumes(np.array([0, 100.0]), np.zeros(2), np.array([4, 4.0]))["borrow"] == pytest.approx(440)


# ---------------- levels ----------------
def test_canal_steps_down_a_steep_slope():
    s = np.arange(0, 1001, 20.0)
    bed, drops = ew.canal_levels(s, 100 - .02 * s, .002, .5, .5)
    over = bed - (100 - .02 * s - .5)
    assert over.max() < .5 and over.min() >= -1e-9
    assert sum(d["m"] for d in drops) == pytest.approx(20 - 2, abs=.5)


@pytest.mark.parametrize("calm", [0, 60, 200])
def test_road_never_climbs_more_than_its_limit(calm):
    s = np.arange(0, 1001, 20.0)
    ground = 100 + 8 * np.sin(s / 60)
    assert np.abs(ew.grades(s, ew.road_levels(s, ground, .05, calm))).max() <= .05 + 1e-9


def test_flat_enough_ground_is_kept():
    s = np.arange(0, 501, 20.0)
    assert ew.road_levels(s, 50 + .03 * s, .08) == pytest.approx(50 + .03 * s)


def test_balance_makes_cut_and_fill_equal():
    s = np.arange(0, 601, 20.0)
    z = (100 + 2 * np.sin(s / 50))[:, None] + np.zeros(len(OFFS))
    w = wk.build(wk.Work(kind=wk.ROAD, steepest=.02), s, OFFS, z)
    v = w["vol"]
    assert abs(v["cut_m3"] - 1.1 * v["fill_m3"]) < .02 * v["cut_m3"]


# ---------------- survey files ----------------
def test_levelled_line_with_and_without_sides():
    p = ew.read_points(b"Chainage;Height;Offset\n0+000;100,0;0\n0+000;101,0;-10\n0+000;99,0;10\n0+040;98,0;0\n0+100;97,0;0\n")
    s, z = ew.along(p, 20, np.array([-10.0, 0, 10]), 0)
    assert p["kind"] == "along" and s[-1] == 100 and z[0].tolist() == [101, 100, 99]
    assert z[list(s).index(40.0)].tolist() == [99, 98, 97]
    p = ew.read_points(b"distance,height\n0,100\n50,99\n100,98\n")
    assert ew.along(p, 50, np.array([-10.0, 0, 10]), 10)[1][1].tolist() == [100, 99, 98]


def test_rwanda_grid_points_make_the_right_ground():
    tm = ew.SYSTEMS["Rwanda national grid (ITRF 2005 / TM Rwanda)"]
    e0, n0 = tm.xy(30.05, -1.95)
    rows = [f"{i},{e0 + x:.3f},{n0 + y:.3f},{1500 + .1 * x + .05 * y:.3f},p" for i, (x, y) in enumerate((x, y) for x in range(-50, 251, 50) for y in range(-50, 51, 25))]
    p = ew.read_points(("No,Easting,Northing,Elevation,Code\n" + "\n".join(rows)).encode(), tm)
    r = ew.route([tm.lonlat(e0, n0), tm.lonlat(e0 + 200, n0)], 20)
    z = ew.from_points(p, r, np.array([-20.0, 0, 20]))
    assert r.length == pytest.approx(200, rel=2e-4)
    assert z[:, 1] == pytest.approx(1500 + .1 * r.s, abs=.02)
    assert z[:, 0] - z[:, 2] == pytest.approx(2.0, abs=.02)     # going east, left is north and higher


@pytest.mark.parametrize("bad", [b"", b"a,b\n1,2\n3,4\n", b"distance,height\nx,y\nz,q\nr,t\n", b"easting,northing,height\n500000,4800000,1500\n500100,4800000,1500\n"])
def test_bad_survey_files_get_a_message(bad):
    with pytest.raises(ew.NoWork):
        ew.read_points(bad)


# ---------------- the whole design ----------------
def _line(kind=wk.CANAL, **k):
    pts = [(29.985, -2.0), (29.9955, -2.0)]                     # over the ridge, down to the river of the made land
    g = ew.around_line(pts, _valley)
    r = ew.route(pts, 20)
    offs = np.arange(-40, 41, 10.0)
    return wk.build(wk.Work(kind=kind, **k), r.s, offs, ew.from_grid(g, r, offs), r, g, [])


def test_the_river_of_the_made_land_is_found():
    pts = [(29.9975, -2.0), (30.0025, -2.0)]
    g = ew.around_line(pts, _valley)
    r = ew.route(pts, 20)
    got = ew.crossings(g, te.flow(g.z), r)
    main = max(got, key=lambda c: c["m2"])
    lon = te.place(RIVER, 0, 13)[1] if hasattr(te, "place") else 30.0
    assert abs(main["lon"] - lon) < .0003
    assert main["m2"] == pytest.approx(121 * 120 * g.size ** 2, rel=.1)


def test_canal_uphill_is_refused_in_words():
    w = _line()
    turned = wk.build(w["k"], w["s"], w["offs"], w["z"][::-1])
    up = w if w["mid"][-1] > w["mid"][0] else turned
    assert any("climb" in c[2] for c in wk.checks(up) if c[0] == "bad")


def test_more_doubt_gives_a_wider_range_around_the_answer():
    w = _line(wk.ROAD)
    a, b, c, d = wk.doubt(w, 1.0)
    assert a < w["vol"]["cut_m3"] < b and c < w["vol"]["fill_m3"] < d


def test_quantities_belong_to_the_design():
    w = _line(wk.ROAD, rock=.25, width=6, gravel=.15)
    q = {x["key"]: x["n"] for x in wk.quantities(w)}
    assert q["soil"] + q["rock"] == pytest.approx(w["vol"]["cut_m3"]) and q["rock"] == pytest.approx(.25 * w["vol"]["cut_m3"])
    assert q["gravel"] == pytest.approx(.9 * w["s"][-1])
    w = _line(wall="Concrete, cast in place", q=.2)
    c = w["water"]
    q = {x["key"]: x["n"] for x in wk.quantities(w)}
    assert q["lining"] == pytest.approx((c["b"] + 2 * c["high"] * math.sqrt(2)) * w["s"][-1])


def test_own_levels_are_used():
    w = _line(wk.ROAD, own=[(0, 1900.0), (100, 1910.0), (5000, 1910.0)])
    assert w["level"][0] == 1900 and w["level"][-1] == 1910
    assert any("more than your limit" in c[1] for c in wk.checks(_line(wk.ROAD, own=[(0, 1900.0), (50, 1930.0), (5000, 1930.0)])))


def test_a_larger_storm_needs_larger_pipes():
    w = _line(wk.ROAD)
    w["cross"] = [{"s": 100.0, "lon": 30, "lat": -2, "m2": 2e5, "way": 700, "fall": 60, "slope": 15, "more": False}]
    zone = fl.ZONES[list(fl.ZONES)[0]]
    a, b = wk.culverts(w, 60, zone, 80)[0], wk.culverts(w, 110, zone, 80)[0]
    assert a["q"] < b["q"] and a["n"] * ca.pipe_flow(a["d"]) <= b["n"] * ca.pipe_flow(b["d"])


def test_files_for_the_surveyor_say_the_same():
    import works_draw as dr
    import works_tab as wt
    w = _line(wk.ROAD)
    out = wk.setting_out(w)
    tm = gf.utm(w["epsg"])
    lon, lat = tm.lonlat(out[3]["East UTM (m)"], out[3]["North UTM (m)"])
    assert (lon, lat) == (pytest.approx(out[3]["Longitude"], abs=2e-7), pytest.approx(out[3]["Latitude"], abs=2e-7))
    assert out[3]["Ground (m)"] - out[3]["Design level (m)"] == pytest.approx(out[3]["Dig (m)"] - out[3]["Fill (m)"], abs=.011)
    text = dr.dxf(w).decode()
    assert text.startswith("0\nSECTION") and text.rstrip().endswith("EOF") and text.count("\nLINE\n") >= 4 * (len(out) - 1)
    shapes = gf.read_shapes("a.gpkg", gf.geopackage(wt.layers(w)))
    assert {"line", "area"} <= {x["type"] for x in shapes}


# ---------------- the page and the report ----------------
def _page(monkeypatch, line=((30.0, -2.0), (30.004, -2.002)), **query):
    from streamlit.testing.v1 import AppTest

    import terrain_tab as tt
    import works_tab as wt
    for f in (tt._raw, tt._yearly, wt._land, wt._crossings, wt._ground):
        f.clear()
    monkeypatch.setattr(te, "decode", lambda key: _valley(*key))
    monkeypatch.setattr(te, "fetch_raw", lambda z, x, y: (z, x, y))
    monkeypatch.setattr(fl, "yearly_max", lambda la, lo: {y: 40.0 + y % 7 * 5 for y in range(1985, 2026)})
    at = AppTest.from_file(str(pathlib.Path(te.__file__).with_name("app.py")), default_timeout=90)
    for k, v in {"for": "works", "place": "Huye", **query}.items():
        at.query_params[k] = v
    at.session_state["cw_line"] = [list(p) for p in line]
    at.run()
    return at


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_page_from_the_line_to_the_files(monkeypatch, lang):
    at = _page(monkeypatch, lang=lang)
    assert not at.exception, at.exception
    if at.error:                                            # the made land falls the other way
        at.toggle(key="cw_turn").set_value(True).run()
    assert not at.error, _words(at)[:600]
    at.toggle(key="cw_ready").set_value(True).run()
    assert not at.exception and not at.error and "not available" not in _words(at)
    at.radio(key="cw_kind").set_value(wk.ROAD).run()
    at.number_input(key="cw_c_soil").set_value(3000.0).run()
    assert not at.exception and not at.error
    assert (at.title[0].value == "🚧 Canals and roads") == (lang == "en")


def test_page_without_a_line_says_what_to_do(monkeypatch):
    at = _page(monkeypatch, line=())
    assert not at.exception and any("Press the line button" in x.value for x in at.info)


def test_canal_that_climbs_is_stopped(monkeypatch):
    seen = [bool(_page(monkeypatch, line=a).error) for a in (((30.0, -2.0), (30.004, -2.0)), ((30.004, -2.0), (30.0, -2.0)))]
    assert sorted(seen) == [False, True]


def test_report_has_all_pages():
    import pandas as pd

    import works_pdf
    import works_tab as wt
    w = _line(wk.ROAD)
    boq = pd.DataFrame([{"No.": 1, "Item": "Dig", "Unit": "m³", "Quantity": 5.0, "Price": 0.0, "Cost": 0}])
    pdf = works_pdf.build(w, boq, "Test", "", "Test", wt.SOURCES)
    assert pdf[:4] == b"%PDF" and pdf.count(b"/Type /Page ") + pdf.count(b"/Type /Page\n") >= 6
