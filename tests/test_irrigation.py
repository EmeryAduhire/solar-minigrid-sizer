"""Irrigation design: water need (Penman-Monteith), pipes, blocks, head, pump. Numbers are compared with other formulas and hand calculations."""
import math

import pytest

import farm_climate as fc
import irrigation as ir
from irrigation import Design


def make(method=ir.DRIP, **k):
    return ir.design(Design(method=method, **{**ir.NORMAL[method], **k}))


# ---------- water need ----------
def test_penman_monteith_against_the_example_of_fao56():
    """FAO-56 example 18 (Brussels, 6 July): ET0 = 3.9 mm/day; actual vapour pressure 1.409 kPa = dew point 12.05 °C."""
    assert fc.et0_day(50.8, 100, 21.5, 12.3, 12.05, 2.078, 22.07, 187) == pytest.approx(3.9, abs=.05)


def test_penman_monteith_moves_the_right_way():
    base = dict(lat=-2, height=1500, tmax=27, tmin=15, dew=14, wind2=2, sun_mj=18, doy=100)
    e = fc.et0_day(**base)
    assert fc.et0_day(**{**base, "wind2": 5}) > e and fc.et0_day(**{**base, "dew": 5}) > e
    assert fc.et0_day(**{**base, "sun_mj": 12}) < e and fc.et0_day(**{**base, "tmax": 31}) > e
    assert fc.et0_day(**{**base, "wind2": 0}) == fc.et0_day(**{**base, "wind2": .5})


def test_all_saved_places_use_both_methods():
    import places
    for name, at in places.SAVED.items():
        if at:
            c = fc.climate_normals(fc.saved_climate(*at)["history"])
            mm = [fc.month_et0(c, at[0], i) / fc.DAYS[i] for i in range(12)]
            assert "Penman-Monteith" in fc.et0_name(c) and all(2.5 < x < 8.5 for x in mm), (name, mm)
            assert mm[0] == pytest.approx((c["et0"][0] + fc.et0_month(at[0], c["tmax"][0], c["tmin"][0], c["tmean"][0], 0) / 31) / 2)


def test_old_climate_without_wind_still_works(musanze):
    lat, _, clim = musanze
    old = {k: v for k, v in clim.items() if k != "et0"}
    assert fc.et0_name(old) == "Hargreaves" and fc.month_et0(old, lat, 6) == fc.et0_month(lat, old["tmax"][6], old["tmin"][6], old["tmean"][6], 6)


def test_a_warmer_year_uses_more_water(musanze):
    lat, _, clim = musanze
    hot = fc.changed(clim, lat, rain=-20, warm=2)
    assert hot["rain_mm"][3] == pytest.approx(clim["rain_mm"][3] * .8)
    assert all(1.02 < b / a < 1.15 for a, b in zip(clim["et0"], hot["et0"]))
    assert fc.changed(clim, lat)["et0"] == clim["et0"]


def test_hardest_month(musanze):
    lat, _, clim = musanze
    dry = ir.month_need(clim, lat, 1.1, list(range(12)), True)
    free = ir.month_need(clim, lat, 1.1, list(range(12)), False)
    assert dry["net"] <= free["net"] and free["net"] == pytest.approx(1.1 * max(fc.month_et0(clim, lat, i) / fc.DAYS[i] for i in range(12)))


# ---------- pipes ----------
@pytest.mark.parametrize("q_m3h,d", [(2, 28), (8, 58), (20, 83), (50, 115), (120, 185)])
def test_friction_agrees_with_hazen_williams(q_m3h, d):
    q = q_m3h / 3600
    assert ir.friction(q, d) == pytest.approx(10.67 * q ** 1.852 / (150 ** 1.852 * (d / 1000) ** 4.8704), rel=.08)          # Hazen-Williams is a little low in small pipes


