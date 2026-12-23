"""Water log, field check, farm score and the files for other programs."""
import copy
import csv
import datetime as dt
import io
import json
import xml.etree.ElementTree as ET
import zipfile

import pytest

import areas
import copilot as cp
import farm_mgmt as fm
import farm_records as fr
import farm_tables as ft
import manage_tab
from conftest import section
from test_sustain import APP
from streamlit.testing.v1 import AppTest

T = dt.date(2026, 12, 23)
DRY = dt.date(2026, 7, 20)                     # in December the usual rain of Musanze is enough; in July it is not
RING = [[29.63, -1.50], [29.631, -1.50], [29.631, -1.501], [29.63, -1.501]]


def _farm(musanze, day):
    lat, lon, clim = musanze
    book = fm.demo_book(clim, lat, lon, "Musanze", day)
    book["watering"], book["inspections"] = [], []
    return {"book": book, "clim": clim, "lat": lat, "boqs": manage_tab._boqs(book, clim, lat), "code": areas.locate(lat, lon)["code"]}


@pytest.fixture
def demo(musanze):
    return _farm(musanze, T)


@pytest.fixture
def dry(musanze):
    return _farm(musanze, DRY)


def _need(f, i=1):
    return next(x for x in fr.water_state(f["book"], f["boqs"], DRY) if x["id"] == f["book"]["crop_plans"][i]["id"])


# ---------------- water ----------------
@pytest.mark.parametrize("amount,unit,flow,m3", [(500, "Litres", 0, .5), (10, "Jerrycans of 20 litres", 0, .2), (3, "m³", 0, 3), (2, "Hours of pumping", 50, 6), (2, "Hours of pumping", 0, 0)])
def test_water_units(amount, unit, flow, m3):
    assert fr.to_m3(amount, unit, flow) == pytest.approx(m3)


def test_water_days_add_up_to_the_plan(demo):
    r = demo["boqs"][demo["book"]["crop_plans"][1]["id"]]
    assert sum(fm.water_days(r).values()) == pytest.approx(r["water"]["total_m3"], rel=.02) and min(fm.water_days(r)) == r["plant"]


def test_no_log_is_never_called_enough(demo):
    rows = fr.water_state(demo["book"], demo["boqs"], T)
    assert len(rows) == 2 and all(x["level"] is None and x["given"] == 0 for x in rows)                # the beans have only rain: no log needed
    assert {x["plot"] for x in rows} == {"B", "C"}


@pytest.mark.parametrize("share,level,word", [(.3, 2, "Only"), (.7, 1, "Only"), (1, 0, "about the water"), (1.6, 1, "More water")])
def test_too_little_right_and_too_much(dry, share, level, word):
    need, pid = _need(dry)["need"], dry["book"]["crop_plans"][1]["id"]
    assert need > 0
    fr.add_water(dry["book"], pid, DRY - dt.timedelta(1), "Drip", need * share)
    x = _need(dry)
    assert x["level"] == level and word in x["what"] and x["next"] and abs(x["pct"] - 100 * share) <= 3


def test_coming_rain_changes_the_advice(dry):
    fr.add_water(dry["book"], dry["book"]["crop_plans"][1]["id"], DRY, "Drip", .1)
    wet = [{"date": str(DRY + dt.timedelta(i)), "rain": 10.0} for i in range(5)]
    x = next(x for x in fr.water_state(dry["book"], dry["boqs"], DRY, wet) if x["plot"] == "B")
    assert "Rain is in the forecast" in x["next"] and "missing" in _need(dry)["next"]


def test_watering_in_a_wet_month_is_not_called_too_little(demo):
    fr.add_water(demo["book"], demo["book"]["crop_plans"][1]["id"], T, "Drip", 1)
    x = next(x for x in fr.water_state(demo["book"], demo["boqs"], T) if x["plot"] == "B")
    assert x["level"] == 0 and "no extra water" in x["what"]


def test_rain_was_enough_covers_seven_days_and_old_logs_do_not_count(dry):
    pid, before = dry["book"]["crop_plans"][1]["id"], _need(dry)["need"]
    fr.add_water(dry["book"], pid, DRY - dt.timedelta(40), "Drip", 99)
    assert _need(dry)["level"] is None
    fr.add_water(dry["book"], pid, DRY, fr.RAIN, 5)
    x = _need(dry)
    assert x["given"] == 0 and 0 < x["need"] < before
    fr.add_water(dry["book"], pid, DRY - dt.timedelta(7), fr.RAIN, 0)
    assert _need(dry)["level"] == 0 and "no extra water" in _need(dry)["what"]


