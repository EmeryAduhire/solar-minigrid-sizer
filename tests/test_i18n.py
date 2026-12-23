"""French screen texts: the file is complete, stored values stay English, English is unchanged."""
from conftest import section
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
    assert t("plan 1,200 kg", "fr") == "prévu 1\u00a0200 kg"                     # the most exact pattern wins over "plan {}"
    assert t("No such text here", "fr") == "No such text here" and t("12.5", "fr") == "12.5" and t("", "fr") == ""


def test_texts_of_several_lines_are_found():
    table = i18n._table()["fr"]
    assert not any("\r" in k + v for k, v in table.items())
    many = [k for k in table if "\n" in k and "{}" not in k]
    assert len(many) >= 2 and all(i18n.translate(k, "fr") == table[k] for k in many)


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
        _ok(section(at, s))
    _ok(at.radio(key="ui_lang").set_value("en").run())
    assert any(t.value == "🧑‍🌾 Farm management" for t in at.title)


def test_every_page_opens_in_french(app_db):    # noqa: F811
    from streamlit.testing.v1 import AppTest
    from test_app_roles import APP
    for page in ("coop", "boq", "greenhouse", "water", "gov", "farm", ""):
        at = AppTest.from_file(APP, default_timeout=90)
        at.query_params["for"], at.query_params["lang"] = page, "fr"
        _ok(at.run())
        assert at.radio(key="ui_lang").value == "fr" and at.selectbox(key="ui_country").label == "🌍 Pays", page


# ---- the whole app in French ----
def test_file_is_complete_and_consistent():
    import csv
    seen = set()
    with i18n.FILE.open(encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            assert r["en"].strip() and r["fr"].strip() and r["en"].strip() not in seen, r["en"][:80]
            seen.add(r["en"].strip())
            for mark in ("{}", "**", "\n"):
                assert r["en"].count(mark) == r["fr"].count(mark), r["en"][:80]


def test_sentences_lists_dates_and_numbers():
    fr = lambda x: i18n.translate(x, "fr").replace("\u00a0", " ")          # noqa: E731
    assert fr("- Weed on time: weeds drink the water of your crop.").startswith("- Sarclez à temps")
    assert fr("Land preparation and ridging – about 4 person-days") == "Préparation du sol et billonnage – environ 4 jours de travail"
    assert fr("Cash after 20 years") == "Trésorerie après 20 ans"
    assert "avr." in fr("🌧️ **Heavy rain:** Mar, Apr – protect the soil, keep drains open, watch for fungal disease.")
    assert fr("Sun 27 Dec") == "dim. 27 déc." and fr("4,182,700 litres") == "4 182 700 litres"
    assert fr("Beans (bush)") == "Haricots (nains)"
    assert fr("-14.478, 35.264") == "-14.478, 35.264"
    long = "The year 5 plan that nobody translated " * 6
    assert fr(long) == long, "a short pattern must not catch a long text"


def test_table_to_fill_in_gives_back_the_saved_words(monkeypatch):
    """What a person sees is French; what is saved stays as it was, except what the person changed."""
    monkeypatch.setattr(i18n, "lang", lambda: "fr")
    shown = {}

    def data_editor(data, *, column_config=None, key=None):
        shown["df"], shown["config"] = data.copy(), column_config
        out = data.copy()
        out.loc[1, "note"] = "Mon texte"                                         # the person types here
        return pd.concat([out, pd.DataFrame({"task": ["Sarclage"], "status": ["Done"], "note": [None], "kg": [3.0]})], ignore_index=True)
    old = pd.DataFrame({"task": ["Weeding (2 times)", "Harvest and threshing"], "status": ["To do", "Done"],
                        "note": [None, "Good"], "kg": [1.0, 2.0]})
    keep = old.copy(deep=True)
    got = i18n._editor(data_editor)(old, column_config={"status": {"type_config": {"type": "selectbox"}}})
    assert list(shown["df"]["task"]) == ["Sarclage (2 fois)", "Récolte et battage"]
    assert list(shown["df"]["status"]) == ["To do", "Done"], "values of a list must stay in the list"
    assert list(got["task"]) == ["Weeding (2 times)", "Harvest and threshing", "Sarclage"]
    assert got["note"][1] == "Mon texte" and list(got["kg"]) == [1.0, 2.0, 3.0]
    pd.testing.assert_frame_equal(old, keep)


def test_no_dose_in_french_either():
    import plant_doctor
    for s in ("Mettre 3 cuillères à soupe dans l'eau", "Utiliser 20 grammes par litre", "Pulvériser 2 ml par litre"):
        assert "[dose: see the label]" in plant_doctor._no_dose(s), s


def test_changing_the_language_keeps_what_was_typed(monkeypatch):
    now, typed = {"lang": "fr"}, {}
    monkeypatch.setattr(i18n, "lang", lambda: now["lang"])
    monkeypatch.setattr(i18n.st, "session_state", {})

    def data_editor(data, *, column_config=None, key=None):
        """Like Streamlit: the typed text is kept only as long as the table shown is the same."""
        name = data.to_csv()
        out = data.copy()
        for (tab, row), v in typed.items():
            if tab == name:
                out.loc[row, "task"] = v
        typed["last"] = name
        return out
    edit = i18n._editor(data_editor)
    df = pd.DataFrame({"task": ["Weeding", "Spraying"], "kg": [1.0, 2.0]})
    edit(df, key="t")
    typed[(typed.pop("last"), 0)] = "Mon texte"
    assert list(edit(df, key="t")["task"]) == ["Mon texte", "Spraying"]
    typed.pop("last")
    for code in ("en", "en", "fr", "fr", "en"):
        now["lang"] = code
        assert list(edit(df, key="t")["task"]) == ["Mon texte", "Spraying"], code
        typed.pop("last")
    new = pd.DataFrame({"task": ["Planting"], "kg": [3.0]})
    assert list(edit(new, key="t")["task"]) == ["Planting"], "new data from the app comes first"


def test_month_and_year_in_french():
    assert i18n.translate("Sep 2026 – Nov 2026", "fr") == "sept. 2026 – nov. 2026"
