"""Page 🚧 Canals and roads: draw a line, get the long section, cross-sections, cut and fill, canal size, culverts, quantities, cost and drawings.

The rules are in works.py, earthwork.py (levels, volumes) and canal.py (water).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

import canal as ca
import design as ds
import downloads
import earthwork as ew
import farm_map
import flood as fl
import gis_files as gf
import i18n
import measure_map
import terrain as te
import terrain_tab as tt
import works as wk

STEPS = ["✏️ Line and ground", "📏 Size", "📈 Levels", "🔪 Cross-sections", "🌊 Crossings", "🧾 Quantities and cost", "⬇️ Reports"]
WARNING = "Preliminary design for planning. Not for construction: levels must be measured in the field, the soil tested, and a licensed engineer must check and sign the design."
OPEN, SURVEY, FILE = "Open height data (free, points 30 m apart)", "My survey points (CSV)", "My height file (GeoTIFF)"
LEVEL = {"good": ("Good", ds.GREEN, "check_circle"), "look": ("Look at it", ds.AMBER, "visibility"), "bad": ("Change it", ds.RED, "error")}
PRICE_KEYS = {"clear": "Clear the strip, 1 m²", "strip": "Topsoil, 1 m³", "soil": "Dig earth, 1 m³", "rock": "Dig rock, 1 m³", "fill": "Fill and compact, 1 m³", "bring": "Bring earth, 1 m³", "away": "Carry earth away, 1 m³",
              "lining": "Lining, 1 m²", "drops": "One drop structure", "gravel": "Gravel, 1 m³", "pipe": "Concrete pipe, 1 m", "heads": "One head wall", "bridges": "One bridge"}
DEFAULTS = {"cw_kind": wk.CANAL, "cw_ground": OPEN, "cw_line": [], "cw_turn": False, "cw_system": list(ew.SYSTEMS)[0], "cw_asline": False, "cw_fall": 0.0, "cw_step": 20.0, "cw_q": 100.0, "cw_wall": "Clay loam",
            "cw_care": "Some grass and weeds", "cw_slope": .2, "cw_bed": 0.0, "cw_side": 0.0, "cw_bank": .5, "cw_deep": 0.0, "cw_drop": .5, "cw_width": 6.0, "cw_steep": 10.0, "cw_calm": 60.0, "cw_ditch": .4,
            "cw_gravel": 15.0, "cw_balance": True, "cw_nc": 1.0, "cw_nf": 1.5, "cw_lift": 0.0, "cw_need": 1.1, "cw_usable": 100.0, "cw_rock": 0.0, "cw_years": 25, "cw_rain": 0.0, "cw_cn": 80, "cw_owner": "", "cw_own": False, "cw_levels": [],
            "cw_other": 10.0, **{f"cw_c_{k}": 0.0 for k in PRICE_KEYS}}


@st.cache_resource(ttl=24 * 3600, show_spinner=False, max_entries=8)
def _land(line: tuple) -> te.Grid:
    return ew.around_line(list(line), tt._tile)


@st.cache_resource(ttl=24 * 3600, show_spinner=False, max_entries=8)
def _crossings(line: tuple, _g: te.Grid, name: str) -> list[dict]:
    return ew.crossings(_g, te.flow(_g.z), ew.route(list(line), 20))


@st.cache_data(ttl=24 * 3600, show_spinner=False, max_entries=20)
def _ground(line: tuple, step: float, _g: te.Grid, name: str, calm: float, wide: float, each: float) -> np.ndarray:
    return ew.from_grid(_g, ew.route(list(line), step), np.arange(-wide, wide + .1, each), calm)


def render(lat: float, lon: float, site: str) -> None:
    s = st.session_state
    for k, v in DEFAULTS.items():
        s[k] = s.get(k, v)
    site = site.strip() or f"Farm near {s.get('f_district', 'my farm')}"
    st.title("🚧 Canals and roads")
    st.caption("Draw a line on the map or load your survey. The app gives the long section, cross-sections, cut and fill, the size of the canal, culverts, quantities, cost and files for your surveyor.")
    steps = st.tabs(STEPS)
    with steps[0]:
        got = _line(lat, lon)
    with steps[1]:
        k = _size()
    if got is None or k is None:
        for t in steps[2:]:
            with t:
                st.info("First draw a line or load your survey in the first tab.")
        return
    try:
        w = wk.build(k, got["s"], got["offs"], got["z"], got["route"], got["grid"], got["cross"])
        climbs = w["canal"] and not k.own and w["mid"][-1] > w["mid"][0] + .05
        if climbs:
            with steps[0]:
                st.error(f"The ground at the end is {w['mid'][-1] - w['mid'][0]:.1f} m higher than at the start. Water does not climb. Turn the line around with the switch above, or draw another line that goes down.")
            for t in steps[2:]:
                with t:
                    st.info("The canal must go down. See the message in the first tab.")
            return
        with steps[4]:                                      # before the quantities, because the pipes are counted there
            _cross(w, got)
        with steps[0]:
            _first(w, got)
        with steps[2]:
            _levels(w, got)
        with steps[3]:
            _sections(w)
        with steps[5]:
            rows = _cost(w, got)
        with steps[6]:
            _reports(w, rows, site, got)
    except (ew.NoWork, ca.NoCanal, fl.NoFlood) as e:
        with steps[0]:
            st.error(str(e))


# ---------------- 1. line and ground ----------------
def _line(lat: float, lon: float) -> dict | None:
    s = st.session_state
    st.header("1. The line and its ground")
    a, b = st.columns(2)
    a.radio("What do you plan?", [wk.CANAL, wk.ROAD], horizontal=True, key="cw_kind")
    b.selectbox("Where do the heights come from?", [OPEN, SURVEY, FILE], key="cw_ground")
    points = own = None
    if s.cw_ground == OPEN:
        st.warning("Open heights are good for comparing routes, not for building: they can be wrong by some metres, and a canal needs centimetres. For quantities you can trust, measure the line and load the points here.")
    try:
        if s.cw_ground == SURVEY:
            points = _survey()
            if points is None:
                return None
        elif s.cw_ground == FILE:
            up = st.file_uploader("Height file (GeoTIFF)", type=["tif", "tiff"], key="cw_tif")
            if not up:
                st.info("Load a GeoTIFF with heights in metres (WGS 84 or UTM).")
                return None
            if up.size > 25_000_000:
                raise ValueError("The file is too big (25 MB maximum).")
            own = tt._own_grid(up.name, up.getvalue())
            h, w = own.shape
            lon, lat = (round(float(v), 5) for v in own.lonlat(h / 2, w / 2))
        if points and points["kind"] == "along":
            return _along(points)
        if points:
            lat, lon = round(float(np.mean(points["lat"])), 5), round(float(np.mean(points["lon"])), 5)
            st.checkbox("My points are the line: go through them in their order", key="cw_asline")
        line = [(float(x), float(y)) for x, y in zip(points["lon"], points["lat"])] if points and s.cw_asline else _drawn(lat, lon, points)
        if not line:
            st.info("Press the line button on the map (╱), touch the way of the canal or road from start to end, then touch the last point again.")
            return None
        c1, c2 = st.columns(2, vertical_alignment="bottom")
        c1.toggle("🔄 Turn the line around (start becomes end)", key="cw_turn")
        c2.number_input("Distance between two cross-sections (m)", min_value=5.0, max_value=100.0, step=5.0, key="cw_step")
        if s.cw_turn:
            line = line[::-1]
        return _from_line(tuple((round(x, 7), round(y, 7)) for x, y in line), points, own)
    except (ValueError, te.NoTerrain, ew.NoWork) as e:
        st.error(str(e))
    except Exception as e:                                  # internet: any problem of the height service
        print("works:", repr(e))
        st.error("The height data could not be read right now. Check the internet and try again.")
    return None


def _survey() -> dict | None:
    s = st.session_state
    st.caption("A table with names in the first line. Either **distance, height** (and **offset**: metres to the right, minus = left) from a levelling, or **easting, northing, height** from a GPS or total station.")
    a, b = st.columns(2, vertical_alignment="bottom")
    up = a.file_uploader("Survey points (CSV)", type=["csv", "txt"], key="cw_csv")
    b.selectbox("Map system of my points", list(ew.SYSTEMS), key="cw_system", help="Not needed for a table with distances.")
    example = "distance,offset,height\n0,0,1520.35\n0,-5,1520.90\n0,5,1519.70\n20,0,1520.10\n40,0,1519.86\n40,-5,1520.30\n40,5,1519.20\n60,0,1519.75\n"
    b.download_button("⬇️ Example file", example, "survey_example.csv", "text/csv", key="cw_example")
    if not up:
        return None
    if up.size > 5_000_000:
        raise ValueError("The file is too big (5 MB maximum).")
    p = ew.read_points(up.getvalue(), ew.SYSTEMS[s.cw_system])
    st.success(f"{len(p['z']):,} points read, heights {p['z'].min():,.2f} to {p['z'].max():,.2f} m." + (f" {p['bad']} lines without numbers were left out." if p["bad"] else ""))
    return p


def _along(p: dict) -> dict:
    s = st.session_state
    a, b = st.columns(2, vertical_alignment="bottom")
    a.number_input("Slope of the ground across the line (%, + falls to the right)", min_value=-100.0, max_value=100.0, step=1.0, key="cw_fall", help="Only used where you measured no points beside the line.")
    b.number_input("Distance between two cross-sections (m)", min_value=5.0, max_value=100.0, step=5.0, key="cw_step")
    if st.toggle("🔄 Turn the line around (start becomes end)", key="cw_turn"):
        p = {**p, "s": p["s"][-1] - p["s"], "off": -p["off"]}
        o = np.argsort(p["s"], kind="stable")
        p |= {"s": p["s"][o], "z": p["z"][o], "off": p["off"][o]}
    offs = np.unique(np.r_[np.arange(-30, 30.1, 2.5), p["off"][np.abs(p["off"]) <= 30]])
    at, z = ew.along(p, s.cw_step, offs, s.cw_fall)
    return {"s": at, "offs": offs, "z": z, "route": None, "grid": None, "cross": [], "line": None, "error": .05, "source": "Survey of the user (distances and heights)"}


def _drawn(lat: float, lon: float, points: dict | None) -> list:
    """The map; returns the last line drawn on it, or the one saved in the project."""
    s = st.session_state
    old = [tuple(p) for p in s.cw_line]
    if old:
        lat, lon = round(old[0][1], 5), round(old[0][0], 5)
    show = [{"name": "Line", "kind": "line", "ring": old, "m2": 0.0, "m": measure_map.line_m(old)}] if old else []
    s.setdefault("cw_centre", (lat, lon))
    if not old and points is not None or s.get("cw_from") != (lat, lon) and not old:
        s.cw_centre = (lat, lon)
    s.cw_from = (lat, lon)
    if farm_map.folium is None:
        st.info("The map is not available right now. Load your survey points instead.")
        return old
    new = [x for x in measure_map._draw(*s.cw_centre, f"cw{s.get('cw_ver', 0)}", True, show, 520) if x["kind"] == "line"]
    if new:
        s.cw_line = [list(p) for p in new[-1]["ring"]]
        s.cw_ver = s.get("cw_ver", 0) + 1                   # the drawn line becomes the saved line on a fresh map
        s.cw_centre = (round(new[-1]["ring"][0][1], 5), round(new[-1]["ring"][0][0], 5))
        st.rerun()

    def wipe():
        s.update(cw_line=[], cw_ver=s.get("cw_ver", 0) + 1)
    if old:
        st.button("🗑️ Remove the line and draw another one", key="cw_wipe", on_click=wipe)
    return old


def _from_line(line: tuple, points: dict | None, own) -> dict:
    s = st.session_state
    r = ew.route(list(line), s.cw_step)
    if points:
        offs = np.arange(-30, 30.1, 2.5)
        if s.cw_asline:
            at = np.array([np.argmin(np.hypot((r.lon - a) * 111320, (r.lat - b) * 111000)) for a, b in zip(points["lon"], points["lat"])])
            z = np.interp(r.s, r.s[at], points["z"])[:, None] - offs * s.cw_fall / 100
            st.number_input("Slope of the ground across the line (%, + falls to the right)", min_value=-100.0, max_value=100.0, step=1.0, key="cw_fall", help="Only used where you measured no points beside the line.")
        else:
            z = ew.from_points(points, r, offs)
        out = {"error": .05, "source": "Survey of the user"}
    else:
        name = getattr(s.get("cw_tif"), "name", "") if own else "open"
        with st.spinner("Reading the heights along the line…"):
            g = own or _land(line)
            wide, each = (30.0, max(min(g.size, 5.0), 1.0)) if own else (40.0, 10.0)
            each = wide / round(wide / each)
            z = _ground(line, s.cw_step, g, name, 0 if own else 100, wide, each)
        offs = np.arange(-wide, wide + .1, each)
        out = {"error": .3 if own else 2.0, "source": "Height file of the user" if own else te.SOURCE, "grid": g, "name": name}
    cross, g = [], out.get("grid")
    if g is None:
        try:
            g = _land(line)
        except Exception as e:                              # the survey is enough without the streams
            print("works streams:", repr(e))
    if g is not None:
        with st.spinner("Looking for streams that cross the line…"):
            cross = _crossings(line, g, out.get("name", "open"))
    return {"s": r.s, "offs": offs, "z": z, "route": r, "cross": cross, "line": line, **out, "grid": g}


def _first(w: dict, got: dict) -> None:
    g = w["mid"]
    v = w["vol"]
    fall = g[0] - g[-1]
    ds.kpis([("straighten", "Length", measure_map.length_text(float(w["s"][-1])), f"{len(w['s'])} cross-sections", ds.BLUE), ("trending_down" if fall >= 0 else "trending_up", "From start to end", f"{abs(fall):,.1f} m " + ("down" if fall >= 0 else "up"), f"Ground {g.min():,.1f}–{g.max():,.1f} m", ds.VIOLET),
             ("landscape", "Earth to dig", f"{v['cut_m3']:,.0f} m³", f"Earth to fill {v['fill_m3']:,.0f} m³", ds.AMBER), ("water", "Streams that cross", f"{len(w['cross'])}", "See the tab Crossings", ds.GREEN)])
    st.subheader("What this line tells you")
    ds.show(*(ds.row(what, f"{i18n.tr(why)} {i18n.tr('Next')}: {i18n.tr(nxt)}", LEVEL[state][0], LEVEL[state][1], LEVEL[state][2]) for state, what, why, nxt in wk.checks(w)))
    a, b, c, d = wk.doubt(w, got["error"])
    st.markdown(f"**{i18n.tr('How sure are the quantities?')}** " + i18n.tr(f"If the real ground is {got['error']:g} m lower or higher than these heights, the cut is {a:,.0f} to {b:,.0f} m³ and the fill {c:,.0f} to {d:,.0f} m³."))


# ---------------- 2. size ----------------
def _size() -> wk.Work | None:
    s = st.session_state
    canal = s.cw_kind == wk.CANAL
    if canal:
        st.header("2. Size of the canal")
        a, b, c = st.columns(3, vertical_alignment="bottom")
        a.number_input("Water to carry (litres per second)", min_value=1.0, max_value=20000.0, step=10.0, key="cw_q", help="From the page Irrigation design, or the flood of the page Terrain and catchment for a drain.")
        b.selectbox("Soil or wall of the canal", list(ca.WALLS), key="cw_wall")
        c.selectbox("How clean will it be?", list(ca.CARE), key="cw_care", disabled=s.cw_wall in ca.LINED)
        a, b, c = st.columns(3, vertical_alignment="bottom")
        a.number_input("Slope of the bed (%)", min_value=.01, max_value=10.0, step=.05, format="%.2f", key="cw_slope", help="0.1 % = 1 m down in 1 km. Earth canals often have 0.05 to 0.3 %.")
        b.number_input("Width of the bed (m, 0 = the app chooses)", min_value=0.0, max_value=20.0, step=.1, key="cw_bed")
        c.number_input("Sides: metres across for 1 m up (0 = usual for this soil)", min_value=0.0, max_value=4.0, step=.25, key="cw_side")
    else:
        st.header("2. Size of the road")
        a, b, c = st.columns(3, vertical_alignment="bottom")
        a.number_input("Width of the road (m)", min_value=2.5, max_value=15.0, step=.5, key="cw_width", help="Many feeder roads in Rwanda are planned with 6 m. Ask the district for the rule.")
        b.number_input("Steepest climb allowed (%)", min_value=1.0, max_value=20.0, step=.5, key="cw_steep", help="Ask the road authority for the limit of your type of road.")
        c.number_input("Gravel (cm)", min_value=0.0, max_value=40.0, step=1.0, key="cw_gravel")
        a, b, c = st.columns(3, vertical_alignment="bottom")
        a.number_input("Depth of the ditches (m, 0 = none)", min_value=0.0, max_value=1.5, step=.1, key="cw_ditch")
        b.number_input("Cut: metres across for 1 m up", min_value=.2, max_value=4.0, step=.1, key="cw_nc", help="Flatter for sand, steeper for rock. A soil test decides.")
        c.number_input("Round the road level over (m)", min_value=0.0, max_value=300.0, step=10.0, key="cw_calm")
    with st.expander("⚙️ Earth and levels"):
        a, b, c = st.columns(3, vertical_alignment="bottom")
        a.number_input("Fill: metres across for 1 m down", min_value=1.0, max_value=4.0, step=.1, key="cw_nf")
        b.number_input("Earth to dig for 1 m³ of compacted fill (m³)", min_value=.8, max_value=1.5, step=.05, key="cw_need")
        c.number_input("Share of the cut that is good for fill (%)", min_value=0.0, max_value=100.0, step=10.0, key="cw_usable")
        a, b, c = st.columns(3, vertical_alignment="bottom")
        a.number_input("Share of the cut that is rock (%)", min_value=0.0, max_value=100.0, step=5.0, key="cw_rock")
        b.number_input("Lift (+) or lower (−) the whole line (m)", min_value=-20.0, max_value=20.0, step=.1, key="cw_lift")
        if canal:
            c.number_input("Bed under the ground (m, 0 = as deep as the water)", min_value=0.0, max_value=5.0, step=.1, key="cw_deep")
            a, b, _ = st.columns(3, vertical_alignment="bottom")
            a.number_input("Height of one drop structure (m)", min_value=.2, max_value=3.0, step=.1, key="cw_drop")
            b.number_input("Top width of the banks (m)", min_value=.2, max_value=4.0, step=.1, key="cw_bank")
        else:
            c.toggle("Balance cut and fill", key="cw_balance")
    k = wk.Work(kind=s.cw_kind, q=s.cw_q / 1000, wall=s.cw_wall, care=s.cw_care, slope=s.cw_slope / 100, bed=s.cw_bed, side=s.cw_side, bank=s.cw_bank, deep=s.cw_deep, drop=s.cw_drop, width=s.cw_width, steepest=s.cw_steep / 100,
                calm=s.cw_calm, ditch=s.cw_ditch, gravel=s.cw_gravel / 100, level=s.cw_balance, nc=s.cw_nc, nf=s.cw_nf, lift=s.cw_lift, need=s.cw_need, usable=s.cw_usable / 100, rock=s.cw_rock / 100,
                own=[tuple(x) for x in s.get("cw_levels") or []] if s.get("cw_own") else [])
    if not canal:
        st.caption("In a cut the road gets a ditch on that side. The gravel is counted on the full width.")
        return k
    try:
        c = wk.water(k)
    except ca.NoCanal as e:
        st.error(str(e))
        return None
    ds.kpis([("water", "Water depth", f"{100 * c['y']:.0f} cm", f"Canal depth with freeboard {100 * c['high']:.0f} cm", ds.BLUE), ("width", "Bed and top width", f"{c['b']:.1f} m / {c['b'] + 2 * c['z'] * c['high']:.1f} m", f"Sides {c['z']:g} across for 1 up", ds.GREEN),
             ("speed", "Speed of the water", f"{c['v']:.2f} m/s", f"This wall holds {c['v_max']:.1f} m/s", ds.RED if c["v"] > c["v_max"] else ds.AMBER), ("waves", "Froude number", f"{c['froude']:.2f}", "Calm water is under 0.8", ds.VIOLET)])
    ds.show(*(ds.row(what, f"{i18n.tr(why)} {i18n.tr('Next')}: {i18n.tr(nxt)}", *LEVEL[state]) for state, what, why, nxt in ca.checks(c, c["v_max"], None)))
    slopes = [x for x in (.05, .1, .2, .3, .5, 1.0) if x]
    rows = []
    for x in slopes:
        q = wk.water(wk.Work(**{**k.__dict__, "slope": x / 100}))
        rows.append({"Slope of the bed (%)": x, "Bed width (m)": q["b"], "Water depth (m)": round(q["y"], 2), "Speed (m/s)": round(q["v"], 2), "This wall holds it": i18n.tr("yes" if q["v"] <= q["v_max"] else "no")})
    st.subheader("The same water with other slopes")
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    return k


# ---------------- 3. levels ----------------
def _levels(w: dict, got: dict) -> None:
    import works_draw as dr
    s = st.session_state
    st.header("3. The long section")
    st.image(dr.picture(dr.long_section, w, size=(10.5, 4.8)), use_container_width=True)
    st.caption("Heights are drawn larger than lengths. Blue arrows: a stream crosses here.")
    d = w["mid"] - w["level"]
    a, b = int(np.argmax(d)), int(np.argmin(d))
    ds.kpis([("arrow_downward", "Deepest cut", f"{max(d[a], 0):.1f} m", f"At {w['s'][a]:,.0f} m", ds.AMBER), ("arrow_upward", "Highest fill", f"{max(-d[b], 0):.1f} m", f"At {w['s'][b]:,.0f} m", ds.GREEN),
             ("stairs", "Drop structures", f"{sum(round(x['m'] / w['k'].drop) for x in w['drops'])}", f"{w['k'].drop:g} m each", ds.BLUE) if w["canal"] else ("trending_up", "Steepest climb", f"{100 * np.abs(ew.grades(w['s'], w['level'])).max():.1f} %", "Of the road", ds.BLUE),
             ("balance", "Earth left over", f"{w['vol']['haul'][-1]:+,.0f} m³", "Plus = too much, minus = missing", ds.VIOLET)])
    if st.toggle("✍️ Write my own levels", key="cw_own", help="The line goes straight between your levels."):
        if not s.get("cw_start"):
            i = sorted({int(x) for x in np.linspace(0, len(w["s"]) - 1, 8)})
            s.cw_start = [list(x) for x in s.get("cw_levels") or [(round(float(w["s"][j]), 1), round(float(w["level"][j]), 2)) for j in i]]
        t = st.data_editor(pd.DataFrame(s.cw_start, columns=["Distance (m)", "Level (m)"]), num_rows="dynamic", use_container_width=True, key="cw_edit")
        new = [[float(x), float(y)] for x, y in t.dropna().to_numpy()]
        if new != (s.get("cw_levels") or []):
            s.cw_levels = new
            st.rerun()
        if len(new) < 2:
            st.warning("Write at least two levels.")
    else:
        s.cw_start = None
    st.subheader("Where the earth goes")
    st.image(dr.picture(dr.haul, w, size=(10.5, 2.7), rect=(.08, .2, .9, .74)), use_container_width=True)
    st.caption("Where the curve climbs, earth is left over; where it falls, earth is used. Between two places with the same height, cut and fill are equal: earth is only moved between them.")
    st.info(WARNING, icon="⚠️")


# ---------------- 4. sections ----------------
def _sections(w: dict) -> None:
    import works_draw as dr
    st.header("4. Cross-sections")
    n = len(w["s"])
    names = [f"{x:,.0f} m" for x in w["s"]]
    big = int(np.argmax(w["sec"]["cut"] + w["sec"]["fill"]))
    pick = st.select_slider("Place along the line", list(range(n)), value=big, format_func=lambda i: names[i], key=f"cw_at_{n}_{w['s'][-1]:.0f}")
    st.image(dr.picture(dr.cross, w, pick, size=(9, 3.8), rect=(.07, .1, .91, .78)), use_container_width=True)
    st.caption("You look along the line towards its end. Brown: ground. Red: finished work. Orange: cut. Green: fill.")
    st.dataframe(pd.DataFrame(wk.setting_out(w)), hide_index=True, use_container_width=True)
    if w["sec"]["open"]:
        st.warning("An empty edge means: the slope does not reach the ground inside the measured strip.")


# ---------------- 5. crossings ----------------
def _cross(w: dict, got: dict) -> None:
    s = st.session_state
    st.header("5. Streams and wet valleys")
    if got["route"] is None:
        st.info("Your table has distances but no places on the map, so the app cannot look for streams. Note them in the field: every stream needs a pipe or a bridge.")
        return
    if got["grid"] is None:
        st.info("The height data for streams could not be read right now.")
        return
    if not w["cross"]:
        st.success("No stream with more than 3 hectares of land above it crosses the line. Small ditches are not seen: walk along the line after rain.")
        return
    a, b, c = st.columns(3, vertical_alignment="bottom")
    a.selectbox("How rare is the storm?", fl.PERIODS, format_func=lambda y: f"Once in {y} years (on average)", key="cw_years")
    b.number_input("My own rain of 24 hours (mm, 0 = use the app's value)", min_value=0.0, max_value=600.0, step=5.0, key="cw_rain")
    c.slider("How much the land lets rain run off (curve number)", 40, 98, key="cw_cn", help="55 dense forest, 75 pasture or terraces, 80 to 88 fields without terraces, 92 town. See the page Terrain and catchment.")
    r = got["route"]
    la, lo = float(r.lat.mean()), float(r.lon.mean())
    try:
        with st.spinner("Reading 40 years of rain…"):
            yearly = tt._yearly(round(la, 2), round(lo, 2))
    except Exception as e:
        print("works rain:", repr(e))
        yearly = None
    near = fl.near_station(la, lo)
    p24 = s.cw_rain or max([fl.rain24(yearly, s.cw_years)] if yearly else [0] + ([fl.station_rain(near[2], s.cw_years)] if near else []))
    if near and yearly and not s.cw_rain:
        p24 = max(p24, fl.station_rain(near[2], s.cw_years))
    if not p24:
        st.warning("The rain service is not answering. Write your own rain of 24 hours to go on.")
        return
    w["cross"] = wk.culverts(w, p24, fl.ZONES[tt._zone(la, lo)], s.cw_cn)
    w["p24"] = p24
    st.caption(f"Rain of 24 hours: {p24:.0f} mm.")
    rows = [{"Distance (m)": round(c["s"]), "Land above (ha)": round(c["m2"] / 1e4, 1), "Highest flow (m³/s)": round(c["q"], 2), "Pipes": f"{c['n']} × {c['d']:g} m" if c["n"] else i18n.tr("bridge or box"), "Length (m)": c["long"] if c["n"] else None,
             "Level over the ground (m)": round(c["room"], 1), "Needed over the ground (m)": round(c["need"], 1) if c["need"] else None} for c in w["cross"]]
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    big = [c for c in w["cross"] if not c["n"]]
    out = []
    if big:
        c = max(big, key=lambda x: x["q"])
        out.append(ds.row(f"Streams too large for pipes: {len(big)}", i18n.tr(f"The largest brings {c['q']:,.0f} m³/s at {c['s']:,.0f} m.") + " " + i18n.tr("A pipe that is too small becomes a dam and the flood takes the road or canal away. Next: move the line, or plan a bridge with an engineer."), "Bridge", ds.RED, "error"))
    low = [c for c in w["cross"] if c["n"] and c["room"] < c["need"] - .05]
    if low and not w["canal"]:
        out.append(ds.row(f"Crossings where the road is too low for its pipe: {len(low)}", i18n.tr("The pipe needs its own height and 50 cm of earth on top, or trucks break it. Next: lift the road there with your own levels, or dig the outlet deeper downstream."), "Look at it", ds.AMBER, "visibility"))
    if w["canal"]:
        out.append(ds.row("Never let a stream flow into the canal", i18n.tr("It brings mud and breaks the banks. Next: lead each stream under the canal in a pipe, or the canal over the stream in an aqueduct."), "Look at it", ds.AMBER, "visibility"))
    if any(c["more"] for c in w["cross"]):
        out.append(ds.row("Some streams come from outside this map", i18n.tr("Their land and flood are larger than shown. Next: open the page Terrain and catchment and touch the stream there."), "Look at it", ds.AMBER, "visibility"))
    if out:
        ds.show(*out)
    st.caption("Pipes: round concrete, head wall with square edge, water in front up to 1.2 times the diameter (FHWA HDS-5, chart 1). The pipe must fall about 1 % and its end must be free.")
    st.info(WARNING, icon="⚠️")


# ---------------- 6. quantities ----------------
def _cost(w: dict, got: dict) -> pd.DataFrame:
    s = st.session_state
    st.header("6. Quantities and cost")
    rows = wk.quantities(w)
    with st.expander("💲 Prices: write your local prices", expanded=True):
        st.caption("All prices start at zero, because prices from another place would only mislead. Ask two or three contractors.")
        cols, seen = st.columns(3), []
        for r in rows:
            k = "pipe" if r["key"].startswith("pipe") else r["key"]
            if k not in seen:
                cols[len(seen) % 3].number_input(PRICE_KEYS[k], min_value=0.0, step=100.0, key=f"cw_c_{k}")
                seen.append(k)
        cols[len(seen) % 3].number_input("For surprises (%)", min_value=0.0, max_value=50.0, step=5.0, key="cw_other")
    out = []
    for i, r in enumerate(rows, 1):
        dia = float(r["key"][4:]) if r["key"].startswith("pipe") else 0
        p = s[f"cw_c_{'pipe' if dia else r['key']}"]
        out.append({"No.": i, "Item": i18n.tr(r["item"]), "Unit": i18n.tr(r["unit"]), "Quantity": round(r["n"], 1), "Price": p, "Cost": round(r["n"] * p)})
    t = pd.DataFrame(out)
    st.dataframe(t, hide_index=True, use_container_width=True)
    total = float(t["Cost"].sum())
    miss = int((t["Price"] == 0).sum())
    if total:
        full = total * (1 + s.cw_other / 100)
        ds.kpis([("payments", "Cost", f"{full:,.0f}", f"With {s.cw_other:.0f} % for surprises", ds.GREEN), ("straighten", "For each metre", f"{full / w['s'][-1]:,.0f}", "Of the line", ds.BLUE)])
    if miss:
        st.warning(f"Items without a price: {miss}. The cost is not complete.")
    st.caption("All pipes use one price for each metre: write the price of your most used size. Not included: land, moving houses and power lines, design, supervision, tax and transport of machines.")
    if got["error"] >= 1:
        st.warning("These quantities come from open heights. Use them to compare routes, not to sign a contract.")
    st.info(WARNING, icon="⚠️")
    return t


# ---------------- 7. reports ----------------
def _reports(w: dict, boq: pd.DataFrame, site: str, got: dict) -> None:
    st.header("7. Drawings, tables and files")
    owner = st.text_input("Prepared for (name on the report)", key="cw_owner", max_chars=60)
    name = f"{'canal' if w['canal'] else 'road'}_{''.join(x if x.isalnum() else '_' for x in site)}"
    st.dataframe(pd.DataFrame(wk.steps(w), columns=["Step", "Formula", "With your numbers", "Answer"]), hide_index=True, use_container_width=True)
    with st.expander("📚 Methods, sources and limits"):
        for t in SOURCES:
            st.markdown("- " + i18n.tr(t))
    out = pd.DataFrame(wk.setting_out(w))
    if st.toggle("Prepare the report and the files", key="cw_ready", help="This takes some seconds."):
        sheets = {"Quantities": boq, "Stations": out, "Every step": pd.DataFrame(wk.steps(w), columns=["Step", "Formula", "With your numbers", "Answer"]),
                  "Checks": pd.DataFrame([{"What": i18n.tr(a), "Why": i18n.tr(b), "Next": i18n.tr(c)} for _, a, b, c in wk.checks(w)]),
                  "Sources": pd.DataFrame({"Methods, sources and limits": [*SOURCES, f"Heights: {got['source']}", WARNING]})}
        if w["cross"] and "q" in w["cross"][0]:
            sheets["Crossings"] = pd.DataFrame([{"Distance (m)": round(c["s"]), "Latitude": round(c["lat"], 6), "Longitude": round(c["lon"], 6), "Land above (ha)": round(c["m2"] / 1e4, 1), "Highest flow (m³/s)": round(c["q"], 2), "Number of pipes": c["n"], "Diameter (m)": c["d"]} for c in w["cross"]])
        pdf = None
        try:
            import works_pdf
            pdf = works_pdf.build(w, boq, site, owner, got["source"], SOURCES)
        except Exception as e:
            print("works pdf:", repr(e))
            st.caption("The PDF is not available right now; the Excel report still works.")
        downloads.buttons("works", name, downloads.excel(sheets), pdf)
        a, b, c = st.columns(3)
        a.download_button("📋 Table for the field (CSV)", out.to_csv(index=False).encode("utf-8-sig"), f"{name}_stations.csv", "text/csv", key="cw_out", use_container_width=True)
        if w["route"] is not None:
            import works_draw as dr
            b.download_button("📐 Plan in 3D (DXF)", dr.dxf(w), f"{name}.dxf", "application/dxf", key="cw_dxf", use_container_width=True)
            la = layers(w)
            c.download_button("🗂️ Shapefiles (zip)", gf.shapefile(la), f"{name}_shapefiles.zip", "application/zip", key="cw_shp", use_container_width=True)
            a.download_button("🗂️ GeoPackage", gf.geopackage(la), f"{name}.gpkg", "application/geopackage+sqlite3", key="cw_gpkg", use_container_width=True)
            st.caption(f"DXF and the table: UTM metres, EPSG:{w['epsg']}. Shapefile and GeoPackage: longitude and latitude (WGS 84).")
    st.info(WARNING, icon="⚠️")


def layers(w: dict) -> dict:
    r, side = w["route"], w["sec"]["sides"]
    edges = []
    for name, sign in (("left", -1), ("right", 1)):
        reach = np.nan_to_num(side[name]["reach"], nan=float(w["sec"]["o"][-1]))
        lon, lat = ew.spread(r, np.array([0.0, 1.0]))
        edges.append([(float(a + sign * d * (b - a)), float(p + sign * d * (q - p))) for (a, b), (p, q), d in zip(lon, lat, reach)])
    return {"line": [{"type": "LineString", "xy": list(zip(r.lon.tolist(), r.lat.tolist())), "props": {"kind": "canal" if w["canal"] else "road", "length_m": round(r.length, 1), "cut_m3": round(w["vol"]["cut_m3"]), "fill_m3": round(w["vol"]["fill_m3"])}}],
            "work_area": [{"type": "Polygon", "xy": [*edges[0], *edges[1][::-1]], "props": {"name": "land needed"}}],
            "stations": [{"type": "Point", "xy": [(float(a), float(b))], "props": {"distance_m": round(float(d), 1), "ground_m": round(float(g), 2), "design_m": round(float(q), 2)}} for a, b, d, g, q in zip(r.lon, r.lat, w["s"], w["mid"], w["level"])],
            "crossings": [{"type": "Point", "xy": [(c["lon"], c["lat"])], "props": {"distance_m": round(c["s"]), "land_ha": round(c["m2"] / 1e4, 1), "flow_m3s": round(c.get("q", 0), 2), "pipes": c.get("n", 0), "diam_m": c.get("d", 0.0)}} for c in w["cross"]]}


SOURCES = ("Volumes: average end area, V = (A1 + A2) ÷ 2 × L. The areas are counted every 5 cm across the line.",
           "Canal: Manning formula. Highest speeds, side slopes, roughness, freeboard and water losses: FAO, Simple methods for aquaculture, chapter 8, tables 34, 35 and 37. Its two worked examples (300 l/s and 1.5 m³/s) come out the same here.",
           "Road level: never steeper than your limit and as near to the ground as possible, then rounded. Curves in plan, sight distance, and camber are not designed.",
           "Pipes: FHWA HDS-5, inlet control, round concrete pipe with head wall. Floods: SCS method with TRRL rain for East Africa, as on the page Terrain and catchment.",
           "Not included: stability of slopes, swelling clay, ground water, soil tests, pavement design, bends of the canal.")
