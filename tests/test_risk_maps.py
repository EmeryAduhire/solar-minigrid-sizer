"""Risk and crop maps: complete data, right limits, sensible places, page in both languages."""
import csv

import numpy as np
import pytest

import areas
import build_risk_data
import map_view as mv
import risk_maps as rm
from test_areas import APP, AppTest


def _codes(country, *districts):
    return [c for c in rm.codes(country) if not districts or areas.info(c)["district"] in districts]


def test_every_area_has_complete_data():
    assert set(rm._all()) == set(areas._all()) == set(areas.index())
    assert len(rm.codes("Rwanda")) == 416 and len(rm.codes("Malawi")) == 432
    for c, r in rm._all().items():
        assert len(r["rain"]) == len(r["temp"]) == len(r["hot"]) == 12 and len(r["years"]) == 10, c
        assert abs(sum(r["rain"]) - np.mean(r["years"])) < 3, c                  # months and years tell the same story
        assert r["height"][1] <= r["height"][0] <= r["height"][2] and 0 <= r["steep"][1] <= r["steep"][0] <= 100, c
        assert 5 < min(r["temp"]) and max(r["temp"]) < 38 and all(h > t for h, t in zip(r["hot"], r["temp"])), c
        if r["soil"]:
            assert 3.5 < r["soil"]["ph"] < 9 and 97 <= sum(r["soil"][k] for k in ("clay", "sand", "silt")) <= 103, c


def test_known_places_come_out_right():
    """Facts from any atlas: the volcano north is high, cool and wet; the east is lower and drier; the Lower Shire is low and hot."""
    med = lambda cs, f: float(np.median([f(rm.record(c)) for c in cs]))          # noqa: E731
    north, east = _codes("Rwanda", "Musanze", "Burera"), _codes("Rwanda", "Nyagatare", "Kirehe")
    assert med(north, lambda r: r["height"][0]) > 1800 > 1600 > med(east, lambda r: r["height"][0])
    assert med(north, lambda r: sum(r["rain"])) > med(east, lambda r: sum(r["rain"])) + 150
    assert med(north, lambda r: np.mean(r["temp"])) < med(east, lambda r: np.mean(r["temp"])) - 2
    assert med(north, lambda r: r["slope"]) > med(east, lambda r: r["slope"])
    shire, hills = _codes("Malawi", "Nsanje (Malawi)", "Chikwawa (Malawi)"), _codes("Malawi", "Dedza (Malawi)", "Ntcheu (Malawi)")
    assert shire and hills and med(shire, lambda r: r["height"][0]) < 300 < 900 < med(hills, lambda r: r["height"][0])
    assert med(shire, lambda r: max(r["hot"])) > med(hills, lambda r: max(r["hot"])) + 3


def test_levels_follow_the_limits_on_the_page():
    assert [rm.level("drought", v) for v in (900, 899, 700, 699, 500, 499)] == [0, 1, 1, 2, 2, 3]
    assert [rm.level("rain", v) for v in (149, 150, 199, 200, 300)] == [0, 1, 1, 2, 3]
    assert [rm.level("heat", v) for v in (28.9, 29, 31, 33)] == [0, 1, 2, 3]
    import hazards
    assert rm.level("erosion", 10) == 4
    for v in (.1, .34, .35, .99, 1, 2.49, 2.5, 9):                             # same words as the farm page
        assert rm.LEVELS[rm.level("erosion", v)] == hazards.level(v)


def test_soil_factor_is_in_the_known_range():
    for c, r in rm._all().items():
        assert .005 < rm.soil_factor(r["soil"]) < .07, c
    assert rm.soil_factor({"sand": 20, "silt": 65, "clay": 15, "oc": 10}) > rm.soil_factor({"sand": 85, "silt": 5, "clay": 10, "oc": 10})
    assert rm.soil_factor(None) == .030


def test_crop_limits_are_those_of_fao():
    f = build_risk_data.DATA / "EcoCrop_DB.csv"
    if not f.exists():
        pytest.skip("the FAO table is only on the computer that builds the data")
    with f.open(encoding="latin-1", newline="") as h:
        db = {int(r["EcoPortCode"]): r for r in csv.DictReader(h)}
    assert set(rm.ECOCROP_CODE) == set(rm.CROPS)
    for name, (temp, rain, ph, months) in rm.CROPS.items():
        r = db[rm.ECOCROP_CODE[name]]
        num = lambda *k: tuple(float(r[x]) for x in k)                           # noqa: E731
        assert num("TMIN", "TOPMN", "TOPMX", "TMAX") == temp, name
        assert num("PHMIN", "PHOPMN", "PHOPMX", "PHMAX") == ph, name
        assert rain is None or num("RMIN", "ROPMN", "ROPMX", "RMAX") == rain, name
        if months < 12:
            assert float(r["GMIN"]) - 15 <= months * 30.4 <= float(r["GMAX"]) + 15, name


def test_crop_score_is_the_weakest_of_the_three():
    assert rm._fit(np.array([10, 14, 18, 25, 33, 40, 47, 60]), (10, 18, 33, 47)).round(2).tolist() == [0, .5, 1, 1, 1, .5, 0, 0]
    for country in ("Rwanda", "Malawi"):
        for crop in rm.CROPS:
            got = rm.crop_fit(crop, country)
            assert set(got) == set(rm.codes(country))
            for x in got.values():
                assert 0 <= x["score"] <= 1 and 0 <= x["fit"] <= 4 and bool(x["why"]) == (x["score"] < .8), (crop, x)
                assert (x["start"] is None) == (rm.CROPS[crop][3] == 12)
    # tea likes acid soil and cool wet hills; mango does not like the cold north
    tea, mango = rm.crop_fit("Tea", "Rwanda"), rm.crop_fit("Mango", "Rwanda")
    mean = lambda d, cs: np.mean([d[c]["score"] for c in cs])                     # noqa: E731
    assert mean(tea, _codes("Rwanda", "Nyaruguru", "Nyamagabe")) > mean(tea, _codes("Rwanda", "Nyagatare"))
    assert mean(mango, _codes("Rwanda", "Bugesera", "Kirehe")) > mean(mango, _codes("Rwanda", "Burera"))


@pytest.mark.parametrize("country,place,lang", [("Rwanda", "Musanze", "en"), ("Malawi", "Mangochi", "fr")])
def test_page_opens(country, place, lang):
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["for"], at.query_params["place"], at.query_params["lang"] = "risk", place, lang
    at.run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    n = 416 if country == "Rwanda" else 432
    count = next(d.value for d in at.dataframe if len(d.value) in (4, 5))
    assert sum(count.iloc[:, 1]) == n and at.radio(key="rk_group").value == list(mv.GROUPS)[0] and at.selectbox(key="rk_map").value == mv.FIRST
    at.radio(key="rk_group").set_value(list(mv.GROUPS)[1]).run()
    at.selectbox(key="rk_map").set_value("Soil erosion").run()
    assert not at.exception and sum(next(d.value for d in at.dataframe if len(d.value) == 5).iloc[:, 1]) == n
    at.radio(key="rk_group").set_value(list(mv.GROUPS)[0]).run()
    at.selectbox(key="rk_map").set_value(mv.CROP_MAP).run()
    assert not at.exception and not at.error
    count = next(d.value for d in at.dataframe if len(d.value) == 5)
    assert sum(count.iloc[:, 1]) == n and len(at.metric) in (4, 7)
