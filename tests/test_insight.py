"""Insight maps: every country complete, every layer with date, source and limits, words that follow the numbers, honest impact test."""
import datetime as dt
import json
import re

import numpy as np
import pytest

import areas
import hazards
import i18n
import insight as ins
import map_view as mv
import market_prices as mp
import ndvi
import places
import risk_maps as rm
from test_areas import APP, AppTest

COUNTRIES = list(areas.CODES.values())
WEEK = [{"date": str(dt.date.today() + dt.timedelta(i)), "rain": 4.0, "tmax": 27.0} for i in range(7)]


@pytest.fixture(autouse=True)
def _forecast(monkeypatch):
    monkeypatch.setattr(hazards, "forecast_many", lambda p: [WEEK] * len(p))
    mv.st.cache_data.clear()


# ---------------- data of every country ----------------
@pytest.mark.parametrize("country", COUNTRIES)
def test_country_is_complete(country):
    codes = rm.codes(country)
    w = ins.watch(country)
    assert len(codes) >= 20 and set(w["areas"]) == set(codes) and w["from"] < w["to"] <= str(dt.date.today()) and len(w["years"]) == 6 and len(w["months"]) == 3
    seen = sum(ins.plants(c) is not None for c in codes) / len(codes)
    assert seen >= .7, seen
    for c in codes:
        a, r = w["areas"][c], rm.record(c)
        assert len(a["n"]) == 6 and all(v is None or 0 < v < 1 for v in a["n"]) and 0 <= a["r"] < 3000 and 0 <= a["u"] < 2000 and (a["f"] is None or 0 <= a["f"] <= 100), c
        assert len(r["rain"]) == len(r["temp"]) == 12 and 0 < sum(r["rain"]) < 4000 and 0 < np.mean(r["temp"]) < 36, c
    x = ndvi.saved(country)
    assert set(x["sectors"]) <= set(codes) and len(x["sectors"]) >= .7 * len(codes)
    outline = areas.unpack(areas.FOLDER / f"districts_{ins.CODE[country]}.json.gz")
    assert set(outline) == {areas.info(c)["district"] for c in codes}
    assert places.FIRST[country] in places.COUNTRIES[country] and places.MONEY[country][1] > 0
    lat, lon = places.COUNTRIES[country][places.FIRST[country]]
    assert areas.locate(lat, lon)["country"] == country == places.country(None, lat, lon)


def test_places_known_from_the_atlas():
    med = lambda d, f: float(np.median([f(rm.record(c)) for c in areas.index() if areas.info(c)["district"] == d]))      # noqa: E731
    rain, high, warm = (lambda r: sum(r["rain"])), (lambda r: r["height"][0]), (lambda r: np.mean(r["temp"]))
    assert med("Turkana (Kenya)", rain) < 600 < 1300 < med("Kakamega (Kenya)", rain)
    assert med("Mombasa (Kenya)", high) < 100 < 1700 < med("Nyandarua (Kenya)", high)
    assert med("Dar-es-salaam (Tanzania)", warm) > med("Njombe (Tanzania)", warm) + 5
    assert med("Afder (Ethiopia)", rain) < 600 < 1400 < med("Jimma (Ethiopia)", rain)
    assert med("Djibouti (Djibouti)", rain) < 300 and med("Kabale (Uganda)", high) > 1700


def test_rain_near_the_sea_is_not_spoiled():
    """The rain file has -9999 on the sea."""
    for d in ("Mombasa (Kenya)", "Lamu (Kenya)", "Pwani (Tanzania)", "Banadir (Somalia)"):
        for c in areas.districts()[d].values():
            assert min(rm.record(c)["rain"]) >= 0 and sum(rm.record(c)["rain"]) > 150, c


# ---------------- layers ----------------
@pytest.mark.parametrize("what", mv.ALL)
def test_every_layer_has_date_source_kind_and_limits(what):
    kind, source, about, limits = mv.INFO[what]
    assert kind in (mv.OBS, mv.FORE, mv.EST, mv.RULE) and source and about.endswith(".") and limits.endswith(".")
    assert (kind == mv.FORE) == ("forecast" in what)
    for country in ("Rwanda", "Kenya", "Djibouti"):
        x = mv.layer(country, what, "Maize")
        assert set(x["class"]) == set(x["text"]) == set(rm.codes(country)) and len(x["names"]) == len(x["colours"]) == len(x["notes"])
        assert all(c is None or 0 <= c < len(x["names"]) for c in x["class"].values()) and all(x["text"].values())
        assert re.search(r"20\d\d", mv.dates(country, what))


