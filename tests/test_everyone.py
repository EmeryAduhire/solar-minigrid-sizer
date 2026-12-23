"""Should I plant this, where to start, and the menu for each kind of person."""
import datetime as dt
import re

import pytest

import areas
import crop_inputs as ci
import first
import grow
import grow_pdf
import grow_tab
import i18n
import menu
import places
import risk_maps as rm
from test_app_roles import APP, AppTest, _ok, db    # noqa: F401

TODAY = dt.date(2026, 12, 23)
HUYE = areas.locate(*places.PLACES["Huye"])["code"]


def _x(crop="Irish potatoes", area=1000, price=None, **k):
    return grow.decide("Rwanda", HUYE, crop, area, TODAY, 1400.0, price or grow.price("Rwanda", crop, 1400.0)[0], **k)


def _page(**q):
    at = AppTest.from_file(APP, default_timeout=60)
    for k, v in q.items():
        at.query_params[k] = v
    return _ok(at.run())


# ---------------- the answer ----------------
def test_the_fit_of_each_month_is_the_same_as_on_the_maps():
    for country in ("Rwanda", "Malawi", "Kenya"):
        for crop in grow.CLIMATE.values():
            got = rm.crop_fit(crop, country)
            for c in rm.codes(country)[::60]:
                assert max(m["score"] for m in rm.fit_by_month(crop, c)) == pytest.approx(got[c]["score"], abs=.011)
    assert all(k in ci.BOOK and v in rm.CROPS for k, v in grow.CLIMATE.items())


def test_the_money_is_right_and_family_work_costs_nothing():
    a, b = _x(), _x(family=False)
    r = ci.boq("Irish potatoes", 1000, a["plant"], None, 0)
    assert b["cost"] == pytest.approx(r["total"] * 1400) and a["cost"] == pytest.approx((r["total"] - r["by_cat"]["Labour"]) * 1400)
    assert a["good"] == pytest.approx(2000 * .9 * 420 - a["cost"]) and a["usual"] == pytest.approx(2000 * .9 * 420 * grow.USUAL - a["cost"])
    assert a["back_kg"] * .9 * 420 == pytest.approx(a["cost"]) and b["day_pay"] is None and a["day_pay"] > 0


def test_yes_careful_and_no():
    assert _x()["answer"] == "yes" and grow.reasons(_x()) == []
    beans = _x("Beans (bush)")
    assert beans["answer"] == "careful" and grow.reasons(beans) == ["bad"] and beans["good"] > 0 > beans["usual"]
    assert _x(price=50)["answer"] == "no" and "loss" in grow.reasons(_x(price=50))
    assert grow.reasons(_x("Carrot")) == ["unknown"] and _x("Carrot")["answer"] == "careful"
    assert _x("Rice (lowland, transplanted)")["answer"] == "no" and _x("Rice (lowland, transplanted)", water=True)["answer"] == "yes"
    wheat = _x("Wheat")
    assert wheat["answer"] == "no" and wheat["score"] < grow.FAIR and wheat["why"]


def test_too_little_money_gives_the_size_that_can_be_paid():
    x = _x(money=100_000)
    assert x["answer"] == "careful" and grow.reasons(x) == ["money"] and x["short"] == pytest.approx(x["cost"] - 100_000)
    assert _x(area=x["can_plant_m2"] * .97)["cost"] <= 100_000 and _x(money=10_000_000)["short"] == 0


def test_planting_starts_with_the_rain_and_never_in_the_past():
    for crop in ci.BOOK:
        for day in (TODAY, dt.date(2027, 2, 27), dt.date(2028, 2, 29)):
            x = grow.decide("Rwanda", HUYE, crop, 500, day, 1400.0, 300)
            assert day < x["plant"] <= day + dt.timedelta(days=425) and all(s["date"] >= day for s in grow.steps(x)), crop
            assert x["days"] == sorted(x["days"])
    assert _x("Maize (hybrid)")["plant"].month in (2, 3, 9, 10)                    # the seasons of Rwanda
    for place in ("Rubavu", "Karongi", "Huye", "Musanze"):                         # the season from February is not skipped when September is better
        x = grow.decide("Rwanda", areas.locate(*places.PLACES[place])["code"], "Irish potatoes", 1000, dt.date(2027, 1, 2), 1400.0, 420)
        assert x["plant"].month in (2, 3) and any(d.month in (9, 10) for d in x["days"]), place
        assert (x["fits_better"] is None) == (place in ("Huye", "Musanze")), place
    assert grow.decide("Malawi", areas.locate(*places.PLACES["Lilongwe (Malawi)"])["code"], "Maize (hybrid)", 1000, dt.date(2026, 6, 1), 1750.0, 500)["plant"].month in (10, 11, 12)


