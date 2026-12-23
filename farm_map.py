"""Farm map: satellite, terrain and street layers; draw or upload parcels; land height; what is nearby."""
from __future__ import annotations

import json
import math
import re
import time
import xml.etree.ElementTree as ET

import pandas as pd
import requests
import streamlit as st

import gis_files
import places
import water_places

try:
    import folium
    from folium.plugins import Draw, LocateControl
    from streamlit_folium import st_folium
except ImportError:          # the rest of the app still works without the map
    folium = None

MAX_UPLOAD = 3_000_000
TANK_M = 5.0        # water goes into a raised tank, so that drip or sprinkler pipes have pressure
ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/{}/MapServer/tile/{{z}}/{{y}}/{{x}}"


# ---------------- geometry (no extra library) ----------------
def _xy(ring):
    """Local metres around the first point: accurate enough for farm-size shapes."""
    lon0, lat0 = ring[0]
    kx, ky = 111320 * math.cos(math.radians(lat0)), 110574
    return [((x - lon0) * kx, (y - lat0) * ky) for x, y in ring]


def area_ha(ring) -> float:
    p = _xy(ring)
    return abs(sum(p[i - 1][0] * p[i][1] - p[i][0] * p[i - 1][1] for i in range(len(p)))) / 2 / 10000


def perimeter_m(ring) -> float:
    p = _xy(ring)
    return sum(math.dist(p[i - 1], p[i]) for i in range(len(p)))


def centroid(ring) -> tuple[float, float]:
    """(lat, lon) of the middle of the shape."""
    p = _xy(ring)
    a = cx = cy = 0.0
    for i in range(len(p)):
        c = p[i - 1][0] * p[i][1] - p[i][0] * p[i - 1][1]
        a += c
        cx += (p[i - 1][0] + p[i][0]) * c
        cy += (p[i - 1][1] + p[i][1]) * c
    lon0, lat0 = ring[0]
    if abs(a) < 1e-9:
        return lat0, lon0
    return lat0 + cy / (3 * a) / 110574, lon0 + cx / (3 * a) / (111320 * math.cos(math.radians(lat0)))


def _rings(geom: dict) -> list:
    t = (geom or {}).get("type")
    if t == "Polygon":
        rings = [geom["coordinates"][0]]
    elif t == "MultiPolygon":
        rings = [p[0] for p in geom["coordinates"]]
    elif t == "GeometryCollection":
        return [r for g in geom.get("geometries", []) for r in _rings(g)]
    else:
        return []
    return [[(float(c[0]), float(c[1])) for c in r] for r in rings if len(r) >= 4]


def read_parcels(name: str, data: bytes) -> list[dict]:
    """Parcels of a GeoJSON, KML, GeoPackage or zipped Shapefile: [{'name', 'ring'}]. GeoJSON and KML must use longitude/latitude."""
    if len(data) > MAX_UPLOAD:
        raise ValueError("The file is too big (3 MB maximum).")
    text = data.decode("utf-8", "ignore").lstrip("\ufeff") if not name.lower().endswith((".zip", ".gpkg")) else ""
    out = []
    if name.lower().endswith((".zip", ".gpkg")):
        out = [{"name": p["name"], "ring": p["ring"]} for p in gis_files.read_shapes(name, data) if p["type"] == "area" and len(p["ring"]) >= 4]
    elif name.lower().endswith(".kml"):
        if "<!DOCTYPE" in text or "<!ENTITY" in text:
            raise ValueError("This KML file is not supported.")
        root = ET.fromstring(text)
        for el in root.iter():
            el.tag = el.tag.split("}")[-1]
        for pm in root.iter("Placemark"):
            label = (pm.findtext("name") or "").strip()
            for poly in pm.iter("Polygon"):
                c = poly.find(".//outerBoundaryIs//coordinates")
                pts = [tuple(float(v) for v in t.split(",")[:2]) for t in (c.text or "").split()] if c is not None else []
                if len(pts) >= 4:
                    out.append({"name": label, "ring": pts})
    else:
        gj = json.loads(text)
        for f in gj.get("features", [gj]):
            pr = f.get("properties") or {}
            label = next((str(pr[k]) for k in pr if k.lower() in ("name", "upi", "parcel", "parcel_id", "id")), "")
            out += [{"name": label, "ring": r} for r in _rings(f.get("geometry") or f)]
    if not out:
        raise ValueError("No parcel shapes were found in this file.")
    if any(not (-180 <= x <= 180 and -90 <= y <= 90) for p in out for x, y in p["ring"]):
        raise ValueError("The file must use longitude and latitude (WGS 84), not metres.")
    for i, p in enumerate(out):
        p["name"] = re.sub(r"[<>&\"'`{}]", "", p["name"])[:40] or f"Parcel {i + 1}"
    return out[:300]


