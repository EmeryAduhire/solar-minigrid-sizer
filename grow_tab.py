"""Page "Should I plant this?" for a small farmer: six short questions, one clear answer, and what to do next. The rules are in grow.py."""
from __future__ import annotations

import calendar
import datetime as dt
import urllib.parse

import streamlit as st

import areas
import crop_inputs as ci
import crops_tab
import dashboard
import design as ds
import downloads
import grow
import grow_pdf
import hazards
import i18n
import measure_map
import menu
import places
import prices_tab

DEFAULTS = {"fa_water": False, "fa_work": "My family", "fa_money": 0.0}
WORK = ("My family", "I pay workers")
HEAD = {"yes": ("🟢", "Yes, you can plant it", "success"), "careful": ("🟡", "Be careful", "warning"), "no": ("🔴", "No, not like this", "error")}
YES = "The place fits, and also the usual harvest of a small farm pays the costs."


def _size(m2: float) -> str:
    return measure_map.size_text(m2)


def _month(d: dt.date) -> str:
    return calendar.month_name[d.month]


def _day(d: dt.date) -> str:
    return i18n.tr(f"{d:%d %b %Y}")


def _money(cur: str, v: float) -> str:
    return f"{cur} {v:,.0f}" if abs(v) >= 100 or cur != "USD" else f"{cur} {v:,.2f}"


def job(j: dict) -> str:
    """One line of work without its date, in the language of the page."""
    return (f"{i18n.tr(j['do'])}: " if j["do"] else "") + i18n.tr(j["what"]) + (f" – {i18n.tr(j['amount'])}" if j["amount"] else "")


def why(x: dict, cur: str) -> list[str]:
    """The reasons in words, the heaviest first."""
    say = {"dry": "Rice needs a field that can stay under water, for example marshland with a canal.",
           "unknown": "The app has no climate numbers for this crop, so it does not know if it grows well here.",
           "place": f"The climate or soil here does not fit this crop well: {x['why']}.",
           "loss": "Even a good harvest does not pay what you spend.",
           "bad": "With the usual harvest of a small farm you would lose money.",
           "money": f"You need {_money(cur, x['short'])} more for this field."}
    return [say[k] for k in grow.reasons(x)] or [YES]


def change(x: dict) -> list[str]:
    """What the farmer can do so that the answer becomes better."""
    out = []
    for k in grow.reasons(x):
        if k == "money":
            out.append(f"With your money you can plant about {_size(x['can_plant_m2'])}. Start with that.")
        elif k == "unknown":
            out.append("Ask a neighbour who grows it, and try it on a small part first.")
        elif k == "place" and x["why"] == "not enough rain":
            out.append("Water the field, or choose another crop below.")
        elif k == "place" and x["why"] == "soil too acid":
            out.append("Test the soil. If it is acid, spread lime 4 weeks before planting.")
        elif k in ("bad", "loss") and not x["family"]:
            out.append("Do more of the work with your family, find a better price, or choose another crop below.")
        elif k in ("bad", "loss"):
            out.append("Plant a small part first, find a better price, or choose another crop below.")
        else:
            out.append("Choose another crop below.")
    if x["fits_better"]:
        out.append(f"The climate fits this crop better if you plant in {_month(x['fits_better'])}.")
    return list(dict.fromkeys(out))


def selling(x: dict) -> list[str]:
    """What to know about the sale."""
    best, out = ", ".join(i18n.tr(calendar.month_name[i + 1]) for i in x["best_months"]), []
    if x["sell"] == "good":
        out.append(f"You harvest in {_month(x['harvest'])}. Prices are usually high then.")
    elif x["sell"] and x["keeps"]:
        out.append(f"You harvest in {_month(x['harvest'])}. If you can wait, dry it well and sell in these months, when prices are usually highest: {best}.")
    if not x["keeps"]:
        out.append("Find a buyer before you plant: this crop does not keep long after harvest.")
    if x["better_day"]:
        out.append(f"If you plant in {_month(x['better_day'])}, you harvest when prices are usually highest.")
    return out


def message(x: dict, cur: str, here: str) -> str:
    """A short text for WhatsApp or SMS, in the language of the page."""
    t, d = i18n.tr, _day
    jobs = [f"- {d(j['date'])}: {job(j)}" for j in grow.steps(x, 5)]
    return "\n".join([f"{t(x['crop'])}, {_size(x['area_m2'])}, {here}", f"{t(HEAD[x['answer']][1])}. {t(why(x, cur)[0])}",
                      f"{t('Money you need')}: {_money(cur, x['cost'])}", f"{t(grow.result(x, 'usual')[0])}: {_money(cur, abs(x['usual']))}", f"{t('Plant from')}: {d(x['plant'])}", *jobs])


