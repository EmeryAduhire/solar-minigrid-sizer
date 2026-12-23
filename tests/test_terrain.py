"""Terrain, catchment, flood and GIS files. No internet: the heights are made here and their right answers are known."""
import io
import math
import pathlib
import sqlite3
import struct
import zipfile

import numpy as np
import pytest

import farm_map
import flood as fl
import gis_files as gf
import terrain as te

INLAND = (.33, .96)


# ---------------- land with known answers ----------------
def _valley(zoom, x, y, more=0):
    """A tile of a made land: a river at the world column RIVER (zoom 13) runs south from the row TOP + 80; on the other side of that row it runs north."""
    k = 2 ** (13 - zoom)
    col, row = np.meshgrid((x * 256 + np.arange(256) + .5) * k, (y * 256 + np.arange(256) + .5) * k)
    far = np.abs(col - RIVER)
    ridge = np.where(far < 60, far, 120 - far)              # tops 60 cells beside the river; behind them the water goes away
    return 2000 - .05 * np.abs(row - TOP - 80 + more) + ridge


RIVER, TOP = te.world(-2.0, 30.0, 13)[0] // 1 + .5, te.world(-2.0, 30.0, 13)[1] // 1 - 200


@pytest.fixture(scope="module")
def land():
    return te.catchment(-2.0, 30.0, 100, _valley)


def test_catchment_of_a_made_valley_has_the_right_size(land):
    rows = 200 - 80 + 1                                     # from the head of the valley to the point
    want = rows * 120 * land["cell_m"] ** 2
    assert land["zoom"] == 13
    assert land["area_m2"] == pytest.approx(want, rel=.06)
    assert not land["edge"]
    assert land["length_m"] == pytest.approx(200 * land["cell_m"], rel=.35)


def test_ring_closes_and_has_the_same_area(land):
    ring = land["ring"]
    assert ring[0] == ring[-1]
    assert farm_map.area_ha(ring) * 1e4 == pytest.approx(land["area_m2"], rel=.01)


def test_the_way_ends_at_the_outlet_and_falls(land):
    assert land["way"][-1] == pytest.approx((land["lon"], land["lat"]))
    g, f = land["grid"], land["flow"]
    z = [f.filled[g.cell(la, lo)] for lo, la in land["way"]]
    assert all(b <= a + 1e-9 for a, b in zip(z, z[1:]))


def test_flow_gives_every_cell_a_way_out_and_counts_all():
    rng = np.random.default_rng(1)
    z = rng.random((60, 70)) * 30
    f = te.flow(z)
    out = f.down < 0
    assert f.cells.ravel()[out].sum() == z.size             # all the water leaves the map, nothing is lost or counted twice
    assert (f.filled >= z - 1e-12).all()
    assert out.sum() == 2 * 60 + 2 * 70 - 4


def test_a_hollow_is_filled_to_its_lowest_border():
    z = np.full((9, 9), 10.0)
    z[4, 4], z[4, 5:] = 1.0, 6.0
    f = te.flow(z)
    assert f.filled[4, 4] == 6.0
    assert f.down[4 * 9 + 4] == 4 * 9 + 5


def test_missing_heights_are_the_border_of_the_map():
    z = np.add.outer(np.arange(20.0), np.zeros(20))
    z[8:12, 8:12] = np.nan
    f = te.flow(z)
    assert f.cells.ravel()[(f.down < 0) & np.isfinite(z).ravel()].sum() == 400 - 16
    assert te.edge(z)[7, 9] and not te.edge(z)[4, 9]


def test_outline_keeps_corner_cells_together():
    m = np.zeros((6, 6), bool)
    m[1, 1] = m[2, 2] = m[3, 2] = True
    ring = te.outline(m)
    area = abs(sum(a[1] * b[0] - b[1] * a[0] for a, b in zip(ring, ring[1:]))) / 2
    assert ring[0] == ring[-1] and area == 3


def test_a_river_too_long_for_the_map_is_refused():
    with pytest.raises(te.NoTerrain):
        te.catchment(-2.0, 30.0, 300, lambda z, x, y: 1e6 - np.add.outer((y * 256 + np.arange(256.0)) * 2.0 ** (13 - z), np.zeros(256)) + 5 * np.abs((x * 256 + np.arange(256) + .5) * 2.0 ** (13 - z) - RIVER))


