"""Streamlit screen for the 🌾 farm planner (uses farm_climate.py, ai_outlook.py, farm_assistant.py)."""
from __future__ import annotations

import datetime as dt
import io

import pandas as pd
import pydeck as pdk
import streamlit as st

import ai_outlook as ao
import farm_ai
import farm_assistant as fa
import downloads
import farm_climate as fc
import hazard_tab
import hazards as hz
import menu
import places

CELL_DLAT, CELL_DLON = 0.5, 0.625      # NASA POWER grid cell size (degrees)


@st.cache_data(ttl=12 * 3600, show_spinner=False)
def _oni():
    return ao.fetch_oni()


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _site_long(lat: float, lon: float, end: int):
    return ao.fetch_site_monthly(lat, lon, 1981, end)


def _ai_outlook(lat: float, lon: float) -> None:
    st.subheader("🤖 AI season outlook (next 6 months)")
    st.write("Machine learning trained on **45 years** of NASA data for this site and the "
             "**El Niño / La Niña** index (NOAA). It gives the chance that each coming month is "
             "**dry** (among the driest third of years), **wet** (wettest third) or **hot**. "
             "Every number is first tested on all past years – the AI only shows a chance where it "
             "proved better than the normal average.")
    try:
        with st.spinner("Training the AI outlook on 45 years of data..."):
            o = ao.outlook(_oni(), _site_long(round(lat, 3), round(lon, 3), dt.date.today().year))
    except Exception as e:
        st.warning(f"The AI outlook is not available right now ({e}).")
        return
    c1, c2 = st.columns(2)
    c1.metric(f"Ocean now ({o['enso_season']})", ao.enso_words(o["enso_now"]),
              f"ENSO index {o['enso_now']:+.2f}")
    c2.metric(f"Rain at the site, {o['rain_last3_months']}", f"{o['rain_last3_mm']} mm")
    if not o["rows"]:
        st.info("Not enough past data at this site for an outlook.")
        return
    df = pd.DataFrame(o["rows"])[["month", "normal_rain_mm", "chance_dry_%", "dry_signal",
                                  "chance_wet_%", "wet_signal", "chance_hot_%", "hot_signal"]]
    st.dataframe(df, use_container_width=True, hide_index=True)
    sig = [r for r in o["rows"] if "✅" in r["dry_signal"] + r["wet_signal"] + r["hot_signal"]]
    if sig:
        lines = []
        for r in sig:
            parts = []
            if "✅" in r["dry_signal"]:
                parts.append(f"dry {r['chance_dry_%']} %")
            if "✅" in r["wet_signal"]:
                parts.append(f"wet {r['chance_wet_%']} %")
            if "✅" in r["hot_signal"]:
                parts.append(f"hot {r['chance_hot_%']} %")
            lines.append(f"**{r['month']}:** {', '.join(parts)} (normal is 33 %)")
        st.success("AI signals found:\n\n" + "\n\n".join(lines))
    else:
        st.info("No reliable AI signal for the coming months at this site – plan with the normal chances above.")
    if o["beyond_record"]:
        st.warning("The ocean index today is outside everything in the past record, so these chances are less certain than usual.")
    st.caption("Normal chance of each outcome = 33 %. 'Skill' > 0 means better than the normal average in "
               "tests on past years; below about 0.2 it is only a weak hint. " + _official(lat, lon))


def _official(lat: float, lon: float) -> str:
    return {"malawi": "Always check the official seasonal forecast from Malawi's Department of Climate Change "
                      "and Meteorological Services.",
            "rwanda": "El Niño mostly changes the short rains (Oct–Dec). Always check the official forecast: "
                      "[Meteo Rwanda](https://www.meteorwanda.gov.rw) and "
                      "[ICPAC](https://www.icpac.net/seasonal-forecast/).",
            }.get((places.country(None, lat, lon) or "").lower(), "The [ICPAC seasonal forecast](https://www.icpac.net/seasonal-forecast/) covers East Africa. Always check the forecast of your national weather service.")