def test_other_crops_are_only_safe_ones():
    got = grow.others("Rwanda", HUYE, 1000, TODAY, 1400.0, False, True, 80_000, "Irish potatoes")
    assert 1 <= len(got) <= 3 and len({o["crop"] for o in got}) == len(got)
    assert all(o["answer"] == "yes" and o["cost"] <= 80_000 and o["usual"] > 0 and o["crop"] not in ("Irish potatoes", grow.RICE) for o in got)
    assert grow.others("Rwanda", None, 1000, TODAY, 1400.0, False, True, 0) == []


def test_every_country_gets_an_answer():
    for c, (_, fx) in places.MONEY.items():
        at = areas.locate(*places.PLACES[places.FIRST[c]])
        for crop in ci.BOOK:
            x = grow.decide(c, at["code"], crop, 400, TODAY, fx, grow.price(c, crop, fx)[0])
            assert x["answer"] in ("yes", "careful", "no") and (x["answer"] == "yes") == (not grow.reasons(x))


def test_the_paper_fits_and_the_message_is_short(monkeypatch):
    drawn, save = [], grow_pdf.PdfPages.savefig
    monkeypatch.setattr(grow_pdf.PdfPages, "savefig", lambda self, fig: (drawn.append(fig), save(self, fig)))
    for lang in ("en", "fr"):
        with i18n.fixed(lang):
            for crop, pages in (("Tomato (open field)", 2), ("Beans (bush)", 1), ("Wheat", 1)):
                x = _x(crop, money=20_000)
                pdf = grow_pdf.build(x, "RWF", 1400.0, "Ngoma, Huye", grow_tab.why(x, "RWF"), grow_tab.change(x), grow_tab.selling(x))
                assert pdf[:4] == b"%PDF" and len(re.findall(rb"/Type /Page\b", pdf)) == pages, crop
                assert all(p.get_position()[1] > .035 for f in drawn[-pages:] for p in f.texts), crop          # nothing below the foot
                assert len(grow_tab.message(x, "RWF", "Ngoma, Huye")) < 900


# ---------------- where to start ----------------
def test_the_order_is_right_and_never_everything():
    codes = rm.codes("Rwanda")
    rows = first.rank("Rwanda", "Soil erosion")
    v = [r["value"] for r in rows]
    assert len(rows) == len(codes) and v == sorted(v, reverse=True) and v[0] == max(rm.value(rm.record(c), "erosion") for c in codes)
    dry = [r["value"] for r in first.rank("Rwanda", "Drought")]
    assert dry == sorted(dry)                                                      # the least rain first
    every = first.rank("Rwanda", first.ALL)
    assert all(0 <= r["score"] <= 100 for r in every) and every[0]["score"] > every[-1]["score"] + 20 and len({round(r["score"], 1) for r in every}) > 100
    assert first.compared("Rwanda")[rows[0]["code"]]["erosion"] == 100


def test_places_that_are_nearly_the_same_are_counted():
    rows = [{"score": s, "value": s} for s in (50, 40, 30, 29.5, 29.2, 10)]
    assert first.close(rows, 3, None) == 2 and first.close(rows, 3, "erosion") == 2 and first.close(rows, 2, None) == 0 and first.close(rows, 6, None) == 0


def test_weak_plants_now_lists_only_places_with_news():
    import insight as ins
    for c in ("Rwanda", "Ethiopia"):
        got = first.rank(c, first.NOW)
        assert all(ins.reading(r["code"])[1] for r in got) and len(got) == sum(bool(ins.reading(x)[1]) for x in rm.codes(c))