def _questions(country: str, lat: float, lon: float, cur: str, fx: float) -> tuple[str, float, float]:
    s = st.session_state

    def put(m2: float) -> None:
        s.ci_area = max(.01, round(m2 / crops_tab.UNITS[s.ci_unit], 4))
    a, b = st.columns(2)
    crop = a.selectbox("Which crop?", list(ci.BOOK), key="ci_crop")
    b.radio("Can you water the field?", [False, True], key="fa_water", horizontal=True, format_func=lambda x: "Yes" if x else "No, only rain")
    measure_map.field_size(lat, lon, "ci_ms", put)
    a, b, c = st.columns([1.2, 1, 2])
    a.number_input("How big is your field?", key="ci_area", min_value=.01, step=crops_tab.step(s.ci_unit), format="%g")
    b.selectbox("Unit", list(crops_tab.UNITS), key="ci_unit")
    c.radio("Who does the work?", WORK, key="fa_work", horizontal=True)
    a, b = st.columns(2)
    a.number_input(f"How much money do you have for this? ({cur})", key="fa_money", min_value=0.0, step=1000.0 if fx > 100 else 10.0, format="%.0f", help="Leave 0 if you do not want to say.")
    key, typical = f"fa_p_{country}_{crop}", grow.price(country, crop, fx)[0]
    s[key] = s.get(key, float(typical))
    b.number_input(f"What will a buyer pay you for 1 kg? ({cur})", key=key, min_value=0.0, step=10.0 if fx > 100 else .05, format="%.0f" if fx > 100 else "%.2f")
    with b:
        prices_tab.hint(country, crop, lat, lon, dt.date.today())
    return crop, s.ci_area * crops_tab.UNITS[s.ci_unit], s[key]


def _next(x: dict, days: list[dict]) -> None:
    st.subheader("👉 What to do next")
    for n, j in enumerate(grow.steps(x, 4), 1):
        st.markdown(f"**{n}. {_day(j['date'])}:** {job(j)}")
    if not x["water"]:
        st.markdown("🌧️ " + i18n.tr("Wait with planting until the rain has made the soil wet."))
    for t in selling(x):
        st.markdown("💰 " + i18n.tr(t))
    for a in hazards.alerts(days)[:1]:
        st.markdown(f"⚠️ {i18n.tr(a['text'])}. {i18n.tr(hazards.ACTIONS[a['kind']][1][0])}")


def _others(country, code, x, today, cur, fx, water, family, money) -> None:
    got = grow.others(country, code, x["area_m2"], today, fx, water, family, money, x["crop"])
    if not got:
        return
    st.subheader("🌱 Other good crops for this field")

    def take(crop: str) -> None:
        st.session_state.ci_crop = crop
    for col, o in zip(st.columns(3), got):
        with col.container(border=True):
            st.markdown(f"**{i18n.tr(o['label'])}:** {i18n.tr(o['crop'])}")
            st.caption(f"Money you need: {_money(cur, o['cost'])}")
            st.caption(f"Money left, usual harvest: {_money(cur, o['usual'])}")
            st.button("Look at this crop", key=f"fa_take_{o['label'].split()[0]}", on_click=take, args=(o["crop"],), use_container_width=True)
    st.caption("Compared with typical prices. Vegetables bring more money but need more care, more sprays and a buyer who is ready.")


