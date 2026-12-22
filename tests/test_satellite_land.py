"""Stage 6: change between two dates, green cover since 2000, land cover, whole farm on one page. No internet."""
import datetime as dt
import io

import numpy as np
import pytest
from PIL import Image

import farm_mgmt as fm
import farm_twin
import satellite as sat
import satellite_land as sl
from conftest import section
from test_areas import APP, AppTest

RING = [[29.63, -1.5], [29.632, -1.5], [29.632, -1.498], [29.63, -1.498], [29.63, -1.5]]


# ---------- change ----------
def _two():
    inside = np.ones((4, 5), bool)
    inside[0, 0] = False
    before, now = np.full((4, 5), .6), np.full((4, 5), .6)
    now[1, :] = .2                  # 5 pixels much less green
    now[2, 0] = .8                  # 1 greener
    now[3, 4] = np.nan              # 1 behind a cloud
    before[0, 0] = now[0, 0] = np.nan
    return (now, inside), (before, inside)


def test_change_counts_only_pixels_seen_twice():
    c = sl.change(*_two())
    assert c["pixels"] == 18 and c["seen"] == pytest.approx(18 / 19)
    assert c["less"] == pytest.approx(5 / 18) and c["more"] == pytest.approx(1 / 18)
    im = np.array(Image.open(io.BytesIO(sl.change_png(c))))
    k = im.shape[0] // 4
    px = lambda y, x: tuple(im[y * k + k // 2, x * k + k // 2])                   # noqa: E731
    assert px(0, 0)[3] == 0 and px(1, 1)[:3] == (140, 81, 10) and px(2, 0)[:3] == (90, 180, 172) and px(3, 4)[:3] == (119, 119, 119)


def test_change_of_different_sizes_and_all_cloud():
    a, b = np.full((4, 5), .5), np.full((5, 5), .5)
    c = sl.change((a, a > 0), (b, b > 0))
    assert c["map"].shape == (4, 5) and c["less"] == c["more"] == 0
    n = np.full((3, 3), np.nan)
    c = sl.change((n, np.ones((3, 3), bool)), (n, np.ones((3, 3), bool)))
    assert c["pixels"] == 0 and c["less"] == 0 and sl.change_png(c)


# ---------- Landsat ----------
def test_landsat_reflectance_cloud_bits_and_correction():
    dn = lambda refl: (refl + .2) / .0000275                                      # noqa: E731
    red, nir, qa = np.full((2, 2), dn(.05)), np.full((2, 2), dn(.35)), np.full((2, 2), 21824.)
    nir[0, 0], qa[0, 0] = dn(.05), 21824 | 8                                     # cloud: must not count
    b, inside = np.stack([red, nir, qa]), np.ones((2, 2), bool)
    v, n = sl.landsat_mean(b, inside, "landsat-8")
    assert v == pytest.approx(.75) and n == 3
    assert sl.landsat_mean(b, inside, "landsat-7")[0] == pytest.approx(.0235 + .9723 * .75)
    assert sl.landsat_mean(b, ~inside, "landsat-8") == (None, 0)


def test_pick_uses_the_clearest_and_the_right_satellite():
    x = lambda d, c, p: {"id": d + p, "date": d, "cloud": c, "platform": p}       # noqa: E731
    got = sl.pick([x("2010-07-01", 5, "landsat-7"), x("2010-07-09", 1, "landsat-5"), x("2010-01-01", 0, "landsat-7"), x("2015-07-01", 1, "landsat-7"),
                   x("2015-07-02", 9, "landsat-8"), *(x(f"2020-08-{i:02d}", i, "landsat-8") for i in range(1, 9))], (6, 7, 8, 9))
    assert [g["date"] for g in got] == ["2010-07-09", "2010-07-01", "2015-07-02", "2020-08-01", "2020-08-02", "2020-08-03", "2020-08-04"]


def _years(f, a=2000, b=2026):
    return [{"year": y, "ndvi": round(f(y), 3), "images": 2} for y in range(a, b + 1)]


def test_trend():
    wave = lambda y: .02 * (-1) ** y                                              # noqa: E731
    down = sl.trend(_years(lambda y: .6 - .005 * (y - 2000) + wave(y)))
    assert down["word"] == "down" and down["per10"] == pytest.approx(-.05, abs=.01)
    assert sl.trend(_years(lambda y: .3 + .005 * (y - 2000) + wave(y)))["word"] == "up"
    assert sl.trend(_years(lambda y: .5 + wave(y)))["word"] == "none" and sl.trend(_years(lambda y: .5))["word"] == "none"
    step = sl.trend(_years(lambda y: (.55 if y < 2013 else .45 + .001 * (y - 2013)) + wave(y) / 10))
    assert step["p"] < .05 and step["word"] == "none"                             # only the change of satellite, not the land
    assert sl.trend(_years(lambda y: .5, 2018)) is None


def test_yearly_drops_images_that_show_little():
    s = [{"date": "2010-07-01", "ndvi": .5, "n": 100}, {"date": "2010-08-01", "ndvi": .1, "n": 30}, {"date": "2011-07-01", "ndvi": None, "n": 0}]
    assert sl.yearly(s) == [{"year": 2010, "ndvi": .5, "images": 1}] and sl.yearly([]) == []


def test_history_does_not_answer_when_most_images_fail(monkeypatch):
    items = [{"id": str(i), "date": f"20{i}-07-01", "cloud": 1, "platform": "landsat-8"} for i in range(13, 23)]
    monkeypatch.setattr(sl, "search_landsat", lambda *a: items)

    def broken(*a, **k):
        raise sl.requests.ConnectionError("down")
    monkeypatch.setattr(sl, "_pixels", broken)
    with pytest.raises(RuntimeError):
        sl.history(sat.ring_geom(RING), (7,), dt.date(2026, 1, 1))


# ---------- land cover ----------
def test_cover():
    c, inside = np.array([[40, 40, 10], [40, 0, 50]]), np.array([[1, 1, 1], [1, 1, 0]], bool)
    assert sl.cover_shares(c, inside) == {40: .75, 10: .25}
    assert Image.open(io.BytesIO(sl.cover_png(c, inside))).mode == "RGBA"


# ---------- whole farm ----------
def _farm(today, clim=None):
    b = fm.demo_book(clim, -1.5, 29.63, "Musanze", today)
    b["plots"][0]["ring"] = RING
    return b


def _state(b, today, clim=None):
    return {r["name"]: r for r in farm_twin.state(b, {p["id"]: fm.plan_boq(p, clim, -1.5) for p in b["crop_plans"]}, [], today)}


def test_state_of_each_plot(today, musanze):
    clim = musanze[2]
    b = _farm(today, clim)
    b["plots"].append({"name": "D", "area_m2": 100})
    for t in b["tasks"]:                                                          # nothing late
        if fm.d(t["due"]) < today:
            t["status"] = "Done"
    s = _state(b, today, clim)
    assert s["A"]["crop"] == "Beans (bush)" and s["A"]["day"] == 20 and s["A"]["colour"] == "green" and s["D"]["colour"] == "none"
    assert s["A"]["water_m3"] is None and s["B"]["water_m3"] is not None and s["A"]["task"][1] >= today
    field = "Plot A (2,000 m²)"
    b["satellite"] = [{"field": field, "date": (today - dt.timedelta(days=d)).isoformat(), "ndvi": .4, "level": lv} for d, lv in ((30, "ok"), (3, "watch"))]
    assert _state(b, today, clim)["A"]["colour"] == "orange"
    b["satellite"][1]["date"] = "2026-01-01"
    b["satellite"].pop(0)
    old = _state(b, today, clim)["A"]
    assert old["old"] and old["colour"] == "green"                                # an old image says nothing about today
    plan = next(p for p in b["crop_plans"] if p["plot"] == "B")
    next(t for t in b["tasks"] if t["plan_id"] == plan["id"]).update(status="To do", due="2027-01-20")
    assert _state(b, today, clim)["B"]["colour"] == "red"


def test_harvested_crop_leaves_the_plot(today):
    b = _farm(today)
    p = b["crop_plans"][0]
    later = fm.plan_boq(p, None, -1.5)["harvest"] + dt.timedelta(days=3)
    assert any("harvest it" in t for _, t in _state(b, later)["A"]["signs"])
    b["harvests"].append({"plan_id": p["id"], "date": later.isoformat(), "harvested_kg": 10})
    assert _state(b, later)["A"]["crop"] is None


# ---------- pages ----------
class _Fake:
    """Numbers instead of the satellite server."""
    def __init__(self, monkeypatch):
        import satellite_tab
        ser = [{"date": d, "id": d, "offset": 1000, "clear": 1.0, "pixels": 400, "ndvi": v, "ndvi_sd": .05, "ndmi": .2, "ndwi": -.4}
               for d, v in (("2025-12-20", .6), ("2026-06-01", .5), ("2026-12-15", .3))]
        monkeypatch.setattr(sat, "search", lambda *a, **k: [{"id": x["id"], "date": x["date"], "cloud": 1, "offset": 1000} for x in ser])
        monkeypatch.setattr(sat, "many", lambda items, *a, **k: ser)
        monkeypatch.setattr(sat, "scene_png", lambda *a, **k: None)
        monkeypatch.setattr(sl, "ndvi_pixels", lambda it, g: _two()[0 if it["id"] == "2026-12-15" else 1])
        monkeypatch.setattr(sl, "history", lambda *a: {"images": 90, "years": _years(lambda y: .6 - .005 * (y - 2000) + .02 * (-1) ** y)})
        monkeypatch.setattr(sl, "cover_item", lambda g: "x")
        monkeypatch.setattr(sl, "cover", lambda i, g: (np.array([[40, 40], [40, 10]]), np.ones((2, 2), bool)))
        for f in (satellite_tab._run, satellite_tab._change, satellite_tab._history, satellite_tab._cover, satellite_tab._png):
            f.clear()


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_pages(monkeypatch, lang):
    _Fake(monkeypatch)
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["for"], at.query_params["lang"] = "manage", lang
    at.session_state["mg_book"] = _farm(dt.date.today())
    at.run()
    press = lambda icon: next(b for b in at.button if b.label.startswith(icon)).click().run()       # noqa: E731
    section(at, "🛰️ Satellite")
    press("🛰️")
    at.radio(key="sat_part").set_value("🔀 Two dates").run()
    assert not at.exception, at.exception
    assert (at.selectbox(key="sat_d1").value, at.selectbox(key="sat_d2").value) == ("2026-12-15", "2025-12-20")
    assert at.metric[0].value.replace("\u00a0", " ") == "28 %"
    at.radio(key="sat_part").set_value("📈 Since 2000").run()
    press("📈")
    assert not at.exception and at.warning
    at.button(key="sat_keep_trend").click().run()
    at.radio(key="sat_part").set_value("🌳 Land cover").run()
    at.button(key="sat_keep_cover").click().run()
    assert not at.exception and {x["kind"] for x in at.session_state["mg_book"]["land"]} == {"trend", "cover"}
    section(at, "🌍 Whole farm")
    assert not at.exception, at.exception
    shown = " ".join(m.value for m in at.metric)
    assert ("Less green" if lang == "en" else "Moins vert") in shown and "75" in " ".join(str(m.delta) for m in at.metric)


def test_whole_farm_without_plots():
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["for"] = "manage"
    at.session_state["mg_book"] = fm.new_book("x", "", -1.5, 29.63)
    at.run()
    section(at, "🌍 Whole farm")
    assert not at.exception and at.info
