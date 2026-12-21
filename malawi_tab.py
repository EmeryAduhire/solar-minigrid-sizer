"""Start page for the whole of Malawi (?for=malawi): touch a district to open its farm plan."""
from __future__ import annotations

import pydeck as pdk
import streamlit as st

import gov_tab
import places
import water_places


def _open(name: str, on_pick) -> None:
    s = st.session_state
    s.f_district = f"{name} (Malawi)"
    s.fm_country = False
    s.mw_ver = s.get("mw_ver", 0) + 1          # a fresh map next time, with nothing selected
    s.mw_pick = None
    on_pick()


def _touched(key: str, on_pick) -> None:
    objects = st.session_state[key].selection.get("objects", {})
    for hits in objects.values():
        for o in hits:
            name = o.get("district") or o.get("properties", {}).get("district")
            if name and f"{name} (Malawi)" in places.MALAWI:
                _open(name, on_pick)
                return


def _listed(on_pick) -> None:
    if st.session_state.mw_pick:
        _open(st.session_state.mw_pick, on_pick)


@st.cache_data(show_spinner=False)
def _ground_url() -> str:
    """The groundwater picture as a data address, small enough for a phone."""
    import base64
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(water_places.ground_image()[0]).resize((500, 1194), Image.NEAREST).save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _map(rows: list[dict], on_pick, under: bool) -> None:
    by = {r["district"]: r for r in rows}
    lo, hi = min(r["rain"] for r in rows), max(r["rain"] for r in rows)
    look = {n: {"district": n, "fill": [0, 0, 0, 1] if under else gov_tab.colour(r["rain"], lo, hi),
                "label": n if under else f"{n}\n{r['rain']:,} mm a year\n{r['dry']} dry months"} for n, r in by.items()}
    feats = [{**f, **look[f["properties"]["name"]], "properties": look[f["properties"]["name"]]}
             for f in gov_tab.shapes()["features"]]
    lk = by["Likoma"]
    key = f"mw_map_{st.session_state.get('mw_ver', 0)}_{under}"
    w = water_places
    picture = [pdk.Layer("BitmapLayer", image=pdk.types.String(_ground_url()), bounds=[w.WEST, w.SOUTH, w.EAST, w.NORTH],
                         id="ground", opacity=.85)] if under else []
    st.pydeck_chart(pdk.Deck(
        views=[pdk.View("MapView", controller=False)],      # fixed map: the page scrolls normally on a phone
        map_style=None, tooltip={"text": "{label}"},
        initial_view_state=pdk.ViewState(latitude=-13.3, longitude=34.3, zoom=5.6),
        layers=picture + [pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": feats}, id="districts", pickable=True,
                          opacity=.85, get_fill_color="properties.fill", get_line_color=[255, 255, 255],
                          line_width_min_pixels=1),
                pdk.Layer("ScatterplotLayer", [{"p": [lk["lon"], lk["lat"]], **look["Likoma"]}], id="likoma",
                          get_position="p", get_fill_color="fill", get_radius=6000, radius_min_pixels=7, pickable=True,
                          stroked=True, get_line_color=[90, 90, 90], line_width_min_pixels=1)]),
        use_container_width=True, height=560, key=key, selection_mode="single-object",
        on_select=lambda: _touched(key, on_pick))
    if under:
        st.markdown("**Chance of finding underground water**")
        st.markdown(w.legend(), unsafe_allow_html=True)
        st.caption("Changed from the [Africa Groundwater Atlas](https://www.bgs.ac.uk/africagroundwateratlas), British Geological "
                   "Survey © UKRI ([CC BY-SA](https://creativecommons.org/licenses/by-sa/3.0/)). A very general map: always do a "
                   "survey before drilling. Boundaries © OpenStreetMap contributors.")
        return
    st.markdown(f"<div style='display:flex;align-items:center;gap:8px;font-size:.85rem'>{lo:,} mm"
                f"<span style='flex:1;height:10px;border-radius:5px;background:linear-gradient(90deg,rgb{gov_tab.LOW},"
                f"rgb{gov_tab.HIGH})'></span>{hi:,} mm</div>", unsafe_allow_html=True)
    st.caption("Average rain in a year, 2016–2025, at each district town (NASA POWER, squares of about 55 km). "
               "Boundaries © OpenStreetMap contributors.")


def render(on_pick) -> None:
    """`on_pick` is called after f_district is set."""
    st.title("🇲🇼 Farm water planner for Malawi")
    st.write("See how much water a field needs, what solar pump is enough, what it costs, and how to prepare for drought, "
             "floods, wind and soil erosion. Free, for all 28 districts.")
    st.header("Touch your district on the map")
    rows = gov_tab.district_rows("Maize", "Drip", 15.0, (), (500.0, 900.0, 50.0, 1.4))
    st.selectbox("Or choose it from the list", sorted(r["district"] for r in rows), index=None, key="mw_pick",
                 placeholder="Choose a district", on_change=_listed, args=(on_pick,))
    under = st.radio("Show on the map", ["🌧️ Rain in a year", "💧 Underground water"], horizontal=True, key="mw_show").startswith("💧")
    try:
        _map(rows, on_pick, under)
    except Exception as e:
        print("malawi map:", repr(e))
        st.info("The map is not available right now. Choose your district from the list.")