def test_farm_pdf_shows_the_score_and_opens_without_one(demo):
    import manage_pdf
    from pypdf import PdfReader
    text = lambda b, q: PdfReader(io.BytesIO(manage_pdf.build(b, q, [], T))).pages[0].extract_text()
    mark = fr.score(demo["book"], demo["boqs"], T)["total"]
    assert f"Farm score: {mark} / 100" in text(demo["book"], demo["boqs"])
    assert "Farm score" not in text(fm.new_book("x"), {})


def test_example_farm_has_examples_that_fit_the_season(musanze):
    lat, lon, clim = musanze
    wet, sunny = (fm.demo_book(clim, lat, lon, "Musanze", day) for day in (T, DRY))
    assert {x["how"] for x in wet["watering"]} == {fr.RAIN} and all(x["m3"] > 0 for x in sunny["watering"])
    got = {x["plot"]: x["level"] for x in fr.water_state(sunny, manage_tab._boqs(sunny, clim, lat), DRY)}
    assert got == {"B": 0, "C": 2}                                                                     # the potatoes got enough, the cabbage too little


# ---------------- field check ----------------
GOOD = {k: v[1][0] for k, v in fr.CHECKS.items()}


def test_every_answer_has_advice_and_good_answers_give_none(demo):
    assert set(fr.FIX) == set(fr.CHECKS) and fr.findings(GOOD) == [] and fr.findings({}) == []
    for key, (_, answers) in fr.CHECKS.items():
        for i in (1, 2):
            f, = fr.findings({**GOOD, key: answers[i]})
            assert f["level"] == i and f["key"] == key and all(isinstance(f[k], str) and f[k] for k in ("what", "why", "next", "task"))
    assert fr.findings({**GOOD, "soil": "Standing water"})[0]["next"] == "Open the drains today."


def test_a_check_makes_each_task_once_and_the_warning_ends_when_it_is_done(demo):
    b = demo["book"]
    x = fr.add_check(b, demo["boqs"], "B", T, {**GOOD, "leaves": "Many", "weeds": "Some"}, "Worker 1")
    assert x["crop"] == "Irish potatoes" and x["plan_id"] == b["crop_plans"][1]["id"]
    assert [f["key"] for _, got in fr.open_findings(b, T) for f in got] == ["leaves", "weeds"]
    assert fr.make_tasks(b, x, T, "Worker 1") == 2 and fr.make_tasks(b, x, T) == 0
    new = [t for t in b["tasks"] if t.get("check_id") == x["id"]]
    assert {t["due"] for t in new} == {"2026-12-24", "2026-12-27"} and all(t["status"] == "To do" and t["worker"] == "Worker 1" for t in new)
    new[0]["status"] = "Done"
    assert [f["key"] for _, got in fr.open_findings(b, T) for f in got] == ["weeds"]
    fr.add_check(b, demo["boqs"], "B", T + dt.timedelta(1), GOOD)
    assert not fr.open_findings(b, T + dt.timedelta(1))                                                # the newest check counts


def test_plots_that_nobody_checked(demo):
    b = demo["book"]
    assert {p for p, n in fr.not_checked(b, demo["boqs"], T)} == {"A", "B", "C"}
    fr.add_check(b, demo["boqs"], "A", T - dt.timedelta(3), GOOD)
    fr.add_check(b, demo["boqs"], "B", T - dt.timedelta(20), GOOD)
    b["disease_reports"] = [{"plot": "C", "date": str(T), "status": "Suspected", "crop": "Cabbage", "problem": "Black rot"}]
    assert fr.not_checked(b, demo["boqs"], T) == [("B", 20)]


# ---------------- score ----------------
def test_no_score_without_records():
    s = fr.score(fm.new_book(), {}, T)
    assert s["total"] is None and s["grade"] is None and all(p["points"] is None and p["fact"] for p in s["parts"]) and not fr.raise_score(s)


