"""Programme and donor report: sums by hand, privacy, photos, the Excel form, the page and the PDF. No internet."""
import base64
import datetime as dt
import io
import json
import pathlib

import pytest

import downloads
import gis_files as gf
import programme as pg

T = dt.date(2026, 12, 23)


def _book(**more):
    b = pg.empty()
    b["about"] |= {"name": "Test", "start": "2026-01-01", "end": "2027-12-31", "money": "RWF"}
    b["places"] = [{"name": "Huye", "code": "RWA.002.004.002", "lat": -2.585, "lon": 29.705, "exact": False}, {"name": "Karama", "code": "RWA.002.004.003", "lat": -2.608, "lon": 29.64, "exact": True}]
    b["budget"] = [{"line": "A", "plan": 3000.0}, {"line": "B", "plan": 1000.0}]
    b["work"] = [{"what": "Train", "place": "Huye", "start": "2026-01-10", "end": "2026-06-30", "done": 100, "line": "A"}, {"what": "Plant", "place": "", "start": "2026-09-01", "end": "2026-12-01", "done": 20, "line": "B"}]
    b["targets"] = [{"name": "Trees", "unit": "trees", "kind": pg.ADD, "base": 0, "goal": 1000}, {"name": "Harvest", "unit": "t/ha", "kind": pg.NEWEST, "base": 10, "goal": 20}]
    b["visits"] = [_visit("2026-02-01", "Huye", 20, 10, 6), _visit("2026-03-01", "Huye", 12, 12, 0, "Trees", 300), _visit("2026-11-20", "Karama", 5, 6, 2, "Trees", 150),
                   _visit("2026-07-01", "Huye", 0, 0, 0, "Harvest", 12), _visit("2026-11-01", "Huye", 0, 0, 0, "Harvest", 16), _visit("2026-11-02", "Karama", 0, 0, 0, "Harvest", 13)]
    return pg.clean(b | more)


def _visit(date, place, women, men, young, target="", value=None, seen="", nxt=""):
    return {"date": date, "place": place, "work": "", "women": women, "men": men, "young": young, "disabled": 0, "target": target, "value": value, "seen": seen, "next": nxt}


# ---------------- sums by hand ----------------
def test_people_are_not_counted_twice_in_the_lowest_number():
    p = pg.people(_book())
    assert (p["seats"], p["women"], p["men"], p["meetings"]) == (65, 37, 28, 3)
    assert p["least"] == 30 + 11                            # the largest meeting of Huye and of Karama
    assert p["share"] == pytest.approx(37 / 65)


def test_results_added_up_and_newest():
    trees, harvest = pg.results(_book(), T)
    assert trees["now"] == 450 and trees["share"] == pytest.approx(.45) and trees["state"] == "On the way"      # 49 % of the time has passed
    assert harvest["now"] == pytest.approx((16 + 13) / 2) and harvest["share"] == pytest.approx(.45)


def test_a_result_that_must_go_down():
    b = _book(targets=[{"name": "Water", "unit": "m³", "kind": pg.NEWEST, "base": 350, "goal": 200}], visits=[_visit("2026-05-01", "Huye", 0, 0, 0, "Water", 275)])
    assert pg.results(b, T)[0]["share"] == pytest.approx(.5)
    b["visits"][0]["value"] = 190.0
    assert pg.results(b, T)[0]["state"] == "Reached"


def test_behind_and_not_measured():
    b = _book(visits=[_visit("2026-05-01", "Huye", 0, 0, 0, "Trees", 100)])
    assert [r["state"] for r in pg.results(b, T)] == ["Behind", "Not measured yet"]


