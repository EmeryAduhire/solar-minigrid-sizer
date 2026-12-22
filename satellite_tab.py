"""🛰️ Satellite section of Farm management: NDVI / NDMI / NDWI of each plot from Sentinel-2."""
from __future__ import annotations

import base64
import datetime as dt

import pandas as pd
import streamlit as st

import farm_map
import farm_mgmt as fm
import satellite as sat

PERIODS = {"Last 6 months": 183, "Last 12 months": 365, "Last 2 years": 730}
_ITEM_CACHE: dict = {}          # (field, image id) -> numbers; shared by all visitors of this server


@st.cache_data(ttl=12 * 3600, show_spinner=False, max_entries=300)
def _run(gkey: str, start: str, end: str, years_back: int) -> dict:
    geom = __import__("json").loads(gkey)
    end_d, start_d = dt.date.fromisoformat(end), dt.date.fromisoformat(start)
    items = sat.search(geom, start_d, end_d)
    cache = {k[1]: v for k, v in _ITEM_CACHE.items() if k[0] == gkey}
    stats = sat.many(items, geom, cache)
    series = sat.clear_series(stats)
    by_year: dict[int, list] = {}
    if series:
        last = dt.date.fromisoformat(series[-1]["date"])
        for y in range(1, years_back + 1):
            a = last.replace(year=last.year - y) if not (last.month == 2 and last.day == 29) else last.replace(year=last.year - y, day=28)
            its = sat.search(geom, a - dt.timedelta(days=20), a + dt.timedelta(days=20))
            by_year[a.year] = sat.many(its, geom, cache)
    for k, v in cache.items():
        _ITEM_CACHE[(gkey, k)] = v
    before = sat.same_time_before(by_year, dt.date.fromisoformat(series[-1]["date"])) if series else []
    return {"n_images": len(items), "series": series, "all": stats, "before": before,
            "assess": sat.assess(series, before)}


@st.cache_data(ttl=24 * 3600, show_spinner=False, max_entries=200)
def _png(item_id: str, offset: int, gkey: str, kind: str) -> bytes | None:
    geom = __import__("json").loads(gkey)
    it = {"id": item_id, "offset": offset}
    try:
        return sat.scene_png(it, geom) if kind == "ndvi" else sat.true_colour_png(it, geom)
    except Exception as e:
        print("satellite png:", repr(e))
        return None


