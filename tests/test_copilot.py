"""AI centre: farm facts without names, the number check, risk radar, what if and the weekly report."""
import copy
import datetime as dt
import io

import openpyxl
import pandas as pd
import pytest

import areas
import copilot as cp
import copilot_pdf
import crop_inputs as ci
import downloads
import farm_mgmt as fm
import farm_tables as ft
import insight as ins
import manage_tab
from test_sustain import APP
from test_workspace import _ai, _ok, db  # noqa: F401
from streamlit.testing.v1 import AppTest

T = dt.date(2026, 12, 23)
CALM = [{"date": str(T + dt.timedelta(i)), "rain": 3.0, "chance": 40, "tmax": 24.0, "gust": 20.0, "dir": 90} for i in range(16)]


@pytest.fixture
def demo(musanze):
    lat, lon, clim = musanze
    book = fm.demo_book(clim, lat, lon, "Musanze", T)
    return {"book": book, "clim": clim, "lat": lat, "boqs": manage_tab._boqs(book, clim, lat), "code": areas.locate(lat, lon)["code"]}


def _radar(f, days=CALM, today=T, code="same"):
    got = cp.radar(f["book"], manage_tab._boqs(f["book"], f["clim"], f["lat"]), days, today, f["code"] if code == "same" else code, "Rwanda")
    return {x["key"]: x for x in got}


# ---------------- facts and names ----------------
def test_the_ai_gets_no_names(demo):
    b = demo["book"]
    b["farm"].update(name="Uwase family farm", owner="Uwase Alice")
    b["plots"][0]["name"], b["crop_plans"][0]["plot"], b["plots"][0]["notes"] = "Mugabo field", "Mugabo field", "call 0788000000"
    b["workers"][0].update(name="Mugabo Jean", phone="0788111222")
    b["tasks"][0].update(task="Weeding with Mugabo Jean", status="To do", due=str(T), notes="0788333444")
    m = cp.masked(b)
    text = cp.facts(m, manage_tab._boqs(m, demo["clim"], demo["lat"]), CALM, T, demo["code"], "Rwanda")
    for secret in ("Uwase", "Mugabo", "0788", "Worker 2"):
        assert secret not in text, secret
    assert "PLOT1" in text and "Weeding with a worker" in text and "Beans (bush)" in text and "Risk radar" in text
    assert b["farm"]["owner"] == "Uwase Alice" and b["plots"][0]["name"] == "Mugabo field"            # the farm itself is not changed


def test_plot_names_go_out_as_codes_and_come_back(demo):
    demo["book"]["plots"][1]["name"] = "Valley"
    assert cp.hide("Water for valley and plot A? A good day", demo["book"]) == "Water for PLOT2 and PLOT1? A good day"
    assert cp.names("PLOT2 first, then PLOT 1, not PLOT9.", demo["book"]) == "“Valley” first, then “A”, not PLOT9."
    assert cp.names("PLOT1", None) == "PLOT1"


@pytest.mark.parametrize("answer,known,new", [
    ("Buy 50 kg of NPK.", "To buy: NPK 50 kg", []), ("Buy 60 kg of NPK.", "To buy: NPK 50 kg", ["60 kg"]), ("Your profit is RWF 1,234,500.", "profit 1234500", []),
    ("Le bénéfice est de 1 234 500 RWF.", "profit 1,234,500", []), ("Il faut 0,85 m³.", "water 0.85 m³", []), ("Water 3 times a week.", "", None),
    ("1. Weed\n2. Mulch\n3. Water 20 mm", "rain 20 mm", []), ("Spray 2 litres.", "", ["2 litres"]), ("Harvest in 2027 gives 40 % more.", "harvest 12 Jan 2027", ["40 %"]), ("Go and look.", "", None)])
def test_numbers_that_are_not_in_the_data(answer, known, new):
    assert cp.new_numbers(answer, known) == new


# ---------------- radar ----------------
def test_radar_without_data_never_says_safe():
    got = {x["key"]: x for x in cp.radar(fm.new_book(), {}, [], T, None, "Rwanda")}
    assert len(got) == 8 and all(x["level"] is None for x in got.values()) and set(cp.EMPTY) == set(got)


