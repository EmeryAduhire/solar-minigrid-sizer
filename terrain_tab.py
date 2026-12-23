"""Page ⛰️ Terrain and catchment: touch a river, get the land that feeds it, its terrain, a design flood, a reservoir, maps and GIS files.

The rules are in terrain.py (heights and flow of water) and flood.py (rain, runoff, peak).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

import design as ds
import downloads
import farm_map
import flood as fl
import gis_files
import greenhouse_tab
import i18n
import measure_map
import terrain as te

STEPS = ["🗺️ Catchment", "⛰️ Terrain", "🌧️ Flood", "🏞️ Reservoir", "🧮 Every step", "⬇️ Maps and reports"]
WARNING = "Preliminary calculation for planning. Measure the levels and the river flow in the field, and let a licensed engineer check it before anything is built."
REACH = {100: "100 m: a small stream near a big river", 200: "200 m: normal", 500: "500 m: wide valley", 1000: "1,000 m: flat marsh"}
DEFAULTS = {"te_lat": 0.0, "te_lon": 0.0, "te_reach": 200, "te_years": 25, "te_rain": 0.0, "te_group": "C", "te_wet": False, "te_cover": ["Crops in rows without terraces", "Trees with grass, coffee, fruit trees", "Forest, thin or grazed"],
            "te_tc": 0.0, "te_dam": 5.0, "te_coef": 10.0, "te_need": 500.0, "te_owner": "", "te_life": 30, **{f"te_s_{k}": v for k, v in zip(fl.COVER, (0.0, 20.0, 20.0, 0.0, 0.0, 0.0, 60.0, 0.0, 0.0, 0.0, 0.0))}}


@st.cache_data(ttl=30 * 24 * 3600, show_spinner=False, max_entries=500)
def _raw(zoom: int, x: int, y: int) -> bytes:
    return te.fetch_raw(zoom, x, y)


def _tile(zoom: int, x: int, y: int):
    return te.decode(_raw(zoom, x, y))


@st.cache_resource(ttl=24 * 3600, show_spinner=False, max_entries=8)
def _catchment(lat: float, lon: float, reach: float) -> dict:
    return te.catchment(lat, lon, reach, _tile)


@st.cache_resource(ttl=3600, show_spinner=False, max_entries=3)
def _own_grid(name: str, data: bytes) -> te.FileGrid:
    return te.FileGrid(gis_files.read_geotiff(data))


@st.cache_data(ttl=7 * 24 * 3600, show_spinner=False, max_entries=200)
def _yearly(lat: float, lon: float) -> dict[int, float]:
    return fl.yearly_max(lat, lon)


@st.cache_data(ttl=24 * 3600, show_spinner=False, max_entries=20)
def _map(_c: dict, key: str, kind: str, _extra: dict) -> bytes:
    import terrain_draw as dr
    return dr.map_png(_c, kind, **_extra)


def render(lat: float, lon: float, site: str) -> None:
    s = st.session_state
    for k, v in DEFAULTS.items():
        s[k] = s.get(k, v)
    if s.get("te_place") != (lat, lon):                     # another place: start there
        if s.get("te_place") or not s.te_lat:
            s.te_lat, s.te_lon, s.te_go = lat, lon, False
        s.te_place = (lat, lon)
    if s.get("te_to"):                                      # chosen on the map in the last run
        s.te_lat, s.te_lon = s.te_to
        s.te_to, s.te_go = None, True
    site = site.strip() or f"Farm near {s.get('f_district', 'my farm')}"
    st.title("⛰️ Terrain and catchment")
    st.caption("Touch a river. The app finds all the land whose water passes that point, and calculates its size, slopes, a design flood and the water a wall could keep.")
    steps = st.tabs(STEPS)
    with steps[0]:
        c, own = _choose()
    if c is None:
        for t in steps[1:]:
            with t:
                st.info("First touch a river on the map in the first tab.")
        return
    lines = te.streams(c, max(c["area_m2"] / 1e6 / 80, 20 * c["cell_m"] ** 2 / 1e6))
    with steps[0]:
        sure = _size(c, lines, own)
    if not sure:
        for t in steps[1:]:
            with t:
                st.info("The size of the catchment is not sure. First choose a better point in the first tab, or confirm the red border there.")
        return
    with steps[1]:
        gap = _terrain(c, lines)
    with steps[2]:
        f = _flood(c)
    with steps[3]:
        lake, wall = _reservoir(c, lat, lon)
    with steps[4]:
        _steps(c, f)
    with steps[5]:
        _reports(c, lines, gap, f, lake, wall, site, own)


# ---------------- 1. the point and its catchment ----------------
def _choose() -> tuple[dict | None, te.FileGrid | None]:
    s = st.session_state
    st.header("1. Choose the point")
    st.write("**Touch the river where you want to know the water**: a bridge, an intake, a place for a pond or a wall. Zoom in first with the + button.")
    own = None
    with st.expander("📂 I have my own heights (GeoTIFF from a drone, a survey or a GIS)"):
        st.caption("One band with heights in metres; WGS 84 or UTM; at most 25 MB. Your file gives better answers than the open data for small places.")
        up = st.file_uploader("Height file (GeoTIFF)", type=["tif", "tiff"], key="te_file")
        if up:
            try:
                if up.size > 25_000_000:
                    raise ValueError("The file is too big (25 MB maximum).")
                own = _own_grid(up.name, up.getvalue())
                h, w = own.shape
                la, lo = own.lonlat(h / 2, w / 2)[::-1]
                st.success(f"Your heights are used: {w} × {h} cells of {own.size:.1f} m" + (f" (averaged {own.averaged} × {own.averaged})" if own.averaged > 1 else "") + ".")
                if s.get("te_file_sig") != (up.name, up.size):
                    s.te_file_sig, s.te_to = (up.name, up.size), (round(float(la), 5), round(float(lo), 5))
                    st.rerun()
            except (ValueError, te.NoTerrain) as e:
                st.error(str(e))
    a, b, c = st.columns([1, 1, 1.4], vertical_alignment="bottom")
    a.number_input("Latitude", min_value=-60.0, max_value=60.0, step=.001, format="%.5f", key="te_lat")
    b.number_input("Longitude", min_value=-180.0, max_value=180.0, step=.001, format="%.5f", key="te_lon")
    c.selectbox("How far from my point may the river be?", list(REACH), format_func=REACH.get, key="te_reach", help="The app takes the largest river inside this distance. Choose a short distance for a small stream beside a big river.")

    def go():
        st.session_state.te_go = True
    st.button("🔎 Find the catchment of this point", type="primary", key="te_find", on_click=go)
    c = None
    if s.get("te_go"):
        try:
            with st.spinner("Reading the heights and following the water… the first time up to one minute"):
                c = te.catchment_in(own, s.te_lat, s.te_lon, s.te_reach) if own else _catchment(round(s.te_lat, 5), round(s.te_lon, 5), s.te_reach)
        except te.NoTerrain as e:
            st.error(str(e))
        except Exception as e:                              # internet: any problem of the height service
            print("terrain:", repr(e))
            st.error("The height data could not be read right now. Check the internet and press the button again.")
    _show_map(c)
    return c, own


def _show_map(c: dict | None) -> None:
    s = st.session_state
    if farm_map.folium is None:
        st.info("The map is not available right now. Write the latitude and longitude above.")
        return
    fo = farm_map.folium
    m = farm_map._base_map([s.te_lat, s.te_lon], lines=False, draw=False)
    fg = fo.FeatureGroup(name="Catchment")
    fo.CircleMarker([s.te_lat, s.te_lon], radius=5, color="#ffffff", weight=2, fill=True, fill_color="#444", fill_opacity=1, tooltip=i18n.tr("Your point")).add_to(fg)
    if c:
        fo.Polygon([(y, x) for x, y in c["ring"]], color="#ff3b30", weight=3, fill=True, fill_opacity=.08).add_to(fg)
        for ln in te.streams(c, max(c["area_m2"] / 1e6 / 60, 20 * c["cell_m"] ** 2 / 1e6)):
            fo.PolyLine([(y, x) for x, y in ln["line"]], color="#35b6ff", weight=1 + ln["order"], opacity=.9).add_to(fg)
        fo.PolyLine([(y, x) for x, y in c["way"]], color="#ffd400", weight=2, dash_array="6 6", tooltip=i18n.tr("Longest way of the water")).add_to(fg)
        fo.CircleMarker([c["lat"], c["lon"]], radius=7, color="#b3261e", weight=3, fill=True, fill_color="#fff", fill_opacity=1, tooltip=i18n.tr("Where the water leaves")).add_to(fg)
        xs, ys = [p[0] for p in c["ring"]], [p[1] for p in c["ring"]]
        m.fit_bounds([(min(ys), min(xs)), (max(ys), max(xs))])
    try:                                                    # the layer goes in separately: added to m after its layer menu it would break the map
        out = farm_map.st_folium(m, key=f"te_map_{s.te_lat:.5f}_{s.te_lon:.5f}_{bool(c)}", height=520, use_container_width=True, feature_group_to_add=fg, returned_objects=["last_clicked"])
    except (ValueError, KeyError, TypeError) as e:
        print("terrain map:", repr(e))
        st.info("The map is not available right now. Write the latitude and longitude above.")
        return
    hit = (out or {}).get("last_clicked")
    if hit and hit != s.get("te_hit"):
        s.te_hit = hit
        s.te_to = (round(hit["lat"], 5), round(hit["lng"], 5))
        st.rerun()


def _km2(m2: float) -> str:
    return f"{m2 / 1e6:,.1f} km²" if m2 >= 1e7 else f"{m2 / 1e6:.2f} km²" if m2 >= 1e6 else f"{m2 / 1e4:,.1f} ha"


def _size(c: dict, lines: list, own) -> bool:
    ds.kpis([("landscape", "Land that feeds this point", _km2(c["area_m2"]), f"Border {measure_map.length_text(c['border_m'])}", ds.GREEN), ("timeline", "Longest way of the water", measure_map.length_text(c["length_m"]), f"It falls {c['drop_m']:,.0f} m", ds.BLUE),
             ("terrain", "Average slope", f"{c['slope_pct']:.0f} %", f"Steeper than 30 %: {c['steep'][30]:.0f} % of the land", ds.AMBER), ("height", "Height above the sea", f"{c['low']:,.0f}–{c['high']:,.0f} m", f"Average {c['mean']:,.0f} m", ds.VIOLET)])
    big = c["larger"]
    if big:
        st.warning(f"A much larger river passes {big['away_m']:.0f} m from your point (more than {big['m2'] / 1e6:,.0f} km²). Did you mean that one?")

        def there():
            st.session_state.te_to = (round(big["lat"], 5), round(big["lon"], 5))
        st.button("➡️ Use the larger river", key="te_big", on_click=there)
    if c["edge"]:
        st.warning("The catchment reaches the border of the height data, so a part of it is probably missing. The real size is larger.")
    gap = abs(c["area_m2"] / c["rough_m2"] - 1) * 100 if c["rough_m2"] else 0
    if own:
        st.caption("Calculated from your own height file.")
    elif gap > 25:
        st.error(f"Do not use this result yet. Two calculations with different detail do not agree: {_km2(c['area_m2'])} and {_km2(c['rough_m2'])}. The land is very flat, or no river passes here. Touch a place where you see the river between two hills.")
        return st.checkbox("I looked at the red border and it is right: go on with this size", key=f"te_sure_{c['lat']:.5f}_{c['lon']:.5f}")
    elif gap > 10:
        st.warning(f"Two calculations with different detail differ by {gap:.0f} %. Parts of the land are flat: check the red border on the map.")
    elif c["rough_m2"]:
        st.caption(f"Checked twice with different detail: the two sizes differ by {gap:.1f} %.")
    st.markdown(f"**{i18n.tr('How sure is this?')}** {i18n.tr('The same method was compared with four official areas of the Rwanda Water Resources Board (1,949 to 8,601 km²): the difference was 0.3 to 2 %. For land under 1 km², in towns and in flat marsh the error can be much larger, because the open heights are about 30 m apart.')}")
    st.markdown(f"➡️ {i18n.tr('Look at the red border on the satellite picture. It must follow the tops of the hills. If it does not, touch the river again, a little upstream.')}")
    return True


# ---------------- 2. terrain ----------------
def _terrain(c: dict, lines: list) -> float:
    import terrain_draw as dr
    st.header("2. The shape of the land")
    usual = te.nice_step(c["high"] - c["low"], 20)
    a, b = st.columns(2, vertical_alignment="bottom")
    kind = a.radio("Map", ["Heights and contour lines", "Slope"], horizontal=True, key="te_kind")
    options = sorted({v for v in (.5, 1, 2, 5, 10, 20, 25, 50, 100, 200, 500) if (c["high"] - c["low"]) / 60 <= v <= max(c["high"] - c["low"], 1)} | {usual})
    gap = b.selectbox("Contour lines every (m)", options, index=options.index(usual), key=f"te_gap_{c['lat']:.4f}")
    extra = {"streams": lines} if kind == "Slope" else {"streams": lines, "lines": te.contours(c["grid"], gap, c["mask"])}
    st.image(_map(c, f"{c['lat']},{c['lon']},{c['area_m2']},{gap},{i18n.lang()}", "slope" if kind == "Slope" else "height", extra), use_container_width=True)
    st.subheader("What this land tells you")
    ds.show(*(ds.row(t, w, tag, col, sym) for t, w, tag, col, sym in _reading(c)))
    a, b = st.columns(2)
    with a:
        st.subheader("The river from its beginning to your point")
        st.image(dr.graph(dr.river, c), use_container_width=True)
    with b:
        st.subheader("How much land lies high")
        st.image(dr.graph(dr.high_curve, c), use_container_width=True)
    side = te.aspect(c)
    st.dataframe(pd.DataFrame(facts(c, lines, side), columns=["What", "Value"]), hide_index=True, use_container_width=True)
    return gap


def facts(c: dict, lines: list, side: dict) -> list[tuple[str, str]]:
    km2 = c["area_m2"] / 1e6
    total = sum(x["m"] for x in lines)
    return [("Area", f"{km2:,.2f} km²"), ("Border length", f"{c['border_m'] / 1000:,.1f} km"), ("Longest way of the water", f"{c['length_m'] / 1000:,.2f} km"), ("Fall on this way", f"{c['drop_m']:,.0f} m"),
            ("Slope of the river (between 10 and 85 % of its length)", f"{c['stream_pct']:.2f} %"), ("Average slope of the land", f"{c['slope_pct']:.1f} %"),
            ("Land steeper than 16 %", f"{c['steep'][16]:.0f} %"), ("Land steeper than 30 %", f"{c['steep'][30]:.0f} %"), ("Lowest, average, highest point", f"{c['low']:,.0f} / {c['mean']:,.0f} / {c['high']:,.0f} m"),
            ("Roundness (1 = a circle)", f"{c['round']:.2f}"), ("Length of drawn rivers", f"{total / 1000:,.1f} km"), ("River network (km for each km²)", f"{total / 1000 / km2:.2f}"), ("Highest river order (Strahler)", f"{max((x['order'] for x in lines), default=1)}"),
            ("Looks to the north / east / south / west", " / ".join(f"{side[k]:.0f}" for k in ("North", "East", "South", "West")) + " %"), ("Cells of the height data", f"{c['cell_m']:.1f} m")]


def _reading(c: dict) -> list[tuple]:
    out, steep = [], c["steep"][16]
    if steep > 50:
        out.append((f"{steep:.0f} % of the land is steeper than 16 %", "Rain runs off fast and takes soil with it. Next: look for bare steep fields in the satellite picture; terraces, grass strips and trees there protect the river, the canal and the pond below.", "Protect the slopes", ds.RED, "landslide"))
    elif steep > 20:
        out.append((f"{steep:.0f} % of the land is steeper than 16 %", "Some slopes lose soil in heavy rain. Next: visit the steep fields first and check for terraces and grass strips.", "Look at it", ds.AMBER, "landslide"))
    else:
        out.append((f"Only {steep:.0f} % of the land is steeper than 16 %", "Water moves slowly. Next: ask where water stays after rain; drainage can matter more than erosion.", "Gentle land", ds.GREEN, "grass"))
    t = fl.tc_kirpich(c["length_m"], c["drop_m"])
    when = f"{t * 60:.0f} minutes" if t < 1.5 else f"{t:.0f} hours"
    out.append((f"The flood arrives in about {when}", "This is the time from the far end of the land to your point in heavy rain. " + ("There is no time for a warning. Next: keep people, pumps and houses away from the river bank." if t < 2 else "A call from upstream can warn people below. Next: agree who calls whom when it rains hard."), "Very fast" if t < 2 else "Time to warn", ds.RED if t < 2 else ds.AMBER, "timer"))
    if c["round"] > .35:
        out.append(("The catchment is compact", "Water from all sides arrives almost together, so the flood is high and short.", "High peak", ds.AMBER, "radio_button_unchecked"))
    else:
        out.append(("The catchment is long", "Water arrives in turns, so the flood is lower and longer than in a round catchment of the same size.", "Lower peak", ds.BLUE, "straighten"))
    return out


# ---------------- 3. flood ----------------
def _zone(lat: float, lon: float) -> str:
    return list(fl.ZONES)[1] if lon > 38.7 and -11.5 < lat < -1 else list(fl.ZONES)[0]


def _flood(c: dict) -> dict | None:
    import terrain_draw as dr
    s = st.session_state
    st.header("3. Heavy rain and flood")
    if c["area_m2"] / 1e6 > 5000:
        st.info("This catchment is too large for a design storm: it never rains hard on all of it at once. Use the measured flows of the water authority.")
        return None
    st.subheader("The rain")
    a, b, d = st.columns(3, vertical_alignment="bottom")
    a.selectbox("How rare is the storm?", fl.PERIODS, format_func=lambda y: f"Once in {y} years (on average)", key="te_years", help="Field drains: 2 to 5 years. Small culverts and canals: 10 to 25. Bridges and spillways of small dams: 50 to 100 and more: ask the authority.")
    mid = te.middle(c)
    try:
        with st.spinner("Reading 40 years of rain…"):
            yearly = _yearly(round(mid[0], 2), round(mid[1], 2))
    except Exception as e:
        print("yearly rain:", repr(e))
        yearly = None
    near, years = fl.near_station(*mid), s.te_years
    sat = fl.rain24(yearly, years) if yearly else None
    meas = fl.station_rain(near[2], years) if near else None
    best = max((v for v in (sat, meas) if v), default=None)
    b.number_input("My own rain of 24 hours (mm, 0 = use the app's value)", min_value=0.0, max_value=600.0, step=5.0, key="te_rain", help="From the weather service, for the same return period. A rain station near the place is always better.")
    zone = d.selectbox("How rain falls here", list(fl.ZONES), index=list(fl.ZONES).index(_zone(*mid)), key=f"te_zone_{c['lat']:.3f}", help="How much of the daily rain falls in a short time. TRRL report 623, measured in Kenya, Uganda and Tanzania.")
    p24 = s.te_rain or best
    if not p24:
        st.warning("The rain service is not answering. Write your own rain of 24 hours to go on.")
        return None
    bits = []
    if sat:
        err = fl.band(list(yearly.values()), years) * fl.DAY_24H
        bits.append(f"satellite data {min(yearly)}–{max(yearly)}: **{sat:.0f} mm** (± {err:.0f} mm only because the record is short)")
    if meas:
        bits.append(f"measured at {near[0]}, {near[1]:.0f} km away: **{meas:.0f} mm**")
    st.markdown("Rain in 24 hours: " + "; ".join(i18n.tr(x) for x in bits) + f". {i18n.tr('Used here')}: **{p24:.0f} mm**" + ("" if s.te_rain else f" ({i18n.tr('the larger one, to be safe') if len(bits) > 1 else i18n.tr('the only one')})") + ".")
    st.caption("Satellite rain is an average over about 50 km. At three stations in Rwanda it was between 12 % too low and 40 % too high for a storm of 10 years.")
    st.subheader("The land")
    a, b = st.columns([1, 1], vertical_alignment="bottom")
    a.selectbox("Soil", list(fl.GROUPS), format_func=lambda g: f"{g} – {i18n.tr(fl.GROUPS[g])}", key="te_group", help="Dig a small hole, fill it with water twice and look how fast it empties.")
    b.checkbox("The soil is already wet from days of rain", key="te_wet", help="In the long rains this is normal, and floods are then much larger.")
    covers = st.multiselect("What covers the land? Look at the satellite picture.", list(fl.COVER), key="te_cover")
    cols = st.columns(3)
    for i, k in enumerate(covers):
        cols[i % 3].number_input(f"{i18n.tr(k)} (%)", min_value=0.0, max_value=100.0, step=5.0, key=f"te_s_{k}")
    shares = {k: s[f"te_s_{k}"] for k in covers}
    if covers and abs(sum(shares.values()) - 100) > .5:
        st.caption(f"The shares add up to {sum(shares.values()):.0f} %; the app scales them to 100 %.")
    with st.expander("⚙️ Time of concentration"):
        st.number_input("My own value (hours, 0 = the app calculates it)", min_value=0.0, max_value=100.0, step=.1, key="te_tc")
    try:
        cn = fl.curve_number(shares, s.te_group, s.te_wet)
    except fl.NoFlood as e:
        st.error(str(e))
        return None
    case = fl.Case(c["area_m2"], c["length_m"], c["drop_m"], c["slope_pct"], p24, fl.ZONES[zone], cn, s.te_tc)
    f = fl.flood(case)
    if f["peak"] <= 0:
        st.info("With this rain and this land all the water goes into the soil: no flood. Try a rarer storm or wet soil.")
        return None
    lo, hi = fl.spread(case)
    ds.kpis([("flood", "Highest flow", f"{f['peak']:,.1f} m³/s", f"Probably between {lo:,.0f} and {hi:,.0f} m³/s", ds.RED), ("water_drop", "Water of the storm", f"{f['volume']:,.0f} m³", f"{100 * f['share']:.0f} % of the rain runs off", ds.BLUE),
             ("timer", "Time to answer", f"{f['tc']:.1f} hours" if f["tc"] >= 1 else f"{f['tc'] * 60:.0f} minutes", "From the far end to your point", ds.AMBER), ("casino", f"Chance in {s.te_life} years", f"{100 * fl.risk(years, s.te_life):.0f} %", "That this flood or a larger one comes", ds.VIOLET)])
    st.image(dr.graph(dr.hydro, f), use_container_width=True)
    if f["km2"] > fl.ARF_LIMIT:
        st.warning("The rain formulas were made for land up to 200 km². For this size the answer is only an order of magnitude: ask for measured flows.")
    rows = []
    for y in fl.PERIODS:
        p = s.te_rain * (1.0 if y == years else np.nan) if s.te_rain else max(v for v in (fl.rain24(yearly, y) if yearly else 0, fl.station_rain(near[2], y) if near else 0))
        if p == p and p > 0:
            g = fl.flood(fl.Case(**{**case.__dict__, "p24": p}))
            rows.append({"Once in (years)": y, "Rain of 24 hours (mm)": round(p), "Highest flow (m³/s)": round(g["peak"], 1), "Water of the storm (m³)": round(g["volume"]), f"Chance in {s.te_life} years (%)": round(100 * fl.risk(y, s.te_life))})
    st.subheader("Small and large floods")
    st.number_input("How many years must the structure stand?", min_value=1, max_value=200, step=5, key="te_life")
    st.dataframe(pd.DataFrame([{k: f"{v:,}" for k, v in r.items()} for r in rows]), hide_index=True, use_container_width=True)
    if f["km2"] <= 2:
        a, b = st.columns([1, 2], vertical_alignment="bottom")
        coef = a.number_input("Runoff coefficient C", min_value=.05, max_value=1.0, value=.45, step=.05, key="te_c")
        b.info(f"Second opinion for small land, rational method: {fl.rational(case, f['tc'], coef):.1f} m³/s.")
    st.markdown(f"**{i18n.tr('What to do next')}:** {i18n.tr('Ask old people how high the water came and mark it on the bank. Measure the river width and that height: if the flow you calculate from them is far from this value, trust the marks.')}")
    st.info(WARNING, icon="⚠️")
    return {**f, "years": years, "table": rows, "cover": shares, "group": s.te_group, "wet": s.te_wet, "zone": zone, "lo": lo, "hi": hi, "own": bool(s.te_rain)}


# ---------------- 4. reservoir ----------------
def _reservoir(c: dict, lat: float, lon: float) -> tuple[dict | None, dict | None]:
    import terrain_draw as dr
    s = st.session_state
    st.header("4. Water behind a wall")
    st.caption("How much water would a wall at your point keep, and how much land would be under water?")
    a, b, d = st.columns(3, vertical_alignment="bottom")
    a.slider("Height of the water at the wall (m)", 1.0, 40.0, step=.5, key="te_dam")
    b.slider("Share of the yearly rain that reaches the river (%)", 2.0, 50.0, step=1.0, key="te_coef", help="Often 5 to 25 % in East Africa. Measure the river for one year, or ask the water authority.")
    d.number_input("Water one hectare needs in the dry season (mm)", min_value=50.0, max_value=2000.0, step=50.0, key="te_need", help="Take it from the page Irrigation design: 100 mm is 1,000 m³ on one hectare. Include the losses.")
    try:
        r = te.reservoir(c, s.te_dam)
    except te.NoTerrain as e:
        st.error(str(e))
        return None, None
    w = te.dam(c, s.te_dam)
    if w["open"]:                                           # a volume here would only mislead
        ds.show(ds.row(*_wall_words(r, w)))
        st.image(dr.graph(dr.valley, w), caption=i18n.tr("The valley at the wall, looking across the river"), use_container_width=True)
        return None, None
    clim, _ = greenhouse_tab._climate(lat, lon)
    year = fl.year_water(c["area_m2"], sum(clim["rain_mm"]), s.te_coef / 100) if clim else None
    ha = r["m3"] / (s.te_need * 10)
    ds.kpis([("water", "Water kept", f"{r['m3']:,.0f} m³", f"Lake of {r['m2'] / 1e4:,.1f} ha", ds.BLUE), ("grass", "It could water", f"{ha:,.0f} ha", "One dry season, without evaporation and leaks", ds.GREEN),
             ("fence", "Length of the wall", f"{w['m']:,.0f} m", f"About {w['earth']:,.0f} m³ of earth", ds.AMBER),
             ("rainy", "Water of a normal year", f"{year:,.0f} m³" if year else "–", (f"Fills the lake {year / r['m3']:.1f} times" if year and r["m3"] else ""), ds.VIOLET)])
    ds.show(ds.row(*_wall_words(r, w)))
    if r["cells"] < 30:
        st.warning(f"The lake covers only {r['cells']} cells of the height data. This is too few: the volume can be wrong by a factor of two. Measure the valley with a level or a drone, and load the file in the first tab.")
    if year and year < r["m3"]:
        st.warning("A normal year brings less water than the lake can hold: it would not fill. Choose a lower wall.")
    if r["cells"] > 1:
        st.image(_lake_map(c, r, w, f"{c['lat']},{c['lon']},{c['area_m2']},{s.te_dam},{i18n.lang()}"), use_container_width=True)
    a, b = st.columns(2)
    a.image(dr.graph(dr.store, r), caption=i18n.tr("Water for each height"), use_container_width=True)
    b.image(dr.graph(dr.valley, w), caption=i18n.tr("The valley at the wall, looking across the river"), use_container_width=True)
    st.markdown(f"**{i18n.tr('Before you dream further')}:** {i18n.tr('who lives and farms on the land that goes under water, who uses the river below, what the soil under the wall is, how the design flood passes safely (spillway), and how fast mud fills the lake. A wall that breaks kills people: a dam always needs an engineer and a permit.')}")
    st.info(WARNING, icon="⚠️")
    return r, w


def _wall_words(r: dict, w: dict) -> tuple:
    if w["open"]:
        return "There is no valley for a wall here", "Beside the river the land is lower than the river or stays flat, so the water would flow around the wall. Next: go along the river to a place where hills stand close on both sides.", "Not here", ds.RED, "block"
    k = r["m3"] / w["earth"]
    text = f"One m³ of earth in the wall would keep {k:.1f} m³ of water"
    if k >= 10:
        return text, "This is a good shape: a narrow wall and a wide valley behind it. Next: measure the valley and dig test holes under the wall.", "Good shape", ds.GREEN, "thumb_up"
    if k >= 3:
        return text, "This can work but costs more for each m³. Next: try points up and down the river where the valley is narrower.", "Medium", ds.AMBER, "balance"
    return text, "Much earth for little water: the river is steep or the valley is wide at the wall. Next: look for a flatter part of the river behind a narrow place, or dig a pond beside the river.", "Expensive", ds.RED, "payments"


@st.cache_data(ttl=3600, show_spinner=False, max_entries=20)
def _lake_map(_c: dict, _r: dict, _w: dict, key: str) -> bytes:
    import terrain_draw as dr
    r0, r1, c0, c1 = dr.box(_c, lake=_r["wet"])
    near = np.zeros_like(_c["mask"])
    near[r0:r1, c0:c1] = _c["mask"][r0:r1, c0:c1]
    span = float(np.ptp(_c["grid"].z[near]))
    return dr.map_png(_c, streams=te.streams(_c, 20 * _c["cell_m"] ** 2 / 1e6), lines=te.contours(_c["grid"], te.nice_step(span, 25), near), lake=_r["wet"], dam=_w)


# ---------------- 5. steps ----------------
def _steps(c: dict, f: dict | None) -> None:
    st.header("5. Every step")
    if f:
        rows = fl.steps(f, f["years"])
        st.dataframe(pd.DataFrame(rows, columns=["Step", "Formula", "With your numbers", "Answer"]), hide_index=True, use_container_width=True, height=36 * (len(rows) + 1))
        if f["cover"]:
            st.dataframe(pd.DataFrame([{"Land": k, "Share (%)": v, "Curve number": fl.COVER[k][("A", "B", "C", "D").index(f["group"])]} for k, v in f["cover"].items()]), hide_index=True, use_container_width=True)
    with st.expander("📚 Methods, sources and limits", expanded=True):
        for t in SOURCES:
            st.markdown("- " + i18n.tr(t))
        st.markdown(WARNING)


SOURCES = ("Heights: Terrain Tiles on AWS (in Africa mostly the SRTM radar of the year 2000, points about 30 m apart). Trees and roofs can be counted as land. New roads, terraces and dams are not in it.",
           "Water flow: hollows are filled, then every cell gives its water to the steepest of its eight neighbours (D8). In flat marsh and in towns with drains the real way can be different.",
           "Rain of 24 hours: largest day of each year, NASA POWER, × 1.13, Gumbel; or three stations in Rwanda (Demarée and Van de Vyver 2013, records 1962–1985); the larger one is used.",
           "Shorter rain: TRRL report 623 for East Africa (1974). For one hour it gives 43, 48 and 56 mm at the three stations in Rwanda; measured: 43, 47 and 56 mm.",
           "Rain over an area: TRRL report 706 (1976), made for land up to 200 km².",
           "Runoff: SCS curve numbers of the USDA (TR-55), made in the USA and not calibrated in Africa: this is the least sure part.",
           "Climate change is not included: heavy rain is becoming stronger. Many engineers add 10 to 30 %.")


# ---------------- 6. reports ----------------
def layers(c: dict, lines: list, gap: float, lake: dict | None, wall: dict | None) -> dict:
    out = {"catchment": [{"type": "Polygon", "xy": c["ring"], "props": {"area_km2": round(c["area_m2"] / 1e6, 4), "border_km": round(c["border_m"] / 1000, 3), "slope_pct": round(c["slope_pct"], 1), "low_m": round(c["low"], 1), "high_m": round(c["high"], 1)}}],
           "point": [{"type": "Point", "xy": [(c["lon"], c["lat"])], "props": {"height_m": round(c["outlet"], 1)}}],
           "rivers": [{"type": "LineString", "xy": x["line"], "props": {"order": x["order"], "length_m": round(x["m"], 1), "area_km2": round(x["km2"], 3)}} for x in lines],
           "longest_way": [{"type": "LineString", "xy": c["way"], "props": {"length_m": round(c["length_m"], 1), "fall_m": round(c["drop_m"], 1)}}] if len(c["way"]) > 1 else [],
           "contours": [{"type": "LineString", "xy": x["line"], "props": {"height_m": x["h"]}} for x in te.contours(c["grid"], gap, c["mask"])]}
    if lake and lake["cells"] > 1:
        g = c["grid"]
        ring = te.outline(lake["wet"])
        lo, la = g.lonlat(np.array([p[0] for p in ring]), np.array([p[1] for p in ring]))
        out["lake"] = [{"type": "Polygon", "xy": list(zip(lo.tolist(), la.tolist())), "props": {"level_m": round(lake["top"], 1), "area_ha": round(lake["m2"] / 1e4, 3), "volume_m3": round(lake["m3"])}}]
    if wall:
        out["wall"] = [{"type": "LineString", "xy": wall["line"], "props": {"top_m": round(wall["top"], 1), "length_m": round(wall["m"], 1) if wall["m"] else None}}]
    return out


def _reports(c, lines, gap, f, lake, wall, site, own) -> None:
    st.header("6. Maps, reports and GIS files")
    s = st.session_state
    owner = st.text_input("Prepared for (name on the report)", key="te_owner", max_chars=60)
    name = f"catchment_{''.join(x if x.isalnum() else '_' for x in site)}"
    side = te.aspect(c)
    sheets = {"Catchment": pd.DataFrame([("Site", site), ("Latitude", f"{c['lat']:.5f}"), ("Longitude", f"{c['lon']:.5f}"), *facts(c, lines, side), ("Note", WARNING)], columns=["What", "Value"]),
              "Height curve": pd.DataFrame({"Share of the land below (%)": [0, 5, 10, 25, 50, 75, 90, 95, 100], "Height (m)": [round(v, 1) for v in c["heights"]]})}
    if f:
        sheets["Floods"] = pd.DataFrame(f["table"])
        sheets["Every step"] = pd.DataFrame(fl.steps(f, f["years"]), columns=["Step", "Formula", "With your numbers", "Answer"])
        sheets["River flow"] = pd.DataFrame([{"Hours": round((i + 1) * f["step"], 3), "Rain (mm)": round(f["rain"][i], 3) if i < len(f["rain"]) else 0.0, "River flow (m³/s)": round(v, 3)} for i, v in enumerate(f["q"])])
    if lake:
        sheets["Reservoir"] = pd.DataFrame([{"Water height (m)": x["h"], "Lake (ha)": round(x["m2"] / 1e4, 3), "Water (m³)": round(x["m3"])} for x in lake["curve"]])
    sheets["Sources"] = pd.DataFrame({"Methods, sources and limits": SOURCES})
    pdf = None
    if st.toggle("Prepare the report and the files", key="te_ready", help="This takes some seconds."):
        try:
            import terrain_pdf
            pdf = terrain_pdf.build(c, lines, gap, f, lake, wall, facts(c, lines, side), SOURCES, site, owner)
        except Exception as e:
            print("terrain pdf:", repr(e))
            st.caption("The PDF is not available right now; the Excel report still works.")
        downloads.buttons("terrain", name, downloads.excel(sheets), pdf)
        la = layers(c, lines, gap, lake, wall)
        a, b, d = st.columns(3)
        a.download_button("🗂️ Shapefiles (zip)", gis_files.shapefile(la), f"{name}_shapefiles.zip", "application/zip", key="te_shp", use_container_width=True)
        b.download_button("🗂️ GeoPackage", gis_files.geopackage(la), f"{name}.gpkg", "application/geopackage+sqlite3", key="te_gpkg", use_container_width=True)
        try:
            d.download_button("⛰️ Heights (GeoTIFF)", gis_files.geotiff(np.where(c["mask"], c["grid"].z, np.nan), *c["grid"].tif()), f"{name}_heights.tif", "image/tiff", key="te_tif", use_container_width=True)
        except te.NoTerrain as e:
            d.caption(str(e))
        st.caption("Shapefile and GeoPackage: longitude and latitude (WGS 84), with catchment, rivers, longest way, contour lines, point, lake and wall. GeoTIFF: heights inside the catchment. They open in QGIS, ArcGIS and Civil 3D.")
    st.caption("The map in the report has a legend, a north arrow, a scale bar and coordinates.")
    st.info(WARNING, icon="⚠️")