def test_friction_of_slow_water_is_poiseuille():
    q, d = 1e-6 * 2, .0138                                          # Re about 185
    assert ir.friction(q, 13.8) == pytest.approx(128 * ir.NU * q / (math.pi * ir.G * d ** 4), rel=1e-6)
    a, b = (ir.friction(x * math.pi / 4 * .0138 * ir.NU, 13.8) for x in (1999.9, 2000.1))
    assert a == pytest.approx(b, rel=.01)                           # no jump where the flow becomes turbulent


def test_line_with_outlets_agrees_with_christiansen():
    """60 sprinkler outlets with the same flow (exponent 0): loss = F × loss of the full flow. F from the published formula."""
    q, n = 1040 / 3.6e6, 20
    z = ir.line(30, n, 12, 80, 0, q, 30, 0)
    full = ir.friction(n * q, 80) * n * 12
    assert z["lost"] / full == pytest.approx(ir.christiansen(n, 1.8), rel=.03)
    assert ir.christiansen(10, 1.852) == pytest.approx(.402, abs=.002) and z["flow"] == pytest.approx(n * q)


def test_line_gives_the_wanted_average_and_follows_the_slope():
    q = 1.6 / 3.6e6
    flat = ir.feed([(166, 0)], .3, 13.8, q, 10, .5)
    up, down = (ir.feed([(166, s)], .3, 13.8, q, 10, .5) for s in (.02, -.02))
    for z in (flat, up, down):
        assert z["flow"] == pytest.approx(166 * q, rel=1e-3)
    assert up["inlet"] > flat["inlet"] > down["inlet"]
    both = ir.feed([(166, .02), (166, -.02)], .3, 13.8, q, 10, .5)
    assert both["flow"] == pytest.approx(332 * q, rel=2e-3) and up["inlet"] > both["inlet"] > down["inlet"]
    comp = ir.feed([(166, .02)], .3, 13.8, q, 10, .05)
    assert comp["uneven"] < up["uneven"] / 5


def test_pipe_table():
    assert ir.inside(110, 10) == pytest.approx(110 - 2 * 110 / 17) and ir.inside(25, 6) == 21
    assert ir.pipe_kg(110, 10) == pytest.approx(math.pi * .1035 * .00647 * 955, rel=.01)     # ring of 110 mm, wall 6.5 mm
    assert ir.nozzle_flow(4, 30) == pytest.approx(1040, rel=.01)


# ---------- FAO tables ----------
def test_furrow_table():
    assert ir.furrow_limits(0, "Clay", 50) == (100, 3.0) and ir.furrow_limits(.2, "Loam", 75) == (150, 2.5)
    assert ir.furrow_limits(-.5, "Sand", 50) == (75, 1.2) and ir.furrow_limits(.1, "Clay", 62.5) == (145, 3.0)
    l, s = ir.furrow_limits(.4, "Loam", 50)
    assert l == 130 and s == pytest.approx(1.6)


def test_every_crop_has_roots():
    assert {c for c in fc.CROPS if c not in ir.ROOTS} == set(ir.NOT_FAO)
    assert ir.adjusted_p(.5, 5) == .5 and ir.adjusted_p(.5, 10) == pytest.approx(.3) and ir.adjusted_p(.75, 1) == .8


# ---------- the whole design ----------
def test_drip_by_hand():
    """1 ha of vegetables, 100 × 100 m, ET0 4.5, calculated by hand on paper."""
    r = make(et0=4.5, kc=1.1, supply=100, lift=10, hours=8)
    net = 1.1 * 4.5 * 1.1
    assert r["net"] == pytest.approx(5.445) and r["gross"] == pytest.approx(net / .9)
    assert r["taw"] == pytest.approx(1000 * .13 * .5) and r["rate"] == pytest.approx(1.6 / .3)
    assert r["hours"] == pytest.approx(6.05 / 5.3333, rel=1e-3) and r["a_day"] == 7
    assert r["day_m3"] == pytest.approx(60.5, abs=.1)
    assert (r["lift"] if "lift" in r else r["d"].lift) + r["d"].supply * r["j"] + r["d"].station + max(r["need"]) == pytest.approx(r["head"])
    assert r["shaft"] == pytest.approx(9.81 * r["q_set"] * r["head"] / .55) and r["motor"] >= 1.15 * r["shaft"]
    assert r["kwh"] == pytest.approx(r["shaft"] / .85 * 7 * r["hours"], rel=1e-6)


