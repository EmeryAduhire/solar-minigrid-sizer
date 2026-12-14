"""Solar Mini-Grid Sizer - Streamlit app.

Run:  streamlit run app.py
Accounts + projects: local files in ./data, or Supabase when secrets contain [supabase].
"""
from __future__ import annotations

import io

import pandas as pd
import streamlit as st

import auth
import farm_tab
import projects as prj
from simulation import diesel_comparison, monthly_balance, simulate_day
from sizing import DEFAULT_CUSTOMER_TYPES, DesignInputs, size_system
from solar_data import MONTHS, design_psh, monthly_psh
from store import get_store

st.set_page_config(page_title="Solar Mini-Grid Sizer", page_icon="☀️", layout="wide")


def _secret(key: str, default=None):
    try:
        return st.secrets[key]
    except Exception:
        return default


STORE = get_store(st.secrets if _secret("supabase") else {})
OWNER = auth.normalise(_secret("owner_email", auth.DEFAULT_OWNER))
OWNER_CODE = _secret("owner_setup_code")
CONTACT_EMAIL = OWNER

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
CUST_DEFAULTS = {"Household (basic)": 80, "Household (medium)": 20, "Shop / kiosk": 5,
                 "School": 1, "Health centre": 1, "Grain mill": 0}
FIELD_DEFAULTS = {
    "f_district": "Huye", "f_lat": -2.60, "f_lon": 29.74, "f_site": "Sample village, Huye",
    "f_psh": 4.5, "f_autonomy": 1.5, "f_dod": 0.8, "f_pr": 0.75, "f_cf": 0.6, "f_growth": 1.2,
    "f_panel": 550, "f_cpv": 450, "f_cbat": 250, "f_cinv": 200, "f_diesel": 1.4,
    **{f"f_cnt_{ct}": n for ct, n in CUST_DEFAULTS.items()},
}
LOAD_COLS = ["appliance", "power_W", "hours_per_day", "qty"]


def init_state() -> None:
    for k_, v in FIELD_DEFAULTS.items():
        st.session_state.setdefault(k_, v)
    st.session_state.setdefault("loads_src", {ct: [list(r) for r in rows]
                                               for ct, rows in DEFAULT_CUSTOMER_TYPES.items()})
    st.session_state.setdefault("ed_ver", 0)
    st.session_state.setdefault("user", None)
    st.session_state.setdefault("current_project", None)
    st.session_state.setdefault("psh", None)


def apply_project(p: dict) -> None:
    data = p.get("data", {})
    for k_ in FIELD_DEFAULTS:
        if k_ in data:
            st.session_state[k_] = data[k_]
    if "loads" in data:
        st.session_state.loads_src = data["loads"]
    if "monthly_psh" in data:
        st.session_state.psh = data["monthly_psh"]
    st.session_state.ed_ver += 1
    st.session_state.current_project = {k_: p.get(k_) for k_ in ("id", "name", "owner", "shared_with")}


def _district_changed() -> None:
    preset = RWANDA_DISTRICTS.get(st.session_state.f_district)
    if preset:
        st.session_state.f_lat, st.session_state.f_lon = preset
        st.session_state.f_site = f"Sample village, {st.session_state.f_district}"
    st.session_state.psh = None


init_state()
# A project chosen with "Open" is applied here, before any input widget is drawn
if st.session_state.get("pending_project"):
    apply_project(st.session_state.pop("pending_project"))

