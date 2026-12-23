"""Crop inputs and BOQ page: seed, fertiliser, sprays, water and labour from planting to harvest."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

import crop_inputs as ci
import crops_pdf
import downloads
import greenhouse_tab
import measure_map
import prices_tab

UNITS = {"m²": 1.0, "hectares": 10000.0, "ares (100 m²)": 100.0, "acres": 4046.86}
WATER = ("Drip", "Sprinkler", "Furrow / flood", "Rain only (no irrigation)")


DEFAULTS = {"ci_crop": "Irish potatoes", "ci_area": 1000.0, "ci_unit": "m²", "ci_date": dt.date.today(), "ci_water": "Drip", "ci_acid": False,
            "ci_cur": "USD", "ci_fx": 1.0, "ci_wrate": 0.0, "ci_owner": ""}


def step(unit: str) -> float:
    return 100.0 if unit == "m²" else 1.0 if unit.startswith("ares") else .25


def render(lat: float, lon: float, site: str) -> None:
    site = site.strip() or f"Farm near {st.session_state.get('f_district', 'my farm')}"
    for k, v in {**DEFAULTS, "ci_date": dt.date.today() + dt.timedelta(days=30)}.items():
        st.session_state[k] = st.session_state.get(k, v)

    st.title("📋 Crop inputs and BOQ")
    st.caption("Choose a crop, the field size and the planting date. The app lists everything needed until harvest – "
               "seed, manure, fertiliser, sprays, water, materials and labour – with quantities, dates, and a priced "
               "Bill of Quantities (BOQ). Change any price to your local price.")

    def put(m2: float) -> None:
        st.session_state.ci_area = max(.01, round(m2 / UNITS[st.session_state.ci_unit], 4))
    measure_map.field_size(lat, lon, "ci_ms", put)
    a, b, c = st.columns(3)
    a.selectbox("Crop", list(ci.BOOK), key="ci_crop")
    b.number_input("Field size", key="ci_area", min_value=.01, step=step(st.session_state.ci_unit))
    c.selectbox("Unit", list(UNITS), key="ci_unit")
    a, b, c = st.columns(3)
    a.date_input("Planting date", key="ci_date")
    b.selectbox("Watering", WATER, key="ci_water")
    c.checkbox("Acid soil (add lime)", key="ci_acid", help="Many highland soils are acid (pH below 5.5). A soil test tells you.")
    s = st.session_state
    book = ci.BOOK[s.ci_crop]
    area_m2 = s.ci_area * UNITS[s.ci_unit]
    st.info(f"**{book.name}:** spacing {book.spacing}. From planting to harvest about **{book.season_days} days**.")

    with st.expander("💱 Currency, harvest and price (change to your local figures)"):
        a, b, c = st.columns(3)
        a.text_input("Currency name", key="ci_cur", max_chars=6)
        b.number_input(f"1 USD = how many {s.ci_cur}", key="ci_fx", min_value=0.0001, step=1.0,
                       help="Type today's exchange rate. Keep 1 to work in USD.")
        c.number_input(f"Water cost per m³ ({s.ci_cur})", key="ci_wrate", min_value=0.0,
                       help="Leave 0 for your own well or river; put the pumping or water bill cost if you pay.")
        a, b = st.columns(2)
        ykey, pkey = f"ci_y_{s.ci_crop}", f"ci_p_{s.ci_crop}"
        st.session_state.setdefault(ykey, book.yield_t_ha)
        st.session_state.setdefault(pkey, round(book.price_kg * s.ci_fx, 2))
        a.number_input("Expected harvest (tonnes per hectare)", key=ykey, min_value=0.0, step=0.5)
        b.number_input(f"Selling price ({s.ci_cur} per kg)", key=pkey, min_value=0.0, step=0.05)
        with b:
            prices_tab.hint(s.get("ui_country", "Rwanda"), s.ci_crop, lat, lon, dt.date.today())
    fx = s.ci_fx

    clim, near = greenhouse_tab._climate(lat, lon)
    if near:
        st.warning(f"Climate from **{near}**, the nearest saved place (NASA is not answering).")
    method = s.ci_water if s.ci_water in ci.METHODS else "Drip"

    # editable prices: stored in USD, shown in the chosen currency
    rkey = f"ci_rates_{s.ci_crop}"
    rates = st.session_state.get(rkey, {})
    r = ci.boq(s.ci_crop, area_m2, s.ci_date, clim, lat, method, s.ci_acid, rates, s.ci_wrate / fx,
               st.session_state[ykey], st.session_state[pkey] / fx)
    if s.ci_water.startswith("Rain only"):
        r["water"] = None

    # ---------- Summary ----------
    st.header("Summary")
    k = st.columns(4)
    k[0].metric("Total cost (BOQ)", f"{s.ci_cur} {r['total'] * fx:,.0f}")
    k[1].metric("Expected harvest", f"{r['harvest_kg']:,} kg", f"from {r['harvest']:%d %b %Y}", delta_color="off")
    k[2].metric("Income if all sold", f"{s.ci_cur} {r['income'] * fx:,.0f}")
    k[3].metric("Profit", f"{s.ci_cur} {r['profit'] * fx:,.0f}")
    k = st.columns(4)
    k[0].metric("Cost to grow 1 kg", f"{s.ci_cur} {r['cost_per_kg'] * fx:,.2f}" if r["cost_per_kg"] else "-")
    k[1].metric("Labour", f"{r['labour_days']:g} person-days")
    if r["water"]:
        k[2].metric("Irrigation water", f"{r['water']['total_m3']:,} m³",
                    f"up to {r['water']['peak_day_m3']} m³/day in {r['water']['peak_month']}", delta_color="off")
    else:
        k[2].metric("Irrigation water", "rain only")
    nu = r["nutrients_kg"]
    k[3].metric("Nutrients given", f"N {nu['N']} · P {nu['P₂O₅']} · K {nu['K₂O']} kg")
    files = st.container(border=True)                        # filled at the end, when the tables are ready

    t1, t2, t3, t4, t5 = st.tabs(["🧾 BOQ", "🗓️ What to do and when", "💧 Water", "✏️ Change prices", "⚠️ Safe use"])
    with t1:
        boq = pd.DataFrame(r["rows"])
        boq.insert(0, "No", range(1, len(boq) + 1))
        boq[f"Rate ({s.ci_cur})"] = (boq.pop("Rate (USD)") * fx).round(2)
        boq[f"Amount ({s.ci_cur})"] = (boq.pop("Amount (USD)") * fx).round(0)
        boq = boq[["No", "Category", "Item", "Quantity", "Unit", f"Rate ({s.ci_cur})", f"Amount ({s.ci_cur})",
                   "To buy", "When", "Note"]]
        st.dataframe(boq, use_container_width=True, hide_index=True)
        st.markdown(f"**TOTAL: {s.ci_cur} {r['total'] * fx:,.0f}** for {area_m2:,.0f} m² of {book.name}.")
        cat = pd.Series({k_: v * fx for k_, v in r["by_cat"].items()}, name=f"Cost ({s.ci_cur})")
        st.bar_chart(cat)
    with t2:
        sch = pd.DataFrame([{"Date": x["date"].strftime("%a %d %b %Y"), "Day": x["day"], "What": x["category"],
                             "Task / product": x["task"], "How much": x["amount"]} for x in r["schedule"]])
        st.dataframe(sch, use_container_width=True, hide_index=True)
        st.caption("Day 0 = planting. Sprays are planned for normal weather: spray only when the crop needs it, "
                   "and more often in long rainy spells (blight).")
    wm = pd.DataFrame()
    with t3:
        if r["water"]:
            wm = pd.DataFrame(r["water"]["months"]).rename(columns={
                "month": "Month", "days": "Days of crop", "crop_water_mm": "Crop uses (mm)", "useful_rain_mm": "Useful rain (mm)", "irrigation_m3": "Irrigation (m³)"})
            st.dataframe(wm, use_container_width=True, hide_index=True)
            st.caption(f"Climate: NASA POWER average year. {r['water']['method']} watering. "
                       "Water more in dry weeks and less after rain. For a solar pump, see 🌾 Water for a farm.")
        else:
            st.info("Rain only: no irrigation is planned. Choose a watering method to see the water needed.")
    with t4:
        st.write(f"Change any price ({s.ci_cur} per unit). The BOQ updates at once.")
        items = list(book.items) + ([ci.LIME] if s.ci_acid else [])
        ed = pd.DataFrame([{"key": ci.item_key(it), "Item": it.name, "Unit": it.unit,
                            f"Price ({s.ci_cur})": round(rates.get(ci.item_key(it), it.rate) * fx, 4)} for it in items])
        new = st.data_editor(ed, key=f"ed_{rkey}_{s.ci_cur}_{fx}", hide_index=True, use_container_width=True,
                             disabled=["key", "Item", "Unit"], column_config={"key": None})
        typical = {ci.item_key(it): it.rate for it in items}
        changed = {row["key"]: float(row[f"Price ({s.ci_cur})"]) / fx for _, row in new.iterrows()
                   if pd.notna(row[f"Price ({s.ci_cur})"])}
        if any(abs(v - rates.get(k_, typical[k_])) > 1e-6 for k_, v in changed.items()):
            st.session_state[rkey] = {**rates, **changed}
            st.rerun()
        if st.button("Reset prices to typical values"):
            st.session_state[rkey] = {}
            st.rerun()
    with t5:
        for tip in ci.SAFETY:
            st.markdown(f"- {tip}")
        st.caption("Products are named by type and active ingredient only. Use products registered in your country "
                   "and ask the local agronomist or extension officer.")

    # ---------- Download ----------
    with files:
        a, b, c = st.columns([2, 1, 1], vertical_alignment="bottom")
        a.text_input("Prepared for (farmer, cooperative or company)", key="ci_owner")
        amount = f"Amount ({s.ci_cur})"
        total = downloads.with_total(boq, "Item", [amount])
        total.loc[len(total) - 1, amount] = round(r["total"] * fx)                      # the exact total, not the sum of rounded lines
        about = {"Prepared for (farmer, cooperative or company)": s.ci_owner.strip(), "Site": site, "Crop": book.name, "Field size (m²)": round(area_m2, 1),
                 "Planting date": f"{s.ci_date:%d %b %Y}", "Harvest from": f"{r['harvest']:%d %b %Y}", f"Total cost ({s.ci_cur})": round(r["total"] * fx),
                 "Expected harvest (kg)": r["harvest_kg"], f"Income if all sold ({s.ci_cur})": round(r["income"] * fx), f"Profit ({s.ci_cur})": round(r["profit"] * fx),
                 f"Cost to grow 1 kg ({s.ci_cur})": round(r["cost_per_kg"] * fx, 2) if r["cost_per_kg"] else "-", "Labour (person-days)": r["labour_days"],
                 "Irrigation water (m³)": r["water"]["total_m3"] if r["water"] else "rain only"}
        downloads.buttons("boq", f"BOQ_{book.name.split(' (')[0].replace(' ', '_')}_{area_m2:.0f}m2",
                          downloads.excel({"BOQ": total, "Summary": downloads.pairs(about), "Schedule": sch, "Water": wm}),
                          downloads.later(crops_pdf.build, site, lat, lon, s.ci_owner.strip(), r, s.ci_cur, fx), columns=(b, c))