def test_money_and_work():
    b = _book(spent=[{"date": "2026-02-01", "line": "A", "amount": 2000, "note": ""}, {"date": "2026-02-01", "line": "B", "amount": 1200, "note": ""}, {"date": "2026-02-01", "line": "", "amount": 100, "note": ""}])
    m = pg.money(b, T)
    assert (m["plan"], m["spent"], m["left"], m["other"]) == (4000, 3300, 700, 100)
    assert m["end"] == pytest.approx(3300 / (356 / 729))
    assert pg.work_share(b) == pytest.approx((1 * 3000 + .2 * 1000) / 4000)
    assert [(w["state"], w["late"]) for w in pg.work(b, T)] == [("Done", 0), ("Late", 22)]
    said = " ".join(c[1] for c in pg.checks(b, T))
    assert "Late activities: Plant" in said and "over their plan: B" in said and "without a budget line: 100" in said


def test_money_faster_than_work_is_told():
    b = _book(work=[{"what": "Train", "place": "", "start": "2026-01-01", "end": "2027-10-01", "done": 10, "line": "A"}], spent=[{"date": "2026-02-01", "line": "A", "amount": 3000, "note": ""}])
    assert any(c[0] == "bad" and "75 % of the money" in c[1] for c in pg.checks(b, T))


def test_a_quiet_programme_is_good():
    b = _book(work=[{"what": "Train", "place": "", "start": "2026-01-01", "end": "2027-10-01", "done": 50, "line": "A"}], targets=[], spent=[{"date": "2026-02-01", "line": "A", "amount": 1500, "note": ""}],
              visits=[_visit("2026-12-01", "Huye", 5, 5, 0), _visit("2026-12-01", "Karama", 5, 5, 0)])
    assert [c[0] for c in pg.checks(b, T)] == ["good"]


def test_report_until_a_day():
    b = pg.until(_book(), dt.date(2026, 2, 28))
    assert pg.people(b)["seats"] == 30 and pg.results(b, dt.date(2026, 2, 28))[0]["now"] is None


def test_mistakes_are_told():
    b = _book(visits=[_visit("2026-02-01", "Huye", 2, 1, 6)])
    b["about"]["end"] = "2025-01-01"
    b["budget"].append({"line": "A", "plan": 5.0})
    assert len(pg.problems(b)) == 3
    assert pg.problems(_book()) == []


# ---------------- privacy ----------------
@pytest.mark.parametrize("text,bad", [("call 0788 123 456", True), ("+250 788 123 456", True), ("1 1990 8 0012345 1 23", True), ("a.b@c.rw", True), ("2026-12-31", False), ("at 30.123456789", False), ("1,200,000 RWF", False),
                                      ("12 kits and 5 pumps in 2026", False), ("", False), ("-1.94412, 30.06188", False)])
def test_private_data(text, bad):
    assert bool(pg.private(text)) == bad


def test_private_data_is_found_everywhere():
    b = _book(visits=[_visit("2026-02-01", "Huye", 2, 1, 0, seen="Ask 0788123456")])
    b["about"]["story"] = "write to me@home.rw"
    assert {t for t, _ in pg.private_in(b)} == {"visits", "about"}


# ---------------- photos ----------------
def _camera(gps=True):
    from PIL import Image
    im = Image.effect_noise((2400, 1800), 60).convert("RGB")
    e = Image.Exif()
    e[0x010F], e[0x0132], e[0x013B] = "Phone of someone", "2026:11:05 10:20:30", "Owner Name"
    if gps:
        e[0x8825] = {1: "S", 2: (1.0, 56.0, 38.4), 3: "E", 4: (30.0, 3.0, 43.2)}
    b = io.BytesIO()
    im.save(b, "JPEG", exif=e)
    return b.getvalue()


def test_photo_is_small_and_without_hidden_data():
    from PIL import Image
    x = pg.photo(_camera())
    raw = base64.b64decode(x["jpg"])
    assert (x["lat"], x["lon"], x["date"]) == (pytest.approx(-1.944), pytest.approx(30.062), "2026-11-05")
    assert len(raw) <= pg.PHOTO_KB * 1024 and b"Owner" not in raw and b"Phone" not in raw and not dict(Image.open(io.BytesIO(raw)).getexif())
    assert pg.photo(_camera(False))["lat"] is None
    with pytest.raises(pg.BadFile):
        pg.photo(b"this is not a picture")