# ---------------- Sidebar: account ----------------
with st.sidebar:
    st.header("👤 Account")
    user = st.session_state.user
    role = auth.role_of(STORE, user)
    if user and role:
        st.success(f"{user} · {role}")
        if st.button("Sign out", use_container_width=True):
            st.session_state.user = None
            st.session_state.current_project = None
            st.rerun()
    else:
        if user and not role:
            st.warning("Your account is waiting for the owner's approval.")
            if st.button("Sign out"):
                st.session_state.user = None
                st.rerun()
        else:
            with st.form("signin"):
                email = st.text_input("Email")
                password = st.text_input("Password", type="password")
                code = ""
                if st.session_state.get("need_code"):
                    code = st.text_input("Owner setup code", type="password")
                submitted = st.form_submit_button("Sign in / create account",
                                                  use_container_width=True)
            st.caption("First time? Enter your email and choose a password. "
                       "The owner approves new accounts.")
            if submitted:
                try:
                    status, msg = auth.sign_in_or_up(STORE, email, password, OWNER, OWNER_CODE, code)
                except Exception:
                    status, msg = "error", ("Accounts are not available right now. You can still "
                                            "use the tool and download the Excel report without signing in.")
                if status == "need_code":
                    st.session_state.need_code = True
                    st.info(msg)
                    st.rerun()
                elif status == "error":
                    st.error(msg)
                else:
                    st.session_state.need_code = False
                    st.session_state.user = auth.normalise(email)
                    st.rerun()
    st.caption(f"Data storage: {STORE.kind}")

USER = st.session_state.user
ROLE = auth.role_of(STORE, USER)
FULL = ROLE is not None
EDIT = True  # everyone can change inputs and download the report; sign-in only for saving projects

st.title("☀️ Solar Mini-Grid Sizer")
st.caption("Size an off-grid solar system or a village mini-grid in minutes: load, solar panels, "
           "battery, inverter, cost, daily battery simulation and diesel comparison. "
           "NEW: 🌾 Farm & climate – heat and rainfall risk map for farmers and solar irrigation pump "
           "sizing. Data: NASA POWER (free, worldwide).")
if not FULL:
    st.info(f"👋 **Free to use** – change the inputs for your own site and download the Excel report. "
            f"Sign in (left) only if you want to save projects. Questions: **{CONTACT_EMAIL}**")
elif st.session_state.current_project:
    cp = st.session_state.current_project
    st.success(f"📁 Project: **{cp['name']}** (owner: {cp['owner']})")

# ---------------- Owner: users admin ----------------
if ROLE == "owner":
    with st.expander("👥 Users (owner only) – approve who can use the tool"):
        users = STORE.list_users()
        if not users:
            st.write("No users yet.")
        for em, u in users.items():
            c1, c2, c3, c4 = st.columns([4, 2, 2, 2])
            c1.write(f"**{em}** · {u.get('role')} · "
                     f"{'✅ approved' if u.get('approved') else '⏳ waiting'}")
            if em == USER:
                continue
            if not u.get("approved"):
                if c2.button("Approve", key=f"ap_{em}"):
                    STORE.save_user(em, {**u, "approved": True})
                    st.rerun()
            else:
                if c2.button("Block", key=f"bl_{em}"):
                    STORE.save_user(em, {**u, "approved": False})
                    st.rerun()
            if c3.button("Make owner" if u.get("role") != "owner" else "Make user", key=f"ro_{em}"):
                STORE.save_user(em, {**u, "role": "user" if u.get("role") == "owner" else "owner"})
                st.rerun()
            if c4.button("Delete", key=f"de_{em}"):
                STORE.delete_user(em)
                st.rerun()

# ---------------- Sidebar: site ----------------
with st.sidebar:
    st.header("📍 Site")
    st.selectbox("Rwanda district (or custom)", list(RWANDA_DISTRICTS), key="f_district",
                 on_change=_district_changed, disabled=not EDIT,
                 help="Pick a district to fill its approximate coordinates, "
                      "or choose 'Custom location' and type any latitude/longitude.")
    lat = st.number_input("Latitude", key="f_lat", format="%.4f", disabled=not EDIT,
                          help="Negative = south of the equator. Rwanda is about -1 to -3.")
    lon = st.number_input("Longitude", key="f_lon", format="%.4f", disabled=not EDIT)
    site = st.text_input("Site name", key="f_site", disabled=not EDIT)

    if st.button("☀️ Get solar data (NASA)", use_container_width=True):
        try:
            with st.spinner("Downloading NASA POWER data..."):
                st.session_state.psh = monthly_psh(lat, lon)
            st.session_state.f_psh = round(design_psh(st.session_state.psh)[1], 2)
        except Exception as e:
            st.error(f"Could not get solar data ({e}). Enter peak sun hours manually.")
    if st.session_state.psh:
        worst_month, worst = design_psh(st.session_state.psh)
        st.success(f"Worst month: {worst_month.title()} – {worst:.2f} h/day of full sun")
    psh = st.number_input("Design peak sun hours (h/day)", key="f_psh", min_value=1.0,
                          max_value=8.0, step=0.1, disabled=not EDIT,
                          help="Equivalent hours of full sunshine per day. Off-grid systems are "
                               "designed on the worst month so they work all year.")