# ---------------- free online data ----------------
@st.cache_data(ttl=7 * 24 * 3600, show_spinner=False, max_entries=500)
def heights(points: tuple) -> list[float]:
    """Land height above sea level in metres, about 90 m detail (Open-Meteo, Copernicus DEM)."""
    r = requests.get("https://api.open-meteo.com/v1/elevation", timeout=20, params={
        "latitude": ",".join(f"{p[0]:.5f}" for p in points), "longitude": ",".join(f"{p[1]:.5f}" for p in points)})
    r.raise_for_status()
    return [float(v) for v in r.json()["elevation"]]


NEAR = {"River or stream": ('way["waterway"~"^(river|stream|canal)$"]', "#1f78d1"),
        "Lake, pond or dam": ('nwr["natural"="water"]', "#1f78d1"),
        "Well or borehole": ('nwr["man_made"~"^(water_well|borehole)$"]', "#0aa5c9"),
        "Main road": ('way["highway"~"^(trunk|primary|secondary|tertiary)$"]', "#d98a1c"),
        "Power line": ('way["power"~"^(line|minor_line)$"]', "#c0392b"),
        "Market": ('nwr["amenity"="marketplace"]', "#7a3b8f")}


def _kind(tags: dict) -> str | None:
    if tags.get("waterway"):
        return "River or stream"
    if tags.get("natural") == "water":
        return "Lake, pond or dam"
    if tags.get("man_made") in ("water_well", "borehole"):
        return "Well or borehole"
    if tags.get("highway"):
        return "Main road"
    if tags.get("power"):
        return "Power line"
    return "Market" if tags.get("amenity") == "marketplace" else None


@st.cache_data(ttl=7 * 24 * 3600, show_spinner=False, max_entries=200)
def nearby(lat: float, lon: float, km: float = 4) -> list[dict]:
    """Nearest mapped things around the farm (OpenStreetMap): [{'kind','name','m','line'}]."""
    q = "[out:json][timeout:12];(" + "".join(f"{s}(around:{int(km * 1000)},{lat},{lon});" for s, _ in NEAR.values()) \
        + ");out tags geom 600;"
    err = None
    main = "https://overpass-api.de/api/interpreter"
    for wait, url in ((0, main), (3, main)):
        time.sleep(wait)
        try:
            r = requests.get(url, params={"data": q}, timeout=14, headers={"User-Agent": "farm-planner/1.0"})
            r.raise_for_status()
            els = r.json()["elements"]
            break
        except (requests.RequestException, ValueError, KeyError) as e:
            err = e
    else:
        raise RuntimeError(f"map service busy ({type(err).__name__})")
    kx, ky = 111320 * math.cos(math.radians(lat)), 110574
    best: dict[str, dict] = {}
    for e in els:
        k = _kind(e.get("tags", {}))
        geo = e.get("geometry") or ([{"lat": e["lat"], "lon": e["lon"]}] if "lat" in e else None)
        if not geo:
            geo = [g for m in e.get("members", []) for g in m.get("geometry", []) if g]
        pts = [(g["lat"], g["lon"]) for g in geo if g]
        if not k or not pts:
            continue
        p = [((b - lon) * kx, (a - lat) * ky) for a, b in pts]
        d = min((_seg(p[i], p[i + 1]) for i in range(len(p) - 1)), default=math.hypot(*p[0]))
        if k not in best or d < best[k]["m"]:
            best[k] = {"kind": k, "name": re.sub(r"[<>&]", "", e["tags"].get("name", ""))[:50], "m": d, "line": pts}
    return sorted(best.values(), key=lambda b: b["m"])