def test_a_large_river_nearby_is_shown(monkeypatch):
    c = te.catchment(-2.0, 30.0 + 55 * 360 / (256 * 2 ** 13), 100, _valley)          # near the top of the hill, 55 cells from the river
    assert c["area_m2"] < 1e6
    assert c["larger"] is None or c["larger"]["m2"] > 4 * c["area_m2"]


def test_streams_and_order(land):
    lines = te.streams(land, .05)
    assert lines and max(x["order"] for x in lines) >= 1
    assert all(len(x["line"]) > 1 and x["m"] > 0 for x in lines)


def test_contours_lie_at_their_height(land):
    lines = te.contours(land["grid"], 10, land["mask"])
    assert lines
    for ln in lines[:20]:
        lo, la = ln["line"][len(ln["line"]) // 2]
        assert te.height_at(land["grid"], la, lo) == pytest.approx(ln["h"], abs=4)


def test_slope_and_side_of_a_plane():
    z = np.add.outer(-np.arange(50.0), np.zeros(50)) * 10
    g = te.Grid(z, 13, int(te.world(0, 30, 13)[0]), int(te.world(0, 30, 13)[1]))
    assert te.slope_pct(g)[25, 25] == pytest.approx(1000 / g.size, rel=.01)
    side = te.aspect({"grid": g, "mask": np.ones((50, 50), bool)})
    assert side["South"] == pytest.approx(100)               # the land falls to the south, so it looks south


def test_reservoir_of_a_made_valley(land):
    """Cross-section: a V of 1 m up on each cell to both sides; the bed rises .05 m a cell. Volume = sum of h² over the cells upstream."""
    r = te.reservoir(land, 3)
    s = land["cell_m"]
    want = sum(max(3 - .05 * i, 0) ** 2 for i in range(60)) * s * s
    assert r["m3"] == pytest.approx(want, rel=.2)
    vol = [x["m3"] for x in r["curve"]]
    assert vol == sorted(vol) and vol[0] == 0
    w = te.dam(land, 3)
    assert w["m"] == pytest.approx(6 * s, rel=.45)
    assert not w["open"]
    want = 2 * sum((4 * h + 2.75 * h * h) * s / 50 for h in np.arange(0, 4, 1 / 50))        # the V goes 1 m up on each cell; the wall is 1 m higher than the water
    assert w["earth"] == pytest.approx(want, rel=.35)


def test_no_wall_where_the_land_beside_the_river_is_lower(land):
    import terrain_tab as tt
    top = {**land, "way": land["way"][:-1] + [(land["lon"], land["lat"])]}
    ridge = np.abs(np.arange(land["grid"].shape[1]) - land["col"]) * -1.0
    g = te.Grid(2000 + np.broadcast_to(ridge, land["grid"].shape).copy(), land["grid"].zoom, land["grid"].x0, land["grid"].y0)
    w = te.dam({**top, "grid": g, "outlet": 2000.0}, 3)
    assert w["open"] and w["m"] is None and w["earth"] is None
    assert "no valley" in tt._wall_words({"m3": 1.0}, w)[0]


def test_two_views_that_disagree_are_told(land):
    """From far the river is long, from near it is short: the answer must carry both sizes."""
    assert abs(land["area_m2"] / land["rough_m2"] - 1) < .1 if land["rough_m2"] else True
    c = te.catchment(-2.0, 30.0, 100, lambda z, x, y: _valley(z, x, y, 400 if z < 13 else 0))
    assert c["rough_m2"] and max(c["rough_m2"] / c["area_m2"], c["area_m2"] / c["rough_m2"]) > 1.25


# ---------------- own height files ----------------
@pytest.mark.parametrize("epsg", [4326, 3857])
def test_geotiff_there_and_back(epsg):
    z = np.arange(300.0).reshape(15, 20) + 1200.25
    z[3, 4] = np.nan
    got = gf.read_geotiff(gf.geotiff(z, 30.0 if epsg == 4326 else 3.34e6, -2.0 if epsg == 4326 else -2.2e5, .001 if epsg == 4326 else 30.0, epsg))
    assert np.array_equal(got["z"], z, equal_nan=True)
    g = te.FileGrid(got)
    lo, la = g.lonlat(7.5, 3.5)
    assert g.cell(float(la), float(lo)) == (7, 3)
    assert g.tif()[3] == epsg


def test_utm_file_gives_the_same_catchment(land):
    """The same valley as a file in UTM 36 S with cells of 20 m."""
    tm = gf.utm(32736)
    x0, y0 = tm.xy(30.0, -2.0)
    col, row = np.meshgrid(np.arange(200), np.arange(300))
    far = np.abs(col - 100)
    z = 2000 - .05 * np.abs(row - 80) + np.where(far < 60, far, 120 - far)
    g = te.FileGrid({"z": z.astype(float), "x0": x0 - 100.5 * 20, "y0": y0 + 250.5 * 20, "dx": 20.0, "dy": 20.0, "tm": tm})
    c = te.catchment_in(g, -2.0, 30.0, 50)
    assert c["area_m2"] == pytest.approx((250 - 80 + 1) * 120 * 400, rel=.06)
    assert farm_map.area_ha(c["ring"]) * 1e4 == pytest.approx(c["area_m2"], rel=.02)
    with pytest.raises(te.NoTerrain):
        te.catchment_in(g, 5.0, 30.0, 50)


def test_large_files_are_averaged():
    z = np.add.outer(np.arange(400.0), np.zeros(400))
    g = te.FileGrid({"z": z, "x0": 30.0, "y0": -2.0, "dx": .0001, "dy": .0001, "tm": None}, most=10_000)
    assert g.shape == (100, 100) and g.averaged == 4 and g.dx == pytest.approx(.0004)
    assert g.z[0, 0] == pytest.approx(1.5)


@pytest.mark.parametrize("bad", [b"no picture", b"II*\0"])
def test_bad_height_files_get_a_clear_message(bad):
    with pytest.raises(ValueError, match="GeoTIFF"):
        gf.read_geotiff(bad)


# ---------------- map systems and shape files ----------------
def test_utm_against_known_numbers():
    """Values of PROJ for WGS 84: 30.1 E, 1.95 S in UTM 36 S and in the national grid of Rwanda."""
    tm = gf.TM(30, 0, .9999, 500000, 5000000)
    assert tm.xy(30.1, -1.95) == pytest.approx((511124.4389, 4784400.5581), abs=.001)
    u = gf.utm(32736)
    for lo, la in ((30.1, -1.95), (35.9, -11.0), (33.0, 0.0)):
        assert u.lonlat(*u.xy(lo, la)) == pytest.approx((lo, la), abs=1e-9)


def test_foreign_map_systems_are_refused():
    with pytest.raises(ValueError, match="UTM"):
        gf.from_wkt('PROJCS["x",PROJECTION["Lambert_Conformal_Conic"]]')
    assert gf.from_wkt(gf.WGS84) is None


LAYERS = {"catchment": [{"type": "Polygon", "xy": [(30, -2), (30.1, -2), (30.1, -1.9), (30, -1.9)], "props": {"name": "Rivière é", "area_km2": 123.456}}],
          "rivers": [{"type": "LineString", "xy": [(30, -2), (30.05, -1.95)], "props": {"order": 2, "note": None}}], "point": [{"type": "Point", "xy": [(30, -2)], "props": {"height_m": 1500}}], "empty": []}


@pytest.mark.parametrize("name", ["a.zip", "a.gpkg"])
def test_shapes_there_and_back(name):
    data = gf.shapefile(LAYERS) if name.endswith("zip") else gf.geopackage(LAYERS)
    got = gf.read_shapes(name, data)
    assert {g["type"] for g in got} == {"area", "line"}
    a = next(g for g in got if g["type"] == "area")
    assert a["name"] == "Rivière é"
    assert {tuple(round(v, 9) for v in p) for p in a["ring"]} == {(30, -2), (30.1, -2), (30.1, -1.9), (30, -1.9)}
    assert farm_map.read_parcels(name, data)[0]["ring"]      # and the farm map accepts the same files


def test_shapefile_headers_are_right():
    z = zipfile.ZipFile(io.BytesIO(gf.shapefile(LAYERS)))
    assert "empty.shp" not in z.namelist()
    b = z.read("catchment.shp")
    assert struct.unpack(">i", b[:4])[0] == 9994 and struct.unpack(">i", b[24:28])[0] * 2 == len(b)
    assert struct.unpack("<i", b[32:36])[0] == 5
    x = z.read("catchment.shx")
    assert struct.unpack(">i", x[24:28])[0] * 2 == len(x)


def test_geopackage_tables():
    con = sqlite3.connect(":memory:")
    con.deserialize(gf.geopackage(LAYERS))
    assert con.execute("PRAGMA application_id").fetchone()[0] == 0x47504B47
    assert con.execute("SELECT COUNT(*) FROM gpkg_contents").fetchone()[0] == 3
    assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_strange_files_are_refused():
    for name in ("x.zip", "x.gpkg"):
        with pytest.raises(ValueError):
            farm_map.read_parcels(name, b"nothing useful")


# ---------------- rain and flood ----------------
def test_short_rain_against_measured_values_in_rwanda():
    """Demaree and Van de Vyver (2013), tables 3-5: rain of 1 hour, 10 years, from the rain of 24 hours."""
    for (_, _, _, row), hour in zip(fl.STATIONS, (43.4, 47.3, 56.3)):
        assert fl.depth(row[10], 1, INLAND) == pytest.approx(hour, rel=.02)


def test_worked_example_of_trrl_706():
    assert fl.depth(94, 1.44, INLAND) == pytest.approx(69.9, abs=.2)
    assert fl.area_factor(1.44, 10) == pytest.approx(.89, abs=.005)
    assert fl.area_factor(1.15, 10) == pytest.approx(.88, abs=.005)


def test_station_line_fits_the_table_between_its_ends():
    for _, _, _, row in fl.STATIONS:
        for y in (5, 10, 20):
            assert fl.station_rain(row, y) == pytest.approx(row[y], abs=.3)
    assert fl.near_station(-2.48, 29.77)[0] == "Rubona"
    assert fl.near_station(5, 38) is None


def test_gumbel_and_runoff():
    assert fl.gumbel([80 - 25 / math.sqrt(2) * math.sqrt(1), 80 + 25 / math.sqrt(2)], 25) == pytest.approx(80 + 2.0438 * 25, rel=.001)
    assert fl.runoff(80, 78) == pytest.approx((80 - .2 * 71.641) ** 2 / (80 + .8 * 71.641), rel=1e-4)
    assert fl.runoff(5, 60) == 0


def test_curve_number_is_the_mean_and_wet_soil_is_higher():
    mix = {"Forest, dense": 50, "Bare soil": 50}
    assert fl.curve_number(mix, "B") == pytest.approx((55 + 86) / 2)
    assert fl.curve_number(mix, "B", True) > fl.curve_number(mix, "B")
    with pytest.raises(fl.NoFlood):
        fl.curve_number({}, "B")


def _case(**k):
    return fl.Case(**{"area_m2": 5e6, "length_m": 4000, "drop_m": 200, "slope_pct": 15, "p24": 80, "zone": INLAND, "cn": 78, **k})


def test_storm_has_its_design_rain_for_every_duration():
    rain = fl.storm(80, INLAND, .25)
    assert sum(rain) == pytest.approx(80)
    for n in (1, 2, 4, 8, 16):
        best = max(sum(rain[i:i + n]) for i in range(len(rain) - n + 1))
        assert best == pytest.approx(fl.depth(80, n * .25, INLAND), rel=.001)


def test_hydrograph_keeps_all_the_water():
    f = fl.flood(_case())
    assert sum(f["q"]) * f["step"] * 3600 == pytest.approx(f["volume"], rel=1e-6)
    assert f["volume"] == pytest.approx(f["runoff"] / 1000 * 5e6)
    assert f["peak"] < .208 * 5 * f["runoff"] / (f["step"] / 2 + .6 * f["tc"])                 # a storm of 24 hours is flatter than one block of rain


def test_flood_goes_the_right_way():
    base = fl.flood(_case())["peak"]
    assert fl.flood(_case(p24=100))["peak"] > base
    assert fl.flood(_case(cn=60))["peak"] < base
    assert fl.flood(_case(tc=3))["peak"] < base
    lo, hi = fl.spread(_case())
    assert lo < base < hi
    assert fl.risk(50, 25) == pytest.approx(.3965, abs=.001)


def test_yearly_max_reads_full_years(monkeypatch):
    import datetime as dt

    import farm_climate as fc
    days = {}
    for y in range(2000, 2021):
        for i in range(365):
            d = dt.date(y, 1, 1) + dt.timedelta(i)
            days[d.strftime("%Y%m%d")] = float(30 + y - 2000) if i == 100 else 1.0
    for i in range(300):
        days[(dt.date(2020, 1, 1) + dt.timedelta(i)).strftime("%Y%m%d")] = -999.0
    monkeypatch.setattr(fc, "_get", lambda url, params: {"properties": {"parameter": {"PRECTOTCORR": days}}})
    got = fl.yearly_max(-2, 30, 2000, 2020)
    assert 2020 not in got and got[2005] == 35.0


# ---------------- the page and the report ----------------
def _page(monkeypatch, **query):
    from streamlit.testing.v1 import AppTest

    import terrain_tab as tt
    tt._raw.clear()
    tt._catchment.clear()
    monkeypatch.setattr(te, "decode", lambda key: _valley(*key))
    monkeypatch.setattr(te, "fetch_raw", lambda z, x, y: (z, x, y))
    monkeypatch.setattr(fl, "yearly_max", lambda la, lo: {y: 40.0 + y % 7 * 5 for y in range(1985, 2026)})
    at = AppTest.from_file(str(pathlib.Path(te.__file__).with_name("app.py")), default_timeout=90)
    for k, v in {"for": "terrain", "place": "Huye", **query}.items():
        at.query_params[k] = v
    at.run()
    assert not at.exception
    at.session_state["te_to"] = (-2.0, 30.0)
    at.run()
    return at


def _words(at):
    return " ".join(str(x.value) for k in ("title", "header", "subheader", "markdown", "caption", "info", "warning", "error") for x in getattr(at, k))


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_page_from_the_river_to_the_files(monkeypatch, lang):
    at = _page(monkeypatch, lang=lang)
    assert not at.exception and not at.error, _words(at)[:500]
    at.toggle(key="te_ready").set_value(True).run()
    assert not at.exception and not at.error
    assert "not available" not in _words(at)
    assert (at.title[0].value == "⛰️ Terrain and catchment") == (lang == "en")


def test_page_says_when_the_heights_do_not_come(monkeypatch):
    at = _page(monkeypatch)
    import terrain_tab as tt

    def broken(*a):
        raise OSError("no internet")
    tt._catchment.clear()
    tt._raw.clear()
    monkeypatch.setattr(te, "fetch_raw", broken)
    at.session_state["te_to"] = (-2.01, 30.0)
    at.run()
    assert not at.exception
    assert any("could not be read" in e.value for e in at.error)


def test_report_has_all_pages(land):
    import terrain_pdf
    import terrain_tab as tt
    lines = te.streams(land, .05)
    f = fl.flood(_case())
    f |= {"years": 25, "table": [{"a": 1, "b": 2, "c": 3, "d": 4, "e": 5}], "lo": 1, "hi": 2}
    pdf = terrain_pdf.build(land, lines, 10, f, te.reservoir(land, 3), te.dam(land, 3), tt.facts(land, lines, te.aspect(land)), tt.SOURCES, "Test", "")
    assert pdf[:4] == b"%PDF" and pdf.count(b"/Type /Page ") + pdf.count(b"/Type /Page\n") >= 5
    la = tt.layers(land, lines, 10, te.reservoir(land, 3), te.dam(land, 3))
    assert {"catchment", "rivers", "contours", "lake", "wall", "point", "longest_way"} <= set(la)
    assert len(gf.read_shapes("a.gpkg", gf.geopackage(la))) > 5


def test_measured_shapes_as_gis_files():
    import measure_map as mm
    shapes = [{"name": "Field", "kind": "area", "ring": [(30, -2), (30.01, -2), (30.01, -1.99)], "m2": 5.0, "m": 6.0}, {"name": "Pipe", "kind": "line", "ring": [(30, -2), (30.01, -2)], "m2": 0, "m": 1113.0}]
    got = gf.read_shapes("a.zip", gf.shapefile(mm.gis_layers(shapes)))
    assert {(g["name"], g["type"]) for g in got} == {("Field", "area"), ("Pipe", "line")}


def test_the_border_goes_to_the_map_beside_its_layer_menu(monkeypatch, land):
    """Added to the map after its layer menu, a layer breaks the script of the map and the map has no height."""
    import streamlit as st

    import terrain_tab as tt
    seen = {}
    monkeypatch.setattr(farm_map, "st_folium", lambda m, **k: seen.update(m=m, **k) or {})
    monkeypatch.setattr(st, "session_state", type("S", (dict,), {"__getattr__": dict.__getitem__})(te_lat=-2.0, te_lon=30.0))
    tt._show_map(land)
    names = [type(x).__name__ for x in seen["m"]._children.values()]
    assert "LayerControl" in names and "FeatureGroup" not in names
    assert len(seen["feature_group_to_add"]._children) >= 4
