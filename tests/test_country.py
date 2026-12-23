"""Country choice: districts, pages, money and totals are kept apart."""
import pytest

import farm_tables as ft
import menu
import places
from streamlit.testing.v1 import AppTest
from test_app_roles import APP, _btn, _ok, db as app_db    # noqa: F401
from test_areas import _code, _farm, _page, _save, db      # noqa: F401


def _open(**q):
    at = AppTest.from_file(APP, default_timeout=60)
    for k, v in q.items():
        at.query_params[k] = v
    return _ok(at.run())


def _modes(at):
    return " ".join(b.label for b in at.sidebar.button if str(b.key).startswith("go_"))


def test_country_of_a_place():
    assert places.country("Huye") == "Rwanda" and places.country("Dowa (Malawi)") == "Malawi"
    assert places.country(places.CUSTOM, -13.9, 33.7) == "Malawi" and places.country(places.CUSTOM, 0.3, 32.5) == "Uganda" and places.country(places.CUSTOM, 5.6, -0.2) is None
    assert places.country(None, None, None) is None


def test_switching_country_changes_districts_pages_and_money(app_db):    # noqa: F811
    at = _open(**{"for": "manage"})
    assert at.selectbox(key="ui_country").value == "Rwanda" and len(at.selectbox(key="f_district").options) == 31
    assert "Districts and projects" not in _modes(at) and at.text_input(key="mg_new_cur_Rwanda").value == "RWF"
    _ok(at.selectbox(key="ui_country").set_value("Malawi").run())
    assert at.selectbox(key="f_district").value == "Lilongwe (Malawi)"
    assert all(o == places.CUSTOM or "(Malawi)" in o for o in at.selectbox(key="f_district").options)
    assert "Districts and projects" in _modes(at) and at.text_input(key="mg_new_cur_Malawi").value == "MWK"
    assert at.session_state["f_lat"] < -9
    _ok(at.selectbox(key="ui_country").set_value("Rwanda").run())
    assert at.selectbox(key="f_district").value == "Huye"


@pytest.mark.parametrize("page", ["boq", "greenhouse", "measure", "manage", "farm", "power"])
def test_place_asks_the_country_first(app_db, page):    # noqa: F811
    at = _open(**{"for": page})
    keys = [x.key for x in at.selectbox]
    assert keys.index("place_country") + 1 == keys.index("f_district")
    _ok(at.selectbox(key="place_country").set_value("Malawi").run())
    assert at.selectbox(key="ui_country").value == "Malawi" and at.selectbox(key="f_district").value == "Lilongwe (Malawi)" and not at.session_state["f_place_ok"]
    _ok(at.selectbox(key="f_district").set_value("Dowa (Malawi)").run())
    assert at.session_state["f_place_ok"] and at.selectbox(key="place_country").value == "Malawi" and at.session_state["f_lat"] < -9
    _ok(at.selectbox(key="ui_country").set_value("Rwanda").run())             # the side menu moves the box too
    assert at.selectbox(key="place_country").value == "Rwanda" and at.selectbox(key="f_district").value == "Huye"


def test_links_choose_the_country(app_db):    # noqa: F811
    assert _open(**{"for": "manage", "place": "Mangochi"}).selectbox(key="ui_country").value == "Malawi"
    gov = _open(**{"for": "gov"})
    assert gov.selectbox(key="ui_country").value == "Malawi" and "Districts" in gov.session_state["f_mode"]
    _ok(gov.selectbox(key="ui_country").set_value("Rwanda").run())             # that page is about Malawi: another page opens
    assert "Water for a farm" in gov.session_state["f_mode"]
    assert _open(**{"for": "malawi"}).selectbox(key="ui_country").value == "Malawi"


def test_pasted_position_in_the_other_country(app_db):    # noqa: F811
    at = _open(**{"for": "manage"})
    _ok(at.text_input(key="fm_pin").set_value("-14.478, 35.264").run())
    assert at.selectbox(key="ui_country").value == "Malawi" and at.selectbox(key="f_district").value == places.CUSTOM


def test_every_page_in_both_countries(app_db):    # noqa: F811
    at = _open(**{"for": "coop"})
    for c in ("Malawi", "Rwanda"):
        _ok(at.selectbox(key="ui_country").set_value(c).run())
        for m in (*menu.groups(c)["💧 Water"], "boq", "power", "coop"):
            _ok(at.button(key=f"go_{m}").click().run())
            assert at.session_state["f_mode"] == menu.PAGE[m]
            assert at.selectbox(key="ui_country").value == c


def test_totals_are_separate(db):    # noqa: F811
    _save(db, "u@x.rw", _farm("R", _code("Musanze"), kg=100))
    _save(db, "u@x.rw", _farm("M", _code("Dowa (Malawi)"), kg=7))
    r, m = (ft.totals_for(db, "u@x.rw", "farmer", c) for c in ("Rwanda", "Malawi"))
    assert [x["District"] for x in r["districts"]] == ["Musanze"] and r["total"]["Actual harvest (kg)"] == 100 and r["elsewhere"] == 1
    assert [x["Farm"] for x in m["farms"]] == ["M"] and m["crops"][0]["Actual harvest (kg)"] == 7
    assert ft.totals_for(db, "u@x.rw", "farmer")["total"]["Farms"] == 2
    assert "elsewhere" not in ft.totals_for(db, "i@x.rw", "institution", "Rwanda")     # not even a count of others


def test_totals_page_follows_the_country(app_db):    # noqa: F811
    _save(app_db, "far@x.rw", _farm("R", _code("Musanze"), kg=5))
    at = _ok(_btn(_page(user="far@x.rw"), "Show totals").click().run())
    assert any("By sector" in m.value for m in at.markdown)
    _ok(at.selectbox(key="ui_country").set_value("Malawi").run())
    assert not any("By sector" in m.value for m in at.markdown)            # Rwanda's numbers are not shown under Malawi