# ---------------- the pages ----------------
def test_a_farmer_gets_an_answer_and_can_act(db):    # noqa: F811
    at = _page(**{"for": "grow", "place": "Huye"})
    head = lambda: next(h.value for h in at.header)                                # noqa: E731
    assert "Yes" in head() and at.number_input(key="fa_p_Rwanda_Irish potatoes").value == 420
    _ok(at.number_input(key="fa_money").set_value(100_000.0).run())
    assert "careful" in head() and any("you can plant about" in m.value for m in at.markdown)
    _ok(at.number_input(key="fa_money").set_value(0.0).run())
    _ok(at.button(key="fa_take_Safest").click().run())
    assert at.session_state["ci_crop"] != "Irish potatoes"
    _ok(at.selectbox(key="ci_crop").set_value("Beans (bush)").run())
    assert "careful" in head()
    _ok(at.selectbox(key="ci_unit").set_value("acres").run())
    _ok(at.number_input(key="ci_area").set_value(.5).run())
    _ok(at.button(key="fa_full").click().run())                                    # the full budget has the same numbers
    assert at.session_state["f_mode"] == menu.PAGE["boq"] and at.session_state["ci_cur"] == "RWF" and at.number_input(key="ci_area").value == .5
    _ok(at.button(key="go_grow").click().run())
    _ok(at.number_input(key="fa_p_Rwanda_Beans (bush)").set_value(0.0).run())
    assert any("Type the price" in i.value for i in at.info)


def test_where_to_start_page(db):    # noqa: F811
    at = _page(**{"for": "first", "place": "Huye"})
    for q in first.QUESTIONS:
        _ok(at.selectbox(key="ft_q").set_value(q).run())
    _ok(at.selectbox(key="ft_q").set_value("Soil erosion").run())
    _ok(at.selectbox(key="ft_district").set_value("Huye").run())
    _ok(at.number_input(key="ft_n").set_value(3).run())
    assert len(at.dataframe[0].value) == 3 and all(p.endswith(", Huye") for p in at.dataframe[0].value["Place"])
    _ok(at.button(key="ft_programme").click().run())
    assert at.session_state["f_mode"] == menu.PAGE["programme"]


@pytest.mark.parametrize("who", list(menu.WHO))
def test_every_kind_of_person_has_a_short_menu_that_works(db, who):    # noqa: F811
    at = _page(who=who)
    side = [b.key for b in at.sidebar.button if str(b.key).startswith(("nav_", "go_"))]
    assert side == menu.WHO[who][1] and len(side) <= 11
    for i, (_, _, slug, _) in enumerate(menu.WHO[who][2]):
        _ok(at.button(key=f"ask_{i}").click().run())
        assert at.session_state["f_mode"] == menu.PAGE[slug] and at.query_params["who"] == [who]
        _ok(at.button(key="go_home").click().run())
    _ok(at.toggle(key="ui_all").set_value(True).run())
    assert "go_boq" in {b.key for b in at.sidebar.button} and "hm_boq" in {b.key for b in at.button}


def test_choosing_and_leaving_a_kind_of_person(db):    # noqa: F811
    at = _page()
    assert at.session_state["ui_who"] is None and "hm_boq" in {b.key for b in at.button}
    _ok(at.button(key="who_farmer").click().run())
    assert "hm_boq" not in {b.key for b in at.button} and at.button(key="ask_0").label == "Should I plant this crop?"
    _ok(at.button(key="who_all").click().run())
    assert "who" not in at.query_params and "hm_boq" in {b.key for b in at.button}
    assert _page(who="nobody").session_state["ui_who"] is None


def test_the_keys_of_the_menus_exist():
    keys = {x[4] for x in (*menu.NAV, *menu.MORE)}
    assert all(k in keys for _, lines, _ in menu.WHO.values() for k in lines) and all(x[2] in menu.PAGE for x in menu.MORE)
    assert all(slug in menu.PAGE for _, _, asks in menu.WHO.values() for _, _, slug, _ in asks)
