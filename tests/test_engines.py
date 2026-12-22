"""Engines: crop BOQ, greenhouse, mini-grid sizing and money plan, climate helpers."""
import datetime as dt
import math

import pytest

import crop_inputs as ci
import farm_climate as fc
import greenhouse as gh
import management as mgmt
import sizing


# ---------- crop BOQ ----------
def test_potato_boq_1000m2(musanze):
    lat, _, clim = musanze
    r = ci.boq("Irish potatoes", 1000, dt.date(2027, 2, 15), clim, lat, "Drip", acid_soil=True)
    assert r["harvest_kg"] == 2000
    assert r["total"] == pytest.approx(sum(x["Amount (USD)"] for x in r["rows"]), abs=0.05)
    assert 150 < r["total"] < 300
    assert any(x["Item"] == ci.LIME.name for x in r["rows"])
    assert r["schedule"] == sorted(r["schedule"], key=lambda s: s["day"])
    assert r["schedule"][-1]["category"] == "Harvest"
    assert r["water"]["total_m3"] > 0


@pytest.mark.parametrize("crop", list(ci.BOOK))
@pytest.mark.parametrize("plant", [dt.date(2027, 9, 1), dt.date(2028, 1, 20), dt.date(2028, 2, 29)])
def test_every_crop_every_season(musanze, crop, plant):
    """Includes 29 February 2028 (a crop season once froze the app in leap years)."""
    lat, _, clim = musanze
    r = ci.boq(crop, 2500, plant, clim, lat)
    assert r["total"] > 0 and r["harvest_kg"] > 0
    assert sum(m["days"] for m in r["water"]["months"]) == ci.BOOK[crop].season_days


def test_boq_scales_with_area(musanze):
    lat, _, clim = musanze
    a = ci.boq("Maize (hybrid)", 1000, dt.date(2027, 3, 1), clim, lat)
    b = ci.boq("Maize (hybrid)", 10000, dt.date(2027, 3, 1), clim, lat)
    assert b["harvest_kg"] == 10 * a["harvest_kg"]
    assert b["total"] == pytest.approx(10 * a["total"], rel=0.05)    # bags are rounded up


def test_user_prices_change_the_total(musanze):
    lat, _, clim = musanze
    it = ci.BOOK["Irish potatoes"].items[0]
    base = ci.boq("Irish potatoes", 1000, dt.date(2027, 2, 15), clim, lat)
    dear = ci.boq("Irish potatoes", 1000, dt.date(2027, 2, 15), clim, lat, rates={ci.item_key(it): it.rate * 2})
    assert dear["total"] > base["total"]


# ---------- climate ----------
def test_et0_and_effective_rain_are_sane(musanze):
    lat, _, clim = musanze
    for i in range(12):
        e = fc.et0_month(lat, clim["tmax"][i], clim["tmin"][i], clim["tmean"][i], i)
        assert 40 < e < 200        # mm per month in the Rwandan highlands
    assert fc.effective_rain(0) == 0
    assert 0 < fc.effective_rain(100) < 100


# ---------- greenhouse ----------
def test_greenhouse_plan(musanze):
    lat, _, clim = musanze
    p = gh.plan(gh.GHInputs(), clim, lat)
    assert p
    best = gh.best_crops(clim, lat, list(gh.HOUSES)[0])
    assert len(best) == len(gh.CROPS)


# ---------- mini-grid ----------
def _village():
    inp = sizing.DesignInputs(customers={"Household (basic)": 80} if "Household (basic)" in sizing.DEFAULT_CUSTOMER_TYPES
                              else {next(iter(sizing.DEFAULT_CUSTOMER_TYPES)): 80, "Milk cooling centre": 1})
    return inp, sizing.size_system(inp)


def test_minigrid_sizing():
    inp, res = _village()
    assert res.daily_energy_kwh > 0 and res.pv_kwp > 0 and res.battery_kwh > 0
    assert res.capex_usd["Total"] > res.capex_usd["Battery"]


def test_safe_tariff_keeps_cash_positive():
    inp, res = _village()
    p = mgmt.PlanInputs()
    safe = mgmt.safe_tariff(inp, res, p, inp.customers)
    p.tariff_usd_kwh = safe
    plan = mgmt.plan(inp, res, p, inp.customers, _search=False)
    assert plan["lowest_cash"] >= -1
    p.tariff_usd_kwh = max(safe - 0.05, 0.01)
    assert mgmt.plan(inp, res, p, inp.customers, _search=False)["lowest_cash"] < 0


def test_loan_payment():
    assert mgmt.loan_payment(0, 0.1, 5) == 0
    assert mgmt.loan_payment(1000, 0.12, 7) == pytest.approx(1000 * 0.12 / (1 - 1.12 ** -7), rel=1e-6)
    assert not math.isnan(mgmt.loan_payment(1000, 0.0, 5))