def test_score_is_the_plain_average_and_moves_with_the_work(demo):
    b = demo["book"]
    s = fr.score(b, demo["boqs"], T)
    known = [p["points"] for p in s["parts"] if p["points"] is not None]
    assert s["total"] == round(sum(known) / len(known)) and all(0 <= p <= 100 for p in known) and s["known"] == len(known) >= fr.MIN_PARTS
    part = lambda x, k: next(p for p in x["parts"] if p["key"] == k)["points"]  # noqa: E731
    assert part(s, "checks") == 0 and part(s, "water") is None and part(s, "harvest") is None
    for plot in "ABC":
        fr.add_check(b, demo["boqs"], plot, T, GOOD)
    better = fr.score(b, demo["boqs"], T)
    assert part(better, "checks") == 100 and better["total"] > s["total"]
    late = copy.deepcopy(b)
    for t in late["tasks"]:
        if fm.d(t["due"]) < T - dt.timedelta(2):
            t["status"], t["done_on"] = "To do", ""
    assert part(fr.score(late, demo["boqs"], T), "work") == 0
    assert [p["points"] for p in fr.raise_score(s)] == sorted(p["points"] for p in fr.raise_score(s))


def test_score_of_steep_land_and_harvest(demo):
    b, part = demo["book"], lambda k, day=T: next(p for p in fr.score(demo["book"], demo["boqs"], day)["parts"] if p["key"] == k)
    assert part("soil")["points"] is None
    b["plots"][0]["slope_pct"], b["plots"][2]["slope_pct"] = 25, 4
    assert part("soil")["points"] == 0
    b["practices"] = [{"plot": "A", "practice": "Terraces"}]
    assert part("soil")["points"] == 100
    p = b["crop_plans"][0]
    r = demo["boqs"][p["id"]]
    b["harvests"] = [{"plan_id": p["id"], "date": str(r["harvest"]), "harvested_kg": r["harvest_kg"] / 2}]
    assert part("harvest", r["harvest"])["points"] is None and part("harvest", r["harvest"] + dt.timedelta(31))["points"] == 50


# ---------------- other parts of the app ----------------
def test_radar_uses_the_log_and_the_checks(dry):
    b = dry["book"]
    days = [{"date": str(DRY + dt.timedelta(i)), "rain": 3.0, "chance": 40, "tmax": 24.0, "gust": 20.0, "dir": 90} for i in range(16)]
    get = lambda: {x["key"]: x for x in cp.radar(b, dry["boqs"], days, DRY, dry["code"], "Rwanda")}  # noqa: E731
    before = get()
    fr.add_water(b, b["crop_plans"][1]["id"], DRY, "Drip", .1)
    fr.add_check(b, dry["boqs"], "B", DRY, {**GOOD, "pests": "Many", "soil": "Standing water"})
    now = get()
    assert not any("% of the water" in s["what"] for s in before["water"]["signs"]) and any("% of the water" in s["what"] and s["level"] == 2 for s in now["water"]["signs"])
    assert any("insects" in s["what"] for s in now["plants"]["signs"])
    assert any("standing" in s["what"] for s in now["soil"]["signs"]) and any("nobody checked" in s["what"] for s in now["plants"]["signs"])


def test_the_ai_gets_the_records_without_names(demo):
    b = demo["book"]
    b["plots"][1]["name"] = b["crop_plans"][1]["plot"] = "Mukamana"
    fr.add_check(b, demo["boqs"], "Mukamana", T, {**GOOD, "leaves": "Some"}, "Worker 1", "call Mukamana 0788123456")
    fr.add_water(b, b["crop_plans"][1]["id"], T, "Drip", 2, "Mukamana did it")
    m = cp.masked(b)
    text = cp.facts(m, manage_tab._boqs(m, demo["clim"], demo["lat"]), [], T, demo["code"], "Rwanda")
    assert "Field check of PLOT2" in text and "Water log, Irish potatoes on PLOT2" in text and "Farm score" in text
    assert not any(x in text + json.dumps(m) for x in ("Mukamana", "0788", "Worker 1"))


def test_old_farm_books_open_and_the_new_lists_are_saved(demo):
    old = {k: v for k, v in demo["book"].items() if k not in ("watering", "inspections")}
    assert fr.water_state(old, demo["boqs"], T) and fr.not_checked(old, demo["boqs"], T) and fr.score(old, demo["boqs"], T) and fr.package(old, demo["boqs"], T)
    cp.masked(old)
    fr.add_check(demo["book"], demo["boqs"], "B", T, GOOD)
    saved = ft.clean(demo["book"])
    assert saved["inspections"] == demo["book"]["inspections"] and ft.rows(saved, demo["boqs"])["farms"]                      # the database tables did not change


