"""Farm management engine and PDF."""
import datetime as dt
import json

import pytest

import farm_mgmt as fm
import manage_pdf


@pytest.fixture
def farm(musanze, today):
    lat, lon, clim = musanze
    b = fm.new_book("Test", "Musanze", lat, lon)
    b["farm"].update(currency="RWF", fx=1400)
    b["plots"] = [{"id": "p1", "name": "A", "area_m2": 1000}, {"id": "p2", "name": "B", "area_m2": 500}]
    b["seasons"] = [{"id": "s1", "name": fm.season_name(today), "start": today.isoformat(), "end": "2027-06-30"}]
    p = fm.add_plan(b, b["seasons"][0]["name"], "A", "Irish potatoes", 1000, today, "Drip", False, clim, lat)
    return b, p, clim, lat


def test_season_names():
    assert fm.season_name(dt.date(2026, 9, 15)) == "Season 2027A"
    assert fm.season_name(dt.date(2027, 1, 10)) == "Season 2027A"
    assert fm.season_name(dt.date(2027, 3, 1)) == "Season 2027B"
    assert fm.season_name(dt.date(2027, 7, 20)) == "Season 2027C"


def test_plan_creates_tasks_and_stock(farm):
    b, p, _, _ = farm
    assert len(b["tasks"]) > 10 and all(t["plan_id"] == p["id"] for t in b["tasks"])
    assert any(s["item"] == "NPK 17-17-17" for s in b["stock_items"])
    assert p["price_kg"] == pytest.approx(0.30 * 1400)


def test_money_in_farm_currency(farm):
    b, p, clim, lat = farm
    usd = fm.plan_boq(p, clim, lat, 1.0)
    rwf = fm.plan_boq(p, clim, lat, 1400)
    assert rwf["total"] == pytest.approx(usd["total"] * 1400, rel=0.01)
    assert rwf["income"] == pytest.approx(2000 * 420, rel=0.01)


def test_done_task_takes_input_out_of_stock_once(farm):
    b, _, _, _ = farm
    b["moves"].append({"id": "m1", "date": "2027-01-30", "item": "NPK 17-17-17", "type": "Purchase", "qty": 50, "cost": 63000})
    t = next(t for t in b["tasks"] if t["item"] == "NPK 17-17-17")
    t["status"], t["done_on"] = "Done", "2027-02-01"
    assert fm.sync_task_uses(b) == 1
    assert fm.sync_task_uses(b) == 0
    assert fm.stock_levels(b)["NPK 17-17-17"] == pytest.approx(50 - t["qty"])
    t["status"] = "To do"
    assert fm.sync_task_uses(b) == 1
    assert fm.stock_levels(b)["NPK 17-17-17"] == 50


def test_stock_report_flags_missing_inputs(farm, today):
    b, _, _, _ = farm
    rep = {r["Item"]: r for r in fm.stock_report(b, today)}
    assert rep["NPK 17-17-17"]["Status"].startswith("🔴")
    assert rep["NPK 17-17-17"]["To buy now"] > 0


def test_profit_and_losses(farm):
    b, p, clim, lat = farm
    b["expenses"] += [{"id": "e1", "date": "2027-02-02", "category": "Labour", "amount": 70000, "plan_id": p["id"]},
                      {"id": "e2", "date": "2027-02-02", "category": "Rent", "amount": 50000, "plan_id": ""}]
    b["harvests"].append({"id": "h1", "plan_id": p["id"], "date": "2027-05-25", "harvested_kg": 1800, "lost_kg": 90})
    b["income"].append({"id": "i1", "plan_id": p["id"], "date": "2027-05-28", "amount": 680000})
    bq = {p["id"]: fm.plan_boq(p, clim, lat, 1400)}
    t = fm.totals(b, bq)
    assert t["gross_profit"] == 680000 - 70000
    assert t["net_profit"] == 680000 - 120000
    perf = fm.performance(b, bq)[0]
    assert perf["Yield achieved %"] == 90 and perf["Post-harvest loss %"] == 5.0


def test_rotation_and_overuse(farm):
    b, _, clim, lat = farm
    fm.add_plan(b, "Season 2027C", "A", "Tomato (open field)", 1000, dt.date(2027, 7, 10), "Drip", False, clim, lat)
    fm.add_plan(b, "Season 2027C", "A", "Beans (bush)", 500, dt.date(2027, 7, 10), "Drip", False, clim, lat)
    assert any(r["Level"] == "🔴" and "Tomato" in r["Finding"] for r in fm.rotation_check(b))
    assert any("plot A" in w for w in fm.plot_overuse(b))


def test_weather_risk_for_spray_on_rainy_day(farm, today):
    b, _, _, _ = farm
    t = next(t for t in b["tasks"] if t["category"] == "Crop protection")
    fc_days = [{"date": t["due"], "rain": 15, "chance": 90, "tmax": 22, "gust": 10}]
    assert fm.weather_task_risks(b, fc_days, fm.d(t["due"]))[0]["Task"] == t["task"]


def test_planting_windows(musanze):
    lat, _, clim = musanze
    w = fm.planting_windows("Beans (bush)", clim, lat, 2027)
    assert len(w) == 12 and all(0 <= x["Rain covers %"] <= 100 for x in w)


def test_demo_is_marked_and_json_safe_and_pdf(musanze):
    lat, lon, clim = musanze
    b = fm.demo_book(clim, lat, lon, "Musanze", dt.date(2027, 2, 1))
    assert b["farm"]["name"].startswith("DEMO")
    json.dumps(b)
    assert all(v >= -1e-6 for v in fm.stock_levels(b).values())
    bq = {p["id"]: fm.plan_boq(p, clim, lat) for p in b["crop_plans"]}
    pdf = manage_pdf.build(b, bq, [], dt.date(2027, 2, 1))
    assert pdf[:4] == b"%PDF" and len(pdf) > 20000