def test_a_silent_forecast_leaves_the_map_grey(monkeypatch):
    monkeypatch.setattr(hazards, "forecast_many", lambda p: 1 / 0)
    x = mv.layer("Rwanda", mv.FC_RAIN)
    assert set(x["class"].values()) == {None} and set(x["text"].values()) == {"The forecast is not answering now"}


def test_page_holds_all_results_and_is_safe():
    code = rm.codes("Burundi")[0]
    page = mv.page("Burundi", mv.FIRST, "", code, "en", "x")
    data = json.loads(re.search(r"const D=(.*?);\nconst esc", page, re.S)[1].replace("<\\/", "</"))
    assert "__DATA__" not in page and data["me"] == code and len(data["places"]) == len(rm.codes("Burundi")) and len(data["districts"]) == 42
    assert all(len(p["f"]) == len(data["facts"]) for p in data["places"]) and sum(data["count"]) + data["empty"] == len(data["places"])
    assert all(len(r) == 4 and r[3] for r in data["readings"].values()) and page.count("</script>") == 2


# ---------------- words follow the numbers ----------------
def _fake(monkeypatch, now, rain, normal=100, flood=0.0):
    code = rm.codes("Kenya")[0]
    monkeypatch.setitem(ins.watch("Kenya")["areas"], code, {"n": [.5, .5, .5, .5, .5, now], "w": .4, "r": rain, "u": normal, "f": flood})
    return code


@pytest.mark.parametrize("now,rain,normal,key,level", [
    (.38, 50, 100, "drought", 3), (.43, 70, 100, "drought", 2), (.43, 100, 100, "weak", 1), (.38, 100, 100, "weak", 2), (.38, 160, 100, "weak_wet", 2), (.5, 50, 100, "early", 2), (.5, 70, 100, "early", 1),
    (.5, 100, 100, "fine", 0), (.6, 100, 100, "fine", 0), (None, 100, 100, "unknown", None), (None, 40, 100, "unseen", 2), (.5, 2, 10, "fine", 0), (.38, 2, 10, "weak", 2)])
def test_reading(monkeypatch, now, rain, normal, key, level):
    assert ins.reading(_fake(monkeypatch, now, rain, normal)) == (key, level)


@pytest.mark.parametrize("now,rain,key,level", [(.1, 50, "dryland", 2), (.1, 70, "dryland", 1), (.05, 70, "dryland", 2), (.1, 100, "fine", 0)])
def test_dry_land_is_not_called_green(monkeypatch, now, rain, key, level):
    code = rm.codes("Kenya")[0]
    monkeypatch.setitem(ins.watch("Kenya")["areas"], code, {"n": [.1] * 5 + [now], "w": None, "r": rain, "u": 100, "f": None})
    assert ins.reading(code) == (key, level)


def test_very_wet_is_more_serious_on_land_that_floods(monkeypatch):
    monkeypatch.setattr(rm, "risks", lambda c: {"erosion": (0, 0), "drought": (0, 0)})
    assert ins.reading(_fake(monkeypatch, .5, 200)) == ("wet", 1)
    code = _fake(monkeypatch, .5, 200, flood=4.0)
    assert ins.reading(code) == ("wet", 2) and "4 %" in ins.extra(code)


def test_a_tiny_difference_on_dry_land_is_no_news(monkeypatch):
    code = rm.codes("Kenya")[0]
    monkeypatch.setitem(ins.watch("Kenya")["areas"], code, {"n": [.1] * 5 + [.085], "w": None, "r": 100, "u": 100, "f": None})
    assert ins.plants(code)["pct"] == -15 and ins.plants(code)["class"] == 2