# ---------------- Customers ----------------
st.header("1. Who will use the electricity?")
cols = st.columns(3)
helps = {
    "Household (basic)": "Lights, phone charging, radio (~0.18 kWh/day).",
    "Household (medium)": "Adds a TV and an efficient fridge (~1 kWh/day).",
    "Shop / kiosk": "Lights, fridge, phone-charging business (~1.2 kWh/day).",
    "School": "Classroom lights, laptops, projector (~4.3 kWh/day).",
    "Health centre": "24 h vaccine fridge, lights, equipment (~5.3 kWh/day).",
    "Grain mill": "3 kW motor, 4 h/day (~12 kWh/day) – productive use.",
}
counts = {ct: int(cols[i % 3].number_input(ct, key=f"f_cnt_{ct}", min_value=0, help=helps[ct],
                                           disabled=not EDIT))
          for i, ct in enumerate(DEFAULT_CUSTOMER_TYPES)}

loads = {}
with st.expander("✏️ Edit appliances (power, hours per day, quantity per customer)"):
    for ctype in DEFAULT_CUSTOMER_TYPES:
        st.markdown(f"**{ctype}**")
        src = st.session_state.loads_src.get(ctype, DEFAULT_CUSTOMER_TYPES[ctype])
        df = pd.DataFrame(src, columns=LOAD_COLS)
        edited = st.data_editor(df, key=f"ed_{ctype}_{st.session_state.ed_ver}",
                                num_rows="dynamic", use_container_width=True, disabled=not EDIT)
        loads[ctype] = [(r.appliance, float(r.power_W), float(r.hours_per_day), int(r.qty))
                        for r in edited.itertuples()
                        if pd.notna(r.appliance) and pd.notna(r.power_W)
                        and pd.notna(r.hours_per_day) and pd.notna(r.qty)]

# ---------------- Assumptions ----------------
with st.expander("⚙️ Technical and cost assumptions (defaults are typical – change if you know better)"):
    a, b, c = st.columns(3)
    autonomy = a.number_input("Days of autonomy", key="f_autonomy", min_value=0.5, step=0.5,
                              disabled=not EDIT,
                              help="How many days the battery can supply the village with no sun.")
    dod = a.number_input("Battery depth of discharge", key="f_dod", min_value=0.3, max_value=0.95,
                         disabled=not EDIT, help="Lithium: 0.8–0.9. Lead-acid: 0.5.")
    pr = a.number_input("PV performance ratio", key="f_pr", min_value=0.5, max_value=0.9,
                        disabled=not EDIT,
                        help="Losses from heat, dust, wiring and controllers. 0.75 is typical.")
    cf = b.number_input("Coincidence factor", key="f_cf", min_value=0.1, max_value=1.0,
                        disabled=not EDIT,
                        help="Share of all appliances running at the same time at peak.")
    growth = b.number_input("Demand growth factor", key="f_growth", min_value=1.0, max_value=2.0,
                            disabled=not EDIT, help="1.2 = design for 20% more demand in the future.")
    panel_w = b.number_input("Panel size (W)", key="f_panel", step=10, disabled=not EDIT)
    c_pv = c.number_input("PV cost (USD/kWp)", key="f_cpv", disabled=not EDIT)
    c_bat = c.number_input("Battery cost (USD/kWh)", key="f_cbat", disabled=not EDIT)
    c_inv = c.number_input("Inverter cost (USD/kW)", key="f_cinv", disabled=not EDIT)
    diesel_price = c.number_input("Diesel price (USD/litre)", key="f_diesel", step=0.1,
                                  disabled=not EDIT)

