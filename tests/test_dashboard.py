"""The dashboard: only real numbers, empty states, project strip, search and the country NDVI map."""
import datetime as dt

import numpy as np
import pytest
import streamlit as st

import dashboard
import design
import hazards
import manage_tab
import map_view as mv
import menu
import ndvi
import risk_maps as rm
import risk_tab
from test_areas import APP, AppTest

DAYS = [{"date": str(dt.date.today() + dt.timedelta(i)), "rain": 3.0, "chance": 40, "tmax": 24.0, "gust": 20.0, "dir": 90} for i in range(16)]


def _home(monkeypatch, days=DAYS, book=None, **q):
    def forecast(lat, lon):
        if days is None:
            raise OSError("offline")
        return days
    monkeypatch.setattr(hazards, "forecast", forecast)
    monkeypatch.setattr(hazards, "forecast_many", lambda p: [days] * len(p))
    st.cache_data.clear()
    at = AppTest.from_file(APP, default_timeout=60)
    for k, v in q.items():
        at.query_params[k] = v
    if book:
        at.session_state["user"], at.session_state["mg_book"] = None, book
    at.run()
    return at


def _html(at):
    return " ".join(str(x.proto.body) for x in at.get("html"))


# ---------------- satellite ----------------
def test_newest_good_pixel_wins_and_cloud_stays_empty():
    new = (np.array([[8000, 9000, 1000, 5000]]), np.array([[0, 2, 1, 3]]))
    old = (np.array([[1000, 6000, 7000, 4000]]), np.array([[0, 0, 0, 2]]))
    v = ndvi.combine([new, old])
    assert v[0, :3].tolist() == [.8, .6, .7] and np.isnan(v[0, 3])            # good old beats a doubtful new one; two clouds = empty


@pytest.mark.parametrize("country", ["Rwanda", "Malawi"])
def test_saved_ndvi_is_complete(country):
    x = ndvi.saved(country)
    assert x["from"] < x["to"] <= str(dt.date.today()) and len(x["sectors"]) >= .8 * len(rm.codes(country))
    assert set(x["sectors"]) <= set(rm.codes(country)) and all(0 < v < 1 for v in x["sectors"].values()) and 0 < x["seen"] <= 1


def test_a_failing_satellite_service_keeps_the_saved_map(monkeypatch):
    monkeypatch.setattr(ndvi, "fetch", lambda c: (_ for _ in ()).throw(OSError("offline")))
    ndvi._look("Rwanda")
    assert ndvi.load("Rwanda") is ndvi.saved("Rwanda")


def test_risk_shares_are_shares():
    assert all(abs(sum(dashboard.risk_shares(c)) - 1) < 1e-9 for c in ("Rwanda", "Malawi"))


# ---------------- page ----------------
def test_guest_sees_no_invented_farm_numbers(monkeypatch):
    at = _home(monkeypatch)
    text = _html(at)
    assert not at.exception and not at.error and "not available right now" not in text
    assert "No farm is open" in text and "Not written yet" in text and "Sectors analysed" in text and "416" in text
    assert not any(x in text for x in ("12,850", "8,420", "245,000", "87%", "2,450"))                  # sample numbers of the design picture


def test_page_stays_when_the_forecast_is_down(monkeypatch):
    at = _home(monkeypatch, days=None)
    assert not at.exception and not at.error and "The forecast is not answering now" in _html(at)


def test_demo_farm_is_marked_and_a_typed_name_is_safe(monkeypatch):
    import farm_mgmt as fm
    book = fm.new_book("<img src=x onerror=alert(1)>", "Huye", "USD")
    text = _html(_home(monkeypatch, book=book))
    assert "<img src=x" not in text and "&lt;img src=x" in text
    book["farm"]["name"] = "DEMO farm"
    assert "example data" in _html(_home(monkeypatch, book=book))