def render(country: str, lat: float, lon: float) -> None:
    s, today = st.session_state, dt.date.today()
    cur, fx = places.MONEY[country]
    for k, v in {**DEFAULTS, **{k: crops_tab.DEFAULTS[k] for k in ("ci_crop", "ci_area", "ci_unit")}}.items():
        s[k] = s.get(k, v)
    st.title("🌱 Should I plant this?")
    st.caption("Answer six short questions. The app says yes, be careful or no, and what to do next.")
    with st.container(border=True):
        crop, m2, price = _questions(country, lat, lon, cur, fx)
    at = areas.locate(lat, lon)
    code = at["code"] if at and at["country"] == country else None
    here = f"{at['sector']}, {at['district'].split(' (')[0]}" if code else str(s.f_district).split(" (")[0]
    if not price:
        st.info("Type the price for 1 kg. Without it the app cannot say if you earn or lose.")
        return
    water, family, money = s.fa_water, s.fa_work == WORK[0], s.fa_money
    x = grow.decide(country, code, crop, m2, today, fx, price, water, family, money)
    days = dashboard.forecast(lat, lon)

    mark, word, box = HEAD[x["answer"]]
    with st.container(border=True, key="fa_answer"):
        st.header(f"{mark} {i18n.tr(word)}")
        for t in why(x, cur):
            getattr(st, box)(t)
        for t in change(x):
            st.markdown("➡️ " + i18n.tr(t))
        ds.kpis([("payments", "Money you need", _money(cur, x["cost"]), f"{_size(m2)} · {here}", ds.BLUE),
                 ("trending_flat", grow.result(x, "usual")[0], _money(cur, abs(x["usual"])), f"{x['kg'] * grow.USUAL:,.0f} kg", ds.GREEN if x["usual"] >= 0 else ds.RED),
                 ("trending_up", grow.result(x, "good")[0], _money(cur, abs(x["good"])), f"{x['kg']:,.0f} kg", ds.GREEN if x["good"] >= 0 else ds.RED),
                 ("calendar_month", "Plant from", f"{x['plant']:%d %b %Y}", f"Harvest from {x['harvest']:%d %b %Y}", ds.VIOLET)])
        st.caption(f"You get your money back when you harvest {x['back_kg']:,.0f} kg or more.")
        if x["day_pay"] and x["day_pay"] > 0:
            st.caption(f"Your family works about {x['work_days']:,.0f} days. With the usual harvest one day of work brings {_money(cur, x['day_pay'])}.")
    _next(x, days)
    _others(country, code, x, today, cur, fx, water, family, money)

    with st.expander("🛒 What to buy"):
        for r in grow.shopping(x, fx):
            st.markdown(f"- {i18n.tr(r['what'])}: **{r['qty']:,g} {i18n.tr(r['unit'])}** – {_money(cur, r['cost'])}")
        st.caption("Typical prices. Ask at your shop: prices change from place to place.")
    with st.expander("🗓️ All the work, from the first day to the harvest"):
        for j in grow.steps(x):
            st.markdown(f"- **{_day(j['date'])}:** {job(j)}")
        st.caption("Spray only when you see the pest or disease, and follow the label of the product.")

    def full() -> None:
        s.update(ci_cur=cur, ci_fx=fx, ci_date=x["plant"], ci_water="Drip" if water else crops_tab.WATER[-1], ci_acid=x["lime"], **{f"ci_p_{crop}": price})
        menu.go("boq")
    a, b, c = st.columns(3)
    a.download_button("📄 Paper for the farmer (PDF)", downloads.later(grow_pdf.build, x, cur, fx, here, why(x, cur), change(x), selling(x)), f"{crop.split(' (')[0].replace(' ', '_')}.pdf",
                      "application/pdf", key="dl_p_grow", use_container_width=True)
    b.link_button("💬 Send with WhatsApp", "https://wa.me/?text=" + urllib.parse.quote(message(x, cur, here)), use_container_width=True)
    c.button("📋 See the full budget", key="fa_full", on_click=full, use_container_width=True)

    with st.expander("ℹ️ How does the app decide?"):
        for t in ("**Yes:** the place fits the crop, and also the usual harvest of a small farm pays the costs.",
                  "**Be careful:** the place fits only a little or is not known, or the usual harvest would lose money, or your money is not enough.",
                  "**No:** the place does not fit, or even a good harvest does not pay the costs."):
            st.markdown(i18n.tr(t))
        st.write(f"Good harvest: {x['kg']:,.0f} kg, with good seed, all the fertiliser and good care. Usual harvest of a small farm: {grow.USUAL:.0%} of it. "
                 "This share comes from small farms in Rwanda (maize, beans and potatoes, Season A 2025, Ministry of Agriculture). The app uses it for every crop and country.")
        st.write("One tenth of the harvest is counted as lost before the sale. The app starts with the lower of two prices: a typical farm price, or the market price less what traders usually keep "
                 "(counted as 30 % of a retail price, 10 % of a wholesale price).")
        st.write("Climate and soil are averages of your whole sector or area. Pests, disease and your own soil can change the result. Ask the agronomist of your sector before you spend much money.")
