"""Streamlit screen for the 🌾 Farm & climate tab (uses farm_climate.py)."""
from __future__ import annotations

import datetime as dt
import io

import pandas as pd
import pydeck as pdk
import streamlit as st

import farm_climate as fc

CELL_DLAT, CELL_DLON = 0.5, 0.625      # NASA POWER grid cell size (degrees)


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _history(lat: float, lon: float, start: int, end: int):
    return fc.site_history(lat, lon, start, end)


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _hottest(lat: float, lon: float):
    return fc.hottest_days(lat, lon)


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _grid(lat: float, lon: float):
    return fc.region_grid(lat, lon)


def _color(value: float, lo: float, hi: float, high_is_bad: bool) -> list[int]:
    """Green (good) -> yellow -> red (bad)."""
    t = 0.5 if hi <= lo else (value - lo) / (hi - lo)
    if not high_is_bad:
        t = 1 - t
    if t < 0.5:                       # green -> yellow
        r, g = int(510 * t), 170
    else:                             # yellow -> red
        r, g = 255, int(170 * (1 - (t - 0.5) * 2))
    return [r, g, 40, 150]


def _risk_map(lat: float, lon: float, site: str) -> None:
    try:
        with st.spinner("Downloading the climate grid from NASA POWER..."):
            cells = _grid(round(lat, 2), round(lon, 2))
    except Exception as e:
        st.warning(f"Could not load the risk map ({e}). The site tables below still work.")
        return
    if not cells:
        st.info("No map data for this area.")
        return
    metric = st.radio("Colour the map by", ["🌡️ Heat: hottest day of the year",
                                            "💧 Dry season: rain in the driest month",
                                            "🌧️ Heavy rain: rain in the wettest month"],
                      horizontal=True, key="farm_map_metric")
    rows = []
    for c in cells:
        hot = max(c["tmax"])
        dry = min(c["rain_mm"])
        wet = max(c["rain_mm"])
        rows.append({**c, "hot": hot, "dry": dry, "wet": wet,
                     "label": (f"Hottest day ≈ {hot:.1f} °C · driest month ≈ {dry:.0f} mm · "
                               f"wettest month ≈ {wet:.0f} mm")})
    key, bad_high, unit = {"🌡️": ("hot", True, "°C"), "💧": ("dry", False, "mm"),
                           "🌧️": ("wet", True, "mm")}[metric.split(" ")[0]]
    lo, hi = min(r[key] for r in rows), max(r[key] for r in rows)
    polys = []
    for r in rows:
        la, lo_ = r["lat"], r["lon"]
        polys.append({
            "polygon": [[lo_ - CELL_DLON / 2, la - CELL_DLAT / 2], [lo_ + CELL_DLON / 2, la - CELL_DLAT / 2],
                        [lo_ + CELL_DLON / 2, la + CELL_DLAT / 2], [lo_ - CELL_DLON / 2, la + CELL_DLAT / 2]],
            "color": _color(r[key], lo, hi, bad_high), "label": r["label"]})
    layers = [
        pdk.Layer("PolygonLayer", polys, get_polygon="polygon", get_fill_color="color",
                  get_line_color=[80, 80, 80, 120], line_width_min_pixels=1, pickable=True),
        pdk.Layer("ScatterplotLayer", [{"lon": lon, "lat": lat, "label": f"📍 {site}"}],
                  get_position=["lon", "lat"], get_fill_color=[20, 60, 200, 230],
                  get_radius=2500, radius_min_pixels=7, pickable=True),
    ]
    st.pydeck_chart(pdk.Deck(layers=layers, tooltip={"text": "{label}"},
                             initial_view_state=pdk.ViewState(latitude=lat, longitude=lon, zoom=7.3)),
                    use_container_width=True)
    st.caption(f"Each square ≈ 55 × 70 km (NASA POWER grid). 🟢 lower risk → 🔴 higher risk. "
               f"Range on this map: {lo:.0f}–{hi:.0f} {unit}. Blue dot = your site. "
               "Move the site in the sidebar (district or latitude/longitude) to see another area.")