def test_radar_of_a_quiet_farm_and_of_a_farm_in_trouble(demo):
    quiet = _radar(demo)
    assert quiet["weather"]["level"] == 0 and quiet["work"]["level"] is not None and quiet["money"]["level"] is not None
    bad = [{**d, "rain": 120.0 if i == 2 else 0.0, "gust": 80.0, "tmax": 41.0} for i, d in enumerate(CALM)]
    demo["book"]["plots"][2]["slope_pct"] = 25
    late = next(t for t in demo["book"]["tasks"] if t["status"] == "To do")
    late["due"] = str(T - dt.timedelta(20))
    got = _radar(demo, bad)
    assert got["weather"]["level"] == 3 and got["soil"]["level"] == 3 and got["soil"]["signs"][0]["where"] == ["C"] and got["work"]["level"] == 3
    assert all(z["what"] and z["next"] for x in got.values() for z in x["signs"])
    lv = [x["level"] if x["level"] is not None else -1 for x in cp.radar(demo["book"], demo["boqs"], bad, T, demo["code"], "Rwanda")]
    assert lv == sorted(lv, reverse=True)


def test_radar_water_money_plants_stock_and_rotation(demo):
    b = demo["book"]
    dry = next(c for c in ins.watch("Kenya")["areas"] if ins.reading(c)[0] == "drought")
    got = _radar(demo, code=dry)
    assert got["water"]["level"] == 2 and got["plants"]["level"] >= 1                                       # beans have only rain
    p = b["crop_plans"][1]
    p["price_kg"] = .01
    assert _radar(demo)["money"]["level"] >= 2 and "loses money" in _radar(demo)["money"]["signs"][0]["what"]
    b["disease_reports"].append({"date": str(T), "plot": "B", "crop": "Irish potatoes", "problem": "Late blight", "status": "Suspected"})
    assert _radar(demo)["plants"]["level"] == 2 and "Late blight" in _radar(demo)["plants"]["signs"][0]["what"]
    b["disease_reports"][0]["date"] = str(T - dt.timedelta(60))
    assert not any("Late blight" in z["what"] for z in _radar(demo)["plants"]["signs"])                      # old news
    t = next(t for t in b["tasks"] if t["status"] == "To do" and t["item"])
    t["due"], b["moves"] = str(T + dt.timedelta(2)), []
    assert _radar(demo)["stock"]["level"] == 3
    assert _radar(demo)["rotation"]["level"] == 0 or _radar(demo)["rotation"]["signs"]
    b["history"] = [{"plot": "B", "season": "Last season", "crop": "Tomato (open field)"}]
    assert _radar(demo)["rotation"]["level"] == 1 and "already planted" in _radar(demo)["rotation"]["signs"][0]["next"]
    b["crop_plans"][1]["plant"] = str(T + dt.timedelta(20))                                                  # still time to choose another crop
    assert _radar(demo)["rotation"]["level"] == 2 and "Plant" in _radar(demo)["rotation"]["signs"][0]["next"]
    b["crop_plans"][1]["plant"] = str(T - dt.timedelta(400))
    assert not _radar(demo)["rotation"]["signs"]                                                             # an old season


# ---------------- what if ----------------
def test_what_if_by_hand(demo):
    f = (demo["book"], demo["clim"], demo["lat"], T)
    same = cp.what_if(*f)
    assert len(same["rows"]) == 3 and all(same["total"][k] == same["total"][k + "2"] for k in ("kg", "income", "cost", "water"))
    t = cp.what_if(*f, price=-20, cost=15)["total"]
    assert t["income2"] == pytest.approx(.8 * t["income"], abs=3) and t["cost2"] == pytest.approx(1.15 * t["cost"], abs=3) and t["profit2"] == pytest.approx(t["income2"] - t["cost2"], abs=3)
    dry = cp.what_if(*f, rain=-50)
    beans, potatoes = (next(r for r in dry["rows"] if r["crop"] == c) for c in ("Beans (bush)", "Irish potatoes"))
    a = fm.plan_boq(demo["book"]["crop_plans"][0], demo["clim"], demo["lat"])
    b = fm.plan_boq(demo["book"]["crop_plans"][0], {**demo["clim"], "rain_mm": [x / 2 for x in demo["clim"]["rain_mm"]]}, demo["lat"])
    assert beans["kg2"] == pytest.approx(beans["kg"] * (1 - 1.15 * (1 - cp.served(b))) / (1 - 1.15 * (1 - cp.served(a))), abs=2) and beans["kg2"] < beans["kg"]
    assert potatoes["kg2"] == potatoes["kg"] and potatoes["water2"] > potatoes["water"]                     # watered: same harvest, more water
    assert all(r["kg2"] == r["kg"] for r in cp.what_if(*f, rain=60)["rows"])                                 # more rain is not more harvest
    assert cp.what_if(demo["book"], None, demo["lat"], T, rain=-50)["total"]["kg2"] == dry["total"]["kg"]    # without climate the rain does nothing