# ---------------- files ----------------
def test_saved_programme_comes_back_the_same_and_bad_ones_do_not_break():
    b = _book()
    assert pg.clean(json.loads(json.dumps(b))) == b
    for bad in ({}, {"about": 3, "places": "x", "visits": [1, None, {"women": "many", "date": 5}]}, {"photos": [{"jpg": "PHNjcmlwdD4="}]}):
        assert pg.clean(bad)["photos"] == [] and pg.checks(pg.clean(bad), T) is not None


def test_excel_form_comes_back():
    import openpyxl
    b = _book()
    wb = openpyxl.load_workbook(io.BytesIO(downloads.excel(pg.template(b))))
    ws = wb.worksheets[0]
    head = [c.value for c in ws[1]]
    assert head == list(pg.FORM.values())
    for i, r in enumerate((["2026-12-01", "Huye", "Train", 7, 3, 2, 0, "Trees", 40, "ok", ""], [dt.datetime(2026, 12, 2), "Nowhere", "", 1, 1], ["soon", "Huye"], ["2026-12-03", "Huye", "", 1, 1, 0, 0, "", None, "0788123456", ""]), 2):
        for j, v in enumerate(r, 1):
            ws.cell(i, j, v)
    out = io.BytesIO()
    wb.save(out)
    good, bad = pg.read_visits(out.getvalue(), b)
    assert len(good) == 1 and good[0]["women"] == 7 and good[0]["value"] == 40 and len(bad) == 3
    good, _ = pg.read_visits("Date;Place;Women\n2026-12-05;Karama;9\n".encode(), b)
    assert good[0]["women"] == 9
    with pytest.raises(pg.BadFile):
        pg.read_visits(b"a,b\n1,2\n", b)


def test_french_excel_form_comes_back(monkeypatch):
    import openpyxl

    import i18n
    i18n.install()
    monkeypatch.setattr(i18n, "lang", lambda: "fr")
    b = _book()
    wb = openpyxl.load_workbook(io.BytesIO(downloads.excel(pg.template(b))))
    ws = wb.worksheets[0]
    head = [c.value for c in ws[1]]
    assert head[1] == "Lieu" and "Femmes" in head
    for j, v in enumerate(["2026-12-01", "Huye", "Train", 7, 3, 2, 0, "Trees", 40, "ok", ""], 1):
        ws.cell(2, j, v)
    out = io.BytesIO()
    wb.save(out)
    good, bad = pg.read_visits(out.getvalue(), b)
    assert not bad and good[0]["women"] == 7 and good[0]["target"] == "Trees"


def test_titles_of_columns_with_settings_are_french(monkeypatch):
    import pandas as pd
    import streamlit as st

    import i18n
    monkeypatch.setattr(i18n, "lang", lambda: "fr")
    d = {"data": pd.DataFrame({"Women": [1], "Men": [2]}), "column_config": {"Women": st.column_config.NumberColumn(min_value=0), "Men": st.column_config.NumberColumn("My title")}}
    i18n._headers(d, None)
    assert d["column_config"]["Women"]["label"] == "Femmes" and d["column_config"]["Men"]["label"] == "My title"


def test_gis_file_has_places_and_photos():
    b = _book(photos=[{"date": "2026-11-05", "place": "Huye", "words": "x", "jpg": pg.photo(_camera())["jpg"], "lat": -1.944, "lon": 30.062}])
    la = pg.layers(b)
    assert la["places"][0]["props"]["seats"] == 54 and len(la["photos"]) == 1
    assert len(gf.geopackage(la)) > 1000
    assert any("5 km" in c[1] for c in pg.checks(_book(photos=[{**b["photos"][0], "place": "Karama"}]), T))


