"""Solar Mini-Grid Sizer - Streamlit app.

Run:  streamlit run app.py
"""
from __future__ import annotations

import io

import pandas as pd
import streamlit as st

from simulation import diesel_comparison, monthly_balance, simulate_day
from sizing import DEFAULT_CUSTOMER_TYPES, DesignInputs, size_system
from solar_data import MONTHS, design_psh, monthly_psh

st.set_page_config(page_title="Solar Mini-Grid Sizer", page_icon="☀️", layout="wide")
st.title("☀️ Solar Mini-Grid Sizer")
st.caption("Size an off-grid solar system or a village mini-grid in minutes: load, solar panels, "
           "battery, inverter, cost, daily battery simulation and diesel comparison. "
           "Solar data: NASA POWER (free, worldwide).")

# Approximate district centres in Rwanda (for quick selection)
RWANDA_DISTRICTS = {
    "Custom location": None,
    "Bugesera": (-2.21, 30.20), "Burera": (-1.47, 29.83), "Gasabo (Kigali)": (-1.92, 30.10),
    "Gatsibo": (-1.58, 30.43), "Gicumbi": (-1.58, 30.07), "Gisagara": (-2.62, 29.83),
    "Huye": (-2.60, 29.74), "Karongi": (-2.06, 29.36), "Kayonza": (-1.90, 30.50),
    "Kirehe": (-2.26, 30.71), "Muhanga": (-2.08, 29.75), "Musanze": (-1.50, 29.63),
    "Ngoma": (-2.16, 30.48), "Nyagatare": (-1.30, 30.33), "Nyamagabe": (-2.47, 29.47),
    "Nyanza": (-2.35, 29.75), "Nyaruguru": (-2.70, 29.57), "Rubavu": (-1.68, 29.26),
    "Rusizi": (-2.48, 28.91), "Rutsiro": (-1.93, 29.33),
}

# ---------------- Sidebar: site ----------------
with st.sidebar:
    st.header("📍 Site")
    district = st.selectbox("Rwanda district (or custom)", list(RWANDA_DISTRICTS), index=7,
                            help="Pick a district to fill its approximate coordinates, "
                                 "or choose 'Custom location' and type any latitude/longitude.")
    preset = RWANDA_DISTRICTS[district]
    lat = st.number_input("Latitude", value=preset[0] if preset else -1.94, format="%.4f",
                          help="Negative = south of the equator. Rwanda is about -1 to -3.")
    lon = st.number_input("Longitude", value=preset[1] if preset else 30.06, format="%.4f")
    site = st.text_input("Site name", value=f"Sample village, {district}" if preset else "My site")

    key = (round(lat, 3), round(lon, 3))
    if st.session_state.get("psh_key") != key:
        st.session_state.psh, st.session_state.psh_key = None, key
    if st.button("☀️ Get solar data (NASA)", use_container_width=True):
        try:
            with st.spinner("Downloading NASA POWER data..."):
                st.session_state.psh = monthly_psh(lat, lon)
        except Exception as e:
            st.error(f"Could not get solar data ({e}). Enter peak sun hours manually.")

    default_psh = 4.5
    if st.session_state.psh:
        worst_month, worst = design_psh(st.session_state.psh)
        default_psh = round(worst, 2)
        st.success(f"Worst month: {worst_month.title()} – {worst:.2f} h/day of full sun")
    psh = st.number_input("Design peak sun hours (h/day)", value=default_psh, min_value=1.0,
                          max_value=8.0, step=0.1,
                          help="Equivalent hours of full sunshine per day. Off-grid systems are "
                               "designed on the worst month so they work all year.")

# ---------------- Customers ----------------
st.header("1. Who will use the electricity?")
cols = st.columns(3)
defaults = {"Household (basic)": 80, "Household (medium)": 20, "Shop / kiosk": 5,
            "School": 1, "Health centre": 1, "Grain mill": 0}
helps = {
    "Household (basic)": "Lights, phone charging, radio (~0.18 kWh/day).",
    "Household (medium)": "Adds a TV and an efficient fridge (~1 kWh/day).",
    "Shop / kiosk": "Lights, fridge, phone-charging business (~1.2 kWh/day).",
    "School": "Classroom lights, laptops, projector (~4.3 kWh/day).",
    "Health centre": "24 h vaccine fridge, lights, equipment (~5.3 kWh/day).",
    "Grain mill": "3 kW motor, 4 h/day (~12 kWh/day) – productive use.",
}
counts = {ct: cols[i % 3].number_input(ct, min_value=0, value=defaults.get(ct, 0), help=helps[ct])
          for i, ct in enumerate(DEFAULT_CUSTOMER_TYPES)}

loads = {}
with st.expander("✏️ Edit appliances (power, hours per day, quantity per customer)"):
    for ctype, items in DEFAULT_CUSTOMER_TYPES.items():
        st.markdown(f"**{ctype}**")
        df = pd.DataFrame(items, columns=["appliance", "power_W", "hours_per_day", "qty"])
        edited = st.data_editor(df, key=f"ed_{ctype}", num_rows="dynamic", use_container_width=True)
        loads[ctype] = [(r.appliance, float(r.power_W), float(r.hours_per_day), int(r.qty))
                        for r in edited.itertuples()
                        if pd.notna(r.appliance) and pd.notna(r.power_W)]

