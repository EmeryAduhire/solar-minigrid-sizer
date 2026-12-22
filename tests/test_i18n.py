"""French screen texts: the file is complete, stored values stay English, English is unchanged."""
import csv

import pandas as pd

import i18n
from test_app_roles import _btn, _ok, db as app_db    # noqa: F401
from test_areas import _farm, _page


def test_file_is_clean():
    rows = list(csv.DictReader(i18n.FILE.open(encoding="utf-8-sig", newline="")))
    assert len(rows) > 150 and len({r["en"] for r in rows}) == len(rows)
    for r in rows:
        assert r["fr"].strip() and r["fr"].count("{}") == r["en"].count("{}"), r["en"]
        assert r["fr"].count("**") == r["en"].count("**"), r["en"]


def test_translate():
    t = i18n.translate
    assert t("Farm name", "fr") == "Nom de la ferme" and t("Farm name", "en") == "Farm name"
    assert t("3 plots", "fr") == "3 parcelles" and t("Expenses (RWF)", "fr") == "Dépenses (RWF)"
    assert t("plan 1,200 kg", "fr") == "prévu 1,200 kg"                     # the most exact pattern wins over "plan {}"
    assert t("No such text here", "fr") == "No such text here" and t("12.5", "fr") == "12.5" and t("", "fr") == ""


def test_headers_do_not_change_the_data(monkeypatch):
    monkeypatch.setattr(i18n, "lang", lambda: "fr")
    df = pd.DataFrame({"District": ["Huye"], "Farms": [1], "x": [2]})
    d = {"data": df, "column_config": {"Farms": "Farm"}}
    i18n._headers(d, None)
    assert d["column_config"] == {"Farms": "Ferme"} and list(df.columns) == ["District", "Farms", "x"]


def test_switch_on_the_farm_page(app_db):    # noqa: F811
    at = _page(_farm("My plot farm"))
    assert any(t.value == "🧑‍🌾 Farm management" for t in at.title)
    _ok(at.radio(key="ui_lang").set_value("fr").run())
    assert any("Gestion de la ferme" in t.value for t in at.title)
    assert at.radio(key="mg_sec").value == "🗺️ Plots & seasons"               # the value behind the label stays English
    assert at.session_state["mg_book"]["farm"]["name"] == "My plot farm"
    from manage_tab import SECTIONS
    for s in SECTIONS:
        _ok(at.radio(key="mg_sec").set_value(s).run())
    _ok(at.radio(key="ui_lang").set_value("en").run())
    assert any(t.value == "🧑‍🌾 Farm management" for t in at.title)


def test_every_page_opens_in_french(app_db):    # noqa: F811
    from streamlit.testing.v1 import AppTest
    from test_app_roles import APP
    for page in ("coop", "boq", "greenhouse", "water", "gov", "farm", ""):
        at = AppTest.from_file(APP, default_timeout=90)
        at.query_params["for"], at.query_params["lang"] = page, "fr"
        _ok(at.run())
        assert at.radio(key="ui_lang").value == "fr" and at.radio(key="ui_country").label == "🌍 Pays", page