# ---------------- files ----------------
def test_zip_has_tables_and_map_files(demo):
    b = demo["book"]
    b["plots"][0]["ring"], b["plots"][0]["name"] = RING, "A & <B>"
    b["crop_plans"][0]["plot"] = "A & <B>"
    b["workers"][0].update(name="Uwase Alice", phone="0788111222")
    for t in b["tasks"]:
        t["worker"] = "Uwase Alice"
    b["expenses"][0]["item"] = "=1+1"
    b["income"] = [{"date": str(T), "buyer": "Kamali", "amount": -5}]
    boqs = manage_tab._boqs(b, demo["clim"], demo["lat"])
    z = zipfile.ZipFile(io.BytesIO(fr.package(b, boqs, T)))
    text = {n: z.read(n).decode("utf-8-sig") for n in z.namelist()}
    assert {"README.txt", "map/plots.geojson", "map/plots.kml", "tables/tasks.csv", "tables/plots.csv", "tables/income.csv"} <= set(text) and "EXAMPLE DATA" in text["README.txt"]
    assert not any(x in t for t in text.values() for x in ("Uwase", "0788111222", "Kamali"))
    assert len(list(csv.DictReader(io.StringIO(text["tables/tasks.csv"])))) == len(b["tasks"])
    spent = list(csv.DictReader(io.StringIO(text["tables/expenses.csv"])))
    assert spent[0]["item"] == "'=1+1" and list(csv.DictReader(io.StringIO(text["tables/income.csv"])))[0]["amount"] == "-5"
    feats = json.loads(text["map/plots.geojson"])["features"]
    ring = feats[0]["geometry"]["coordinates"][0]
    assert len(feats) == 1 and ring[0] == ring[-1] and len(ring) == 5 and feats[0]["properties"]["crop"] == "Beans (bush)"
    assert sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(ring, ring[1:])) > 0
    root = ET.fromstring(text["map/plots.kml"])
    assert [e.text for e in root.iter("{http://www.opengis.net/kml/2.2}name")][1] == "A & <B>"
    whole = zipfile.ZipFile(io.BytesIO(fr.package(b, boqs, T, people=True)))
    assert "Uwase Alice" in whole.read("tables/workers.csv").decode("utf-8-sig") and "share this file with care" in whole.read("README.txt").decode()


def test_zip_of_an_empty_farm():
    z = zipfile.ZipFile(io.BytesIO(fr.package(fm.new_book(), {}, T)))
    assert z.namelist() == ["README.txt"]


# ---------------- pages ----------------
def _page(musanze, name, **change):
    lat, lon, clim = musanze
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["mg_book"] = {**fm.demo_book(clim, lat, lon, "Musanze", dt.date.today()), **change}
    at.query_params["for"], at.query_params["place"] = "manage", "Musanze"
    at.run()
    at = section(at, name)
    assert not at.exception, at.exception
    return at


def test_water_page_saves_a_watering(musanze):
    at = _page(musanze, "🚿 Water log")
    n = len(at.session_state["mg_book"]["watering"])
    at.number_input(key="wl_amount_Litres").set_value(1500.0)
    next(b for b in at.button if b.label == "Save the watering").click().run()
    assert not at.exception and len(at.session_state["mg_book"]["watering"]) == n + 1 and at.session_state["mg_book"]["watering"][-1]["m3"] == 1.5
    next(b for b in at.button if b.label == "Save the watering").click().run()
    assert at.error or len(at.session_state["mg_book"]["watering"]) == n + 2


def test_check_page_saves_and_makes_tasks(musanze):
    at = _page(musanze, "📋 Field check", inspections=[])
    next(r for r in at.radio if r.label == "Weeds?").set_value("Many")
    next(b for b in at.button if b.label == "Save the check").click().run()
    book = at.session_state["mg_book"]
    assert not at.exception and len(book["inspections"]) == 1 and book["inspections"][0]["weeds"] == "Many"
    n = len(book["tasks"])
    next(b for b in at.button if "Make tasks" in b.label).click().run()
    assert not at.exception and len(at.session_state["mg_book"]["tasks"]) == n + 1


@pytest.mark.parametrize("name", ["🏅 Farm score", "📈 Reports", "📊 Dashboard"])
def test_other_pages_open_with_the_new_records(musanze, name):
    _page(musanze, name)


@pytest.mark.parametrize("name", ["🏅 Farm score", "📋 Field check", "🚿 Water log", "📈 Reports"])
def test_pages_open_for_an_empty_farm(musanze, name):
    _page(musanze, name, **{k: v for k, v in fm.new_book().items() if isinstance(v, list)})