def _season_text(lat: float, lon: float) -> str:
    """Short answer for the question helper."""
    try:
        with st.spinner("Checking 45 years of data..."):
            o = ao.outlook(_oni(), _site_long(round(lat, 3), round(lon, 3), dt.date.today().year))
    except Exception:
        return "The season outlook is not available right now. Try again in a few minutes. " + _official(lat, lon)
    parts = [f"{r['month']} {'more' if r[f'chance_{w}_%'] > 33 else 'less'} likely to be {w} than normal"
             for r in o["rows"] for w in ("dry", "wet", "hot") if "✅" in r[f"{w}_signal"]]
    txt = f"The ocean now shows **{ao.enso_words(o['enso_now'])}** (index {o['enso_now']:+.1f}). "
    txt += ("Signals for your area: " + "; ".join(parts) + ". These are hints, not a promise. "
            if parts else "It gives no reliable signal for the next months at your place. ")
    if not any("dry" in p or "wet" in p for p in parts):
        txt += "For rain, the app has **no reliable signal**. "
    if o["beyond_record"]:
        txt += "Today's index is outside the past record, so be extra careful. "
    return txt + _official(lat, lon)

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
        st.warning(f"Could not load the risk map ({e}). The other results still work.")
        return
    if not cells:
        st.info("No map data for this area.")
        return
    metric = st.radio("Colour the map by", ["🌡️ Heat: hottest day of the year",
                                            "💧 Dry season: rain in the driest month",
                                            "🌧️ Heavy rain: rain in the wettest month"],
                      horizontal=True, key="fm_map_metric")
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
               "Change the place at the top to see another area.")


def _ask(ctx: dict) -> None:
    st.header("5. Ask any farm question")
    cfg = farm_ai.config()
    use_ai = False
    if cfg:
        use_ai = st.checkbox("Use the AI. I am 18 or older and I am not in the EU, EEA, UK or Switzerland.", key="fm_ai_ok")
        st.caption("The AI is Google Gemini. Your question and this farm's numbers go to Google, and people there may read them, "
                   "so do not write names, phone numbers or other private things. AI can be wrong: check important advice "
                   "with an extension officer.")
    if not use_ai:
        st.caption("Built-in helper: it answers from this page's numbers and a small farm guide, and says so when it does not know.")

    def set_q(text: str) -> None:
        st.session_state.fm_q = text

    for c, ex in zip(st.columns(len(fa.EXAMPLES)), fa.EXAMPLES):
        c.button(ex, on_click=set_q, args=(ex,), use_container_width=True)
    q = st.text_input("Your question", key="fm_q", max_chars=600,
                      placeholder="Example: My maize leaves have holes. What can I do?").strip()
    st.caption("💡 For a sick plant, write which leaves (old bottom or young top), the colour and pattern, and if the soil is wet or dry.")
    if not q:
        return
    with st.chat_message("assistant", avatar="🌾"):
        if use_ai:
            log = st.session_state.setdefault("fm_ai_log", {})
            facts = farm_ai.farm_data(ctx)
            text = log.get((q, facts))
            if text is not None:
                st.markdown(text)
            else:
                try:
                    # the answer appears word by word while Google writes it
                    text = st.write_stream(farm_ai.ask_stream(q, ctx, [(k[0], v) for k, v in log.items()], cfg))
                    text = text if isinstance(text, str) else "".join(map(str, text))
                    if text.strip():
                        log[(q, facts)] = text
                    else:
                        text = None
                except RuntimeError as e:
                    text = None
                    st.info(f"{e} Here is the built-in answer.")
            if text:
                st.caption("AI answer (Google Gemini). It can be wrong.")
                return
        st.write(fa.answer(q, ctx))


@st.cache_data(ttl=3 * 3600, show_spinner=False, max_entries=500)
def _week(lat: float, lon: float) -> list[dict]:
    return fc.week_forecast(lat, lon)