def test_report_has_all_parts():
    import programme_pdf
    import programme_tab as pt
    b = pg.example("Rwanda", "Huye", T, "RWF")
    b["photos"] = [{"date": "2026-11-05", "place": b["places"][0]["name"], "words": "Drip kit", "jpg": pg.photo(_camera())["jpg"], "lat": None, "lon": None}] * 7
    b["about"]["story"] = "The farmers changed the way they water. " * 60
    pdf = programme_pdf.build(b, T, pt.COUNTED)
    assert pdf[:4] == b"%PDF" and pdf.count(b"/Type /Page ") + pdf.count(b"/Type /Page\n") >= 8
    t = pt.tables(b, T)
    assert t["Budget"].iloc[-1]["Spent"] == 9_700_000 and t["Results"].iloc[0]["Now"] == 30
    assert downloads.excel(t)[:2] == b"PK"


# ---------------- the page ----------------
def _page(book=None, **query):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(pathlib.Path(pg.__file__).with_name("app.py")), default_timeout=90)
    for k, v in {"for": "programme", "place": "Huye", **query}.items():
        at.query_params[k] = v
    if book:
        at.session_state["pg_book"] = book
    at.run()
    assert not at.exception, at.exception
    return at


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_page_from_the_example_to_the_report(lang):
    at = _page(lang=lang)
    at.button(key="pg_example").click().run()
    assert not at.exception and not at.error and at.session_state["pg_book"]["about"]["example"]
    assert any(("invented" if lang == "en" else "invent") in w.value for w in at.warning)
    at.toggle(key="pg_ready").set_value(True).run()
    assert not at.exception and not at.error and not any("not available" in c.value or "pas disponible" in c.value for c in at.caption)
    at.button(key="pg_wipe").click().run()
    assert not at.exception and at.session_state["pg_book"]["places"] == []


def test_field_form_adds_one_visit_and_refuses_private_data():
    at = _page(_book())
    n = len(at.session_state["pg_book"]["visits"])
    at.number_input(key="pg_f_women").set_value(8)
    at.text_area(key="pg_f_seen").set_value("Call 0788123456")
    at.button(key="FormSubmitter:pg_form-💾 Save this visit").click().run()
    assert not at.exception and at.error and len(at.session_state["pg_book"]["visits"]) == n
    at.number_input(key="pg_f_women").set_value(8)
    at.text_area(key="pg_f_seen").set_value("The pump works")
    at.button(key="FormSubmitter:pg_form-💾 Save this visit").click().run()
    v = at.session_state["pg_book"]["visits"]
    assert not at.exception and not at.error and len(v) == n + 1 and v[-1]["women"] == 8 and v[-1]["place"] == "Huye"


def test_places_are_added_from_the_list():
    at = _page()
    at.multiselect(key="pg_s_Huye").set_value(["Karama"]).run()
    at.button(key="pg_add").click().run()
    p = at.session_state["pg_book"]["places"]
    assert not at.exception and [x["name"] for x in p] == ["Karama"] and p[0]["lat"] == pytest.approx(-2.608)


def test_no_report_with_private_data():
    b = _book()
    b["visits"][0]["seen"] = "0788123456"
    at = _page(b)
    assert at.error and not [t for t in at.toggle if t.key == "pg_ready"]


def test_the_programme_belongs_to_the_project(monkeypatch):
    monkeypatch.setattr("rights.may_create", lambda *a: True)
    at = _page(_book())
    at.session_state["pj_todo"] = ("First", "", False)
    at.run()
    at.session_state["pj_todo"] = ("Second", "", True)
    at.run()
    assert not at.exception and at.session_state["pg_book"]["places"] == []
    first = next(r for r in at.session_state["pj_local"].values() if r["name"] == "First")
    assert len(first["data"]["state"]["pg_book"]["visits"]) == 6
    at.selectbox(key="pj_pick").set_value(first["id"]).run()
    assert not at.exception and len(at.session_state["pg_book"]["visits"]) == 6