inp = DesignInputs(
    customers=counts, loads=loads, peak_sun_hours=psh, performance_ratio=pr,
    autonomy_days=autonomy, depth_of_discharge=dod, coincidence_factor=cf,
    growth_factor=growth, panel_watt=panel_w, cost_pv_per_kwp=c_pv,
    cost_battery_per_kwh=c_bat, cost_inverter_per_kw=c_inv,
)
res = size_system(inp)

# ---------------- Sidebar: projects (signed-in users) ----------------
def _current_data() -> dict:
    data = {k_: st.session_state.get(k_) for k_ in FIELD_DEFAULTS}
    data["loads"] = {ct: [list(r) for r in rows] for ct, rows in loads.items()}
    if st.session_state.psh:
        data["monthly_psh"] = st.session_state.psh
    return data


if FULL:
    with st.sidebar:
        st.header("📁 Projects")
        mine = prj.visible(STORE.list_projects(), USER, ROLE)
        if mine:
            names = {prj.label(p, USER): p for p in mine}
            choice = st.selectbox("Open a project", list(names))
            if st.button("Open", use_container_width=True):
                st.session_state.pending_project = names[choice]
                st.rerun()
        else:
            st.caption("No projects yet – save your first one below.")

        cp = st.session_state.current_project
        new_name = st.text_input("Project name", value=cp["name"] if cp else site)
        c1, c2 = st.columns(2)
        if c1.button("Save as new", use_container_width=True):
            p = STORE.save_project({"name": new_name.strip() or site, "owner": USER,
                                    "shared_with": [], "data": _current_data()})
            st.session_state.current_project = {k_: p.get(k_) for k_ in ("id", "name", "owner", "shared_with")}
            st.success("Saved.")
            st.rerun()
        if cp and prj.can_edit(cp, USER, ROLE):
            if c2.button("Save", use_container_width=True):
                p = STORE.save_project({**cp, "name": new_name.strip() or cp["name"],
                                        "data": _current_data()})
                st.session_state.current_project = {k_: p.get(k_) for k_ in ("id", "name", "owner", "shared_with")}
                st.success("Saved.")
            with st.expander("Share / delete this project"):
                shared = ", ".join(cp.get("shared_with") or [])
                emails = st.text_input("Share with (emails, comma separated)", value=shared)
                if st.button("Update sharing"):
                    lst = sorted({auth.normalise(e) for e in emails.split(",") if auth.valid_email(auth.normalise(e))})
                    p = STORE.save_project({**cp, "shared_with": lst, "data": _current_data()})
                    st.session_state.current_project = {k_: p.get(k_) for k_ in ("id", "name", "owner", "shared_with")}
                    st.success("Sharing updated.")
                if st.button("🗑️ Delete project"):
                    STORE.delete_project(cp["id"])
                    st.session_state.current_project = None
                    st.rerun()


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

tab1, tab2, tab3, tab4, tab6, tab5 = st.tabs(["🔋 Daily simulation", "📅 Month by month",
                                              "⛽ Solar vs diesel", "📊 Loads & costs",
                                              "🌾 Farm & climate (NEW)", "ℹ️ How it works"])

with tab6:
    farm_tab.render(lat, lon, site, psh)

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
st.download_button("⬇️ Download Excel report", disabled=not EDIT, data=buf.getvalue(),
                   file_name=f"solar_sizing_{site.replace(' ', '_').replace(',', '')}.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
st.caption("Solar Mini-Grid Sizer · built by Emery ADUHIRE · indicative pre-feasibility tool.")
