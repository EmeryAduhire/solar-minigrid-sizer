"""Drawing and measuring on the map: right sizes, right place in the other pages, files that a GIS can open."""
import json

import pytest

import farm_map
import measure_map as mm
from test_areas import APP, AppTest


def _square(lat, lon, side_m):
    import math
    dy, dx = side_m / 110574, side_m / (111320 * math.cos(math.radians(lat)))
    return [[lon, lat], [lon + dx, lat], [lon + dx, lat + dy], [lon, lat + dy], [lon, lat]]


def _poly(ring):
    return {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [ring]}}


def test_sizes_are_right():
    shapes = mm.read([_poly(_square(-1.5, 29.63, 100)), {"geometry": {"type": "Point", "coordinates": [30, -2]}},
                      {"geometry": {"type": "LineString", "coordinates": _square(-1.5, 29.63, 100)[:3]}}])
    assert [s["name"] for s in shapes] == ["Shape 1", "Line 1"]
    assert abs(shapes[0]["m2"] - 10000) < 5 and abs(shapes[0]["m"] - 400) < .2 and abs(shapes[1]["m"] - 200) < .2
    assert mm.read(None) == [] and mm.size_text(9999) == "9,999 m²" and mm.size_text(25000) == "2.50 ha" and mm.length_text(1500) == "1.50 km"


@pytest.mark.parametrize("lat,lon", [(-1.5, 29.63), (-14.0, 33.8), (-16.9, 35.3)])
def test_against_the_exact_earth_shape(lat, lon):
    pyproj = pytest.importorskip("pyproj")
    ring = [(lon, lat), (lon + .004, lat + .001), (lon + .005, lat + .006), (lon - .001, lat + .004), (lon, lat)]
    a, p = pyproj.Geod(ellps="WGS84").polygon_area_perimeter(*zip(*ring))
    assert abs(farm_map.area_ha(ring) * 10000 / abs(a) - 1) < .005 and abs(farm_map.perimeter_m(ring) / p - 1) < .005


def test_files_can_be_opened_again():
    shapes = mm.read([_poly(_square(-14, 33.8, 80)), _poly(_square(-14.01, 33.8, 50))])
    shapes[0]["name"] = "A & B <plot>"
    for name, text in (("x.geojson", mm.geojson(shapes)), ("x.kml", mm.kml(shapes))):
        back = farm_map.read_parcels(name, text.encode())
        assert len(back) == 2 and [round(farm_map.area_ha(b["ring"]) * 1e4) for b in back] == [round(s["m2"]) for s in shapes], name
    assert json.loads(mm.geojson(shapes))["features"][0]["properties"]["area_m2"] == round(shapes[0]["m2"], 1)


def _open(monkeypatch, mode, drawings, **state):
    seen = []

    def st_folium(m, **k):
        seen.append(k)
        return {"all_drawings": drawings}
    monkeypatch.setattr(farm_map, "st_folium", st_folium)
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["for"], at.query_params["place"] = mode, "Musanze"
    for k, v in state.items():
        at.session_state[k] = v
    at.run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    return at, seen


@pytest.mark.parametrize("mode,switch,box,unit", [("boq", "ci_ms_on", "ci_area", 1), ("greenhouse", "gh_ms_on", "gh_area", 1)])
def test_drawn_size_goes_into_the_box(monkeypatch, mode, switch, box, unit):
    at, seen = _open(monkeypatch, mode, [_poly(_square(-1.5, 29.63, 40))], **{switch: True})
    assert seen and abs(at.number_input(key=box).value - 1600) <= 1
    at.number_input(key=box).set_value(777.0).run()                                # a typed size is not overwritten
    assert at.number_input(key=box).value == 777 and not at.exception


def test_no_map_is_loaded_until_asked(monkeypatch):
    at, seen = _open(monkeypatch, "boq", None)
    assert not seen and at.number_input(key="ci_area").value == 1000


def test_shapes_stay_when_visiting_another_page(monkeypatch):
    at, seen = _open(monkeypatch, "measure", [_poly(_square(-1.5, 29.63, 100))])
    at.button(key="go_boq").click().run()
    monkeypatch.setattr(farm_map, "st_folium", lambda m, **k: {"all_drawings": [_poly(_square(-1.51, 29.63, 50))]})
    at.button(key="go_measure").click().run()
    assert not at.exception and abs(float(at.metric[0].value.split(" ")[0].replace(",", "")) - 12500) <= 1      # the old shape and the new one
    at.button(key="ms_clear").click().run()
    assert abs(float(at.metric[0].value.split(" ")[0].replace(",", "")) - 2500) <= 1


def test_page_and_budget_button(monkeypatch):
    at, _ = _open(monkeypatch, "measure", [_poly(_square(-1.5, 29.63, 100)), _poly(_square(-1.51, 29.63, 50))])
    assert at.metric[0].value.replace(",", "")[:5] in ("12500", "12499", "12501")
    next(b for b in at.button if "BOQ" in b.label).click().run()
    assert not at.exception and at.session_state["f_mode"].endswith("BOQ") and abs(at.number_input(key="ci_area").value - 12500) <= 1