def _seg(a, b) -> float:
    """Distance from (0,0) to the segment a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0 if n == 0 else max(0, min(1, -(a[0] * dx + a[1] * dy) / n))
    return math.hypot(a[0] + t * dx, a[1] + t * dy)


# ---------------- screen ----------------
def new_place() -> None:
    """Call when the user picks another place: move the map and forget the old shapes."""
    s = st.session_state
    s.fm_map_ver = s.get("fm_map_ver", 0) + 1
    s.fm_center = (s.f_lat, s.f_lon)
    s.fm_shapes, s.fm_source, s.fm_sig, s.fm_near = [], None, None, None


def _base_map(center, lines: bool = False, draw: bool = True):
    m = folium.Map(location=center, zoom_start=15, tiles=None, control_scale=True, max_zoom=19)
    folium.TileLayer("OpenStreetMap", name="Streets and rivers", max_zoom=19).add_to(m)
    folium.TileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", name="Terrain (contour lines)", max_zoom=19,
                     max_native_zoom=17, show=False,
                     attr="© OpenStreetMap contributors, SRTM | © OpenTopoMap (CC-BY-SA)").add_to(m)
    folium.TileLayer(ESRI.format("World_Imagery"), name="Satellite", max_zoom=19, max_native_zoom=17,
                     attr="Imagery © Esri, Maxar, Earthstar Geographics").add_to(m)
    folium.TileLayer(ESRI.format("Elevation/World_Hillshade"), name="Hills and slopes (shade)", overlay=True, show=False,
                     opacity=.45, max_zoom=19, max_native_zoom=15, attr="Hillshade © Esri").add_to(m)
    folium.TileLayer(ESRI.format("Reference/World_Boundaries_and_Places"), name="Place names", overlay=True,
                     max_zoom=19, max_native_zoom=15, attr="© Esri").add_to(m)
    shape = {"shapeOptions": {"color": "#ffd400", "weight": 3, "fillOpacity": .15}}
    box = {"shapeOptions": {**shape["shapeOptions"], "showArea": True}}                      # the size shows while drawing
    if draw:
        Draw(draw_options={"polygon": {**shape, "allowIntersection": False, "showArea": True}, "rectangle": box, "marker": not lines,
                           "polyline": {**shape, "metric": True} if lines else False, "circle": False, "circlemarker": False}).add_to(m)
    LocateControl(strings={"title": "Show where I am"}).add_to(m)
    if places.region(*center) == "malawi":
        try:
            water_places.add_to(m, folium, *center)
        except Exception as e:
            print("water layer:", repr(e))
    folium.LayerControl(collapsed=True).add_to(m)
    return m


def _extra_layer(s):
    fg = folium.FeatureGroup(name="Farm details")
    for p in s.get("fm_uploaded") or []:
        folium.Polygon([(y, x) for x, y in p["ring"]], color="#ffd400", weight=2, fill=True, fill_opacity=.12,
                       tooltip=f"{p['name']}: {area_ha(p['ring']):.2f} ha").add_to(fg)
    for n in s.get("fm_near") or []:
        tip = f"{n['kind']} {n['name']}".strip()
        col = NEAR[n["kind"]][1]
        if len(n["line"]) > 1:
            folium.PolyLine(n["line"], color=col, weight=4, tooltip=tip).add_to(fg)
        else:
            folium.CircleMarker(n["line"][0], radius=7, color=col, fill=True, tooltip=tip).add_to(fg)
    return fg


def render() -> None:
    """Draws the map and writes position, field size and lift into the session before those boxes are drawn."""
    s = st.session_state
    if folium is None:
        st.info("The map is not available right now. You can still type the field size below.")
        return
    if "fm_center" not in s:
        new_place()
    st.write("**Draw your field:** press the ⬟ button on the map, touch each corner of the field, then touch the first "
             "corner again. You can draw several parcels. Then press the pin button and touch your **water source** to measure how high the water must go. The layers button on the right shows terrain, slopes, streets, water and underground water.")
    with st.expander("📂 I have a parcel file (GeoJSON or KML)"):
        up = st.file_uploader("Parcel file", type=["geojson", "json", "kml", "zip", "gpkg"], key="fm_file")
        st.caption("Official parcel boundaries come from the land office; there is no free public parcel map to show here. "
                   "If the office or a surveyor gives you a file, add it here. The file is used only during your visit.")
        sig = (up.name, up.size) if up else None
        if sig != s.get("fm_file_sig"):
            s.fm_file_sig, s.fm_uploaded = sig, []
            if up:
                try:
                    s.fm_uploaded = read_parcels(up.name, up.getvalue())
                    s.fm_center = centroid(s.fm_uploaded[0]["ring"])
                    s.fm_map_ver += 1
                    s.fm_shapes, s.fm_source, s.fm_near = [], None, None
                except (ValueError, KeyError, TypeError, AttributeError, ET.ParseError) as e:
                    st.error(str(e) if type(e) is ValueError else "I could not read this file.")
    out = st_folium(_base_map(s.fm_center), key=f"farm_map_{s.fm_map_ver}", height=470, use_container_width=True,
                    returned_objects=["all_drawings"], feature_group_to_add=_extra_layer(s))
    drawn = (out or {}).get("all_drawings")
    if drawn is not None:
        s.fm_shapes = [{"name": f"Parcel {i + 1}", "ring": r} for i, r in
                       enumerate(r for f in drawn for r in _rings(f.get("geometry")))]
        pts = [f["geometry"]["coordinates"] for f in drawn if f["geometry"]["type"] == "Point"]
        s.fm_source = (pts[-1][1], pts[-1][0]) if pts else None
    parcels = (s.get("fm_uploaded") or []) + (s.get("fm_shapes") or [])
    if parcels:
        _use_parcels(parcels)
    elif s.get("fm_source"):
        st.info("Now draw the field too, so I can measure how high the water must go up.")
    if st.button("🔎 Show rivers, wells, roads, power lines and markets near the farm"):
        try:
            with st.spinner("Looking around the farm..."):
                s.fm_near = nearby(round(s.f_lat, 4), round(s.f_lon, 4))
            st.rerun()
        except Exception:
            st.warning("The free service that finds rivers, wells and roads is busy now. Try again later; everything else on this page still works.")
    if s.get("fm_near") is not None:
        if s.fm_near:
            st.dataframe(pd.DataFrame([{"Nearest": n["kind"], "Name": n["name"] or "–", "Distance": f"{n['m'] / 1000:.1f} km"
                                        if n["m"] >= 950 else f"{max(n['m'], 1):.0f} m"} for n in s.fm_near]),
                         hide_index=True, use_container_width=True)
        st.caption("From OpenStreetMap, within 4 km. Many wells, small rivers and power lines are not on the map yet, "
                   "so ask local people too.")


def _use_parcels(parcels: list[dict]) -> None:
    s = st.session_state
    if len(parcels) > 1:
        names = ["All parcels"] + [f"{i + 1}. {p['name']}" for i, p in enumerate(parcels)]
        pick = st.selectbox("Which parcel do you want to irrigate?", names)
        if pick != names[0]:
            parcels = [parcels[names.index(pick) - 1]]
    total = sum(area_ha(p["ring"]) for p in parcels)
    lat, lon = centroid(max(parcels, key=lambda p: area_ha(p["ring"]))["ring"])
    s.fm_used = [p["ring"] for p in parcels]
    s.fm_land = None
    ring = [(y, x) for p in parcels for x, y in p["ring"]][:79]
    src = s.get("fm_source")
    lift = None
    try:
        h = heights(tuple([(lat, lon), *ring] + ([src] if src else [])))
        field = h[:-1] if src else h
        s.fm_land = {"low": min(field), "high": max(field)}
        if src:
            s.fm_land["source"] = h[-1]
            lift = max(0.0, round((max(field) - h[-1]) * 1.1, 0)) + TANK_M
    except Exception:
        pass
    sig = (round(total, 4), round(lat, 5), round(lon, 5), src)
    if total > 0 and sig != s.get("fm_sig"):      # only when the drawing changes, so typed values are kept
        s.fm_sig, s.f_lat, s.f_lon = sig, lat, lon
        s.fm_area = max(0.05, round(total if s.fm_unit == "hectares" else total / 0.4047, 2))
        if lift:
            s.fm_head = min(300.0, lift)
    c = st.columns(3)
    c[0].metric(f"Field size ({total / 0.4047:.2f} acres)", f"{total:.2f} ha")
    c[1].metric("Fence length", f"{sum(perimeter_m(p['ring']) for p in parcels):,.0f} m")
    if s.fm_land:
        c[2].metric("Land height" + (f" (water source {s.fm_land['source']:.0f} m)" if "source" in s.fm_land else ""),
                    f"{s.fm_land['low']:.0f}–{s.fm_land['high']:.0f} m")
        if lift:
            st.success(f"From the map, the water must go up about **{lift:.0f} m** (10% added for pipes and {TANK_M:.0f} m for a raised tank). I put it in the "
                       "box below. Height maps can be wrong by several metres, so measure it before buying a pump. "
                       "For a borehole, add the depth down to the water.")
    if total > 500:
        st.warning("This shape is very big. Check that you drew only the field.")
