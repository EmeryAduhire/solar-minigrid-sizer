"""Stage 7: real market prices, offers from recorded harvests, interested people, buyers and suppliers."""
import datetime as dt

import pytest

import crop_inputs as ci
import farm_mgmt as fm
import farm_tables as ft
import market as mk
import market_prices as mp
from conftest import section
from test_app_roles import APP, AppTest, _btn, _ok, db    # noqa: F401

T = dt.date.today()
PHONE = "+250 788 123 456"


# ---------- prices ----------
@pytest.mark.parametrize("country", ["Rwanda", "Malawi"])
def test_every_price_is_a_plain_number_from_the_source(country):
    for c in (*mp.crops(country), *mp.inputs(country)):
        s, now = mp.series(country, c), mp.latest(country, c)
        assert all(p > 0 and n >= 1 for _, p, n in s) and [m for m, *_ in s] == sorted({m for m, *_ in s})
        assert now["low"] <= now["price"] <= now["high"] and now["markets"] >= 3 and now["month"] <= dt.date(2026, 11, 1)
    assert set(mp.crops("Rwanda")) - set(ci.BOOK) == {"Bananas"} and mp.inputs("Rwanda") == []


def test_known_values_of_the_wfp_file():
    p = mp.latest("Rwanda", "Irish potatoes")
    assert (p["month"], p["price"], p["markets"]) == (dt.date(2026, 7, 1), 600.0, 19) and p["year_change"] == pytest.approx(1 / 3)
    assert round(mp.latest("Malawi", "Maize (hybrid)")["price"]) == 1217


def test_season_nearest_market_and_no_guess():
    s = mp.season("Rwanda", "Maize (hybrid)")
    assert s["clear"] and s["years"] >= 10 and 2 in s["low"] and 10 in s["best"]                # cheap in March after the harvest, dear in November
    assert mp.season("Malawi", "Tomato (open field)") is None                                  # one year of prices: no season
    assert not mp.season("Rwanda", "Rice (lowland, transplanted)")["clear"]
    near = mp.markets("Rwanda", "Beans (bush)", -2.6, 29.74)
    assert [r["km"] for r in near] == sorted(r["km"] for r in near) and near[0]["km"] < 60
    assert mp.latest("Rwanda", "Carrot") is None and mp.markets("Rwanda", "Carrot") == [] and mp.series("Kenya", "Carrot") == ()
    assert mp.is_old(dt.date(2026, 1, 1), dt.date(2026, 8, 1)) and not mp.is_old(dt.date(2026, 7, 1), dt.date(2026, 12, 22))


# ---------- offers ----------
def _book(name="Hill farm", kg=1000, lost=50):
    b = fm.new_book(name, "Musanze", -1.5, 29.63)
    b["farm"].update(currency="RWF", fx=1400)
    p = fm.add_plan(b, "2027A", "A", "Irish potatoes", 1000, T - dt.timedelta(days=110), make_tasks=False)
    b["harvests"] = [{"id": "h", "plan_id": p["id"], "date": T.isoformat(), "harvested_kg": kg, "lost_kg": lost}]
    return b, p["id"]


def _sale(pid, **more):
    return {"side": mk.SELL, "crop": "Irish potatoes", "qty_kg": 400, "price_kg": 450, "currency": "RWF", "country": "Rwanda", "district": "Musanze",
            "until": T + dt.timedelta(days=20), "name": "Emma", "phone": PHONE, "show_phone": False, "plan_id": pid, **more}


def test_offer_from_a_recorded_harvest(db):    # noqa: F811
    b, pid = _book()
    b["income"] = [{"plan_id": pid, "qty_kg": 100, "amount": 1}]
    mk.publish(db, "far@x.rw", "farmer", _sale(pid), T, b)
    left = mk.left_to_sell(b, mk.my_offers(db, "far@x.rw"))[0]
    assert left["left"] == 1000 - 50 - 100 - 400
    with pytest.raises(mk.Refused, match="Only 450 kg"):
        mk.publish(db, "far@x.rw", "farmer", _sale(pid, qty_kg=451), T, b)
    b["harvests"] = []
    with pytest.raises(mk.Refused, match="Only 0 kg"):
        mk.publish(db, "far@x.rw", "farmer", _sale(pid, qty_kg=1), T, b)


