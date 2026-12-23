"""Business plan: right arithmetic, an honest answer, and a page that keeps what the farmer typed."""
import json

import pytest

import crop_inputs as ci
import plan_calc as pc
import plan_tab
from test_areas import APP, AppTest

PLAN = {"sales": [{"what": "Beans", "qty": 100, "unit": "kg", "price": 10, "lost": 10, "month": 3}],
        "costs": [{"what": "Seed", "amount": 200, "month": 1}, {"what": "Labour", "amount": 100, "month": 2}],
        "months": 6, "equipment": 100, "equipment_years": 5, "own_days": 10, "day_wage": 5, "cash": 400, "loan": 100, "loan_rate": 20}


def test_profit_by_hand():
    r = pc.result(PLAN)                                       # 900 in; 300 costs + 10 wear (100/5/2) + 10 interest (100*20%/2)
    assert (r["income"], r["costs"], r["wear"], r["interest"], r["own"]) == (900, 300, 10, 10, 50)
    assert r["profit"] == 580 and r["after_own"] == 530
    b = pc.break_even(PLAN)
    assert abs(b["rows"][0]["min_price"] - 10 * 320 / 900) < 1e-9
    at_min = {**PLAN, "sales": [{**PLAN["sales"][0], "price": b["rows"][0]["min_price"]}]}
    assert abs(pc.result(at_min)["profit"]) < 1e-9
    assert pc.grid(PLAN)[3][3] == pytest.approx(580) and pc.grid(PLAN)[0][0] < pc.grid(PLAN)[5][5]


def test_answers():
    def at(price):
        return pc.verdict({**PLAN, "sales": [{**PLAN["sales"][0], "price": price}]})
    assert [at(x) for x in (3, 4, 10)] == ["loss", "risky", "good"]
    assert pc.verdict({**PLAN, "sales": [], "costs": [], "equipment": 0, "loan": 0}) == "empty"
    assert pc.verdict({**PLAN, "sales": []}) == "loss"


def test_cash_month_by_month():
    rows = pc.cash(PLAN)                                      # 500 start; -200 -100 equipment; -100; +900; loan and interest back at the end
    assert [r["hand"] for r in rows] == [200, 100, 1000, 1000, 1000, 890] and pc.short_of(PLAN) is None
    assert pc.short_of({**PLAN, "cash": 0}) == (300, 2)
    assert rows[-1]["hand"] - PLAN["cash"] == pytest.approx(pc.result(PLAN)["profit"] - 90)       # the rest of the equipment (90) is paid but still worth something


@pytest.mark.parametrize("bad", [None, "", "x", float("nan"), float("inf"), -5])
def test_strange_values_do_not_break_it(bad):
    p = {**PLAN, "sales": [{**PLAN["sales"][0], "qty": bad, "month": bad}], "costs": [{"what": "", "amount": bad, "month": bad}]}
    assert pc.result(p)["income"] == 0 and pc.result(p)["costs"] == 0 and len(pc.cash(p)) == 6


@pytest.mark.parametrize("crop", list(ci.BOOK))
def test_every_crop_gives_a_plan_equal_to_its_budget(crop):
    got = pc.from_crop(crop, 10000, 1.0)
    want = ci.boq(crop, 10000, __import__("datetime").date(2026, 1, 1), None, 0.0)
    assert abs(sum(c["amount"] for c in got["costs"]) - want["total"]) <= len(got["costs"]) and got["sales"][0]["qty"] == want["harvest_kg"]
    assert all(1 <= c["month"] <= got["months"] <= pc.MAX_MONTHS for c in got["costs"])


def test_plan_file():
    good = {"kind": "farm_plan", "currency": "RWF", "name": "x", "sales": PLAN["sales"], "costs": PLAN["costs"], "numbers": {v: PLAN[v] for v in plan_tab.NUMBERS.values()}}
    d = plan_tab.read_file(json.dumps(good).encode())
    assert d["sales"][0]["price"] == 10 and d["bp_months"] == 6 and isinstance(d["bp_months"], int) and isinstance(d["bp_loan"], float)
    for wrong in (b"", b"[]", b"{}", b'{"kind":"farm_plan"}', b"\xff", json.dumps({**good, "kind": "farm_book"}).encode()):
        with pytest.raises(ValueError):
            plan_tab.read_file(wrong)


def _open(**q):
    at = AppTest.from_file(APP, default_timeout=60)
    for k, v in {"for": "plan", **q}.items():
        at.query_params[k] = v
    at.run()
    assert not at.exception, at.exception
    return at


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_page_and_empty_plan(lang):
    at = _open(lang=lang)
    assert any("### " in x.value for x in [*at.success, *at.warning, *at.error])
    next(b for b in at.button if b.label.startswith("📄")).click().run()
    assert not at.exception and at.session_state["bp_sales"] == [] and not any("### " in x.value for x in [*at.success, *at.warning, *at.error])


def test_numbers_stay_when_visiting_another_page():
    at = _open()
    at.number_input(key="bp_loan").set_value(5000.0).run()
    at.session_state["bp_sales"] = [{"what": "Eggs", "qty": 7.0, "unit": "tray", "price": 9.0, "lost": 0.0, "month": 1}]
    at.button(key="go_water").click().run()
    at.button(key="go_plan").click().run()
    assert not at.exception and at.number_input(key="bp_loan").value == 5000 and at.session_state["bp_sales"][0]["what"] == "Eggs"


def test_money_follows_the_country():
    at = _open()
    assert any("RWF" in m.value for m in at.metric)
    at.selectbox(key="ui_country").set_value("Malawi").run()
    assert not at.exception and any("MWK" in m.value for m in at.metric) and not any("RWF" in m.value for m in at.metric)