def render(lat: float, lon: float, site: str, panel_psh_default: float) -> None:
    st.write("Climate risks for farmers at this site, and the size of a **solar water pump** for "
             "irrigation. Data: NASA POWER (free), last 10 years.")
    end = dt.date.today().year - 1
    start = end - 9
    try:
        with st.spinner("Downloading 10 years of climate data from NASA POWER..."):
            hist = _history(round(lat, 3), round(lon, 3), start, end)
            hot_days = _hottest(round(lat, 3), round(lon, 3))
    except Exception as e:
        st.error(f"Could not get climate data from NASA POWER ({e}). Check the internet and try again.")
        return
    clim = fc.climate_normals(hist)

    # ---------- Map ----------
    st.subheader("🗺️ Risk map around the site")
    _risk_map(lat, lon, site)

    # ---------- Monthly risk at the site ----------
    st.subheader(f"📅 Month by month at {site} ({start}–{end} average)")
    with st.expander("⚙️ Risk limits (change for your crop)"):
        a, b = st.columns(2)
        heat_mod = a.number_input("Average daily max – moderate heat risk from (°C)",
                                  value=fc.HEAT_MODERATE_C, step=0.5)
        heat_high = a.number_input("Average daily max – high heat risk from (°C)",
                                   value=fc.HEAT_HIGH_C, step=0.5)
        dry_mm = b.number_input("Dry month if rain below (mm)", value=fc.DRY_MM, step=5.0)
        heavy_mm = b.number_input("Heavy rain if above (mm/month)", value=fc.HEAVY_MM, step=10.0)
    risk = pd.DataFrame(fc.risk_table(lat, clim, hot_days, heat_mod, heat_high, dry_mm, heavy_mm))
    ch = risk.set_index("month")[["rain_mm", "crop_water_ET0_mm"]]
    ch.index = [f"{i + 1:02d} {m}" for i, m in enumerate(ch.index)]
    st.bar_chart(ch, stack=False, y_label="mm per month",
                 color=["#1f77b4", "#ff7f0e"])
    st.caption("Blue = rain. Orange = water a full green crop uses (ET0). "
               "When orange is higher than blue, crops need irrigation. "
               "'hottest_day_C' = typical hottest day of the month on NASA's ~55 km grid "
               "(can read high in hilly areas).")
    st.dataframe(risk, use_container_width=True, hide_index=True)
    dry_months = risk[risk["water_risk"].str.contains("Dry|stress")]["month"].tolist()
    hot_months = risk[risk["heat_risk"].str.contains("High|Moderate")]["month"].tolist()
    wet_months = risk[risk["water_risk"].str.contains("Heavy")]["month"].tolist()
    msgs = []
    if dry_months:
        msgs.append(f"💧 **Dry / water stress:** {', '.join(dry_months)} – plan irrigation or "
                    "drought-tolerant crops.")
    if hot_months:
        msgs.append(f"🌡️ **Heat risk:** {', '.join(hot_months)} – avoid crop flowering in these months, "
                    "use mulch and shade.")
    if wet_months:
        msgs.append(f"🌧️ **Heavy rain:** {', '.join(wet_months)} – protect soil (terraces, drainage), "
                    "watch for floods and fungal disease.")
    st.info("\n\n".join(msgs) if msgs else "No strong heat or water risk in the average year.")

    # ---------- Chances from past years ----------
    st.subheader("🔮 What to expect: chances from the last 10 years")
    odds = pd.DataFrame(fc.history_odds(hist, dry_mm, heavy_mm))
    st.dataframe(odds, use_container_width=True, hide_index=True)
    trend = fc.warming_trend(hist)
    if trend is not None:
        word = "warmer" if trend > 0 else "cooler"
        st.caption(f"Average daily maximum temperature: the last 5 years were **{abs(trend):.2f} °C {word}** "
                   f"than the first 5 years ({start}–{end}).")
    st.caption("'Chance' = how many of the last 10 years had that problem in that month. "
               "Example: 60 % dry in July = 6 years out of 10. It helps plan planting dates – "
               "it is not a weather forecast.")
    yearly = pd.DataFrame(hist)
    yearly["date"] = pd.to_datetime(yearly["year"].astype(str) + "-"
                                    + yearly["month"].map(lambda m: f"{fc.MONTHS.index(m) + 1:02d}") + "-01")
    l, r = st.columns(2)
    l.line_chart(yearly.set_index("date")[["rain_mm"]], y_label="Rain (mm/month)")
    r.line_chart(yearly.set_index("date")[["tmax"]], y_label="Average max temperature (°C)")

    # ---------- Solar irrigation pump ----------
    st.subheader("☀️💧 Solar irrigation pump")
    c1, c2, c3 = st.columns(3)
    area = c1.number_input("Field size (hectares)", value=1.0, min_value=0.05, step=0.25,
                           help="1 ha = 100 m × 100 m.")
    crop = c1.selectbox("Crop", list(fc.CROPS), index=3)
    method = c2.selectbox("Irrigation method", list(fc.METHODS), index=0,
                          help="Drip wastes least water; furrow wastes most.")
    head = c2.number_input("Total lift (m)", value=20.0, min_value=1.0, step=1.0,
                           help="Height from the water (river, well) to the field, plus about 10% for pipes.")
    default_months = [m.title() for m in fc.MONTHS
                      if m.title() in dry_months] or ["Jun", "Jul", "Aug"]
    months = c3.multiselect("Months to irrigate", [m.title() for m in fc.MONTHS],
                            default=default_months)
    with st.expander("💲 Costs and efficiencies"):
        e1, e2, e3 = st.columns(3)
        cost_pv = e1.number_input("Solar panels (USD/kWp)", value=500.0, step=50.0)
        cost_pump = e1.number_input("Pump + controller (USD/kW)", value=900.0, step=50.0)
        cost_tank = e2.number_input("Water storage (USD/m³)", value=50.0, step=5.0,
                                    help="Plastic tank ~60–100; lined pond ~10–30 USD/m³.")
        storage = e2.number_input("Storage (days of pumping)", value=0.5, min_value=0.0, step=0.25)
        pump_eff = e3.number_input("Pump system efficiency", value=0.45, min_value=0.2, max_value=0.7,
                                   step=0.05)
        diesel = e3.number_input("Diesel / petrol price (USD/litre)", value=1.4, step=0.1)
    pump = fc.size_pump(lat, clim, fc.PumpInputs(
        area_ha=area, crop=crop, method=method, months=months, head_m=head, pump_eff=pump_eff,
        cost_pv_kwp=cost_pv, cost_pump_kw=cost_pump, cost_tank_m3=cost_tank,
        storage_days=storage, diesel_price=diesel))
    if not pump["needed"]:
        st.success("In the months you chose, rain covers the crop's water need – no irrigation needed.")
    else:
        k = st.columns(4)
        k[0].metric("Water per day", f"{pump['water_m3_day']} m³", f"design month: {pump['design_month']}")
        k[1].metric("Solar panels", f"{pump['pv_kwp']} kWp")
        k[2].metric("Pump size", f"{pump['pump_kw']} kW")
        k[3].metric("Water storage", f"{pump['tank_m3']} m³")
        k2 = st.columns(4)
        k2[0].metric("Investment", f"USD {pump['capex']['Total']:,}")
        k2[1].metric(f"Solar – {pump['years']} years", f"USD {pump['solar_total_usd']:,}")
        k2[2].metric(f"Diesel pump – {pump['years']} years", f"USD {pump['diesel_total_usd']:,}")
        k2[3].metric("CO₂ avoided", f"{pump['co2_tonnes']} t")
        st.caption(f"A small fuel pump would use about {pump['diesel_litres_season']:,} litres per season. "
                   "Costs are indicative – ask local suppliers for quotes.")
    pt = pd.DataFrame(pump["table"])
    st.dataframe(pt, use_container_width=True, hide_index=True)

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        risk.to_excel(xw, sheet_name="Climate risk", index=False)
        odds.to_excel(xw, sheet_name="Chances 10 years", index=False)
        pt.to_excel(xw, sheet_name="Irrigation by month", index=False)
        if pump["needed"]:
            summ = {"Site": site, "Latitude": lat, "Longitude": lon, "Crop": crop,
                    "Area (ha)": area, "Method": method, "Lift (m)": head,
                    "Months": ", ".join(months), "Design month": pump["design_month"],
                    "Water (m3/day)": pump["water_m3_day"], "PV (kWp)": pump["pv_kwp"],
                    "Pump (kW)": pump["pump_kw"], "Storage (m3)": pump["tank_m3"],
                    **{f"Cost – {k_}": v for k_, v in pump["capex"].items()},
                    "Diesel litres per season": pump["diesel_litres_season"],
                    "Solar lifetime cost (USD)": pump["solar_total_usd"],
                    "Diesel lifetime cost (USD)": pump["diesel_total_usd"],
                    "CO2 avoided (t)": pump["co2_tonnes"]}
            pd.DataFrame(list(summ.items()), columns=["Item", "Value"]).to_excel(
                xw, sheet_name="Solar pump", index=False)
        pd.DataFrame(hist).to_excel(xw, sheet_name="NASA monthly data", index=False)
    st.download_button("⬇️ Download farm & climate report (Excel)", data=buf.getvalue(),
                       file_name=f"farm_climate_{site.replace(' ', '_').replace(',', '')}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.caption("Method: crop water = Kc × ET0 (Hargreaves, FAO-56) minus effective rain (USDA-SCS); "
               "pump energy = water × lift ÷ pump efficiency; panels sized on the worst chosen month. "
               "Indicative pre-feasibility only.")
