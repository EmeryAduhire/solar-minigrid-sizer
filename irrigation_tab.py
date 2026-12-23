"""Page 📐 Irrigation design: from the crop water need to pipes, pump, drawing, quantities and report. The rules are in irrigation.py."""
from __future__ import annotations

import pandas as pd
import streamlit as st

import design as ds
import downloads
import farm_climate as fc
import farm_map
import greenhouse_tab
import i18n
import irrigation as ir

STEPS = ["🌱 Field and water", "🔧 Equipment", "📊 Design", "🧮 Every step", "🧾 Quantities and cost", "⬇️ Reports"]
WARNING = "Preliminary design for planning. It must be checked and signed by a licensed engineer before construction."
_N = ir.NORMAL[ir.DRIP]
DEFAULTS = {"id_method": ir.DRIP, "id_crop": "Vegetables (tomato, cabbage, onion)", "id_len": 100.0, "id_wid": 100.0, "id_sl": 0.0, "id_sw": 0.0, "id_soil": "Loam", "id_months": [], "id_rain": False,
            "id_margin": 10.0, "id_et0": 0.0, "id_root": .5, "id_p": 40.0, "id_wetted": 40.0, "id_eff": _N["eff"] * 100, "id_hours": _N["hours"], "id_every": 0, "id_sets": 0, "id_row": _N["row"],
            "id_out": _N["out"], "id_q": _N["q"], "id_h0": _N["h0"], "id_comp": False, "id_line": 13.8, "id_wetd": 26.0, "id_supply": 100.0, "id_lift": 10.0, "id_suction": 0.0, "id_alt": 1500.0,
            "id_station": _N["station"], "id_vmax": 1.5, "id_jmax": 1.5, "id_peff": 55.0, "id_meff": 85.0, "id_source": 0.0, "id_owner": "", **{f"id_c_{k}": v for k, v in ir.PRICES.items()}}
LEVEL = {ir.OK: ("Good", ds.GREEN, "check_circle"), ir.LOOK: ("Look at it", ds.AMBER, "visibility"), ir.BAD: ("Change it", ds.RED, "error")}


def _method_changed() -> None:
    """The usual equipment of the new method goes into the boxes."""
    s = st.session_state
    n = ir.NORMAL[s.id_method]
    s.id_row, s.id_out, s.id_q, s.id_h0, s.id_eff, s.id_station, s.id_hours, s.id_every, s.id_sets, s.id_comp = n["row"], n["out"], n["q"], n["h0"], n["eff"] * 100, n["station"], n["hours"], 0, 0, False


def _crop_changed() -> None:
    root, p = ir.ROOTS.get(st.session_state.id_crop, (.5, .5))
    st.session_state.id_root, st.session_state.id_p = root, p * 100


def _use_field() -> None:
    s = st.session_state
    s.id_len, s.id_wid = (round(x, 1) for x in ir.equal_rectangle([farm_map._xy(r) for r in s.fm_used]))


def _inputs(clim: dict, lat: float, need: dict) -> ir.Design:
    s = st.session_state
    own = s.id_et0 > 0
    return ir.Design(method=s.id_method, crop=s.id_crop, length=s.id_len, width=s.id_wid, slope_l=s.id_sl, slope_w=s.id_sw, et0=s.id_et0 if own else need["et0"], kc=fc.CROPS[s.id_crop],
                     rain=need["rain"] if s.id_rain else 0.0, margin=s.id_margin / 100, soil=s.id_soil, root=s.id_root, p=s.id_p / 100, wetted=s.id_wetted / 100, eff=s.id_eff / 100, hours=s.id_hours,
                     interval=int(s.id_every), sets=int(s.id_sets), row=s.id_row, out=s.id_out, q=s.id_q, h0=s.id_h0, x=.05 if s.id_comp else .5, line_id=s.id_line, wet_d=s.id_wetd, supply=s.id_supply,
                     lift=s.id_lift, suction=s.id_suction, altitude=s.id_alt, station=s.id_station, v_max=s.id_vmax, j_max=s.id_jmax, pump_eff=s.id_peff / 100, motor_eff=s.id_meff / 100,
                     psh=need["psh"], source=s.id_source)


