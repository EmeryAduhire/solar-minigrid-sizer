"""Where a farm in Malawi can get water: rivers, lakes, wells and underground water, and which irrigation fits.

Stored in the app, so it works without any online service:
- malawi_water.json.gz        rivers, lakes, wells, springs, dams (c) OpenStreetMap contributors, ODbL
- malawi_groundwater.png      groundwater classes, changed from the Africa Groundwater Atlas, British Geological Survey, CC BY-SA
"""
from __future__ import annotations

import gzip
import json
import math
import pathlib

import streamlit as st

HERE = pathlib.Path(__file__).parent
WEST, SOUTH, EAST, NORTH = 32.6, -17.2, 36.0, -9.3            # edges of the groundwater picture (web mercator)
KM = 10                                                         # how far to look for water
BLUE, DRY, WELL = "#1f78d1", "#7fb2e5", "#0aa5c9"

# pixel value -> class. Depth and yield: Africa Groundwater Atlas, Hydrogeology of Malawi (Chavula 2012)
GROUND = {
    1: {"name": "Sand, silt and clay of the valleys and lake shore", "chance": "Good", "rgb": (0, 90, 200), "level": 10,
        "text": "Water is usually 5–10 m below the ground and boreholes are about 60 m deep. Some give a lot of water "
                "(average 15 litres a second in studies), but a small farm borehole can give much less. The water can be salty: test it."},
    2: {"name": "Sandy rock", "chance": "Medium to good", "rgb": (60, 160, 200), "level": None,
        "text": "It can hold a useful amount of water, but there are few studies of it in Malawi."},
    3: {"name": "Volcanic rock", "chance": "Medium", "rgb": (140, 190, 150), "level": None,
        "text": "Water is found in cracks, so one borehole can be good and the next one dry."},
    4: {"name": "Old hard rock with a weathered layer", "chance": "Low to medium", "rgb": (225, 190, 110), "level": 25,
        "text": "Water is usually 15–25 m below the ground, boreholes are 45–50 m deep and give about 1–2 litres a second. "
                "That suits drip irrigation on a small field."},
    5: {"name": "Cracked sedimentary rock", "chance": "Low to medium", "rgb": (235, 160, 90), "level": None,
        "text": "Water is found in cracks, so the result changes from place to place."},
    6: {"name": "Hard rock such as granite", "chance": "Low", "rgb": (200, 100, 80), "level": None,
        "text": "It holds little water. Look for a river, a spring or a small dam first."},
}
WET_FEET = {"Rice"}
CLOSE_CROPS = {"Pasture / fodder", "Groundnuts", "Irish potatoes", "Beans", "Soya beans", "Tea", "Sugar cane"}


# ---------------- data ----------------
@st.cache_resource(show_spinner=False)
def _data() -> dict:
    return json.loads(gzip.decompress((HERE / "malawi_water.json.gz").read_bytes()))


@st.cache_resource(show_spinner=False)
def _picture():
    from PIL import Image
    return Image.open(HERE / "malawi_groundwater.png").copy()


def _my(lat: float) -> float:
    return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def ground(lat: float, lon: float) -> dict | None:
    """Groundwater class at a place; None outside the map or on a lake."""
    im = _picture()
    x = int((lon - WEST) / (EAST - WEST) * im.width)
    y = int((_my(NORTH) - _my(lat)) / (_my(NORTH) - _my(SOUTH)) * im.height)
    for r in range(0, 13, 2):                    # a town on the shore can fall on the lake: look up to about 4 km around
        for dx, dy in ((0, 0),) if r == 0 else ((-r, 0), (r, 0), (0, r), (0, -r), (-r, r), (r, r), (-r, -r), (r, -r)):
            if 0 <= x + dx < im.width and 0 <= y + dy < im.height:
                g = GROUND.get(im.getpixel((x + dx, y + dy)))
                if g:
                    return g
    return None


def ground_image():
    """Coloured picture for the maps, and its edges [[south, west], [north, east]]."""
    import numpy as np
    a = np.array(_picture())
    out = np.zeros((*a.shape, 4), dtype="uint8")
    for k, g in GROUND.items():
        out[a == k] = (*g["rgb"], 255)
    return out, [[SOUTH, WEST], [NORTH, EAST]]


