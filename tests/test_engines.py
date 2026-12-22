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


def test_monthly_temperature_is_an_average_not_the_hottest_day(monkeypatch):
    """NASA's monthly file gives the hottest day of the month; the app must average the daily values (found 22 Dec 2026)."""
    import datetime as dt
    days = [dt.date(2023, 1, 1) + dt.timedelta(i) for i in range(59)]
    val = lambda f: {d.strftime("%Y%m%d"): f(d) for d in days}                      # noqa: E731
    asked = []

    def fake(url, params, timeout=60):
        asked.append(url)
        return {"geometry": {"coordinates": [30, -2, 1500.0]}, "properties": {"parameter": {
            "T2M_MAX": val(lambda d: 40.0 if d.day == 10 else 25.0), "T2M_MIN": val(lambda d: 5.0 if d.day == 10 else 15.0),
            "T2M": val(lambda d: 20.0), "PRECTOTCORR": val(lambda d: 2.0), "ALLSKY_SFC_SW_DWN": val(lambda d: 18.0)}}}
    monkeypatch.setattr(fc, "_get", fake)
    a, b = fc.site_history(-2, 30, 2023, 2023)
    assert asked[0].endswith("/daily/point") and (a["month"], b["month"]) == ("JAN", "FEB")
    assert 25 < a["tmax"] < 26 and 14 < a["tmin"] < 15 and a["day_max"] == 40 and a["day_min"] == 5
    assert abs(a["rain_mm"] - 62) < .01 and abs(b["rain_mm"] - 56) < .01 and abs(a["psh"] - 5) < .01


def test_saved_climate_has_averages_and_extremes():
    import places
    for name, at in places.PLACES.items():
        if at:
            c = fc.climate_normals(fc.saved_climate(*at)["history"])
            for i in range(12):
                assert c["day_min"][i] < c["tmin"][i] < c["tmean"][i] < c["tmax"][i] < c["day_max"][i], (name, i)
    kigali = fc.climate_normals(fc.saved_climate(*places.PLACES[places.find("Gasabo")])["history"])
    assert 24 < sum(kigali["tmax"]) / 12 < 29                                       # usual afternoons in Kigali: 26-28 deg C