@pytest.mark.parametrize("m", ir.METHODS)
@pytest.mark.parametrize("size", [(60, 40), (100, 100), (250, 160)])
@pytest.mark.parametrize("slope", [(0, 0), (.3, .5), (-.4, 0)])
def test_water_put_in_is_water_needed(m, size, slope):
    r = make(m, length=size[0], width=size[1], slope_l=slope[0], slope_w=slope[1], et0=5, hours=10)
    d = r["d"]
    given = r["q_set"] * 3600 * r["hours"] * r["turns"] / r["every"]            # m³ a day by the pump
    assert given == pytest.approx(r["day_m3"], rel=.17)                         # blocks have whole rows and outlets
    assert r["turns"] <= r["most"] and r["turns"] * r["together"] >= r["blocks"] == r["cols"] * r["down"]
    assert r["v"] <= d.v_max + 1e-9 and r["sub"]["v"] <= d.v_max * 1.01 and ir.friction(r["q_set"], r["main_d"]) * 100 <= d.j_max
    assert r["pn"] * 10.2 >= 1.3 * r["head"] > 0
    q = ir.quantities(r)
    assert all(x["Amount (USD)"] == pytest.approx(x["Quantity"] * x["Price (USD)"], rel=.02, abs=1) for x in q) and len(q) >= 9
    assert len(ir.timetable(r)) == r["turns"] and len(ir.steps(r)) >= 17
    assert max(x["Day"] for x in ir.timetable(r)) <= r["every"]


def test_a_long_field_is_cut_in_columns():
    a, b = make(length=100), make(length=400)
    assert b["cols"] > a["cols"] and b["lat"]["uneven"] <= .06


def test_steep_land():
    with pytest.raises(ir.NoDesign, match="steep"):
        make(slope_l=60, length=200)
    r = make(slope_w=15, width=200)
    assert next(c for c in r["checks"] if c["title"] == "Even watering")["level"] > 0
    assert next(c for c in make(slope_w=15, width=200, x=.02)["checks"] if c["title"] == "Even watering")["level"] == 0


def test_impossible_numbers_say_why():
    with pytest.raises(ir.NoDesign, match="Rain covers"):
        make(rain=9)
    with pytest.raises(ir.NoDesign, match="longer than"):
        make(hours=.5)
    with pytest.raises(ir.NoDesign, match="more than zero"):
        make(length=0)
    with pytest.raises(ir.NoDesign, match="no pump is needed"):
        make(lift=-80)


def test_checks_find_the_problems():
    level = lambda r, t: next(c["level"] for c in r["checks"] if c["title"] == t)          # noqa: E731
    assert level(make(source=2), "Flow of the water source") == ir.BAD and level(make(source=500), "Flow of the water source") == ir.OK
    assert level(make(), "Flow of the water source") == ir.LOOK                             # not known is not "good"
    assert level(make(suction=8), "Suction height") == ir.BAD and level(make(suction=1.5), "Suction height") == ir.OK
    assert make(altitude=0)["suction_max"] - make(altitude=2000)["suction_max"] == pytest.approx(2.2, abs=.2)
    s = make(ir.SPRINKLER, soil="Clay")
    assert level(s, "Rain speed of the sprinklers") == ir.BAD and level(s, "Overlap of the sprinklers") == ir.OK
    assert level(make(ir.SPRINKLER, row=18, out=18, hours=20), "Overlap of the sprinklers") == ir.BAD
    assert level(make(ir.FURROW, slope_l=2), "Slope of the furrows") == ir.BAD
    assert level(make(ir.FURROW, q=2.5, slope_l=.5), "Water in each furrow") == ir.BAD
    assert level(make(hours=6), "Hours of the pump") == ir.OK and level(make(hours=12), "Hours of the pump") == ir.LOOK
    r = make(interval=6, hours=8)
    assert level(r, "Days between waterings") == ir.LOOK
    assert [c["level"] for c in r["checks"]] == sorted((c["level"] for c in r["checks"]), reverse=True)
    assert all(c["next"] and c["why"] for c in r["checks"] if c["level"])                   # every problem says what to do