def _inside(p: list) -> bool:
    """Is (0,0) inside the closed shape p?"""
    hit = False
    for (x1, y1), (x2, y2) in zip(p, p[1:] + p[:1]):
        if (y1 > 0) != (y2 > 0) and x1 + (0 - y1) / (y2 - y1) * (x2 - x1) > 0:
            hit = not hit
    return hit


def _near_point(p: list) -> tuple[float, float, float]:
    """(distance, x, y) of the point of the line p closest to (0,0)."""
    best = (math.hypot(*p[0]), *p[0])
    for (ax, ay), (bx, by) in zip(p, p[1:]):
        dx, dy = bx - ax, by - ay
        n = dx * dx + dy * dy
        t = 0 if n == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / n))
        x, y = ax + t * dx, ay + t * dy
        best = min(best, (math.hypot(x, y), x, y))
    return best


@st.cache_data(show_spinner=False, max_entries=300)
def near(lat: float, lon: float, km: float = KM) -> list[dict]:
    """Water around the farm, nearest first: kind, name, m, side, at (lat, lon), line, dry."""
    kx, ky = 111320 * math.cos(math.radians(lat)), 110574
    dlat, dlon = km * 1000 / ky, km * 1000 / kx
    out = []
    for w in _data()["items"]:
        s, we, n, e = w["b"]
        if s > (lat + dlat) * 1e4 or n < (lat - dlat) * 1e4 or we > (lon + dlon) * 1e4 or e < (lon - dlon) * 1e4:
            continue
        pts = [(a / 1e4, b / 1e4) for a, b in w["p"]]
        xy = [((b - lon) * kx, (a - lat) * ky) for a, b in pts]
        d, x, y = _near_point(xy)
        if w["k"] == "Lake or pond" and len(xy) > 3 and _inside(xy):
            d = x = y = 0.0
        if d <= km * 1000:
            side = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"][
                round(math.degrees(math.atan2(x, y)) / 45) % 8]
            out.append({"kind": w["k"], "name": w.get("n", ""), "dry": bool(w.get("d")), "m": d, "side": side,
                        "at": (lat + y / ky, lon + x / kx), "line": pts})
    return sorted(out, key=lambda o: o["m"])


def best_of_each(found: list[dict]) -> list[dict]:
    """The nearest place of each kind; for rivers also the nearest one that is not marked as dry part of the year."""
    out, seen = [], set()
    for f in found:
        key = (f["kind"], f["dry"])
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out


def far(m: float) -> str:
    return "here" if m < 1 else f"{m / 1000:.1f} km" if m >= 950 else f"{max(10, round(m, -1)):.0f} m"


# ---------------- advice ----------------
def advice(crop: str, source: str, slope: float, distance: float | None, guess: bool = False) -> tuple[str, list[str]]:
    """Irrigation method that fits, with the reasons. Simple rules used in small-farm irrigation."""
    borehole = source == "borehole"
    flat, close = slope <= 2, distance is not None and distance <= 300
    if crop in WET_FEET:
        why = ["Rice grows best in level fields with standing water."]
        if borehole or not flat:
            why.append("But it needs a lot of water and flat land. With a borehole or on a slope, choose another crop if you can.")
        return "Furrow / flood", why
    if borehole:
        why = ["A borehole gives limited water, and drip wastes the least."]
        if crop in CLOSE_CROPS:
            why.append("For plants that grow close together, put the drip lines close together, or use a small sprinkler if the borehole is strong.")
        return "Drip", why
    if crop in CLOSE_CROPS:
        why = [f"{crop.split(' (')[0]} covers the whole ground, and sprinklers water all of it evenly."]
        why.append("Water early in the morning, when there is little wind." if slope <= 8 else
                   "On this slope use small, gentle sprinklers so that water does not run off.")
        return "Sprinkler", why
    if flat and close and crop in ("Maize", "Cotton", "Sorghum", "Tobacco", "Sweet potatoes", "Cassava"):
        return "Furrow / flood", ["The land is almost flat and the water is close, so furrows are the cheapest to build.",
                                  "Furrows use about 50 % more water than drip. If the river gets low, change to drip.",
                                  "On sandy soil do not use furrows, because the water sinks before it reaches the end."]
    why = ["Drip gives water at each plant and wastes the least, so the pump and panels can be smaller."]
    if slope > 2:
        why.append("I assume a slope of 3 %, where water in furrows can run off and take soil with it. Draw your field to get its real slope."
                   if guess else f"The land slopes about {slope:g} %, and water in furrows would run off and take soil with it.")
    if distance is not None and distance > 300:
        why.append("The water is far, so every litre you save makes the pipe and pump cheaper.")
    return "Drip", why