def test_others_never_see_email_phone_or_farm(db):    # noqa: F811
    b, pid = _book()
    mk.publish(db, "far@x.rw", "farmer", _sale(pid), T, b)
    x = mk.offers(db, "agr@x.rw", "Rwanda", T)[0]
    assert "far@x.rw" not in str(x) and "788" not in str(x) and not {"owner", "plan_id", "lat"} & set(x) and not x["mine"]
    assert mk.offers(db, "agr@x.rw", "Malawi", T) == [] and mk.offers(db, "agr@x.rw", "Rwanda", T + dt.timedelta(days=21)) == []
    mk.publish(db, "agr@x.rw", "agronomist", _sale("", side=mk.BUY, show_phone=True), T)
    assert [o["phone"] for o in mk.offers(db, "far@x.rw", "Rwanda", T) if o["side"] == mk.BUY] == [PHONE]
    db.save_user("far@x.rw", {**db.get_user("far@x.rw"), "approved": False})                   # blocked people disappear
    assert [o["side"] for o in mk.offers(db, "adm@x.rw", "Rwanda", T)] == [mk.BUY]


@pytest.mark.parametrize("bad", [{"qty_kg": 0}, {"qty_kg": float("nan")}, {"name": " "}, {"phone": "call me"}, {"until": T}, {"until": T + dt.timedelta(days=200)},
                                 {"price_kg": -1}, {"crop": ""}, {"side": "Gift"}, {"phone": "", "show_phone": True}])
def test_wrong_offers_are_refused(db, bad):    # noqa: F811
    b, pid = _book()
    with pytest.raises(mk.Refused):
        mk.publish(db, "far@x.rw", "farmer", _sale(pid, **bad), T, b)
    assert mk.my_offers(db, "far@x.rw") == []


def test_no_account_and_example_farm(db):    # noqa: F811
    b, pid = _book("DEMO farm (example data)")
    with pytest.raises(mk.Refused):
        mk.publish(db, "far@x.rw", "farmer", _sale(pid), T, b)
    for u, r in ((None, None), ("far@x.rw", None)):
        with pytest.raises(ft.NotAllowed):
            mk.publish(db, u, r, _sale(pid), T, b)


def test_selling_a_part_and_who_may_close(db):    # noqa: F811
    b, pid = _book()
    lid = mk.publish(db, "far@x.rw", "farmer", _sale(pid), T, b)["id"]
    with pytest.raises(ft.NotAllowed):
        mk.close(db, "agr@x.rw", "agronomist", lid)
    mk.close(db, "far@x.rw", "farmer", lid, mk.SOLD, 150)
    x = mk.my_offers(db, "far@x.rw")[0]
    assert (x["status"], x["qty_kg"]) == (mk.OPEN, 250)
    mk.close(db, "far@x.rw", "farmer", lid, mk.SOLD, 250)
    assert mk.my_offers(db, "far@x.rw")[0]["status"] == mk.SOLD
    lid = mk.publish(db, "far@x.rw", "farmer", _sale(pid), T, b)["id"]
    mk.close(db, "adm@x.rw", "admin", lid)
    assert mk.offers(db, "far@x.rw", "Rwanda", T) == [] and db.get_project(lid)["owner"] == "far@x.rw"


def test_interest_goes_only_to_the_seller(db):    # noqa: F811
    b, pid = _book()
    lid = mk.publish(db, "far@x.rw", "farmer", _sale(pid), T, b)["id"]
    mk.show_interest(db, "agr@x.rw", "agronomist", lid, "Buyer B", PHONE, "I take all", T)
    mk.show_interest(db, "agr@x.rw", "agronomist", lid, "Buyer B", PHONE, "Half of it", T)
    got = mk.interested(db, "far@x.rw")[lid]
    assert [i["text"] for i in got] == ["Half of it"] and "agr@x.rw" not in str(got) and mk.interested(db, "coo@x.rw") == {}
    with pytest.raises(mk.Refused, match="own offer"):
        mk.show_interest(db, "far@x.rw", "farmer", lid, "Me", PHONE, "", T)
    mk.close(db, "far@x.rw", "farmer", lid)
    with pytest.raises(mk.Refused, match="no longer"):
        mk.show_interest(db, "coo@x.rw", "cooperative_manager", lid, "C", PHONE, "", T)


def test_traders(db):    # noqa: F811
    t = {"type": "Buyer", "name": "Agro Ltd", "products": "Potatoes", "country": "Rwanda", "district": "Huye", "phone": PHONE, "checked": "2026-01-01"}
    mk.save_trader(db, "agr@x.rw", "agronomist", t)
    got = mk.traders(db, "far@x.rw", "Rwanda")
    assert len(got) == 1 and got[0]["checked"] == "" and "agr@x.rw" not in str(got)             # nobody checks himself
    with pytest.raises(ft.NotAllowed):
        mk.check_trader(db, "agronomist", got[0]["id"], T)
    mk.check_trader(db, "admin", got[0]["id"], T)
    mk.save_trader(db, "agr@x.rw", "agronomist", t)
    assert mk.traders(db, "far@x.rw", "Rwanda")[0]["checked"]                                   # nothing changed: still checked
    mk.save_trader(db, "agr@x.rw", "agronomist", {**t, "phone": "+250 788 000 000"})
    assert not mk.traders(db, "far@x.rw", "Rwanda")[0]["checked"] and len(mk.traders(db, "far@x.rw", "Rwanda")) == 1
    with pytest.raises(ft.NotAllowed):
        mk.remove_trader(db, "far@x.rw", "farmer", got[0]["id"])
    mk.remove_trader(db, "agr@x.rw", "agronomist", got[0]["id"])
    assert mk.traders(db, "far@x.rw", "Rwanda") == []