def _calendar(pump: dict, inp, lat: float, lon: float) -> tuple[list[dict], list[dict] | None]:
    cal = fc.water_calendar(pump, inp)
    total = sum(r["month_m3"] for r in cal)
    st.subheader("💧 How much water, and when")
    st.write(f"Your field needs about **{total:,.0f} m³** in these {len(cal)} months "
             f"({total * 1000:,.0f} litres).")
    df = pd.DataFrame(cal)
    ch = df.set_index("month")[["day_m3"]].rename(columns={"day_m3": "m³ a day"})
    ch.index = [f"{fc.MONTHS.index(m.upper()) + 1:02d} {m}" for m in ch.index]
    st.bar_chart(ch, color="#2a6f97", y_label="m³ a day", height=240)
    st.dataframe(pd.DataFrame({"Month": df.month, "Each day (m³)": df.day_m3.round(1), "Each week (m³)": df.week_m3.round(0),
                               "Whole month (m³)": df.month_m3.round(0), "Litres on each m² a day": df.litres_m2.round(1),
                               "Pump hours a day": df.hours.round(1)}), hide_index=True, use_container_width=True)
    st.caption("For a full-grown crop in a normal year. Young plants need less. If it rains, water less.")
    days = None
    try:
        days = _week(round(lat, 2), round(lon, 2))
        give = fc.water_next_days(days, inp)
        st.subheader("🌦️ Your field in the next 7 days")
        st.dataframe(pd.DataFrame([{"Day": dt.date.fromisoformat(x["date"]).strftime("%a %d %b"), "Rain (mm)": round(x["rain"], 1),
                                    "Chance of rain": "–" if x["chance"] is None else f"{x['chance']:.0f} %",
                                    "Hottest (°C)": x["tmax"], "Water to give (m³)": round(g)}
                                   for x, g in zip(days, give)]), hide_index=True, use_container_width=True)
        st.caption("If a full-grown crop is in the field now. Forecast by Open-Meteo.com (CC BY 4.0); it can change, "
                   "so look at the soil before you water.")
    except Exception:
        st.caption("The 7-day forecast is not available right now.")
    return cal, days


def _area_name(lat: float, lon: float) -> str:
    near = fc.saved_climate(lat, lon, 0.6)
    return f"near {near['name']}" if near else places.country(None, lat, lon) or "not listed"


def quick_ctx(lat: float, lon: float) -> dict | None:
    """What the helper needs to know, from the saved climate and the boxes of this page. No download. None = no saved place near."""
    s, saved = st.session_state, fc.saved_climate(lat, lon) or fc.saved_climate(lat, lon, 0.5)
    if not saved:
        return None
    clim = fc.climate_normals(saved["history"])
    inp = fc.PumpInputs(area_ha=s.fm_area if s.fm_unit == "hectares" else s.fm_area * 0.4047, crop=s.fm_crop, method=s.fm_method,
                        months=fc.driest_months(clim), head_m=s.fm_head, pump_eff=s.fm_eff, cost_pv_kwp=s.fm_cpv, cost_pump_kw=s.fm_cpump,
                        cost_tank_m3=s.fm_ctank, storage_days=s.fm_storage, diesel_price=s.fm_diesel)
    return {"lat": lat, "clim": clim, "risk": fc.risk_table(lat, clim, saved["hottest"]), "inputs": inp, "pump": fc.size_pump(lat, clim, inp),
            "area": _area_name(lat, lon), "season": lambda: _season_text(lat, lon)}


STEPS = ["📍 Farm and field", "💧 Water and pump", "🌦️ Weather and risks", "📅 Climate", "🤖 Ask", "⬇️ Reports"]