def render(lat: float, lon: float, site: str) -> None:
    s = st.session_state
    for k, v in DEFAULTS.items():
        s[k] = s.get(k, v)
    site = site.strip() or f"Farm near {s.get('f_district', 'my farm')}"
    st.title("📐 Irrigation design")
    st.caption("From the thirst of the crop to a complete system: blocks, pipes, pressure, pump, solar panels, drawing, quantities and a report with every formula. For drip, sprinkler and furrow.")
    clim, near = greenhouse_tab._climate(lat, lon)
    if clim is None:
        st.error("NASA's climate service is not answering right now. Choose a district from the list, or try again in a few minutes.")
        return
    if near:
        st.warning(f"NASA is not answering, so the climate is for **{near}**, the nearest saved place.")
    steps = st.tabs(STEPS)
    with steps[0]:
        need = _field(clim, lat)
    with steps[1]:
        _equipment()
    if need is None:
        return
    d = _inputs(clim, lat, need)
    try:
        r = ir.design(d)
    except ir.NoDesign as e:
        for t in steps[2:]:
            with t:
                st.error(str(e))
        with steps[0]:
            st.error(str(e))
        return
    with steps[0]:
        _need_result(r, need)
    with steps[2]:
        _result(r)
    with steps[3]:
        _calculation(r, clim)
    with steps[4]:
        rows = _money(r)
    with steps[5]:
        _reports(r, rows, need, site, lat, lon, clim)


# ---------------- 1. field and water ----------------
def _field(clim: dict, lat: float) -> dict | None:
    s = st.session_state
    st.header("1. Field and water")
    a, b, c = st.columns(3)
    a.selectbox("Crop", sorted(fc.CROPS), key="id_crop", on_change=_crop_changed)
    b.selectbox("Irrigation method", ir.METHODS, key="id_method", on_change=_method_changed, help="Drip wastes least water; furrow needs flat land and most water.")
    c.selectbox("Soil", list(ir.SOILS), key="id_soil", help="Wet a little soil and roll it: sand falls apart, loam makes a short ribbon, clay makes a long shiny ribbon.")
    used = s.get("fm_used")
    if used:
        ha = sum(farm_map.area_ha(r) for r in used)
        st.button(f"📐 Use the field I drew on the map ({ha:.2f} ha)", on_click=_use_field, help="The app takes a rectangle with the same area and the same direction as your drawing.")
    a, b, c, e = st.columns(4)
    a.number_input("Length along the rows (m)", min_value=5.0, max_value=3000.0, step=10.0, key="id_len")
    b.number_input("Width across the rows (m)", min_value=5.0, max_value=3000.0, step=10.0, key="id_wid")
    c.number_input("Slope along the rows (%)", min_value=-60.0, max_value=60.0, step=.5, key="id_sl", help="Metres up on each 100 metres, seen from the corner where the water arrives. Write − when the land goes down.")
    e.number_input("Slope across the rows (%)", min_value=-60.0, max_value=60.0, step=.5, key="id_sw", help="Metres up on each 100 metres, seen from the corner where the water arrives. Write − when the land goes down.")
    st.caption("The design uses a rectangle. The water arrives at one corner; the rows start there. Measure the slope with a level, a clinometer or a surveyor: maps are too rough for one field.")
    months = st.multiselect("Months to irrigate", [m.title() for m in fc.MONTHS], default=s.id_months or fc.driest_months(clim), key="id_months_box", help="The system is made for the hardest of these months.")
    s.id_months = months
    if not months:
        st.info("Choose at least one month to irrigate.")
        return None
    a, b, c = st.columns(3, vertical_alignment="bottom")
    a.number_input("Extra water for safety (%)", min_value=0.0, max_value=50.0, step=5.0, key="id_margin", help="The climate data has an error of 10 to 20 %. A margin of 10 % is normal.")
    b.number_input("My own ET₀ from a weather station (mm/day, 0 = use NASA)", min_value=0.0, max_value=15.0, step=.1, key="id_et0", help="A station near the farm is always better than a satellite value.")
    c.checkbox("Count the normal rain", key="id_rain", help="Without rain the system is strong enough for a dry year. With rain it is smaller and cheaper, but short in a dry year.")
    with st.expander("🌱 Roots and soil water"):
        a, b, c = st.columns(3)
        a.number_input("Root depth (m)", min_value=.1, max_value=3.0, step=.1, key="id_root")
        b.number_input("Share of soil water the crop may use (%)", min_value=10.0, max_value=80.0, step=5.0, key="id_p")
        if s.id_method == ir.DRIP:
            c.number_input("Share of the soil that gets wet (%)", min_value=10.0, max_value=100.0, step=5.0, key="id_wetted", help="Drip wets only a part: 30 to 60 % for rows, more for close lines.")
        st.caption("Start values: FAO-56, table 22 (roots) and table 19 (soil). Tobacco is not in the FAO table: middle values are used.")
    need = ir.month_need(clim, lat, fc.CROPS[s.id_crop], [fc.MONTHS.index(m.upper()) for m in months], s.id_rain)
    if s.id_et0 > 0:
        need = {**need, "et0": s.id_et0}
    return need