@pytest.mark.parametrize("country", ["Rwanda", "Kenya", "Ethiopia"])
def test_the_list_starts_with_the_most_serious(country):
    lv = [ins.reading(c)[1] or 0 for c in ins.ranked(country)]
    assert lv == sorted(lv, reverse=True)
    g = ins.groups(country)
    assert sum(len(x["codes"]) for x in g) == sum(v > 0 for v in lv) and all(x["key"] not in ("fine", "unknown") for x in g)


# ---------------- impact ----------------
def test_impact_finds_a_real_change_and_not_a_common_one(monkeypatch):
    codes = list(rm.codes("Kenya"))
    rng = np.random.default_rng(1)
    base = {c: rng.uniform(.4, .6) for c in codes}
    years = ins.watch("Kenya")["years"]

    def world(gain):
        for c in codes:
            n = [base[c] + (.08 if y >= 2024 else 0) + rng.normal(0, .005) + (gain if c in codes[:5] and y >= 2024 else 0) for y in years]      # 2024 on: greener everywhere
            monkeypatch.setitem(ins.watch("Kenya")["areas"], c, {**ins.watch("Kenya")["areas"][c], "n": n})
        return ins.impact(codes[:5], codes[20:40], "Kenya", 2024)
    same, real = world(0), world(.05)
    assert same["project"] > .06 and not same["clear"] and abs(same["difference"]) < .01             # rain made all places greener: no effect of the project
    assert real["clear"] and .04 < real["difference"] < .06 and real["years_before"] == [y for y in years if y < 2024]
    assert ins.impact(codes[:5], codes[20:40], "Kenya", years[1]) is None and ins.impact(codes[:5], codes[20:23], "Kenya", 2024) is None


def test_similar_places_are_not_the_project():
    codes = list(rm.codes("Uganda"))[:3]
    assert not set(ins.similar(codes, "Uganda")) & set(codes)


# ---------------- prices ----------------
def test_prices_per_country():
    assert "Somalia" not in mp._all() and mp.crops("Eritrea") == [] and mp.currency("Eritrea") == ""
    for c in mp._all():
        assert mp.currency(c) == places.MONEY[c][0] and mp.crops(c)
        for crop in mp.crops(c):
            x = mp.latest(c, crop)
            assert x["price"] > 0 and x["markets"] >= 3
    assert mp.kind("Tanzania") == "Wholesale" and mp.kind("Kenya") == "Retail"
    usd = {c: mp.latest(c, "Maize (hybrid)")["price"] / places.MONEY[c][1] for c in ("Kenya", "Uganda", "Tanzania", "Ethiopia", "Burundi", "South Sudan")}
    assert all(.1 < v < 1.5 for v in usd.values()), usd                                             # one kilogram, not a bag of 100 kg


# ---------------- pages ----------------
@pytest.mark.parametrize("country,lang", [("Kenya", "en"), ("Ethiopia", "fr"), ("Somalia", "en")])
def test_every_part_opens_in_a_new_country(country, lang, monkeypatch):
    calm = [{"date": str(dt.date.today() + dt.timedelta(i)), "rain": 3.0, "chance": 50, "tmax": 24.0, "gust": 20.0, "dir": 90} for i in range(16)]
    monkeypatch.setattr(hazards, "forecast", lambda a, b: calm)                                     # a real warning is a red box too
    at = AppTest.from_file(APP, default_timeout=90)
    at.query_params["for"], at.query_params["place"], at.query_params["lang"] = "risk", places.FIRST[country], lang
    at.run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    assert at.selectbox(key="ui_country").value == country
    for key in ("go_prices", "go_farm", "go_manage", "go_coop", "go_market", "go_boq", "top_home"):
        at.button(key=key).click().run()
        assert not at.exception and not at.error, (key, [e.value for e in at.error], [e.value for e in at.exception])


def test_french_covers_all_readings_and_layers():
    texts = [x for r in ins.READINGS.values() for x in (*r[:3], *r[3])] + [x for i in mv.INFO.values() for x in (i[0], i[2], i[3])] + mv.ALL + ins.LEVELS + ins.GREEN + ins.RAIN + ins.WET + ins.FLOOD
    same = {x for x in texts if i18n.translate(x, "fr") == x}
    assert not same, same
