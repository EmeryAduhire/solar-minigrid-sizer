"""Page "Market prices": real prices per crop, the usual good and bad months, and the markets near the farm."""
from __future__ import annotations

import calendar
import datetime as dt

import pandas as pd
import streamlit as st

import downloads
import i18n
import market_prices as mp

PERIODS = {"Last 3 years": 3, "Last 10 years": 10, "Since 2012": 99}
MONTHS = [calendar.month_abbr[i] for i in range(1, 13)]


def when(d: dt.date) -> str:
    return i18n.tr(f"{d:%b %Y}") if i18n.lang() == "en" else i18n.tr(f"1 {d:%b %Y}")[2:]


def hint(country: str, crop: str, lat: float, lon: float, today: dt.date) -> None:
    """One line beside a price that the person types."""
    now = mp.latest(country, crop)
    if not now:
        return
    near = mp.markets(country, crop, lat, lon)
    cur = mp.currency(country)
    if mp.kind(country) == "Wholesale":
        st.caption(f"Wholesale price in the markets: {cur} {now['price']:,.0f} per kg ({when(now['month'])}, {now['markets']} markets). A farmer usually gets a little less.")
    else:
        st.caption(f"Retail price in the markets: {cur} {now['price']:,.0f} per kg ({when(now['month'])}, {now['markets']} markets). "
                   "A farmer usually gets less than the retail price.")
    if near:
        st.caption(f"Nearest market with a price: {near[0]['market']}, {near[0]['km']:.0f} km, {cur} {near[0]['price']:,.0f} per kg ({when(near[0]['month'])}).")
    if mp.is_old(now["month"], today):
        st.caption("⚠️ This price is more than 6 months old. Ask at the market.")


def render(country: str, lat: float, lon: float) -> None:
    today, cur = dt.date.today(), mp.currency(country)
    st.title("📈 Market prices")
    st.caption("Real prices that people wrote down in the markets each month. See if a price is good, when prices are usually high, "
               "and what the markets near you pay.")
    names = [*mp.crops(country), *mp.inputs(country)]
    if not names:
        st.info("The World Food Programme has no recent prices for this country, so the app shows none. Ask at your market and type the price in your plan.")
        st.caption(f"Source: {mp.SOURCE}.")
        return
    whole = mp.kind(country) == "Wholesale"
    crop = st.selectbox("Crop or input", names, index=names.index("Maize (hybrid)") if "Maize (hybrid)" in names else 0, key=f"mk_crop_{country}")
    unit = "bag" if crop in mp.INPUTS else "kg"
    now, near = mp.latest(country, crop), mp.markets(country, crop, lat, lon)
    k = st.columns(3)
    k[0].metric(f"Price per {unit}, middle of {now['markets']} markets", f"{cur} {now['price']:,.0f}", when(now["month"]), delta_color="off")
    k[1].metric("Change in one year", f"{now['year_change']:+.0%}" if now["year_change"] is not None else "–")
    k[2].metric("Half of the markets are between", f"{now['low']:,.0f} – {now['high']:,.0f}")
    if mp.is_old(now["month"], today):
        st.warning("The newest price is more than 6 months old. Ask at the market before you decide.")
    st.info("These are **wholesale prices**: what traders pay for bags of 100 kg, shown here for one kilogram. A farmer usually gets a little less." if whole else
            "These are **retail prices**: what people pay in the market. A farmer who sells to a trader usually gets less.")

    s = pd.DataFrame([{"Month": mp.day(m), f"Price ({cur})": round(p), "Markets": n} for m, p, n in mp.series(country, crop) if n >= 3])
    good = mp.season(country, crop)
    t1, t2, t3, t4 = st.tabs(["📈 Price over time", "🗓️ Best months to sell", "🏪 Markets near you", "⚖️ Is my price good?"])
    with t1:
        years = PERIODS[st.radio("Period", list(PERIODS), key="mk_period", horizontal=True)]
        st.line_chart(s[s["Month"] >= dt.date(max(2012, mp.day(int(mp.month(now["month"]))).year - years), now["month"].month, 1)], x="Month", y=f"Price ({cur})")
        st.caption("The middle price of the markets that reported in that month (at least 3). Prices are not corrected for inflation: "
                   "over many years part of the rise is only money losing value.")
    months = pd.DataFrame()
    with t2:
        if unit == "bag" or not good:
            st.info("Not enough years of prices to speak of good and bad months.")
        else:
            months = pd.DataFrame({"Month": MONTHS, "Price against the year (%)": [round(100 * (x - 1)) for x in good["index"]]})
            if good["clear"]:
                name = lambda ix: ", ".join(i18n.tr(calendar.month_name[i + 1]) for i in ix)                        # noqa: E731
                st.success(f"Prices are usually highest in: {name(good['best'])}.")
                st.write(f"Prices are usually lowest in: {name(good['low'])}.")
            else:
                st.info("The price of this crop changes little during the year.")
            st.bar_chart(months.assign(Month=[f"{i:02d}" for i in range(1, 13)]), x="Month", y="Price against the year (%)")
            st.caption(f"01 = January. How far each month is above or below the middle of its year, from at least {good['years']} years. "
                       "This is what happened in the past, not a forecast. Before you store a crop, count the losses, the store and the money you need now.")
    table = pd.DataFrame([{"Market": r["market"], "District": r["district"], "Distance (km)": round(r["km"]), f"Price ({cur})": round(r["price"]),
                           "Month": when(r["month"])} for r in near])
    with t3:
        if len(table):
            st.dataframe(table, hide_index=True, use_container_width=True)
            st.caption("Straight distance from the place you chose (📍 Place), not by road. Only prices of the last 6 reported months.")
    with t4:
        own = st.number_input(f"The price somebody offers you ({cur} per {unit})", min_value=0.0, key=f"mk_own_{country}")
        if own:
            st.write(f"This is **{100 * own / now['price']:.0f} %** of the {'wholesale' if whole else 'retail'} price of {when(now['month'])}.")
            if near:
                st.write(f"It is **{100 * own / near[0]['price']:.0f} %** of the price in {near[0]['market']}, the nearest market with a price ({near[0]['km']:.0f} km).")
            st.caption("There is no official farm-gate price here. Compare with a second buyer, and count transport and market fees.")
        else:
            st.caption("Type the price. The app compares it with the market.")

    a, b = st.columns([2, 1], vertical_alignment="center")
    a.caption(f"Source: {mp.SOURCE}.")
    a.caption("Crops that are not in the list have no verified price in this source. The app does not guess one.")
    about = {"Crop or input": crop, "Country": country, "Currency": cur, "Unit": unit, "Kind of price": "Wholesale price of bags, for one kg" if whole else "Retail price in the market", "Source": mp.SOURCE}
    downloads.buttons("prices", f"Prices_{country}_{crop.split(' (')[0].replace(' ', '_')}",
                      downloads.excel({"Prices": s, "Markets": table, "Months": months, "About": downloads.pairs(about)}), columns=(b, b))