# ---------------- Assumptions ----------------
with st.expander("⚙️ Technical and cost assumptions (defaults are typical – change if you know better)"):
    a, b, c = st.columns(3)
    autonomy = a.number_input("Days of autonomy", value=1.5, min_value=0.5, step=0.5,
                              help="How many days the battery can supply the village with no sun.")
    dod = a.number_input("Battery depth of discharge", value=0.8, min_value=0.3, max_value=0.95,
                         help="Lithium: 0.8–0.9. Lead-acid: 0.5.")
    pr = a.number_input("PV performance ratio", value=0.75, min_value=0.5, max_value=0.9,
                        help="Losses from heat, dust, wiring and controllers. 0.75 is typical.")
    cf = b.number_input("Coincidence factor", value=0.6, min_value=0.1, max_value=1.0,
                        help="Share of all appliances running at the same time at peak.")
    growth = b.number_input("Demand growth factor", value=1.2, min_value=1.0, max_value=2.0,
                            help="1.2 = design for 20% more demand in the future.")
    panel_w = b.number_input("Panel size (W)", value=550, step=10)
    c_pv = c.number_input("PV cost (USD/kWp)", value=450)
    c_bat = c.number_input("Battery cost (USD/kWh)", value=250)
    c_inv = c.number_input("Inverter cost (USD/kW)", value=200)
    diesel_price = c.number_input("Diesel price (USD/litre)", value=1.4, step=0.1)

inp = DesignInputs(
    customers=counts, loads=loads, peak_sun_hours=psh, performance_ratio=pr,
    autonomy_days=autonomy, depth_of_discharge=dod, coincidence_factor=cf,
    growth_factor=growth, panel_watt=panel_w, cost_pv_per_kwp=c_pv,
    cost_battery_per_kwh=c_bat, cost_inverter_per_kw=c_inv,
)
res = size_system(inp)

if res.daily_energy_kwh == 0:
    st.warning("Add at least one customer to see the design.")
    st.stop()

# ---------------- Results ----------------
st.header("2. Recommended system")
k = st.columns(4)
k[0].metric("Daily energy demand", f"{res.daily_energy_kwh} kWh")
k[1].metric("Solar panels", f"{res.pv_kwp} kWp", f"{res.n_panels} × {panel_w} W")
k[2].metric("Battery", f"{res.battery_kwh} kWh", f"{res.battery_ah:,.0f} Ah @ 48 V")
k[3].metric("Inverter", f"{res.inverter_kw} kW", f"peak load {res.peak_load_kw} kW")
k2 = st.columns(4)
k2[0].metric("Total investment", f"USD {res.capex_usd['Total']:,}")
k2[1].metric("Cost of energy (LCOE)", f"USD {res.lcoe_usd_per_kwh}/kWh")
connected = sum(counts.values())
k2[2].metric("Customers connected", f"{connected}")
k2[3].metric("Investment per customer", f"USD {res.capex_usd['Total'] / max(connected, 1):,.0f}")

tab1, tab2, tab3, tab4, tab5 = st.tabs(["🔋 Daily simulation", "📅 Month by month",
                                        "⛽ Solar vs diesel", "📊 Loads & costs", "ℹ️ How it works"])

with tab1:
    st.write("Hour-by-hour energy on a typical day: solar production, village demand and battery charge.")
    sim_psh = st.slider("Sun on this day (peak sun hours)", 1.0, 7.0, float(psh), 0.1,
                        help="Move left to test a cloudy day.")
    sim = simulate_day(inp, res, psh=sim_psh)
    hrs = pd.DataFrame(sim["hours"]).set_index("hour")
    st.line_chart(hrs[["pv_kWh", "load_kWh"]], y_label="kWh per hour", x_label="Hour of day")
    st.area_chart(hrs[["battery_soc_pct"]], y_label="Battery charge (%)", x_label="Hour of day")
    s = st.columns(4)
    s[0].metric("Solar produced", f"{sim['pv_day_kwh']} kWh")
    s[1].metric("Lowest battery level", f"{sim['min_soc_pct']} %")
    s[2].metric("Energy not supplied", f"{sim['unmet_kwh']} kWh")
    s[3].metric("Surplus (battery full)", f"{sim['spilled_kwh']} kWh")
    if sim["unmet_kwh"] > 0:
        st.error("Some demand is not met on this day – add panels/battery or reduce load.")
    elif sim["min_soc_pct"] > 90 and sim["spilled_kwh"] > sim["pv_day_kwh"] * 0.4:
        st.info("Lots of surplus: the system may be oversized, or you can add productive uses "
                "(mill, welding, irrigation) in the daytime.")
    else:
        st.success("The system covers the demand on this day.")