def test_dashboard_says_what_where_why_and_what_next(monkeypatch):
    text = _html(_home(monkeypatch, place="Musanze"))
    if "Nothing unusual now" not in text:
        assert all(x in text for x in ("What is happening", "Where", "Why it matters", "What to do next"))
    assert "What needs attention now" in text and "Places to look at" in text


def test_country_is_in_sight_and_not_in_the_settings(monkeypatch):
    at = _home(monkeypatch)
    assert at.selectbox(key="ui_country").options[:3] == ["🌍 Rwanda", "🌍 Malawi", "🌍 Kenya"] and len(at.selectbox(key="ui_country").options) == 11
    at.selectbox(key="ui_country").set_value("Kenya").run()
    assert not at.exception and "Sub-counties analysed" in _html(at) and at.session_state["f_district"] == "Nakuru (Kenya)"
    at.button(key="nav_prices").click().run()
    assert at.selectbox(key="ui_country").value == "Kenya" and "ui_country" not in [x.key for x in at.sidebar.selectbox]


def test_one_broken_card_does_not_break_the_others(monkeypatch):
    monkeypatch.setattr(mv, "page", lambda *a: 1 / 0)
    at = _home(monkeypatch)
    text = _html(at)
    assert not at.exception and text.count("This card is not available right now.") == 1 and "Climate risk overview" in text


def test_storm_reaches_the_bell_and_the_alerts(monkeypatch):
    at = _home(monkeypatch, days=[{**d, "rain": 70.0} if i == 2 else d for i, d in enumerate(DAYS)])
    assert _html(at).count("Heavy rain, up to 70 mm") >= 3                      # bell, advisor and alert card


def test_create_then_activate_a_project(monkeypatch):
    monkeypatch.setattr("rights.may_create", lambda *a: True)
    at = _home(monkeypatch)
    ids = []
    for name in ("Potatoes", "Maize"):
        at.button(key="pj_new_btn").click().run()
        at.text_input(key="pj_quick_name").set_value(name)
        next(b for b in at.button if b.label == "Create project" and b.key != "pj_new_btn").click().run()
        assert not at.exception and at.session_state["pj"]["name"] == name
        ids.append(at.session_state["pj"]["id"])
    at.selectbox(key="pj_pick").set_value(ids[0]).run()
    assert at.session_state["pj"]["name"] == "Maize" and not at.button(key="pj_activate").disabled      # waits for the button
    at.button(key="pj_activate").click().run()
    assert at.session_state["pj"]["name"] == "Potatoes" and at.button(key="pj_activate").disabled


def test_search_opens_a_tool_a_place_and_a_crop(monkeypatch):
    at = _home(monkeypatch)
    at.selectbox(key="db_find").set_value("🌱 Beans").run()
    assert at.selectbox(key="db_crop").value == "Beans" and at.selectbox(key="db_layer").value == risk_tab.CROP_MAP
    at.selectbox(key="db_find").set_value("📍 Musanze").run()
    assert at.session_state["f_district"] == "Musanze" and not at.exception
    at.selectbox(key="db_find").set_value(menu.PAGE["prices"]).run()
    assert at.session_state["f_mode"] == menu.PAGE["prices"] and not at.exception


def test_main_menu_opens_the_right_part():
    assert all(sec is None or sec in manage_tab.SECTIONS for _, _, _, sec, _ in menu.NAV) and all(s is None or s in menu.PAGE for _, _, s, _, _ in menu.NAV)


def test_menu_reports_opens_that_section(monkeypatch):
    at = _home(monkeypatch)
    at.button(key="nav_reports").click().run()
    assert at.session_state["f_mode"] == menu.PAGE["manage"] and at.session_state["mg_sec"] == "📈 Reports" and not at.exception


def test_drawings_are_pictures_streamlit_keeps():
    for x in (design.donut([(.4, "#fff")], "40%"), design.spark([1, 3, 2]), design.rain_bars(DAYS)):
        assert x.startswith("<img") and "<svg" not in x
