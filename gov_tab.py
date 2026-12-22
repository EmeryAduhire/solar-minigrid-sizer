"""Government and projects page: all Malawi districts on one map, and a programme budget."""
from __future__ import annotations

import io
import json
import pathlib
from dataclasses import replace

import pandas as pd
import pydeck as pdk
import streamlit as st

import downloads
import farm_climate as fc
import places

HERE = pathlib.Path(__file__).parent
LOW, HIGH = (226, 238, 246), (16, 78, 122)          # one colour, light to dark
METRICS = {"Water needed per hectare (m³ a season)": "water_ha", "Rain in a year (mm)": "rain",
           "Dry months in a year": "dry", "Solar panels per hectare (kWp)": "pv_ha",
           "Rain in the driest year of the last 10 (mm)": "worst_year"}


@st.cache_data(show_spinner=False)
def shapes() -> dict:
    return json.loads((HERE / "malawi_districts.json").read_text(encoding="utf8"))


@st.cache_data(show_spinner=False)
def district_rows(crop: str, method: str, head: float, months: tuple, prices: tuple) -> list[dict]:
    """One row for each district, for 1 hectare. Uses only climate saved in the app."""
    base = fc.PumpInputs(1.0, crop, method, [], head, cost_pv_kwp=prices[0], cost_pump_kw=prices[1],
                         cost_tank_m3=prices[2], diesel_price=prices[3])
    rows = []
    for name, (lat, lon) in places.MALAWI.items():
        short = name.replace(" (Malawi)", "")
        if short == "Mzuzu":                        # a city inside Mzimba district
            continue
        c = fc.saved_climate(lat, lon)
        clim = fc.climate_normals(c["history"])
        ms = list(months) or fc.driest_months(clim)
        p = fc.size_pump(lat, clim, replace(base, months=ms))
        yearly: dict[int, float] = {}
        for r in c["history"]:
            yearly[r["year"]] = yearly.get(r["year"], 0) + r["rain_mm"]
        season = sum(t["water_m3_per_day"] * fc.DAYS[i] for i, t in enumerate(p["table"]) if t["irrigate"])
        rows.append({"district": short, "lat": lat, "lon": lon, "rain": round(sum(clim["rain_mm"])),
                     "worst_year": round(min(yearly.values())), "dry": sum(v < fc.DRY_MM for v in clim["rain_mm"]),
                     "months": ", ".join(ms), "water_ha": round(season),
                     "day_ha": p.get("water_m3_day", 0.0) if p["needed"] else 0.0,
                     "pv_ha": p["pv_kwp"] if p["needed"] else 0.0, "pump_ha": p["pump_kw"] if p["needed"] else 0.0,
                     "cost_ha": p["capex"]["Total"] if p["needed"] else 0,
                     "litres_ha": p["diesel_litres_season"] if p["needed"] else 0})
    return rows


def colour(v: float, lo: float, hi: float) -> list[int]:
    t = .5 if hi <= lo else (v - lo) / (hi - lo)
    return [round(a + (b - a) * t) for a, b in zip(LOW, HIGH)]


def _map(rows: list[dict], label: str, key: str) -> None:
    by = {r["district"]: r for r in rows}
    lo, hi = min(r[key] for r in rows), max(r[key] for r in rows)
    feats = []
    for f in shapes()["features"]:
        r = by[f["properties"]["name"]]
        feats.append({**f, "properties": {"label": f"{r['district']}: {r[key]:,}", "fill": colour(r[key], lo, hi)}})
    lk = by["Likoma"]
    st.pydeck_chart(pdk.Deck(
        map_style=None, tooltip={"text": "{label}"},
        initial_view_state=pdk.ViewState(latitude=-13.3, longitude=34.3, zoom=5.6),
        layers=[pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": [
                    {**f, "label": f["properties"]["label"]} for f in feats]}, pickable=True, opacity=.85,
                    get_fill_color="properties.fill", get_line_color=[255, 255, 255], line_width_min_pixels=1),
                pdk.Layer("ScatterplotLayer", [{"p": [lk["lon"], lk["lat"]], "label": f"Likoma: {lk[key]:,}",
                                                "fill": colour(lk[key], lo, hi)}], get_position="p",
                          get_fill_color="fill", get_radius=6000, pickable=True, stroked=True,
                          get_line_color=[90, 90, 90], line_width_min_pixels=1)]),
        use_container_width=True, height=560)
    st.markdown(f"<div style='display:flex;align-items:center;gap:8px;font-size:.85rem'>{lo:,}"
                f"<span style='flex:1;height:10px;border-radius:5px;background:linear-gradient(90deg,rgb{LOW},rgb{HIGH})'>"
                f"</span>{hi:,}</div>", unsafe_allow_html=True)
    st.caption(f"{label}. Touch a district to see its value. Boundaries © OpenStreetMap contributors.")