def test_what_if_leaves_out_finished_crops_and_explains(demo):
    b = copy.deepcopy(demo["book"])
    b["harvests"].append({"plan_id": b["crop_plans"][0]["id"], "date": str(T), "harvested_kg": 100})
    assert len(cp.what_if(b, demo["clim"], demo["lat"], T)["rows"]) == 2
    assert cp.what_if(b, demo["clim"], demo["lat"], T + dt.timedelta(400))["rows"] == []
    f = (demo["book"], demo["clim"], demo["lat"], T)
    for case in cp.cases(demo["code"]).values():
        said = dict(cp.meaning(cp.what_if(*f, **case), "USD"))
        assert said["What happens"] and said["What to do next"]
    loss = dict(cp.meaning(cp.what_if(*f, price=-60, cost=100), "USD"))
    assert "would lose USD" in loss["What happens"] and "Do not start" in loss["What to do next"]
    assert set(cp.KY) <= set(ci.BOOK) and cp.KY["Maize (hybrid)"] == 1.25 and cp.KY["Groundnuts"] == .7


def test_the_driest_year_is_a_measured_one(demo):
    change, dry, mean = cp.driest(demo["code"])
    years = cp.rm.record(demo["code"])["years"]
    assert dry == round(min(years)) and mean == round(sum(years) / len(years)) and change < 0 and cp.driest(None) is None


# ---------------- week and answers ----------------
def _week(demo):
    return cp.week(demo["book"], demo["boqs"], CALM, T, demo["code"], "Rwanda")


def test_week_counts_only_its_own_days(demo):
    b, pid = demo["book"], demo["book"]["crop_plans"][0]["id"]
    b["income"] = [{"date": str(T), "amount": 100, "plan_id": pid}, {"date": str(T - dt.timedelta(6)), "amount": 20, "plan_id": pid}, {"date": str(T - dt.timedelta(7)), "amount": 999, "plan_id": pid}]
    b["expenses"].append({"date": str(T + dt.timedelta(1)), "category": "Labour", "amount": 555, "plan_id": ""})
    w = _week(demo)
    assert w["earned"] == 120 and w["spent"] < 555 and w["rain"] == 21 and w["to"] == T + dt.timedelta(6)
    assert all(T <= fm.d(t["due"]) <= w["to"] for t in w["jobs"]) and all(fm.d(t["due"]) < T for t in w["late"])
    text = cp.week_text(w, "Hill farm", "this week")
    assert text.startswith("*Hill farm*") and "21 mm" in text and len(text) < 2500
    pdf = copilot_pdf.build(w, "DEMO farm", "23 Dec 2026 – 29 Dec 2026")
    assert pdf[:4] == b"%PDF" and len(pdf) > 8000


def test_week_as_excel(demo):
    w = _week(demo)
    sheets = cp.week_tables(w, "Hill farm", "this week")
    book = openpyxl.load_workbook(io.BytesIO(downloads.excel({k: pd.DataFrame(v) for k, v in sheets.items()})))
    assert book.sheetnames[0] == "Summary" and {"Risk radar", "Tasks", "To buy", "Weather"} <= set(book.sheetnames)
    assert book["Tasks"].max_row == 1 + len(w["late"]) + len(w["jobs"]) and book["Weather"].max_row == 8 and book["To buy"].max_row == 1 + len(w["buy"])
    assert book["Weather"]["A2"].value.date() == T and book["Weather"]["B2"].value == 3 and len({r["Part"] for r in sheets["Risk radar"]}) == 8
    empty = cp.week_tables(cp.week(fm.new_book(), {}, [], T, None, "Rwanda"), "x", "y")
    assert openpyxl.load_workbook(io.BytesIO(downloads.excel({k: pd.DataFrame(v) for k, v in empty.items()}))).sheetnames == ["Summary", "Risk radar"]


def test_week_of_an_empty_farm_without_forecast():
    w = cp.week(fm.new_book(), {}, [], T, None, "Rwanda")
    assert w["rain"] is None and cp.first_jobs(w) == [] and copilot_pdf.build(w, "x", "y")[:4] == b"%PDF" and cp.week_text(w, "x", "y") == "*x*\ny"


@pytest.mark.parametrize("kind", list(cp.QUICK.values()))
def test_answers_without_ai(demo, kind):
    f = (demo["book"], demo["boqs"], CALM, T, demo["code"], "Rwanda")
    assert len(cp.answer(kind, *f)) > 20 and cp.answer(kind, fm.new_book(), {}, [], T, None, "Rwanda")
    assert next(k for q, k in cp.QUICK.items() if cp.about(q) == kind) == kind


def test_typed_questions_find_the_farm_answer():
    assert [cp.about(q) for q in ("Do I make a profit?", "Que dois-je acheter ?", "tasks today", "Quel est le risque ?", "How do I plant beans?")] == ["money", "buy", "week", "risk", None]


