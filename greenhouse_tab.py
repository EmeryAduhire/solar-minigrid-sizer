"""Greenhouse planner page: for farmers, agri-companies, cooperatives and governments."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

import downloads
import farm_climate as fc
import greenhouse as gh
import greenhouse_pdf
import measure_map

DEFAULTS = {"gh_crop": "Tomato (hybrid, tall)", "gh_area": 1000.0, "gh_house": "Steel tunnel (galvanised)",
            "gh_cooling": gh.COOLING[0], "gh_head": 15.0, "gh_cold": False, "gh_rain": True,
            "gh_loss": 0.10, "gh_workers": 2.0, "gh_salary": 80.0, "gh_fert": 0.60, "gh_protect": 0.25,
            "gh_pv": 500.0, "gh_bat": 250.0, "gh_tank": 50.0, "gh_drip": 1.5, "gh_diesel": 1.4,
            "gh_n": 50, "gh_grant": 0.5, "gh_owner": ""}


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _history(lat: float, lon: float, start: int, end: int):
    return fc.site_history(lat, lon, start, end)


def _climate(lat: float, lon: float):
    saved = fc.saved_climate(lat, lon)
    if saved:
        return fc.climate_normals(saved["history"]), None
    end = dt.date.today().year - 1
    try:
        with st.spinner("Downloading 10 years of climate data from NASA..."):
            return fc.climate_normals(_history(round(lat, 3), round(lon, 3), end - 9, end)), None
    except Exception:
        near = fc.saved_climate(lat, lon, 0.5)
        if near:
            return fc.climate_normals(near["history"]), near["name"]
    return None, None


def _crop_changed() -> None:
    """New crop: put its typical yield, price and seed cost in the boxes."""
    c = gh.CROPS[st.session_state.gh_crop]
    st.session_state.gh_yield, st.session_state.gh_price, st.session_state.gh_seed = c.yield_kg_m2, c.price, c.seed_m2


def render(lat: float, lon: float, site: str) -> None:
    site = site.strip() or f"Greenhouse near {st.session_state.get('f_district', 'my farm')}"
    for k, v in DEFAULTS.items():
        st.session_state[k] = st.session_state.get(k, v)
    if "gh_yield" not in st.session_state:
        _crop_changed()

    st.title("🌱 Greenhouse planner")
    st.caption("For farmers, agri-companies, cooperatives, investors and governments: which hybrid crops grow best "
               "in a greenhouse here, how much water and electricity they need, what it costs, what it earns, "
               "and how it helps against climate change. Free first estimate.")

    clim, near = _climate(lat, lon)
    if clim is None:
        st.error("NASA's climate service is not answering right now. Choose a district from the list on the left, "
                 "or try again in a few minutes.")
        return
    if near:
        st.warning(f"NASA is not answering, so the climate is for **{near}**, the nearest saved place.")

    steps = st.tabs(["🌱 Best crops here", "🏠 Your greenhouse", "📊 Results", "👥 Many greenhouses", "⬇️ Report"])
    # ---------- 1. Best crops here ----------
    with steps[0]:
        st.header("1. Best greenhouse crops for this place")
        a, b = st.columns(2)
        a.selectbox("Greenhouse type", list(gh.HOUSES), key="gh_house",
                    help="Local wood is cheap but lasts about 5 years; steel lasts 12–15 years and stays cooler with roof vents.")
        b.radio("Cooling", gh.COOLING, key="gh_cooling", horizontal=True,
                help="Fans and misting cool about 3 °C more but use electricity (solar is sized for it).")
        table = gh.best_crops(clim, lat, st.session_state.gh_house, 1000.0, st.session_state.gh_cooling)
        df = pd.DataFrame(table).drop(columns="score")
        df["Litres per kg"] = pd.to_numeric(df["Litres per kg"], errors="coerce").astype("Int64")   # empty when no harvest
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.caption("For 1,000 m² with typical yields and farm-gate prices. 'Too hot / too cold': months when the inside "
                   "temperature is outside what the crop likes. Profit is only real if you can sell all of the harvest.")
        with st.expander("📈 Outside temperature and rain here (NASA, average year)"):
            cl = pd.DataFrame({"Hottest day (°C)": clim["day_max"], "Coldest night (°C)": clim["day_min"],
                               "Rain (mm)": clim["rain_mm"]}, index=[f"{i + 1:02d} {m.title()}" for i, m in enumerate(fc.MONTHS)])
            st.line_chart(cl[["Hottest day (°C)", "Coldest night (°C)"]])
            st.bar_chart(cl[["Rain (mm)"]])

    # ---------- 2. Your greenhouse ----------
    with steps[1]:
        st.header("2. Your greenhouse")
        st.text_input("Owner, company or cooperative (for the report)", key="gh_owner",
                      placeholder="e.g. your farm, company or cooperative")
        measure_map.field_size(lat, lon, "gh_ms", lambda m2: st.session_state.update(gh_area=float(max(50, round(m2)))))
        a, b, c = st.columns(3)
        a.selectbox("Crop (hybrid seed)", list(gh.CROPS), key="gh_crop", on_change=_crop_changed)
        crop = gh.CROPS[st.session_state.gh_crop]
        st.info(f"**{crop.name}:** {crop.note}  One crop takes about **{crop.months:g} months**.")
        b.number_input("Greenhouse floor area (m²)", key="gh_area", min_value=50.0, step=100.0,
                       help="A common size is 8 m × 30 m = 240 m² per tunnel; 1,000 m² is about 4 tunnels.")
        c.number_input("Water lifted to the tank (m)", key="gh_head", min_value=0.0, step=1.0)
        a, b, c = st.columns(3)
        if crop.name != gh.NURSERY:
            a.number_input("Harvest per crop (kg per m²)", key="gh_yield", min_value=0.0, step=0.5)
            b.number_input("Selling price (USD per kg)", key="gh_price", min_value=0.0, step=0.05)
        c.number_input("Seed or seedlings (USD per m² per crop)", key="gh_seed", min_value=0.0, step=0.05)
        a, b, c = st.columns(3)
        a.checkbox("Collect rain from the roof", key="gh_rain")
        b.checkbox("Add a solar cold room for the harvest", key="gh_cold",
                   help="10 m³ cold room: less waste, sell later at a better price.")
        c.number_input("Harvest lost or not sold (share)", key="gh_loss", min_value=0.0, max_value=0.9, step=0.05)
        with st.expander("⚙️ Workers and prices (change to your local figures)"):
            a, b, c = st.columns(3)
            a.number_input("Workers per 1,000 m²", key="gh_workers", min_value=0.0, step=0.5)
            a.number_input("Salary per worker per month (USD)", key="gh_salary", min_value=0.0, step=10.0)
            b.number_input("Fertiliser per m² per crop (USD)", key="gh_fert", min_value=0.0, step=0.05)
            b.number_input("Crop protection per m² per crop (USD)", key="gh_protect", min_value=0.0, step=0.05)
            b.number_input("Drip and fertigation kit (USD per m²)", key="gh_drip", min_value=0.0, step=0.1)
            c.number_input("Solar panels (USD per kWp)", key="gh_pv", min_value=0.0, step=50.0)
            c.number_input("Battery (USD per kWh)", key="gh_bat", min_value=0.0, step=10.0)
            c.number_input("Water tank (USD per m³)", key="gh_tank", min_value=0.0, step=5.0)
            c.number_input("Diesel price (USD per litre)", key="gh_diesel", min_value=0.0, step=0.1)

    s = st.session_state
    inp = gh.GHInputs(crop=s.gh_crop, area_m2=s.gh_area, house=s.gh_house, head_m=s.gh_head,
                      yield_kg_m2=s.gh_yield, price_usd_kg=s.gh_price, seed_usd_m2=s.gh_seed,
                      loss_share=s.gh_loss, fert_usd_m2=s.gh_fert, protect_usd_m2=s.gh_protect,
                      workers_per_1000m2=s.gh_workers, salary_month=s.gh_salary, cooling=s.gh_cooling,
                      cold_store=s.gh_cold, rain_harvest=s.gh_rain, diesel_price=s.gh_diesel,
                      cost_pv_kwp=s.gh_pv, cost_battery_kwh=s.gh_bat, cost_tank_m3=s.gh_tank, drip_usd_m2=s.gh_drip)
    p = gh.plan(inp, clim, lat)
    w, e, m, bn, fit = p["water"], p["power"], p["money"], p["benefits"], p["fit"]

    # ---------- 3. Results ----------
    with steps[2]:
        st.header("3. Results")
        msg = f"Climate fit for {crop.name}: **{fit['word']}**."
        if fit["hot_months"]:
            msg += f" Too hot inside in {', '.join(fit['hot_months'])}: shade net, open vents, or fans and misting."
        if fit["cold_months"]:
            msg += f" Cold nights in {', '.join(fit['cold_months'])}: close the greenhouse in the evening; growth is slower."
        (st.success if fit["score"] >= 65 else st.warning)(msg)
        files = st.container()

        t1, t2, t3, t4, t5 = st.tabs(["💧 Water", "⚡ Electricity and solar", "💵 Costs and profit",
                                      "🌍 Climate and food", "📋 Good practice"])
        with t1:
            k = st.columns(4)
            k[0].metric("Water per year", f"{w['year_m3']:,} m³")
            k[1].metric(f"Per day in {w['peak_month']}", f"{w['peak_day_m3']} m³", f"{w['peak_day_m3'] * 1000:,.0f} litres",
                        delta_color="off")
            k[2].metric("Rain from the roof covers", f"{w['rain_share']:.0%}" if s.gh_rain else "not used")
            k[3].metric("Tank size", f"{w['tank_m3']} m³")
            wm = pd.DataFrame(w["months"])
            wm.index = [f"{i + 1:02d} {mo}" for i, mo in enumerate(wm["month"])]
            wm = wm.rename(columns={"need_m3": "Water the crop needs", "roof_rain_m3": "Rain from the roof"})
            st.bar_chart(wm[["Water the crop needs", "Rain from the roof"]], stack=False, y_label="m³ per month")
            st.caption("Drip watering inside the greenhouse. Plants under plastic use about 30% less water than outside.")
        with t2:
            k = st.columns(4)
            k[0].metric("Electricity per day", f"{e['kwh_day']} kWh")
            k[1].metric("Solar panels", f"{e['pv_kwp']} kWp")
            k[2].metric("Battery", f"{e['battery_kwh']} kWh")
            k[3].metric("Solar cost", f"USD {e['solar_capex']:,}")
            st.dataframe(pd.DataFrame(e["loads"], columns=["Use", "kWh per day"]), use_container_width=True, hide_index=True)
            st.caption(f"Sized on the month with least sun ({e['worst_psh']} h/day). Instead of a diesel pump, this saves "
                       f"about {e['diesel_l_year']:,} litres (USD {e['diesel_usd_year']:,}) per year. "
                       "For bigger loads use ⚡ Electricity for a village → farm business.")
        with t3:
            k = st.columns(4)
            k[0].metric("Money to build", f"USD {m['build_total']:,}")
            k[1].metric("Income per year", f"USD {m['income_year']:,}",
                        f"{m['kg_year']:,} kg" if m["kg_year"] else f"{m['seedlings_year']:,} seedlings", delta_color="off")
            k[2].metric("Profit per year", f"USD {m['profit_year']:,}")
            k[3].metric("Money back in", f"{m['payback_years']} years" if m["payback_years"] else "not paid back")
            l, r = st.columns(2)
            l.markdown("**To build (once)**")
            l.dataframe(pd.DataFrame(list(m["build"].items()), columns=["Item", "USD"]), use_container_width=True, hide_index=True)
            r.markdown(f"**Every year** ({m['cycles']:g} crops a year, {m['workers']} workers)")
            r.dataframe(pd.DataFrame(list(m["yearly"].items()), columns=["Item", "USD"]), use_container_width=True, hide_index=True)
            if m["cost_per_kg"]:
                st.caption(f"Cost to grow 1 kg: about USD {m['cost_per_kg']} (without the building). "
                           f"Profit after saving to rebuild the greenhouse: USD {m['profit_after_rebuild']:,} per year.")
        with t4:
            k = st.columns(4)
            k[0].metric("Water per kg", f"{bn['water_l_per_kg']} L" if bn["water_l_per_kg"] else "-",
                        f"open field: {bn['open_l_per_kg']} L" if bn["open_l_per_kg"] else None, delta_color="off")
            k[1].metric("Open-field land for the same food", f"{bn['open_field_ha_same_food']} ha")
            k[2].metric("CO₂ avoided (solar, not diesel)", f"{bn['co2_t_year']} t/year")
            k[3].metric("Jobs", f"{bn['jobs']}")
            st.markdown(
                f"- Feeds about **{bn['people_fed_veg']:,} people** with vegetables for a year.\n"
                "- Grows food in dry seasons and heavy rains: plastic protects from hail, floods and drought.\n"
                "- Less land is cleared and less water is taken from rivers; drip and roof rain save water.\n"
                "- Solar power instead of a diesel pump: no fuel cost and no smoke.")
        with t5:
            for tip in gh.TIPS:
                st.markdown(f"- {tip}")

    # ---------- 4. Programme ----------
    with steps[3]:
        st.header("4. Programme: many greenhouses")
        st.caption("For a company, cooperative, NGO or government: how much a programme of greenhouses costs and gives.")
        a, b = st.columns(2)
        a.number_input("Number of greenhouses like this one", key="gh_n", min_value=1, step=10)
        b.number_input("Grant share (government or donor)", key="gh_grant", min_value=0.0, max_value=1.0, step=0.05)
        pr = gh.programme(p, int(s.gh_n), s.gh_grant)
        k = st.columns(4)
        k[0].metric("Total budget", f"USD {pr['budget']:,}")
        k[1].metric("Grant", f"USD {pr['grant']:,}")
        k[2].metric("Farmers or company pay", f"USD {pr['farmers_pay']:,}")
        k[3].metric("Jobs", f"{pr['jobs']:,}")
        k = st.columns(4)
        k[0].metric("Food per year", f"{pr['food_t']:,} t" if pr["food_t"] else f"{pr['seedlings']:,} seedlings")
        k[1].metric("People fed (vegetables)", f"{pr['people_fed']:,}")
        k[2].metric("Solar installed", f"{pr['solar_kwp']} kWp")
        k[3].metric("CO₂ avoided", f"{pr['co2_t']} t/year")

    # ---------- 5. Report ----------
    with steps[4]:
        st.header("5. Download report")
        pdf = downloads.later(greenhouse_pdf.build, site, lat, lon, s.gh_owner.strip(), inp, p, pr, table)
        name = f"greenhouse_plan_{site.replace(' ', '_').replace(',', '')}"
        about = {"Site": site, "Crop": crop.name, "Greenhouse type": s.gh_house, "Greenhouse floor area (m²)": s.gh_area, "Water per year (m³)": w["year_m3"],
                 "Tank size (m³)": w["tank_m3"], "Electricity per day (kWh)": e["kwh_day"], "Solar panels (kWp)": e["pv_kwp"], "Battery (kWh)": e["battery_kwh"],
                 "Money to build (USD)": m["build_total"], "Income per year (USD)": m["income_year"], "Profit per year (USD)": m["profit_year"],
                 "Money back in (years)": m["payback_years"] or "not paid back"}
        money = ["Item", "USD"]
        xls = downloads.excel({
            "Summary": downloads.pairs(about), "To build": downloads.with_total(pd.DataFrame(list(m["build"].items()), columns=money), "Item", ["USD"]),
            "Every year": downloads.with_total(pd.DataFrame(list(m["yearly"].items()), columns=money), "Item", ["USD"]),
            "Water": pd.DataFrame(w["months"])[["month", "need_m3", "roof_rain_m3"]].rename(columns={
                "month": "Month", "need_m3": "Water the crop needs (m³)", "roof_rain_m3": "Rain from the roof (m³)"}),
            "Electricity": pd.DataFrame(e["loads"], columns=["Use", "kWh per day"]), "Best crops": df,
            "Programme": downloads.pairs({"Number of greenhouses": int(s.gh_n), "Total budget (USD)": pr["budget"], "Grant (USD)": pr["grant"],
                                          "Farmers or company pay (USD)": pr["farmers_pay"], "Jobs": pr["jobs"], "Solar installed (kWp)": pr["solar_kwp"]})})
        downloads.buttons("gh", name, xls, pdf)
    with files:
        downloads.buttons("gh_top", name, xls, pdf)