def render() -> None:
    st.title("🏛️ Irrigation planner for districts and projects")
    st.caption("Compare all 28 districts of Malawi and estimate the water, equipment and budget of a solar irrigation programme.")
    steps = st.tabs(["🗺️ Compare districts", "📋 Plan a programme"])
    with steps[0]:
        st.header("1. What will farmers grow?")
        c1, c2 = st.columns(2)
        crop = c1.selectbox("Crop", sorted(fc.CROPS), key="gv_crop")
        method = c2.selectbox("Irrigation method", list(fc.METHODS), key="gv_method")
        head = c1.number_input("Typical water lift (m)", min_value=1.0, max_value=300.0, step=1.0, key="gv_head")
        months = c2.multiselect("Months to irrigate", [m.title() for m in fc.MONTHS], key="gv_months",
                                placeholder="Empty = the 4 driest months of each district")
        with st.expander("💲 Prices (example values – replace with tender or supplier prices)"):
            e = st.columns(3)
            pv = e[0].number_input("Solar panels (USD/kWp)", min_value=0.0, step=50.0, key="gv_pv")
            pump = e[1].number_input("Pump + controller (USD/kW)", min_value=0.0, step=50.0, key="gv_pump")
            tank = e[2].number_input("Water storage (USD/m³)", min_value=0.0, step=5.0, key="gv_tank")
            fuel = e[0].number_input("Diesel price (USD/litre)", min_value=0.0, step=0.1, key="gv_fuel")
            other = e[1].number_input("Other costs per hectare (USD)", min_value=0.0, step=100.0, key="gv_other",
                                      help="Drip pipes, borehole, transport, installation, training. 0 = not included yet.")
        rows = district_rows(crop, method, head, tuple(months), (pv, pump, tank, fuel))

        st.header("2. Compare the districts")
        label = st.selectbox("Show on the map", list(METRICS), key="gv_metric")
        a, b = st.columns([3, 2])
        with a:
            _map(rows, label, METRICS[label])
        cols = {"district": "District", METRICS[label]: label}
        b.dataframe(pd.DataFrame(rows).sort_values(METRICS[label], ascending=METRICS[label] in ("rain", "worst_year"))
                    [list(cols)].rename(columns=cols), hide_index=True, use_container_width=True, height=560)
        every = pd.DataFrame(rows).rename(columns={
            "district": "District", "rain": "Rain a year (mm)", "worst_year": "Driest year (mm)", "dry": "Dry months",
            "months": "Months irrigated", "water_ha": "Water (m³/ha/season)", "day_ha": "Peak water (m³/ha/day)",
            "pv_ha": "Panels (kWp/ha)", "pump_ha": "Pump (kW/ha)", "cost_ha": "Equipment (USD/ha)",
            "litres_ha": "Diesel (litres/ha/season)"})
        downloads.buttons("gov_all", "irrigation_districts", downloads.excel({"All districts, 1 hectare": every}))

    with steps[1]:
        st.header("3. Plan a programme")
        names = [r["district"] for r in rows]
        pick = st.multiselect("Districts in the programme", names, key="gv_pick")
        p1, p2 = st.columns(2)
        farmers = p1.number_input("Farmers in each district", min_value=1, max_value=1_000_000, step=50, key="gv_farmers")
        plot = p2.number_input("Irrigated field for each farmer (hectares)", min_value=0.05, max_value=1000.0, step=0.05, key="gv_plot")
        if not pick:
            st.info("Choose one or more districts to see the budget.")
            return
        prog = []
        for r in rows:
            if r["district"] in pick:
                ha = farmers * plot
                prog.append({"District": r["district"], "Farmers": farmers, "Hectares": round(ha, 1), "Months": r["months"],
                             "Water per day (m³)": round(r["day_ha"] * ha), "Water a season (m³)": round(r["water_ha"] * ha),
                             "Solar panels (kWp)": round(r["pv_ha"] * ha, 1), "Budget (USD)": round((r["cost_ha"] + other) * ha),
                             "Diesel avoided a season (litres)": round(r["litres_ha"] * ha)})
        df = pd.DataFrame(prog)
        tot = {k: df[k].sum() for k in df.columns if k not in ("District", "Months")}
        k = st.columns(3)
        k[0].metric("Farmers", f"{tot['Farmers']:,}")
        k[1].metric("Irrigated land", f"{tot['Hectares']:,.0f} ha")
        k[2].metric("Budget", f"USD {tot['Budget (USD)']:,}")
        k = st.columns(3)
        k[0].metric("Water a season", f"{tot['Water a season (m³)']:,} m³")
        k[1].metric("Solar panels", f"{tot['Solar panels (kWp)']:,.0f} kWp")
        k[2].metric("CO₂ avoided a season", f"{tot['Diesel avoided a season (litres)'] * 2.68 / 1000:,.0f} t",
                    help="Compared with small diesel or petrol pumps doing the same work.")
        st.caption(f"Budget for each farmer: **USD {tot['Budget (USD)'] / tot['Farmers']:,.0f}**. "
                   + ("It includes your other costs." if other else
                      "**Not included yet:** drip pipes, boreholes, transport, installation and training."))
        st.dataframe(df, hide_index=True, use_container_width=True)

        info = {"crop": crop, "method": method, "head": head, "plot": plot, "other": other, "metric": label,
                "key": METRICS[label], "prices": (pv, pump, tank, fuel)}
        d1, d2 = st.columns(2)
        try:
            import farm_pdf
            d1.download_button("⬇️ Programme report (PDF)", type="primary", mime="application/pdf",
                               data=farm_pdf.build_programme(info, rows, prog, tot, shapes()), file_name="irrigation_programme.pdf")
        except Exception as ex:
            print("programme pdf:", repr(ex))
            d1.caption("The PDF is not available right now; use the Excel file.")
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as xw:
            df.to_excel(xw, sheet_name="Programme", index=False)
            every.to_excel(xw, sheet_name="All districts, 1 hectare", index=False)
            downloads.polish(xw)
        d2.download_button("📊 Download Excel", data=buf.getvalue(), file_name="irrigation_programme.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.warning("Planning estimate, not official government data. Climate is taken at each district town (NASA POWER 2016–2025, "
               "squares of about 55 km). Neighbouring districts can share one square, so dry valleys such as the Lower Shire may look "
               "wetter than they are: compare with weather-station records before deciding. The app does not know how much river or groundwater is available, the soil, or who "
               "owns the land; these need a field study and the responsible water and land offices.")