def _need_result(r: dict, need: dict) -> None:
    d = r["d"]
    ds.kpis([("wb_sunny", "Reference evaporation ET₀", f"{d.et0:.1f} mm a day", f"Hardest month: {need['month']}", ds.AMBER), ("grass", "The crop uses", f"{r['etc']:.1f} mm a day", f"Crop factor {d.kc:g}", ds.GREEN),
             ("water_drop", "Water for the field", f"{r['day_m3']:.0f} m³ a day", f"{r['ha']:.2f} ha, with losses", ds.BLUE), ("event_repeat", "Watering", f"Every {r['every']} days" if r["every"] > 1 else "Every day", f"The soil keeps enough for {r['longest']:.1f} days", ds.VIOLET)])


# ---------------- 2. equipment ----------------
def _equipment() -> None:
    s = st.session_state
    st.header("2. Equipment")
    st.caption("The boxes start with usual values. Put the numbers of the catalogue of your supplier.")
    a, b, c = st.columns(3)
    if s.id_method == ir.DRIP:
        a.number_input("Distance between drip lines (m)", min_value=.2, max_value=10.0, step=.1, key="id_row")
        b.number_input("Distance between drippers (m)", min_value=.1, max_value=5.0, step=.05, key="id_out")
        c.number_input("Flow of one dripper (litres an hour)", min_value=.2, max_value=100.0, step=.1, key="id_q")
        a, b, c = st.columns(3, vertical_alignment="bottom")
        a.number_input("Pressure at the dripper (m, 10 m = 1 bar)", min_value=1.0, max_value=40.0, step=1.0, key="id_h0")
        b.number_input("Inside diameter of the drip line (mm)", min_value=5.0, max_value=35.0, step=.1, key="id_line", help="A line of 16 mm outside is often 13.8 mm inside; 20 mm outside is often 17.6 mm.")
        c.checkbox("Pressure-compensating drippers", key="id_comp", help="They give the same flow at different pressures. Good on slopes and for long lines; they cost more.")
    elif s.id_method == ir.SPRINKLER:
        a.number_input("Distance between sprinkler lines (m)", min_value=2.0, max_value=60.0, step=1.0, key="id_row")
        b.number_input("Distance between sprinklers on the line (m)", min_value=2.0, max_value=60.0, step=1.0, key="id_out")
        c.number_input("Wetted diameter (m)", min_value=3.0, max_value=100.0, step=1.0, key="id_wetd")
        a, b, c = st.columns(3, vertical_alignment="bottom")
        a.number_input("Flow of one sprinkler (litres an hour)", min_value=20.0, max_value=30000.0, step=20.0, key="id_q")
        b.number_input("Pressure at the sprinkler (m, 10 m = 1 bar)", min_value=5.0, max_value=80.0, step=1.0, key="id_h0")
        mm = c.number_input("I know only the nozzle (mm)", min_value=0.0, max_value=20.0, step=.5, key="id_nozzle", help="The app shows the flow of a round nozzle at this pressure: 0.95 × area × √(2 g h).")
        if mm:
            st.info(f"A nozzle of {mm:g} mm gives about {ir.nozzle_flow(mm, s.id_h0):,.0f} litres an hour at {s.id_h0:g} m.")
    else:
        a.number_input("Distance between furrows (m)", min_value=.2, max_value=3.0, step=.05, key="id_row", help="FAO: 0.30 to 0.60 m on sand, 0.75 to 1.50 m on clay.")
        b.number_input("Water in one furrow (litres a second)", min_value=.05, max_value=3.0, step=.1, key="id_q")
        c.number_input("Pressure at the gate (m)", min_value=.2, max_value=5.0, step=.1, key="id_h0")
    a, b, c = st.columns(3)
    a.number_input("Hours a day the pump may work", min_value=.5, max_value=24.0, step=.5, key="id_hours", help="A solar pump without a tank works 5 to 7 hours a day.")
    b.number_input("Days between waterings (0 = the app chooses)", min_value=0, max_value=30, step=1, key="id_every")
    c.number_input("Parts watered one after the other (0 = the app chooses)", min_value=0, max_value=200, step=1, key="id_sets", help="More parts = a smaller pump and thinner pipes, but more valves and more work.")
    st.subheader("Water source, pump and main pipe")
    a, b, c = st.columns(3)
    a.number_input("Pipe from the water to the field (m)", min_value=0.0, max_value=20000.0, step=10.0, key="id_supply")
    b.number_input("Height from the water to the field corner (m)", min_value=-200.0, max_value=300.0, step=1.0, key="id_lift", help="From the lowest water level of the dry season to the ground at the field corner.")
    c.number_input("Water the source gives (m³ an hour, 0 = I don't know)", min_value=0.0, max_value=10000.0, step=1.0, key="id_source")
    with st.expander("⚙️ More details of pump and pipes"):
        a, b, c = st.columns(3)
        a.number_input("Height of the pump above the water (m, 0 = in the water)", min_value=0.0, max_value=15.0, step=.5, key="id_suction")
        b.number_input("Height above the sea (m)", min_value=-100.0, max_value=4500.0, step=50.0, key="id_alt", help="High places have less air pressure, so a pump can suck less.")
        c.number_input("Pressure lost in filter, meter and valves (m)", min_value=0.0, max_value=30.0, step=.5, key="id_station")
        a.number_input("Fastest water in pipes (m/s)", min_value=.3, max_value=3.0, step=.1, key="id_vmax")
        b.number_input("Largest loss in the main pipe (m on 100 m)", min_value=.1, max_value=10.0, step=.1, key="id_jmax")
        c.number_input("Watering efficiency (%)", min_value=30.0, max_value=98.0, step=5.0, key="id_eff")
        a.number_input("Pump efficiency (%)", min_value=15.0, max_value=90.0, step=5.0, key="id_peff")
        b.number_input("Motor and controller efficiency (%)", min_value=30.0, max_value=98.0, step=5.0, key="id_meff")