def render(lat: float, lon: float, site: str, steps: list) -> None:
    """steps: the tabs named in STEPS, already on the page."""
    with steps[0]:
        end = dt.date.today().year - 1
        saved = fc.saved_climate(lat, lon)          # listed districts: stored in the app, always available
        if saved:
            hist, hot_days = saved["history"], saved["hottest"]
        else:
            try:
                with st.spinner("Downloading 10 years of climate data from NASA..."):
                    hist = _history(round(lat, 3), round(lon, 3), end - 9, end)
                    hot_days = _hottest(round(lat, 3), round(lon, 3))
            except Exception:
                near = fc.saved_climate(lat, lon, 0.5)
                if not near:
                    st.error("NASA's climate service is not answering right now. Try again in a few minutes, "
                             "or choose a district from the list: those work without it.")
                    return
                hist, hot_days = near["history"], near["hottest"]
                st.warning(f"NASA is not answering now, so these numbers are for **{near['name']}**, the nearest "
                           "saved place. Try again later for your exact farm.")
        years = f"{min(r['year'] for r in hist)}–{max(r['year'] for r in hist)}"
        clim = fc.climate_normals(hist)

        # ---------- 2. The field ----------
        st.header("2. Your field")
        c1, c2 = st.columns(2)
        crop = c1.selectbox("Crop", sorted(fc.CROPS), key="fm_crop")
        unit = c2.radio("Field size in", ["hectares", "acres"], horizontal=True, key="fm_unit")
        size = c2.number_input(f"Field size ({unit})", min_value=0.05, step=0.5, key="fm_area")
        area = size if unit == "hectares" else size * 0.4047
        head = c1.number_input("How high must the water go up? (m)", min_value=1.0, max_value=300.0, step=1.0,
                               key="fm_head", help="From the water level in the lake, river or borehole up to the "
                                                    "field or tank. Add about 10% for the pipes.")
        method = c2.selectbox("Irrigation method", list(fc.METHODS), key="fm_method",
                              help="Drip wastes least water; furrow wastes most.")
        months = st.multiselect("Months to irrigate", [m.title() for m in fc.MONTHS], default=fc.driest_months(clim),
                                help="Starts with the 4 driest months, about one dry-season crop. For sugar cane, tea, "
                                     "banana, coffee or fruit trees, choose every dry month.")
        if not months:
            st.info("Choose at least one month to irrigate.")
            return
        with st.expander("💲 Prices and efficiencies (example values – put your local prices)"):
            e1, e2, e3 = st.columns(3)
            cost_pv = e1.number_input("Solar panels (USD/kWp)", min_value=0.0, step=50.0, key="fm_cpv")
            cost_pump = e1.number_input("Pump + controller (USD/kW)", min_value=0.0, step=50.0, key="fm_cpump")
            cost_tank = e2.number_input("Water storage (USD/m³)", min_value=0.0, step=5.0, key="fm_ctank",
                                        help="A plastic tank costs more per m³ than a lined pond.")
            storage = e2.number_input("Storage (days of pumping)", min_value=0.0, step=0.25, key="fm_storage")
            pump_eff = e3.number_input("Pump system efficiency", min_value=0.2, max_value=0.7, step=0.05, key="fm_eff")
            diesel = e3.number_input("Diesel / petrol price (USD/litre)", min_value=0.0, step=0.1, key="fm_diesel")
            extra = st.number_input("Other costs: drip pipes, borehole, transport, installation (USD)", min_value=0.0,
                                    step=100.0, key="fm_extra", help="0 = not included yet.")
        inp = fc.PumpInputs(area_ha=area, crop=crop, method=method, months=months, head_m=head, pump_eff=pump_eff,
                            cost_pv_kwp=cost_pv, cost_pump_kw=cost_pump, cost_tank_m3=cost_tank,
                            storage_days=storage, diesel_price=diesel)
        pump = fc.size_pump(lat, clim, inp)
        rows = fc.risk_table(lat, clim, hot_days)
        risk = pd.DataFrame(rows)

    # ---------- 3. Result ----------
    with steps[1]:
        st.header("3. What you need")
        files = st.container()                               # the download buttons, filled at the end
        money, cal, days = None, [], None
        if not pump["needed"]:
            st.success("In the months you chose, normal rain covers the crop. No irrigation is needed.")
        else:
            k = st.columns(4)
            k[0].metric("Water per day", f"{pump['water_m3_day']:.0f} m³")
            k[1].metric("Solar panels", f"{pump['pv_kwp']:.1f} kWp")
            k[2].metric("Pump", f"{pump['pump_kw']:.1f} kW")
            k[3].metric("Water storage", f"{pump['tank_m3']:.0f} m³")
            st.caption(f"Sized for {pump['design_month']}, the hardest month you chose.")
            k = st.columns(3)
            total = pump["capex"]["Total"] + extra
            k[0].metric("Investment", f"USD {total:,.0f}")
            k[1].metric(f"Solar pump, {pump['years']} years", f"USD {pump['solar_total_usd']:,}")
            k[2].metric(f"Fuel pump, {pump['years']} years", f"USD {pump['diesel_total_usd']:,}")
            st.caption(("The investment includes your other costs. " if extra else
                        "**Not included yet:** drip pipes, borehole, transport and installation (add them under Prices). ")
                       + "The solar and fuel comparison covers only panels or engine, pump, storage, fuel and upkeep. "
                         "Prices are estimates until you get supplier quotes.")
            with st.expander("🚰 Does my water source give enough?"):
                flow = st.number_input("Water my source gives (m³ per hour, 0 = I don't know)", min_value=0.0, step=0.5,
                                       key="fm_flow", help="For a borehole, use the tested yield.")
                psh = next(r["sun_hours"] for r in pump["table"] if r["month"] == pump["design_month"])
                need = pump["water_m3_day"] / psh
                if not flow:
                    st.write(f"The source should give about **{need:.1f} m³ per hour** while the sun shines.")
                elif flow >= need:
                    st.success(f"Yes. You need about {need:.1f} m³ per hour and the source gives {flow:g}.")
                else:
                    st.error(f"Not enough. You need about {need:.1f} m³ per hour and the source gives {flow:g}. "
                             f"It can serve about {area * flow / need:.2f} ha.")
            with st.expander("💰 Can it pay for itself? (use your own farm figures)"):
                m1, m2, m3 = st.columns(3)
                kg = m1.number_input("Extra harvest per year (kg, whole field)", min_value=0.0, step=100.0, key="fm_kg")
                price = m2.number_input("Selling price (USD per kg)", min_value=0.0, step=0.05, key="fm_price")
                grow = m3.number_input("Extra costs per year: seed, fertiliser, labour (USD)", min_value=0.0, step=50.0,
                                       key="fm_grow")
                if kg and price:
                    net = kg * price - grow - 0.02 * total
                    pay = f"{total / net:.1f} years" if net > 0 else "does not pay back"
                    money = {"net": net, "payback": pay}
                    if net > 0:
                        st.success(f"Extra income about **USD {net:,.0f} a year**. The investment is earned back in about **{pay}**.")
                    else:
                        st.error(f"With these figures the farm loses about USD {-net:,.0f} a year, so it does not pay back.")
                    st.caption("Upkeep of 2% of the investment a year is taken off. Harvest and prices are your figures, not a forecast.")
                else:
                    st.write("Enter your expected harvest and selling price to see the result.")

            cal, days = _calendar(pump, inp, lat, lon)
    try:
        with steps[2]:
            haz = hazard_tab.render(lat, lon, clim["rain_mm"], area, _official(lat, lon))
    except Exception as e:
        print("hazard section:", repr(e))
        st.info("The weather and erosion section is not available right now.")
        haz = {}
    pdf = None
    try:
        import farm_pdf
        pdf = downloads.later(farm_pdf.build, site, lat, lon, years, rows, inp, pump, extra, money, cal,
                             st.session_state.get("fm_used") if st.session_state.get("fm_sig") else None, st.session_state.get("fm_land"), haz)
    except Exception as e:
        print("farm pdf:", repr(e))
        with steps[5]:
            st.caption("The PDF is not available right now; the Excel report below still works.")

    with steps[4]:
        _ask({"lat": lat, "clim": clim, "risk": rows, "inputs": inp, "pump": pump, "forecast": days,
              "area": _area_name(lat, lon), "season": lambda: _season_text(lat, lon),
              "hazards": "\n".join(x for x in (haz.get("text", ""), st.session_state.get("fm_water", "")) if x)})

    # ---------- 5. Climate ----------
    with steps[3]:
        st.header("6. Your climate, month by month")
        ch = risk.set_index("month")[["rain_mm", "crop_water_ET0_mm"]]
        ch.columns = ["Rain", "Water a green field uses"]
        ch.index = [f"{i + 1:02d} {m}" for i, m in enumerate(ch.index)]
        st.bar_chart(ch, stack=False, y_label="mm per month", color=["#2a6f97", "#d9822b"])
        st.caption(f"Average {years}. When orange is higher than blue, crops need irrigation. Data: NASA POWER, squares of "
                   "about 55 km; local rain can differ, so compare with a rain gauge near you.")
        for icon, title, word, col, tip in (
                ("💧", "Dry or water stress", "Dry|stress", "water_risk", "plan irrigation or drought-tolerant crops"),
                ("🌡️", "Heat risk", "High", "heat_risk", "avoid flowering in these months, use mulch and shade"),
                ("🌧️", "Heavy rain", "Heavy", "water_risk", "protect the soil, keep drains open, watch for fungal disease")):
            ms = risk[risk[col].str.contains(word)]["month"].tolist()
            if ms:
                st.write(f"{icon} **{title}:** {', '.join(ms)} – {tip}.")
        odds = pd.DataFrame(fc.history_odds(hist))
        pt = pd.DataFrame(pump["table"])
        with st.expander("📋 Detailed tables"):
            st.write("**Risk each month**")
            st.dataframe(risk, use_container_width=True, hide_index=True)
            st.write("**How often it happened in the past years**")
            st.dataframe(odds, use_container_width=True, hide_index=True)
            st.write("**Water and energy each month**")
            st.dataframe(pt, use_container_width=True, hide_index=True)

        if st.toggle("🤖 Show AI season outlook (next 6 months)", key="fm_show_ai"):
            _ai_outlook(lat, lon)
        if st.toggle("🗺️ Show risk map of the region", key="fm_show_map"):
            _risk_map(lat, lon, site)

    with steps[5]:
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as xw:
            items = {"Site": site, "Latitude": lat, "Longitude": lon, "Crop": crop, "Area (ha)": round(area, 2),
                     "Method": method, "Lift (m)": head, "Months": ", ".join(months), "Climate years": years}
            if pump["needed"]:
                items |= {"Design month": pump["design_month"], "Water (m3/day)": pump["water_m3_day"],
                          "PV (kWp)": pump["pv_kwp"], "Pump (kW)": pump["pump_kw"], "Storage (m3)": pump["tank_m3"],
                          **{f"Cost – {k_} (USD)": v for k_, v in pump["capex"].items()}, "Other costs (USD)": extra,
                          "Fuel litres per season": pump["diesel_litres_season"],
                          "Solar lifetime cost (USD)": pump["solar_total_usd"],
                          "Fuel pump lifetime cost (USD)": pump["diesel_total_usd"]}
            pd.DataFrame([(a, str(b) if isinstance(b, str) else b) for a, b in items.items()],
                         columns=["Item", "Value"]).to_excel(xw, sheet_name="Farm plan", index=False)
            risk.to_excel(xw, sheet_name="Climate risk", index=False)
            odds.to_excel(xw, sheet_name="Past years", index=False)
            pt.to_excel(xw, sheet_name="Water by month", index=False)
            downloads.polish(xw)
        name = f"farm_plan_{''.join(ch if ch.isalnum() else '_' for ch in site)}"
        downloads.buttons("farm", name, buf.getvalue(), pdf)
    with files:
        st.button("📐 Design the pipes, the pressure and the pump in detail", key="farm_design", on_click=menu.go, args=("design",))
        downloads.buttons("farm_top", name, buf.getvalue(), pdf)
        st.caption("Method: crop water = Kc × ET0 (average of Penman-Monteith and Hargreaves) minus effective rain (USDA-SCS); Kc is the mid-season value "
                   "from FAO tables. Panels are sized for the hardest month. First estimate only, not a final design.")