# ---------- pages ----------
def _page(user=None, lang="en", book=None, **q):
    at = AppTest.from_file(APP, default_timeout=60)
    for k, v in {"for": "market", "lang": lang, **q}.items():
        at.query_params[k] = v
    at.session_state["user"] = user
    if book:
        at.session_state["mg_book"] = book
    return _ok(at.run())


@pytest.mark.parametrize("lang", ["en", "fr"])
@pytest.mark.parametrize("place", ["Musanze", "Dowa"])
def test_prices_page(db, lang, place):    # noqa: F811
    at = _page(lang=lang, place=place, **{"for": "prices"})
    box = next(x for x in at.selectbox if str(x.key).startswith("mk_crop_"))
    for crop in mp._all()["Malawi" if place == "Dowa" else "Rwanda"]["products"]:
        _ok(box.set_value(crop).run())
        box = next(x for x in at.selectbox if str(x.key).startswith("mk_crop_"))
        assert at.metric[0].value.startswith("MWK" if place == "Dowa" else "RWF")
    own = next(x for x in at.number_input if str(x.key).startswith("mk_own_"))
    _ok(own.set_value(100.0).run())
    assert any("%" in m.value and "**" in m.value for m in at.markdown)


def test_market_page_needs_an_account(db):    # noqa: F811
    b, pid = _book()
    mk.publish(db, "far@x.rw", "farmer", _sale(pid, name="Secret name"), T, b)
    at = _page()
    assert not at.tabs and "Secret name" not in " ".join(m.value for m in at.markdown)


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_sell_answer_and_write_the_sale_down(db, lang):    # noqa: F811
    b, pid = _book()
    at = _page("far@x.rw", lang, b, **{"for": "manage"})
    section(at, "🛒 Sell")
    at.number_input(key="mk_s_price").set_value(450.0)
    at.text_input(key="mk_name_sell").set_value("Emma")
    _ok(_btn(at, "Publish" if lang == "en" else "Publier").click().run())
    lid = mk.my_offers(db, "far@x.rw")[0]["id"]
    who = _page("agr@x.rw", lang)
    who.text_input(key=f"mk_name_{lid}").set_value("Buyer B")
    who.text_input(key=f"mk_phone_{lid}").set_value(PHONE)
    _ok(_btn(who, "Send" if lang == "en" else "Envoyer").click().run())
    assert who.success
    _ok(at.run())
    assert any("Buyer B" in m.value and "788" in m.value for m in at.markdown)
    next(x for x in at.number_input if str(x.key).startswith("mk_kg_")).set_value(500.0)
    next(x for x in at.number_input if str(x.key).startswith("mk_got_")).set_value(225000.0)
    _ok(_btn(at, "✅").click().run())
    inc = at.session_state["mg_book"]["income"]
    assert [(i["plan_id"], i["qty_kg"], i["amount"]) for i in inc] == [(pid, 500.0, 225000.0)]
    assert mk.my_offers(db, "far@x.rw")[0]["qty_kg"] == 450 and mk.left_to_sell(b, mk.my_offers(db, "far@x.rw"))[0]["left"] == 0        # 1000 - 50 lost - 500 sold - 450 still offered


def test_wanted_offer_and_trader_entry_on_the_page(db):    # noqa: F811
    at = _page("agr@x.rw", place="Musanze")
    at.number_input(key="mk_b_qty").set_value(200.0)
    at.text_input(key="mk_name_buy").set_value("Buyer B")
    _ok(_btn(at, "Publish").click().run())
    assert mk.offers(db, "far@x.rw", "Rwanda", T)[0]["district"] == "Musanze"
    at.text_input(key="mk_t_name").set_value("Agro")
    at.text_input(key="mk_t_phone").set_value(PHONE)
    at.text_input(key="mk_t_prod").set_value("Beans")
    save = [b for b in at.button if b.label == "Save"][0]
    save.click().run()
    assert at.error and not mk.traders(db, "far@x.rw", "Rwanda")
    at.checkbox(key="mk_t_yes").check()
    _ok([b for b in at.button if b.label == "Save"][0].click().run())
    assert mk.traders(db, "far@x.rw", "Rwanda")[0]["name"] == "Agro"
