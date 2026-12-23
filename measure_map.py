"""Draw on the satellite map and measure: area, border length and distances, like in a GIS program.

page()        the page "Measure on the map": many shapes and lines, parcel files, download for GIS and Google Earth
field_size()  a small version for other pages: the drawn size goes straight into their size box
"""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

import pandas as pd
import streamlit as st

import downloads
import farm_map
import gis_files
import menu

ACRE_M2 = 4046.856


def line_m(pts: list) -> float:
    """Length of a line of (lon, lat) points in metres."""
    return sum(farm_map.perimeter_m([a, b]) / 2 for a, b in zip(pts, pts[1:]))


def read(drawings: list | None) -> list[dict]:
    """What was drawn: [{'name', 'kind': 'area' | 'line', 'ring' (lon, lat points), 'm2', 'm'}]"""
    out, n = [], {"area": 0, "line": 0}
    for f in drawings or []:
        g = f.get("geometry") or {}
        if g.get("type") == "LineString" and len(g["coordinates"]) > 1:
            n["line"] += 1
            pts = [(float(c[0]), float(c[1])) for c in g["coordinates"]]
            out.append({"name": f"Line {n['line']}", "kind": "line", "ring": pts, "m2": 0.0, "m": line_m(pts)})
        for r in farm_map._rings(g):
            n["area"] += 1
            out.append(area(f"Shape {n['area']}", r))
    return out


def area(name: str, ring: list) -> dict:
    return {"name": name, "kind": "area", "ring": ring, "m2": farm_map.area_ha(ring) * 10000, "m": farm_map.perimeter_m(ring)}


def size_text(m2: float) -> str:
    return f"{m2 / 10000:,.2f} ha" if m2 >= 10000 else f"{m2:,.0f} m²"


def length_text(m: float) -> str:
    return f"{m / 1000:,.2f} km" if m >= 1000 else f"{m:,.0f} m"


def geojson(shapes: list[dict]) -> str:
    return json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"name": s["name"], **({"area_m2": round(s["m2"], 1), "border_m": round(s["m"], 1)} if s["kind"] == "area"
                                                                  else {"length_m": round(s["m"], 1)})},
         "geometry": {"type": "Polygon", "coordinates": [_closed(s["ring"])]} if s["kind"] == "area"
         else {"type": "LineString", "coordinates": s["ring"]}} for s in shapes]}, ensure_ascii=False)


def _closed(ring: list) -> list:
    return list(ring) if ring[0] == ring[-1] else [*ring, ring[0]]


def kml(shapes: list[dict]) -> str:
    out = []
    for s in shapes:
        pts = " ".join(f"{x},{y},0" for x, y in (_closed(s["ring"]) if s["kind"] == "area" else s["ring"]))
        c = f"<coordinates>{pts}</coordinates>"
        size = size_text(s["m2"]) if s["kind"] == "area" else length_text(s["m"])
        out.append(f"<Placemark><name>{escape(s['name'])}</name><description>{size}</description>"
                   + (f"<Polygon><outerBoundaryIs><LinearRing>{c}</LinearRing></outerBoundaryIs></Polygon>" if s["kind"] == "area"
                      else f"<LineString>{c}</LineString>") + "</Placemark>")
    return ('<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document>' + "".join(out) + "</Document></kml>")


def gis_layers(shapes: list[dict]) -> dict:
    """The measured shapes for gis_files.shapefile and gis_files.geopackage."""
    return {"areas": [{"type": "Polygon", "xy": _closed(s["ring"]), "props": {"name": s["name"], "area_m2": round(s["m2"], 1), "border_m": round(s["m"], 1)}} for s in shapes if s["kind"] == "area"],
            "lines": [{"type": "LineString", "xy": s["ring"], "props": {"name": s["name"], "length_m": round(s["m"], 1)}} for s in shapes if s["kind"] != "area"]}