def render(book: dict, lat: float, lon: float, today: dt.date) -> None:
    s = st.session_state
    book.setdefault("satellite", [])
    st.subheader("🛰️ Satellite monitoring")
    st.caption("Sentinel-2 images (every 2–5 days, 10 m pixels). For each image only the cloud-free part of the field is "
               "used. **Observations** are the measured index values; **interpretations** say what they may mean – "
               "always check in the field. A vegetation index is not a yield measurement.")
    fields = {f"Plot {p['name']} ({fm.num(p.get('area_m2')):,.0f} m²)": sat.ring_geom(p["ring"])
              for p in book["plots"] if p.get("ring")}
    fields["Farm point (100 m × 100 m square)"] = sat.square(lat, lon, 50)
    if len(fields) == 1:
        st.info("Draw your plots on the map (🗺️ Plots & seasons) to follow each plot. Until then the app uses a "
                "100 m square around the farm point, which may include neighbours' land.")
    a, b, c = st.columns([2, 1, 1])
    name = a.selectbox("Field", list(fields), key="sat_field")
    period = b.selectbox("Period", list(PERIODS), index=1, key="sat_period")
    years = c.selectbox("Compare with earlier years", [0, 1, 2, 3], index=3, key="sat_years",
                        help="Same time of year in earlier years, to see if the field is greener or less green than usual.")
    geom = fields[name]
    gkey = sat.key(geom)
    start = today - dt.timedelta(days=PERIODS[period])
    run_key = (gkey, start.isoformat(), today.isoformat(), years)
    if s.get("sat_last") != run_key:
        st.caption("The first time takes about 30–60 seconds (the satellite server reads every image); after that it is instant.")
        if not st.button("🛰️ Get satellite data", type="primary"):
            return
    try:
        with st.spinner("Reading Sentinel-2 images for this field…"):
            res = _run(gkey, start.isoformat(), today.isoformat(), years)
        s.sat_last = run_key
    except Exception as e:
        print("satellite:", repr(e))
        st.error("The satellite service is not answering right now. Try again in a few minutes.")
        return

    ser = res["series"]
    st.caption(f"{res['n_images']} images in the period; {len(ser)} with at least {int(sat.MIN_CLEAR * 100)}% of the field "
               "free of cloud. " + sat.SOURCE)
    if not ser:
        st.warning("No cloud-free image in this period (long rainy season?). Choose a longer period.")
        return
    note = sat.small_field_note(ser[-1]["pixels"])
    if note:
        st.info(note)
    last, asm = ser[-1], res["assess"]
    k = st.columns(4)
    prev = ser[-2] if len(ser) > 1 else None
    k[0].metric("Green cover (NDVI)", f"{last['ndvi']:.2f}", f"{last['ndvi'] - prev['ndvi']:+.2f} since {prev['date']}" if prev else None)
    k[1].metric("Leaf moisture (NDMI)", f"{last['ndmi']:.2f}")
    k[2].metric("Water signal (NDWI)", f"{last['ndwi']:.2f}", "open water likely" if last["ndwi"] > 0.05 else "no open water",
                delta_color="off")
    if res["before"]:
        med = sorted(res["before"])[len(res["before"]) // 2]
        k[3].metric("Usual NDVI at this time", f"{med:.2f}", f"now {last['ndvi'] - med:+.2f}")
    else:
        k[3].metric("Usual NDVI at this time", "–")
    st.markdown(f"**📏 Observation ({last['date']}):** {asm['observation']}")
    (st.warning if asm["level"] == "watch" else st.success)(f"**💭 Interpretation:** {asm['interpretation']}")

    # time series
    df = pd.DataFrame(ser)
    df["date"] = pd.to_datetime(df["date"])
    st.markdown("#### Green cover and leaf moisture over time")
    st.line_chart(df.set_index("date")[["ndvi", "ndmi"]].rename(columns={"ndvi": "NDVI (green cover)",
                                                                           "ndmi": "NDMI (leaf moisture)"}))
    plot_name = name.split(" (")[0].replace("Plot ", "")
    crops = [p for p in book["crop_plans"] if p.get("plot") == plot_name]
    if crops:
        st.caption("Crops on this plot: " + "; ".join(
            f"{p['crop']} planted {fm.d(p['plant']):%d %b %Y}" for p in crops) +
            ". NDVI should rise after planting, stay high while the crop grows, and fall at ripening and harvest.")
    st.caption("NDVI: under 0.15 bare soil or water · 0.15–0.3 very little green · 0.3–0.5 medium · 0.5–0.7 good · "
               "over 0.7 dense. NDMI above 0 means moist leaves; falling NDMI on a green crop can mean water stress.")

    # images on the map and comparison
    st.markdown("#### Look at the field on a date, or compare two dates")
    dates = [x["date"] for x in reversed(ser)]
    a, b = st.columns(2)
    d1 = a.selectbox("Date", dates, key="sat_d1")
    d2 = b.selectbox("Compare with", dates, index=min(len(dates) - 1, 3), key="sat_d2")
    view = st.radio("Picture", ["NDVI colours", "Natural colours"], horizontal=True, key="sat_view")
    kind = "ndvi" if view.startswith("NDVI") else "rgb"
    c1, c2 = st.columns(2)
    for col, d_ in ((c1, d1), (c2, d2)):
        row = next(x for x in ser if x["date"] == d_)
        img = _png(row["id"], row.get("offset", 0), gkey, kind)
        with col:
            st.markdown(f"**{dt.date.fromisoformat(d_):%d %b %Y}** – NDVI {row['ndvi']:.2f}")
            _map(geom, img, f"sat_map_{d_}_{kind}_{gkey[-12:]}")
    r1, r2 = (next(x for x in ser if x["date"] == d) for d in (d1, d2))
    st.caption(f"Change between the two dates: NDVI {r1['ndvi'] - r2['ndvi']:+.2f}, NDMI {r1['ndmi'] - r2['ndmi']:+.2f}. "
               "Colours: red = little green, yellow = medium, green = dense. Each square is one 10 m satellite pixel.")

    # keep a record
    if st.button("💾 Add this reading to the farm's monitoring record"):
        book["satellite"] = [x for x in book["satellite"] if not (x.get("field") == name and x.get("date") == last["date"])]
        book["satellite"].append({"field": name, "date": last["date"], "ndvi": last["ndvi"], "ndmi": last["ndmi"],
                                  "ndwi": last["ndwi"], "clear_pct": round(100 * last["clear"]),
                                  "usual_ndvi": round(sorted(res["before"])[len(res["before"]) // 2], 3) if res["before"] else None,
                                  "level": asm["level"], "interpretation": asm["interpretation"],
                                  "source": "Sentinel-2 L2A"})
        st.success("Saved. It appears in the farm report and the dashboard.")
    if book["satellite"]:
        with st.expander(f"📒 Monitoring record ({len(book['satellite'])} readings)"):
            st.dataframe(pd.DataFrame(book["satellite"]), hide_index=True, use_container_width=True)
    with st.expander("All images in the period (including cloudy ones)"):
        st.dataframe(pd.DataFrame(res["all"])[["date", "clear", "ndvi", "ndmi", "ndwi", "pixels"]]
                     .rename(columns={"clear": "share cloud-free"}), hide_index=True, use_container_width=True)


def _map(geom: dict, png: bytes | None, key: str) -> None:
    if farm_map.folium is None:
        if png:
            st.image(png, use_container_width=True)
        return
    x0, y0, x1, y1 = sat.bounds(geom)
    m = farm_map.folium.Map(location=[(y0 + y1) / 2, (x0 + x1) / 2], zoom_start=17, tiles=None, max_zoom=19,
                            control_scale=True)
    farm_map.folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                              attr="© Esri", name="Satellite photo", max_zoom=19, max_native_zoom=18).add_to(m)
    if png:
        farm_map.folium.raster_layers.ImageOverlay("data:image/png;base64," + base64.b64encode(png).decode(),
                                                   bounds=[[y0, x0], [y1, x1]], opacity=.85, name="Sentinel-2").add_to(m)
    farm_map.folium.GeoJson(geom, style_function=lambda _: {"color": "#ffffff", "weight": 2, "fill": False}).add_to(m)
    m.fit_bounds([[y0, x0], [y1, x1]])
    farm_map.st_folium(m, key=key, height=300, use_container_width=True, returned_objects=[])