with tab2:
    if st.session_state.psh:
        mb = pd.DataFrame(monthly_balance(inp, res, st.session_state.psh))
        mb.index = [f"{i + 1:02d} {m}" for i, m in enumerate(mb["month"])]
        st.bar_chart(mb[["pv_usable_kWh", "demand_kWh"]], stack=False, y_label="kWh per month")
        short = mb[mb["surplus_kWh"] < 0]
        if len(short):
            st.warning(f"Months with a shortfall: {', '.join(short['month'])}.")
        else:
            st.success("Solar covers the demand in every month of the year.")
        st.dataframe(mb, use_container_width=True, hide_index=True)
    else:
        st.info("Click **☀️ Get solar data (NASA)** in the sidebar to see the monthly balance.")

with tab3:
    dc = diesel_comparison(res, inp, diesel_price_usd_l=diesel_price)
    d = st.columns(3)
    d[0].metric(f"Diesel only – {dc['years']} years", f"USD {dc['diesel_total_usd']:,}")
    d[1].metric(f"Solar mini-grid – {dc['years']} years", f"USD {dc['solar_total_usd']:,}")
    d[2].metric("Savings with solar", f"USD {dc['savings_usd']:,}")
    st.write(f"A diesel generator of about **{dc['generator_kw']} kW** would burn "
             f"**{dc['diesel_litres_per_year']:,} litres per year**. Solar avoids about "
             f"**{dc['co2_avoided_tonnes']} tonnes of CO₂** over {dc['years']} years.")
    st.bar_chart(pd.Series({"Diesel": dc["diesel_total_usd"], "Solar": dc["solar_total_usd"]},
                           name="Lifetime cost (USD)"))
    st.caption("Undiscounted totals: equipment, fuel, maintenance and replacements.")

with tab4:
    lt = pd.DataFrame(res.load_table)
    l, r = st.columns(2)
    l.subheader("Energy by customer type (kWh/day)")
    l.bar_chart(lt.groupby("customer_type")["energy_Wh_day"].sum().div(1000))
    r.subheader("Investment breakdown (USD)")
    r.bar_chart(pd.Series({k_: v for k_, v in res.capex_usd.items() if k_ != "Total"}))
    st.dataframe(lt, use_container_width=True, hide_index=True)

with tab5:
    st.markdown("""
**Method (pre-feasibility sizing)**
1. **Demand** = Σ appliance power × hours × quantity × customers. A growth factor is added.
2. **Solar panels (kWp)** = design energy ÷ (battery × inverter efficiency) ÷ (peak sun hours × performance ratio).
   Peak sun hours come from NASA POWER, worst month.
3. **Battery (kWh)** = design energy × days of autonomy ÷ (depth of discharge × inverter efficiency).
4. **Inverter (kW)** = connected load × coincidence factor × growth × 1.25 margin.
5. **Cost of energy (LCOE)** = annualised investment (with battery replacement, 8% discount rate, 20 years) + O&M, divided by energy served.
6. **Daily simulation**: PV follows a sine curve from 6:00 to 18:00; each customer type has a typical hourly load shape.

*Results are indicative. A detailed design should use measured loads, local supplier quotes,
cable sizing and protection studies.*
""")

# ---------------- Report ----------------
st.header("3. Download report")
sim_report = simulate_day(inp, res)
summary = pd.DataFrame({
    "Item": ["Site", "Latitude", "Longitude", "Design peak sun hours", "Customers",
             "Daily energy (kWh)", "Design energy incl. growth (kWh)", "Peak load (kW)",
             "Solar array (kWp)", "Number of panels", "Battery (kWh)", "Battery (Ah @ 48 V)",
             "Inverter (kW)", "Total investment (USD)", "LCOE (USD/kWh)",
             "Lowest battery level, design day (%)"],
    "Value": [site, lat, lon, psh, connected, res.daily_energy_kwh, res.design_energy_kwh,
              res.peak_load_kw, res.pv_kwp, res.n_panels, res.battery_kwh, res.battery_ah,
              res.inverter_kw, res.capex_usd["Total"], res.lcoe_usd_per_kwh,
              sim_report["min_soc_pct"]],
})
buf = io.BytesIO()
with pd.ExcelWriter(buf, engine="openpyxl") as xw:
    summary.to_excel(xw, sheet_name="Summary", index=False)
    pd.DataFrame(res.load_table).to_excel(xw, sheet_name="Loads", index=False)
    pd.DataFrame(list(res.capex_usd.items()), columns=["Item", "USD"]).to_excel(
        xw, sheet_name="Costs", index=False)
    pd.DataFrame(sim_report["hours"]).to_excel(xw, sheet_name="Daily simulation", index=False)
    dcr = diesel_comparison(res, inp, diesel_price_usd_l=diesel_price)
    pd.DataFrame(list(dcr.items()), columns=["Item", "Value"]).to_excel(
        xw, sheet_name="Solar vs diesel", index=False)
    if st.session_state.psh:
        pd.DataFrame(monthly_balance(inp, res, st.session_state.psh)).to_excel(
            xw, sheet_name="Monthly balance", index=False)
st.download_button("⬇️ Download Excel report", buf.getvalue(),
                   file_name=f"solar_sizing_{site.replace(' ', '_').replace(',', '')}.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
st.caption("Solar Mini-Grid Sizer · built by Emery ADUHIRE · indicative pre-feasibility tool.")
