"""Countries side by side: sums, ranking, findings, crops, twins, page and report."""
import io
import math

import pytest

import areas
import insight as ins
import observatory as ob
import observatory_draw as dr
import observatory_tab as ot
import risk_maps as rm

ALL = list(ob.COUNTRIES)


def test_size_of_a_square_at_the_equator():
    # one degree by one degree at the equator: 111.195 km x 111.195 km, a little less because the ball bends
    assert ob.ring_km2([(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]) == pytest.approx(math.radians(1) * math.sin(math.radians(1)) * ob.R_KM ** 2)
    assert ob.ring_km2([(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]) == pytest.approx(12363, rel=.001)


@pytest.mark.parametrize("name", ALL)
def test_size_of_every_country_is_near_the_official_one(name):
    assert ob.country(name)["values"]["km2"] == pytest.approx(ot.OFFICIAL[name], rel=.07)


@pytest.mark.parametrize("name", ALL)
def test_numbers_of_a_country_are_possible(name):
    c = ob.country(name)
    for k, (_, unit, *_rest) in ob.METRICS.items():
        v = c["values"][k]
        assert v is None or (0 <= v <= 100 if unit == "%" else v > 0), (name, k, v)
    assert c["values"]["driest"] == min(c["years"].values()) <= c["values"]["rain"]
    assert c["years"][c["driest_year"]] == c["values"]["driest"]


def test_average_counts_the_land():
    assert ob._mean([(10, 1), (20, 3), (None, 50)]) == 17.5
    assert ob._mean([(None, 5)]) is None
    km = ob.sizes("Rwanda")
    hand = sum(sum(rm.record(c)["rain"]) * w for c, w in km.items()) / sum(km.values())
    assert ob.country("Rwanda")["values"]["rain"] == pytest.approx(hand, rel=.01)


def test_ranking_puts_the_worst_first():
    r = [v for _, v in ob.ranking("drought", ALL)]
    assert r == sorted(r, reverse=True)
    d = [v for _, v in ob.ranking("driest", ALL)]
    assert d == sorted(d)


def test_findings_do_not_contradict_each_other():
    out = ob.findings(ALL)
    assert out and all(all(x) for x in out)
    calm = " ".join(w for s, w, *_ in out if s == "good")
    for n in ALL:
        if (ob.country(n)["values"]["dry_now"] or 0) >= 30 or ob.country(n)["values"]["check"] >= 5:
            assert n not in calm


def test_crop_shares_and_months():
    rows = ob.crop("Irish potatoes")
    assert {r["country"] for r in rows} == set(ALL)
    assert [r["good"] for r in rows] == sorted((r["good"] for r in rows), reverse=True)
    r = next(r for r in rows if r["country"] == "Rwanda")
    fit, km = rm.crop_fit("Irish potatoes", "Rwanda"), ob.sizes("Rwanda")
    assert r["km2"] == pytest.approx(sum(w for c, w in km.items() if fit[c]["fit"] >= 3))
    assert all(r["very"] <= r["good"] <= 100 and len(r["months"]) <= 2 for r in rows)
    assert not any(r["months"] for r in ob.crop("Coffee"))                # a tree has no planting month here


def test_twins_are_alike_and_in_other_countries():
    code = areas.districts()["Musanze"]
    code = next(iter(code.values()))
    others = [n for n in ALL if n != "Rwanda"]
    t = ob.twins(code, others)
    assert len(t) == 10 and t[0]["distance"] <= t[-1]["distance"]
    assert all(areas.info(r["code"])["country"] != "Rwanda" for r in t)
    assert len({(areas.info(r["code"])["country"], areas.info(r["code"])["district"]) for r in t}) == 10
    me = ob._facts(code)
    assert abs(t[0]["height"] - me["height"]) < 600 and abs(t[0]["temp"] - me["temp"]) < 3
    assert ob._season(rm.record(code), rm.record(code)) == 0
    for k in ob.shared_crops(code, t[0]["code"]):
        assert rm.crop_fit(k, "Rwanda")[code]["fit"] >= 3


def test_words_for_how_alike():
    assert [ob.alike(x) for x in (.1, .6, .7, 1.2, 1.3)] == [0, 0, 1, 1, 2]


def test_map_shares_are_100_percent():
    png, share = dr.picture(["Rwanda", "Burundi"], "Soil erosion", "", (-1.95, 30.1))
    assert png[:4] == b"\x89PNG" and sum(share.values()) == pytest.approx(100)
    high = ob.country("Rwanda")["values"]["erosion"], ob.country("Burundi")["values"]["erosion"]
    assert min(high) - 1 <= sum(list(share.values())[2:]) <= max(high) + 1


def test_report_has_pages():
    pypdfium2 = pytest.importorskip("pypdfium2")
    code = next(iter(areas.districts()["Musanze"].values()))
    names = ["Rwanda", "Uganda", "Burundi"]
    pdf = pypdfium2.PdfDocument(io.BytesIO(dr.report(names, "Maize", "Busogo, Musanze", ob.twins(code, names[1:]))))
    text = " ".join(p.get_textpage().get_text_range() for p in pdf)
    assert len(pdf) == 4 and "Uganda" in text and "Sources" in text or "CHIRPS" in text


def test_page_opens_in_both_languages_and_with_one_country():
    from streamlit.testing.v1 import AppTest
    for lang in ("en", "fr"):
        at = AppTest.from_file("app.py", default_timeout=120)
        at.query_params["for"], at.query_params["lang"] = "countries", lang
        at.run()
        assert not at.exception
        assert any("🌍" in t.value for t in at.title)
    at.multiselect(key="ob_names").set_value(["Rwanda"]).run()
    assert not at.exception and at.info


def test_the_dates_and_limits_are_written():
    assert str(ins.RAIN_LIMITS[1]) in ob.METRICS["dry_now"][2]
    assert "not over people" in ob.LIMITS[0]