def test_compare_and_curve():
    r = make()
    rows = ir.compare(r["d"])
    assert [x["method"] for x in rows] == list(ir.METHODS) and rows[0]["head"] == pytest.approx(r["head"])
    assert rows[2]["day"] > rows[1]["day"] > rows[0]["day"]                                  # furrow needs most water, drip least
    c = ir.system_curve(r)
    q, h = min(c, key=lambda p: abs(p[0] - r["q_set"] * 3600))
    assert q == pytest.approx(r["q_set"] * 3600) and h == pytest.approx(r["head"]) and [y for _, y in c] == sorted(y for _, y in c)


def test_names_and_prices():
    assert [ir.block_name(k) for k in (0, 25, 26, 52)] == ["A", "Z", "AA", "BA"]
    r = make()
    a, b = (sum(x["Amount (USD)"] for x in ir.quantities(r, p)) for p in (None, {"dripline_m": .30}))
    assert b > a


def test_rectangle_of_a_drawn_field():
    a, b = ir.equal_rectangle([[(0, 0), (80, 60), (50, 100), (-30, 40)]])                    # 100 x 50 m, turned
    assert (a, b) == pytest.approx((100, 50))
    a, b = ir.equal_rectangle([[(0, 0), (100, 0), (0, 100)]])
    assert a * b == pytest.approx(5000)
    assert ir.equal_rectangle([[(1, 1), (1, 1), (1, 1)]]) == (0.0, 0.0)


# ---------- drawing, report and page ----------
@pytest.mark.parametrize("m", ir.METHODS)
def test_drawing_and_report(m):
    import irrigation_draw as dr
    import irrigation_pdf
    r = make(m, length=180, width=120)
    assert dr.picture(r)[:4] == b"\x89PNG" and dr.curve_picture(r)[:4] == b"\x89PNG"
    x = dr.dxf(r).decode("ascii")
    assert x.startswith("0\nSECTION") and x.endswith("0\nEOF\n") and x.count("\nCIRCLE\n") == r["blocks"] and "PRELIMINARY" in x
    pairs = x.strip().split("\n")
    assert len(pairs) % 2 == 0 and all(c.strip().isdigit() for c in pairs[::2])
    assert x.count("\n8\nLINES\n") == r["rows_block"] * r["blocks"]
    assert irrigation_pdf.build(r, ir.quantities(r), "Aug", "Test farm", -2, 30, "", "Hargreaves")[:4] == b"%PDF"


def page(**query):
    import pathlib
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(pathlib.Path(ir.__file__).with_name("app.py")), default_timeout=60)
    for k, v in {"for": "design", "place": "Huye", **query}.items():
        at.query_params[k] = v
    return at.run()


def words(at):
    return " ".join(str(x.value) for k in ("markdown", "caption", "error", "info", "header", "title", "subheader") for x in getattr(at, k))


def test_page_opens_and_follows_the_method():
    at = page()
    assert not at.exception and "Irrigation design" in words(at) and not at.error
    at.selectbox(key="id_method").set_value("Sprinkler").run()
    assert not at.exception and at.session_state.id_row == 12 and at.session_state.id_h0 == 30
    at.selectbox(key="id_method").set_value("Furrow").run()
    assert not at.exception and at.session_state.id_eff == 60
    at.selectbox(key="id_crop").set_value("Maize").run()
    assert not at.exception and at.session_state.id_root == 1.0


def test_page_says_why_a_design_is_impossible():
    at = page()
    at.number_input(key="id_hours").set_value(.5).run()
    assert not at.exception and any("longer than" in e.value for e in at.error)


def test_page_in_french():
    at = page(lang="fr")
    assert not at.exception and "irrigation" in words(at).lower()