# ---------------- 3. design ----------------
def _result(r: dict) -> None:
    import irrigation_draw as dr
    d = r["d"]
    st.header("3. Your system")
    q = r["q_set"] * 3600
    ds.kpis([("speed", "Pump flow", f"{q:.1f} m³ an hour", f"{r['day_m3']:.0f} m³ a day", ds.BLUE), ("height", "Total head", f"{r['head']:.0f} m", f"Pipe class PN{r['pn']:g}", ds.VIOLET),
             ("bolt", "Pump motor", f"{r['motor']:g} kW", f"Works {r['run']:.1f} hours a day", ds.AMBER), ("solar_power", "Solar panels", f"{r['pv']:.1f} kWp", f"{r['kwh']:.1f} kWh a day", ds.GREEN)])
    bad = [c for c in r["checks"] if c["level"]]
    with st.container(border=True, key="db_card_idcheck"):
        ds.head("flag", "What to look at first" if bad else "No problem found")
        ds.show(*(ds.row(c["title"], c["what"], LEVEL[c["level"]][0], LEVEL[c["level"]][1], LEVEL[c["level"]][2]) for c in r["checks"]))
    for c in bad:
        st.markdown(f"**{i18n.tr(c['title'])}**  \n{i18n.tr('Why it matters')}: {i18n.tr(c['why'])}  \n➡️ {i18n.tr(c['next'])}")
    st.subheader("The plan of the field")
    st.image(dr.picture(r), use_container_width=True)
    note = "The letter is the block, the number is its turn. "
    if r["rows_block"] > dr.MOST_LINES:
        note += f"Only one of {dr.geometry(r)['skipped']} lines is drawn; the DXF file has them all."
    st.caption(note)
    n = "Lines" if d.method != ir.FURROW else "Furrows"
    ds.show(ds.row("Blocks", f"{r['blocks']} blocks of {r['lb']:.0f} × {r['wb']:.0f} m, {r['turns']} turns of {r['hours']:.1f} hours", symbol="grid_view", colour=ds.GREEN),
            ds.row(n, f"{n} across the field: {r['rows']}; in one block: {r['rows_block']}" + (f"; fed from {r['side']}" if d.method != ir.FURROW else ""), symbol="view_week", colour=ds.GREEN),
            ds.row("Block pipe", f"PE100 {r['sub']['od']} mm PN6, {r['sub_m']:.0f} m in total, water speed {r['sub']['v']:.1f} m/s", symbol="linear_scale", colour=ds.AMBER),
            ds.row("Main pipe", f"PE100 {r['main']} mm PN{r['pn']:g}, {r['main_m']:.0f} m in total, water speed {r['v']:.1f} m/s, loss {100 * r['j']:.1f} m on 100 m", symbol="timeline", colour=ds.BLUE))
    st.subheader("When each block gets water")
    st.dataframe(pd.DataFrame(ir.timetable(r)), hide_index=True, use_container_width=True)
    st.caption("One full round, in the hardest month. When the round is finished it starts again." if r["every"] == 1 else f"One full round, in the hardest month. It starts again after {r['every']} days.")
    st.subheader("Which pump to buy")
    a, b = st.columns([1.3, 1])
    a.image(dr.curve_picture(r), use_container_width=True)
    with b:
        kind = "a pump that hangs in the water (submersible)" if d.suction <= 0 else "a surface pump"
        st.markdown(f"Ask for **{i18n.tr(kind)}** that gives **{q:.1f} m³/h at {r['head']:.0f} m**. The red point must lie on the curve of the pump, near its best efficiency.")
        st.markdown("The blue line shows what your pipes ask. A pump whose curve crosses it far from the point wastes energy.")
    st.subheader("The same field with other methods")
    out = []
    for x in ir.compare(d, _prices()):
        out.append({"Method": x["method"], "Water a day (m³)": None if x["error"] else round(x["day"]), "Pump flow (m³/h)": None if x["error"] else round(x["flow"], 1), "Head (m)": None if x["error"] else round(x["head"]),
                    "Motor (kW)": None if x["error"] else x["kw"], "Solar panels (kWp)": None if x["error"] else round(x["pv"], 1), "Cost (USD)": None if x["error"] else round(x["cost"]),
                    "Problem": x["error"] or ", ".join(i18n.tr(t) for t in x["bad"]) or "–"})
    st.dataframe(pd.DataFrame(out), hide_index=True, use_container_width=True)
    st.caption("The other methods are calculated with usual equipment, so this is only a first comparison. The cost uses the prices of the page Quantities and cost.")
    st.info(WARNING, icon="⚠️")