def _use(method: str, lift: float | None, flow: float | None) -> None:
    s = st.session_state
    s.fm_method = method
    if lift:
        s.fm_head = float(min(300.0, max(1.0, lift)))
    if flow is not None:
        s.fm_flow = flow
    s.wp_used = method


def _named(o: dict) -> str:
    """'River Shire', but not 'River Mzimba River'."""
    n, k = o["name"], o["kind"].split(" or ")[0]
    return o["kind"] if not n else n if any(x in n.lower() for x in (k.lower(), "dam", "reservoir", "pond", "borehole", "spring", "water")) else f"{k} {n}"


def _label(o: dict) -> str:
    return f"{_named(o)} – {far(o['m'])}" + (f" {o['side']}" if o["m"] >= 1 else "")


def render(lat: float, lon: float, heights, tank_m: float) -> str:
    """Draws the section; returns a short text for the AI."""
    s = st.session_state
    st.subheader("💧 Where can I get water?")
    try:
        found = best_of_each(near(round(lat, 4), round(lon, 4)))
    except Exception as e:
        print("water places:", repr(e))
        found = []
    g = ground(lat, lon)
    c1, c2 = st.columns([3, 2])
    with c1:
        if found:
            import pandas as pd
            st.dataframe(pd.DataFrame([{"Water": _named(o) + (" (often dry)" if o["dry"] else ""),
                                        "Distance": far(o["m"]) + (f" {o['side']}" if o["m"] >= 1 else "")} for o in found]),
                         hide_index=True, use_container_width=True)
        else:
            st.info(f"No river, lake or well is on the map within {KM} km. Small ones may be missing, so ask local people.")
    with c2:
        if g:
            {"Good": st.success, "Low": st.error}.get(g["chance"], st.info)(
                f"**Underground water: {g['chance'].lower()} chance**\n\n{g['name']}. {g['text']}")
        else:
            st.info("**Underground water:** no information at this place.")
    options = ["I have not decided yet"] + [_label(o) for o in found] + ["Underground water (new borehole)"]
    if s.get("wp_source") not in options:
        s.wp_source = options[0]
    pick = st.selectbox("Which water will you use?", options, key="wp_source")
    text = "Water on the map near the farm: " + ("; ".join(_label(o) + (" (often dry)" if o["dry"] else "") for o in found) or "none")
    if g:
        text += f". Underground water: {g['chance'].lower()} chance, {g['name']}. {g['text']}"
    if pick != options[0]:
        o = found[options.index(pick) - 1] if pick != options[-1] else None
        method, why = advice(s.get("fm_crop", ""), "borehole" if o is None or o["kind"] == "Well or borehole" else "surface",
                             float(s.get("fm_slope", 3.0)), o["m"] if o else None,
                             guess=not s.get("fm_sig") and s.get("fm_slope", 3.0) == 3.0)
        extra = tank_m if method != "Furrow / flood" else 0.0
        lift, flow = None, 0.0
        if o is None:
            if g and g["level"]:
                lift = round(g["level"] * 1.1 + extra)
                flow = 3.6 if g["level"] == 25 else 0.0
        elif o["kind"] != "Well or borehole":
            try:
                h = heights(((round(lat, 5), round(lon, 5)), (round(o["at"][0], 5), round(o["at"][1], 5))))
                lift = max(1.0, round(max(0.0, h[0] - h[1]) * 1.1 + extra))
            except Exception as e:
                print("water heights:", repr(e))
        st.success(f"**Irrigation that fits {s.get('fm_crop', 'your crop').split(' (')[0].lower()}: {method}**\n\n" + "\n".join(f"- {w}" for w in why))
        notes = []
        if o is None:
            if lift:
                notes.append(f"Usual water depth here is up to {g['level']} m, so the pump lifts about {lift:.0f} m"
                             + (f", with {extra:.0f} m for a raised tank." if extra else "."))
            if flow:
                notes.append("I count 1 litre a second (3.6 m³ an hour), the low end for this rock.")
            notes.append("A borehole can be dry or salty. Ask for a groundwater survey first, and a pumping test before you buy the pump.")
        elif o["kind"] == "Well or borehole":
            notes.append("Ask who owns it and how much water it gives. A well for drinking water must not be used for irrigation without agreement.")
        else:
            if lift:
                notes.append(f"From the height map the pump lifts about {lift:.0f} m"
                             + (f", with {extra:.0f} m for a raised tank" if extra else "") + ". It can be wrong by several metres, so measure it.")
            if o["m"] < 1:
                notes.append("The position used is on the water. Draw your field on the map, or paste its position, to get the real distance and height.")
            if o["m"] > 1000:
                notes.append(f"The water is {far(o['m'])} away. A long pipe costs a lot, so compare it with a borehole.")
            if o["dry"]:
                notes.append("This river is marked as dry in part of the year. Check it in September and October.")
            notes.append("Measure the water in the driest month, and keep crops some metres away from the bank.")
        notes.append("Ask the water office if you need a permit.")
        st.markdown("\n".join(f"- {n}" for n in notes))
        st.button(f"✅ Use {method.lower()}" + (f" and {lift:.0f} m lift" if lift else "") + " in my plan", on_click=_use,
                  args=(method, lift, flow), type="primary")
        if s.pop("wp_used", None):
            st.toast("Your plan is updated below.", icon="✅")
        text += f". The farmer is looking at: {pick}. The app suggests {method}."
    st.caption(f"Rivers, lakes and wells within {KM} km: © OpenStreetMap contributors; many small ones are missing. Underground water: changed from "
               "the [Africa Groundwater Atlas](https://www.bgs.ac.uk/africagroundwateratlas), British Geological Survey © UKRI "
               "([CC BY-SA](https://creativecommons.org/licenses/by-sa/3.0/)), a very general map: it shows a chance, not a sure place to drill.")
    return text