def _labels(shapes: list[dict], files: list[dict]):
    """The size written on each shape, and the shapes of a parcel file."""
    fl = farm_map.folium
    fg = fl.FeatureGroup(name="Sizes")
    for s in files:
        pts = [(y, x) for x, y in s["ring"]]
        (fl.Polygon(pts, color="#ffd400", weight=2, fill=True, fill_opacity=.12) if s["kind"] == "area" else fl.PolyLine(pts, color="#ffd400", weight=3)).add_to(fg)
    for s in [*shapes, *files][:100]:
        y, x = farm_map.centroid(s["ring"]) if s["kind"] == "area" else s["ring"][len(s["ring"]) // 2][::-1]
        text = size_text(s["m2"]) if s["kind"] == "area" else length_text(s["m"])
        fl.Marker([y, x], icon=fl.DivIcon(icon_size=(120, 20), icon_anchor=(60, 10), html=(
            "<div style='text-align:center;font:600 13px sans-serif;color:#fff;text-shadow:0 0 3px #000,0 0 3px #000,0 0 3px #000;"
            f"white-space:nowrap;pointer-events:none'>{text}</div>"))).add_to(fg)
    return fg


def _draw(lat: float, lon: float, key: str, lines: bool, files: list[dict], height: int) -> list[dict]:
    """The map. Returns what is drawn on it now."""
    s = st.session_state
    before = s.get(f"{key}_shapes") or []
    out = farm_map.st_folium(farm_map._base_map([lat, lon], lines=lines), key=f"{key}_map_{lat:.4f}_{lon:.4f}", height=height,
                             use_container_width=True, returned_objects=["all_drawings"], feature_group_to_add=_labels(before, files))
    now = (out or {}).get("all_drawings")
    if now is None:
        return before if s.get(f"{key}_at") == (lat, lon) else []
    shapes = read(now)
    s[f"{key}_at"] = (lat, lon)
    if shapes != before:
        s[f"{key}_shapes"] = shapes
        st.rerun()                                          # so that the sizes are written on the map at once
    return shapes


def field_size(lat: float, lon: float, key: str, put) -> None:
    """Switch + map for another page. put(m2) writes the size into that page's box; call this BEFORE the box is drawn."""
    s = st.session_state
    if farm_map.folium is None or not st.toggle("📐 Draw it on the map: the size is measured for you", key=f"{key}_on"):
        return
    st.caption("Press ⬟ (or ■), touch each corner, then touch the first corner again. The size goes into the box below. Draw more shapes to add them together.")
    try:
        shapes = [x for x in _draw(lat, lon, key, False, [], 400) if x["kind"] == "area"]
    except (ValueError, KeyError, TypeError) as e:
        print("measure map:", repr(e))
        st.info("The map is not available right now. You can still type the size.")
        return
    total = round(sum(x["m2"] for x in shapes))
    if total and s.get(f"{key}_sig") != total:                # only when the drawing changes, so a typed size is kept
        s[f"{key}_sig"] = total
        put(total)
    if total:
        st.success(f"Measured: **{total:,} m²** = {total / 10000:,.2f} ha = {total / ACRE_M2:,.2f} acres. I put it in the size box below.")


def page(lat: float, lon: float) -> None:
    s = st.session_state
    st.title("📐 Measure on the map")
    st.caption("Draw on the satellite picture and see the area, the border length and distances at once, in m², hectares and acres. Free.")
    if farm_map.folium is None:
        st.info("The map is not available right now.")
        return
    st.write("**Area:** press ⬟, touch each corner, then the first corner again (■ draws a rectangle). **Distance:** press the line button, touch "
             "along the way, then touch the last point again. The ✎ button moves corners and the bin removes a shape.")
    files = []
    with st.expander("📂 I have a parcel file (GeoJSON, KML, Shapefile or GeoPackage)"):
        up = st.file_uploader("Parcel file", type=["geojson", "json", "kml", "zip", "gpkg"], key="ms_file")
        if up:
            try:
                files = [area(p["name"], p["ring"]) for p in farm_map.read_parcels(up.name, up.getvalue())]
                lat, lon = (round(v, 5) for v in farm_map.centroid(files[0]["ring"]))
            except (ValueError, KeyError, TypeError, AttributeError, ET.ParseError) as e:
                st.error(str(e) if type(e) is ValueError else "I could not read this file.")
    kept = [{**x, "name": f"{'Shape' if x['kind'] == 'area' else 'Line'} {i + 1}", "ring": [tuple(c) for c in x["ring"]]}
            for i, x in enumerate(s.get("ms_loaded") or [])]
    if kept:
        st.button("🗑️ Remove the shapes drawn before", key="ms_clear", on_click=lambda: s.update(ms_loaded=[]))
    new = _draw(lat, lon, "ms", True, [*files, *kept], 560)
    shapes = kept + [{**x, "name": f"{x['name'].split()[0]} {len(kept) + i + 1}"} for i, x in enumerate(new)] + files
    areas_, lines = [x for x in shapes if x["kind"] == "area"], [x for x in shapes if x["kind"] == "line"]
    if not shapes:
        st.info("Nothing is drawn yet. The size shows here and on the map as soon as you close the shape.")
        return
    m2 = sum(x["m2"] for x in areas_)
    if areas_:
        c = st.columns(4)
        c[0].metric("Area", f"{m2:,.0f} m²")
        c[1].metric("Hectares", f"{m2 / 10000:,.3f}")
        c[2].metric("Acres", f"{m2 / ACRE_M2:,.3f}")
        c[3].metric("Border length", length_text(sum(x["m"] for x in areas_)))
    if lines:
        st.metric("Distance", length_text(sum(x["m"] for x in lines)))
    table = pd.DataFrame([{"Name": x["name"], "Area (m²)": round(x["m2"], 1) if x["kind"] == "area" else None,
                                "Hectares": round(x["m2"] / 10000, 4) if x["kind"] == "area" else None,
                                "Acres": round(x["m2"] / ACRE_M2, 4) if x["kind"] == "area" else None,
                                "Border or length (m)": round(x["m"], 1)} for x in shapes])
    st.dataframe(table, hide_index=True, use_container_width=True)
    if areas_:
        def use():
            s.update(ci_area=float(max(1, round(m2))), ci_unit="m²")
            menu.go("boq")
        st.button("📋 Make a crop budget (BOQ) for this area", on_click=use, type="primary")
    xls = downloads.with_total(table, "Name", ["Area (m²)", "Hectares", "Acres"]) if len(areas_) > 1 else table
    downloads.buttons("measure", "measured", downloads.excel({"Measured": xls}))
    a, b = st.columns(2)
    a.download_button("⬇️ Shapes for GIS (GeoJSON)", geojson(shapes), "measured.geojson", "application/geo+json", use_container_width=True)
    b.download_button("⬇️ Shapes for Google Earth (KML)", kml(shapes), "measured.kml", "application/vnd.google-earth.kml+xml", use_container_width=True)
    a.download_button("🗂️ Shapefiles (zip)", gis_files.shapefile(gis_layers(shapes)), "measured_shapefiles.zip", "application/zip", use_container_width=True)
    b.download_button("🗂️ GeoPackage", gis_files.geopackage(gis_layers(shapes)), "measured.gpkg", "application/geopackage+sqlite3", use_container_width=True)
    st.caption("Flat map area, slopes are not added. The satellite picture can be some metres out of place, so use this for planning, "
               "not for land titles: those need the land office or a surveyor.")