# ---------------- 4. steps ----------------
def _calculation(r: dict, clim: dict) -> None:
    st.header("4. Every step")
    st.caption("Check them with a calculator. Pressure is written in metres of water: 10 m = 1 bar.")
    st.dataframe(pd.DataFrame(ir.steps(r), columns=["Step", "Formula", "With your numbers", "Answer"]), hide_index=True, use_container_width=True, height=36 * (len(ir.steps(r)) + 1))
    with st.expander("📚 Methods, sources and limits", expanded=True):
        st.markdown(f"- **ET₀:** {'your own value' if st.session_state.id_et0 > 0 else fc.et0_name(clim) + ', NASA POWER daily data of ten years. Checked against a second source at 71 places: 67 within 15 %, the worst 21 % too low'}.\n"
                    "- **Soil and roots:** FAO-56 tables 19 and 22. Laboratory tests of your soil are better.\n"
                    "- **Pressure:** Darcy-Weisbach with the Swamee-Jain factor, outlet by outlet; smooth plastic pipe; water at 20 °C.\n"
                    "- **Pipes:** PE100, wall from ISO 4427 classes; the class carries 1.3 times the total head.\n"
                    "- **Furrows:** FAO training manual 5, table 3.\n"
                    "- **Not included:** water hammer, thrust blocks, strength of the pipe under roads, water quality, permits and a soil survey.")
        st.markdown(WARNING)


# ---------------- 5. money ----------------
def _prices() -> dict:
    return {k: st.session_state[f"id_c_{k}"] for k in ir.PRICES}


