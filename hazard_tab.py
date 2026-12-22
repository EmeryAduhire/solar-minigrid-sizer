"""Farm page section: weather alerts, wind, erosion, climate change and what to do."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

import hazards as hz

ICON = {"rain": "🌧️", "dry": "🏜️", "wind": "💨", "heat": "🌡️", "erosion": "⛰️", "climate": "🌍"}


@st.cache_data(ttl=3 * 3600, show_spinner=False, max_entries=500)
def _days(lat, lon):
    return hz.forecast(lat, lon)


@st.cache_data(ttl=30 * 24 * 3600, show_spinner=False, max_entries=200)
def _wind(lat, lon):
    return hz.fetch_wind(lat, lon)


@st.cache_data(ttl=30 * 24 * 3600, show_spinner=False, max_entries=200)
def _change(lat, lon):
    return hz.fetch_change(lat, lon)


def _d(iso: str) -> str:
    return dt.date.fromisoformat(iso).strftime("%a %d %b")


def render(lat: float, lon: float, rain: list[float], area_ha: float, official: str) -> dict:
    """Draws the section and returns what the AI, the helper and the PDF need."""
    s = st.session_state
    st.header("4. Weather, wind, erosion and climate change")
    near = hz.saved(lat, lon)
    h: dict = {"days": None, "alerts": [], "wind": near and near["wind"], "change": None}
    try:
        h["days"] = _days(round(lat, 2), round(lon, 2))
        h["alerts"] = hz.alerts(h["days"])
    except Exception as e:
        print("forecast:", repr(e))
    if h["days"]:
        for a in h["alerts"]:
            when = _d(a["dates"][0]) + (f" to {_d(a['dates'][-1])}" if len(a["dates"]) > 1 else "")
            (st.error if a["level"] == 2 else st.warning)(f"{ICON[a['kind']]} **{a['text']}** – {when}")
        if not h["alerts"]:
            st.success("✅ No heavy rain, strong wind, extreme heat or long dry spell in the forecast for the next 16 days.")

    t1, t2, t3, t4, t5 = st.tabs(["🌦️ Next 16 days", "💨 Wind", "⛰️ Erosion", "🌍 Climate change", "🛠️ What to do"])
    with t1:
        if h["days"]:
            df = pd.DataFrame(h["days"])
            ch = df.set_index("date")[["rain"]].rename(columns={"rain": "Rain (mm)"})
            ch.index = pd.to_datetime(ch.index)
            st.bar_chart(ch, color="#2a6f97", y_label="mm a day", height=220)
            st.dataframe(pd.DataFrame({"Day": [_d(x) for x in df.date], "Rain (mm)": df.rain.round(1),
                                       "Chance of rain": [f"{x:.0f} %" if pd.notna(x) else "–" for x in df.chance],
                                       "Hottest (°C)": df.tmax.round(1), "Strongest gust (km/h)": df.gust.round(0),
                                       "Wind from": [hz.compass(x) if pd.notna(x) else "–" for x in df.dir]}),
                         hide_index=True, use_container_width=True, height=300)
            st.caption(f"Alerts: rain of {hz.RAIN_DAY} mm or more in a day, gusts of {hz.GUST} km/h or more, {hz.HOT} °C or more, "
                       f"{hz.DRY_RUN} days without rain. After the first week a forecast is only a hint. A thunderstorm can be stronger "
                       "than shown. Forecast: Open-Meteo.com (CC BY 4.0). " + official)
        else:
            st.info("The forecast is not available right now. Try again later.")
    with t2:
        if not h["wind"] and st.button("Get 10 years of wind for this place", key="hz_wind_go"):
            s.hz_wind_at = (round(lat, 2), round(lon, 2))
        if not h["wind"] and s.get("hz_wind_at") == (round(lat, 2), round(lon, 2)):
            try:
                with st.spinner("Downloading 10 years of wind (up to a minute)..."):
                    h["wind"] = _wind(*s.hz_wind_at)
            except Exception as e:
                print("wind:", repr(e))
                st.info("The wind history is not available right now. Try again later.")
        if h["wind"]:
            w = h["wind"]
            i = max(range(12), key=lambda k: w["gust"][k])
            c = st.columns(3)
            c[0].metric("Windiest month", hz.MON[i])
            c[1].metric("It mostly blows from the", w["dir"][i])
            c[2].metric("Strongest gust, 2016–2025", f"{max(w['max']):.0f} km/h")
            ch = pd.DataFrame({"Usual daily gust": w["gust"], "Strongest": w["max"]},
                              index=[f"{k + 1:02d} {m}" for k, m in enumerate(hz.MON)])
            st.bar_chart(ch, stack=False, y_label="km/h", color=["#2a6f97", "#d9822b"], height=240)
            st.write(f"**Windbreak:** plant the line of trees or tall grass on the **{w['dir'][i]}** side of the field, across the wind. "
                     "It protects the crop for a distance of about 10 times its height.")
            st.caption((f"Stored for {near['name']}. " if near else "") + "Data: ERA5 weather history through Open-Meteo.com (CC BY 4.0). "
                       "It is an average over a wide area, so real gusts in a storm can be stronger.")
    with t3:
        land, sig = s.get("fm_land"), s.get("fm_sig")
        if land and sig and s.get("hz_slope_sig") != sig:            # only when a new field is drawn
            s.hz_slope_sig = sig
            s.fm_slope = float(min(60.0, max(.5, round(100 * (land["high"] - land["low"]) / max((area_ha * 1e4) ** .5, 30), 1))))
        c1, c2 = st.columns(2)
        slope = c1.number_input("Slope of the field (%)", min_value=0.0, max_value=60.0, step=1.0, key="fm_slope",
                                help="How many metres the land goes down in 100 metres. A drawn field fills this from the height map.")
        soil = c1.selectbox("Soil", list(hz.SOILS), key="fm_soil")
        cover = c2.selectbox("What covers the ground in the rains?", list(hz.COVERS), key="fm_cover")
        done = c2.multiselect("Protection you already have", list(hz.MEASURES), key="fm_protect")
        e = hz.erosion(rain, slope, soil, cover, done)
        h |= {"erosion": e, "slope": slope, "cover": cover, "measures": done}
        {"Low": st.success, "Medium": st.info, "High": st.warning, "Very high": st.error}[e["level"]](
            f"Erosion risk: **{e['level']}**. The most dangerous months are {', '.join(e['peak'])}.")
        rest = [m for m in hz.MEASURES if m not in done]
        if rest and e["level"] != "Low":
            st.write("**What would help most**")
            rows = []
            for m in rest:
                f = e["unprotected"] * hz.protection(done + [m])
                rows.append((f, {"If you add": m, "Soil loss goes down by about": f"{100 * (1 - f / e['score']):.0f} %", "New risk": hz.level(f)}))
            st.dataframe(pd.DataFrame([r for _, r in sorted(rows, key=lambda x: x[0])]), hide_index=True, use_container_width=True)
        st.caption("A simple score from the factors of the soil loss equation (USLE): rain, soil, slope, plants and protection. "
                   "It compares choices; it is not a measured soil loss. The percentages are typical values.")
    with t4:
        raw = near and near["change"]
        if not raw and st.button("Get the climate models for this place", key="hz_change_go"):
            s.hz_change_at = (round(lat, 2), round(lon, 2))
        if not raw and s.get("hz_change_at") == (round(lat, 2), round(lon, 2)):
            try:
                with st.spinner("Reading 4 climate models (up to a minute)..."):
                    raw = _change(*s.hz_change_at)
            except Exception as e_:
                print("climate models:", repr(e_))
                st.info("The climate models are not available right now. Try again later.")
        if raw:
            g = h["change"] = hz.change_summary(raw)
            c = st.columns(3)
            c[0].metric("Afternoons get warmer by", f"{g['warm']['mid']:+.1f} °C")
            c[1].metric(f"Days of {hz.HOT} °C or more, a year", f"{g['hot_past']['mid']:.0f} → {g['hot_future']['mid']:.0f}")
            c[2].metric("Rain in a year", f"{g['rain']['low']:+.0f} to {g['rain']['high']:+.0f} %")
            st.write(f"Years 2031–2050 compared with 1991–2010, from {g['n']} climate models. Warming is between "
                     f"{g['warm']['low']:+.1f} and {g['warm']['high']:+.1f} °C. **Rain: {g['rain_word']}.** Days with 30 mm of rain or more: "
                     f"about {g['wet_past']['mid']:.0f} a year before, {g['wet_future']['mid']:.0f} later.")
            st.caption((f"Stored for {near['name']}. " if near else "") + "Data: CMIP6 HighResMIP models through Open-Meteo.com (CC BY 4.0), "
                       "for a future with high emissions. Models show a direction, not the weather of a given year.")
    with t5:
        st.write("The most urgent for your farm is first.")
        order = hz.order(h["alerts"], h.get("erosion"))
        for n, k in enumerate(order):
            title, steps = hz.ACTIONS[k]
            with st.expander(f"{ICON[k]} {title}", expanded=n == 0):
                for x in steps:
                    st.markdown("- " + x)
        st.caption("In danger, follow the official warnings and move to a safe place first. " + official)
    h["order"] = order
    h["text"] = hz.facts(h)
    return h