# ---------------- page ----------------
def _page(book=None, **q):
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["for"], at.query_params["place"] = "ai", "Musanze"
    for k, v in q.items():
        at.query_params[k] = v
    if book:
        at.session_state["mg_book"] = book
    return _ok(at.run())


def _all(at):
    return " ".join(x.value for g in (at.markdown, at.caption, at.info, at.warning) for x in g) + " ".join(str(x.proto.body) for x in at.get("html"))


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_every_part_opens(demo, db, lang):    # noqa: F811
    at = _page(demo["book"], lang=lang)
    for part in ("🎯 Risk radar", "🔮 What if", "📰 Weekly report", "💬 Ask"):
        _ok(at.radio(key="ai_sec").set_value(part).run())
        assert not at.error, part
    at.radio(key="ai_sec").set_value("🔮 What if").run()
    _ok(at.selectbox(key="wi_case").set_value("Everything at once").run())
    assert at.slider(key="wi_price").value == -20 and at.slider(key="wi_cost").value == 15
    _ok(at.slider(key="wi_price").set_value(-10).run())
    assert at.selectbox(key="wi_case").value == "My own numbers"


def test_without_a_farm_the_page_helps(db):    # noqa: F811
    at = _page()
    assert "No farm is open" in _all(at)
    for part in ("🎯 Risk radar", "🔮 What if", "📰 Weekly report"):
        _ok(at.radio(key="ai_sec").set_value(part).run())
    _ok(at.button(key="ai_demo").click().run())
    assert at.session_state["mg_book"]["farm"]["name"].startswith("DEMO") and "not a real farm" in _all(at)


def test_chat_with_the_farm(demo, db, monkeypatch):    # noqa: F811
    seen = _ai(monkeypatch, "Give\nPLOT1\n77\nkg\nfirst.")
    demo["book"]["plots"][0]["name"] = demo["book"]["crop_plans"][0]["plot"] = "Kwa Mama"
    at = _page(demo["book"])
    _ok(at.checkbox(key="fm_ai_ok").check().run())
    _ok(at.chat_input(key="ai_box").set_value("What does Kwa Mama need?").run())
    sent, last = seen[-1][0], at.session_state["ai_chats"][0]["messages"][-1]
    assert "Kwa Mama" not in str(sent) and sent[-1]["content"] == "What does PLOT1 need?" and "FARM BOOK" in sent[0]["content"]
    assert "Kwa Mama" in last["text"] and last["new"] == ["77 kg"]
    assert "Not in your farm data" in _all(at)


def test_exact_answers_need_no_ai(demo, db, monkeypatch):    # noqa: F811
    at = _page(demo["book"])
    _ok(at.button(key="ai_q_money").click().run())
    m = at.session_state["ai_chats"][0]["messages"]
    assert len(m) == 2 and m[1]["exact"] and "By your plan" in m[1]["text"] and "without AI" in _all(at)
    _ok(at.chat_input(key="ai_box").set_value("What are my late tasks?").run())
    assert at.session_state["ai_chats"][0]["messages"][-1]["exact"]


def test_all_my_farms(demo, db):    # noqa: F811
    calm, late = fm.new_book("Calm farm", "Musanze", demo["lat"], 29.63), copy.deepcopy(demo["book"])
    late["farm"]["name"] = "Late farm"
    for x in late["tasks"]:
        x.update(status="To do", due=str(dt.date.today() - dt.timedelta(30)))
    for book in (calm, late):
        ft.save(db, "far@x.rw", "farmer", {}, book, manage_tab._boqs(book, demo["clim"], demo["lat"]))
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["for"], at.query_params["place"] = "ai", "Musanze"
    at.session_state["user"] = "far@x.rw"
    _ok(at.run())
    _ok(at.radio(key="ai_sec").set_value("🎯 Risk radar").run())
    _ok(at.button(key="ai_all").click().run())
    who, rows = at.session_state["ai_farms"]
    assert who == "far@x.rw" and [r["Farm"] for r in rows] == ["Late farm", "Calm farm"] and rows[0]["level"] == 3 and rows[0]["Late tasks"] == len(late["tasks"])
    at.session_state["user"] = "agr@x.rw"                    # another person on the same screen sees nothing of it
    _ok(at.run())
    assert "Late farm" not in str([d.value.to_dict() for d in at.dataframe])


def test_every_country_is_in_sight_on_home(db):    # noqa: F811
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["place"] = "Musanze"
    _ok(at.run())
    lands = [b for b in at.button if str(b.key).startswith("land_")]
    assert [b.label for b in lands] == list(areas.CODES.values()) and len(lands) == 11
    _ok(at.button(key="land_Kenya").click().run())
    assert at.selectbox(key="ui_country").value == "Kenya" and "Nakuru" in at.selectbox(key="f_district").value