def _money(r: dict) -> list[dict]:
    s = st.session_state
    st.header("5. Quantities and cost")
    box = st.container()
    with st.expander("💲 Prices (examples – put your local prices)", expanded=False):
        c = st.columns(3)
        for i, (k, name, step) in enumerate((("pipe_kg", "PE pipe (USD per kg)", .1), ("dripline_m", "Drip line (USD per m)", .01), ("sprinkler", "Sprinkler with riser (USD)", 1.0), ("gate", "Connector, gate or siphon (USD)", .1),
                                             ("valve", "Block valve (USD)", 5.0), ("filter", "Filter and fertiliser set (USD)", 10.0), ("pump_kw", "Pump with controller (USD per kW)", 50.0),
                                             ("pv_kwp", "Solar panels (USD per kWp)", 50.0), ("trench_m", "Trench (USD per m)", .1))):
            c[i % 3].number_input(name, min_value=0.0, step=step, key=f"id_c_{k}")
        st.caption("The weight of the pipe comes from its size and class. Ask three suppliers for a price before you decide.")
    rows = ir.quantities(r, _prices())
    total = sum(x["Amount (USD)"] for x in rows)
    with box:
        a, b, c = st.columns(3)
        a.metric("Whole system", f"USD {total:,.0f}")
        b.metric("For one hectare", f"USD {total / r['ha']:,.0f}")
        c.metric("Pump and solar panels", f"USD {sum(x['Amount (USD)'] for x in rows if x['Item'].startswith(('Pump', 'Solar'))):,.0f}")
        st.dataframe(downloads.with_total(pd.DataFrame(rows), "Item", ["Amount (USD)"]), hide_index=True, use_container_width=True)
        st.caption("Pipes have 5 % extra for cutting. The first prices are examples, not offers of suppliers. Not included: borehole, tank, pump house, fence, tax and transport.")
    return rows


# ---------------- 6. reports ----------------
def _reports(r: dict, rows: list[dict], need: dict, site: str, lat: float, lon: float, clim: dict) -> None:
    import irrigation_draw as dr
    s = st.session_state
    st.header("6. Reports and drawing")
    owner = st.text_input("Prepared for (name on the report)", key="id_owner", max_chars=60)
    name = f"irrigation_design_{''.join(c if c.isalnum() else '_' for c in site)}"
    d = r["d"]
    checks = pd.DataFrame([{"Check": c["title"], "Result": LEVEL[c["level"]][0], "What": c["what"], "What to do": c["next"]} for c in r["checks"]])
    facts = downloads.pairs({"Site": site, "Latitude": lat, "Longitude": lon, "Crop": d.crop, "Method": d.method, "Soil": d.soil, "Area (ha)": round(r["ha"], 2), "Length (m)": d.length, "Width (m)": d.width,
                             "Design month": need["month"], "Water (m³ a day)": round(r["day_m3"], 1), "Pump flow (m³/h)": round(r["q_set"] * 3600, 1), "Total head (m)": round(r["head"], 1), "Motor (kW)": r["motor"],
                             "Solar panels (kWp)": round(r["pv"], 1), "Main pipe (mm)": r["main"], "Pipe class (bar)": r["pn"], "Block pipe (mm)": r["sub"]["od"], "Blocks": r["blocks"], "Turns": r["turns"], "Note": WARNING})
    xls = downloads.excel({"Design": facts, "Checks": checks, "Every step": pd.DataFrame(ir.steps(r), columns=["Step", "Formula", "With your numbers", "Answer"]),
                           "Quantities": downloads.with_total(pd.DataFrame(rows), "Item", ["Amount (USD)"]), "Timetable": pd.DataFrame(ir.timetable(r)),
                           "Pump": pd.DataFrame([{"Flow (m³/h)": round(a, 2), "Head (m)": round(b, 2)} for a, b in ir.system_curve(r)])})
    pdf = None
    try:
        import irrigation_pdf
        pdf = irrigation_pdf.build(r, rows, need["month"], site, lat, lon, owner, "own value" if s.id_et0 > 0 else fc.et0_name(clim))
    except Exception as e:
        print("irrigation pdf:", repr(e))
        st.caption("The PDF is not available right now; the Excel report still works.")
    downloads.buttons("irrig", name, xls, pdf)
    a, b = st.columns(2)
    a.download_button("📐 Download the drawing (DXF for AutoCAD)", dr.dxf(r), f"{name}.dxf", "application/dxf", key="id_dxf", use_container_width=True)
    b.download_button("🖼️ Download the drawing (picture)", dr.picture(r), f"{name}.png", "image/png", key="id_png", use_container_width=True)
    st.caption("The DXF file is in metres, with one layer for each kind of pipe. The corner where the water arrives is the point 0, 0; it has no map coordinates.")
    st.info(WARNING, icon="⚠️")
