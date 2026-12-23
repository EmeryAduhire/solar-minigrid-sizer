"""The menu: Home, groups, links, and tabs instead of one long page."""
import pytest

import manage_tab
import menu
from test_areas import APP, AppTest


def _open(**q):
    at = AppTest.from_file(APP, default_timeout=60)
    for k, v in q.items():
        at.query_params[k] = v
    at.run()
    assert _fine(at)
    return at


def _fine(at):
    """No crash. (A red "loses money" answer is a result, not a fault.)"""
    return not at.exception and not [e.value for e in at.error if "went wrong" in e.value or "not answering" in e.value]


def test_home_shows_one_card_for_each_page():
    at = _open()
    assert at.session_state["f_mode"] == menu.HOME
    keys = {b.key for b in at.button}
    assert {f"hm_{k}" for k in menu.PAGE if k != "gov"} <= keys and "hm_gov" not in keys
    at.selectbox(key="ui_country").set_value("Malawi").run()
    assert "hm_gov" in {b.key for b in at.button} and not at.exception


@pytest.mark.parametrize("slug", [k for k in menu.PAGE if k != "gov"])
def test_card_opens_the_page_and_home_comes_back(slug):
    at = _open()
    at.button(key=f"hm_{slug}").click().run()
    assert _fine(at) and at.session_state["f_mode"] == menu.PAGE[slug]
    assert at.query_params["for"] in (slug, [slug])                                # a shared link opens the same page
    at.button(key="top_home").click().run()
    assert at.session_state["f_mode"] == menu.HOME and "for" not in at.query_params and not at.exception


def test_only_the_group_in_use_is_open():
    at = _open(**{"for": "boq"})
    is_open = {e.label: e.proto.expanded for e in at.sidebar.expander if e.label in menu.GROUPS}
    assert [k for k, v in is_open.items() if v] == ["🌱 Crops and budget"] and len(is_open) == 6


def test_place_name_follows_the_page_but_a_typed_name_stays():
    at = _open()
    at.button(key="go_boq").click().run()
    assert at.text_input(key="f_site").value == "Farm near Huye"
    at.text_input(key="f_site").set_value("Kwa Mama").run()
    at.button(key="go_greenhouse").click().run()
    assert at.text_input(key="f_site").value == "Kwa Mama"


def test_every_part_of_farm_management_is_in_one_group():
    assert len(manage_tab.SECTIONS) == len(set(manage_tab.SECTIONS)) == 20 and max(map(len, manage_tab.GROUPS.values())) <= 4


@pytest.mark.parametrize("slug,tabs", [("farm", 6), ("greenhouse", 5), ("risk", 5), ("water", 3), ("power", 4), ("gov", 2), ("prices", 4)])
def test_long_pages_are_in_tabs(slug, tabs):
    at = _open(**{"for": slug})
    assert len(at.tabs) >= tabs and all(len(t.children) for t in at.tabs[:tabs])


def test_no_empty_tab_when_the_forecast_is_down(monkeypatch):
    import hazards
    import requests

    def down(*a, **k):
        raise requests.ConnectionError("offline")
    monkeypatch.setattr(requests, "get", down)
    import streamlit as st
    st.cache_data.clear()
    at = _open(**{"for": "farm"})
    assert hazards and all(len(t.children) for t in at.tabs) and any("forecast is not available" in i.value for i in at.info)