# ---------------- maps ----------------
def add_to(m, folium, lat: float, lon: float) -> None:
    """Adds the water layers to a folium map."""
    fg = folium.FeatureGroup(name="Water: rivers, lakes, wells")
    for o in near(round(lat, 4), round(lon, 4)):
        tip = _named(o) + (" (dry part of the year)" if o["dry"] else "")
        if o["kind"] == "Lake or pond" and len(o["line"]) > 3:
            folium.Polygon(o["line"], color=BLUE, weight=2, fill=True, fill_opacity=.35, tooltip=tip).add_to(fg)
        elif len(o["line"]) > 1:
            folium.PolyLine(o["line"], color=DRY if o["dry"] else BLUE, weight=4, tooltip=tip,
                            dash_array="6 8" if o["dry"] else None).add_to(fg)
        else:
            folium.Marker(o["line"][0], tooltip=tip, icon=folium.DivIcon(
                html="<div style='font-size:22px;line-height:22px'>💧</div>", icon_size=(22, 22), icon_anchor=(11, 20))).add_to(fg)
    fg.add_to(m)
    img, edges = ground_image()
    folium.raster_layers.ImageOverlay(img, edges, name="Chance of underground water", opacity=.45, mercator_project=False,
                                      show=False, attr="Africa Groundwater Atlas, BGS © UKRI, CC BY-SA").add_to(m)


def legend() -> str:
    """HTML legend of the groundwater classes, best first."""
    return "<div style='display:flex;flex-wrap:wrap;gap:4px 14px;font-size:.85rem'>" + "".join(
        f"<span><span style='display:inline-block;width:12px;height:12px;border-radius:3px;background:rgb{g['rgb']};margin-right:5px'>"
        f"</span>{g['chance']}: {g['name'].lower()}</span>" for g in GROUND.values()) + "</div>"
