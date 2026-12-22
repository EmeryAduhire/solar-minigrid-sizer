"""🛰️ Satellite section of Farm management: NDVI / NDMI / NDWI of each plot from Sentinel-2."""
from __future__ import annotations

import base64
import datetime as dt
import json
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests
import streamlit as st

import farm_map
import downloads
import farm_mgmt as fm
import i18n
import satellite as sat
import satellite_land as sl

PARTS = ["🌿 Now", "🔀 Two dates", "📈 Since 2000", "🌳 Land cover"]
SEASONS = {"Dry season (June to September)": (6, 7, 8, 9), "Whole year": tuple(range(1, 13))}
PERIODS = {"Last 6 months": 183, "Last 12 months": 365, "Last 2 years": 730}
_ITEM_CACHE: dict = {}          # (field, image id) -> numbers; shared by all visitors of this server


@st.cache_data(ttl=12 * 3600, show_spinner=False, max_entries=300)
def _run(gkey: str, start: str, end: str, years_back: int) -> dict:
    geom = json.loads(gkey)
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
    geom = json.loads(gkey)
    it = {"id": item_id, "offset": offset}
    try:
        return sat.scene_png(it, geom) if kind == "ndvi" else sat.true_colour_png(it, geom)
    except Exception as e:
        print("satellite png:", repr(e))
        return None


@st.cache_data(ttl=24 * 3600, show_spinner=False, max_entries=200)
def _change(now: tuple, before: tuple, gkey: str) -> dict:
    geom = json.loads(gkey)
    with ThreadPoolExecutor(2) as ex:
        a, b = ex.map(lambda x: sl.ndvi_pixels({"id": x[0], "offset": x[1]}, geom), (now, before))
    c = sl.change(a, b)
    return {**{k: v for k, v in c.items() if k not in ("map", "inside")}, "png": sl.change_png(c)}


@st.cache_data(ttl=7 * 24 * 3600, show_spinner=False, max_entries=200)
def _history(gkey: str, months: tuple, end: str) -> dict:
    return sl.history(json.loads(gkey), months, dt.date.fromisoformat(end))


@st.cache_data(ttl=30 * 24 * 3600, show_spinner=False, max_entries=200)
def _cover(gkey: str) -> dict | None:
    geom = json.loads(gkey)
    item = sl.cover_item(geom)
    if not item:
        return None
    c, inside = sl.cover(item, geom)
    return {"shares": sl.cover_shares(c, inside), "png": sl.cover_png(c, inside)}


def _legend(pairs) -> None:
    st.markdown("<div style='display:flex;flex-wrap:wrap;gap:6px 18px;font-size:.88rem'>" + "".join(
        f"<span><span style='display:inline-block;width:14px;height:14px;border-radius:3px;margin-right:6px;vertical-align:-2px;border:1px solid #8888;"
        f"background:{c}'></span>{i18n.tr(n)}</span>" for n, c in pairs) + "</div>", unsafe_allow_html=True)


def _keep(book: dict, row: dict) -> None:
    """One record of each kind for each field; the last one kept is last."""
    book["land"] = [x for x in book["land"] if (x.get("kind"), x.get("field")) != (row["kind"], row["field"])] + [row]
    st.success("Saved. It appears in 🌍 Whole farm.")


def render(book: dict, lat: float, lon: float, today: dt.date) -> None:
    book.setdefault("satellite", [])
    book.setdefault("land", [])
    st.subheader("🛰️ Satellite monitoring")
    fields = {f"Plot {p['name']} ({fm.num(p.get('area_m2')):,.0f} m²)": sat.ring_geom(p["ring"])
              for p in book["plots"] if p.get("ring")}
    fields["Farm point (100 m × 100 m square)"] = sat.square(lat, lon, 50)
    if len(fields) == 1:
        st.info("Draw your plots on the map (🗺️ Plots & seasons) to follow each plot. Until then the app uses a "
                "100 m square around the farm point, which may include neighbours' land.")
    a, b = st.columns([1, 2], vertical_alignment="bottom")
    name = a.selectbox("Field", list(fields), key="sat_field")
    part = b.radio("What do you want to see?", PARTS, key="sat_part", horizontal=True)     # not tabs: a map in a closed tab gets the wrong size
    if part == PARTS[2]:
        _since(book, name, fields[name], today)
    elif part == PARTS[3]:
        _land(book, name, fields[name])
    else:
        _sentinel(book, name, fields[name], today, part == PARTS[1])


def _sentinel(book: dict, name: str, geom: dict, today: dt.date, two: bool) -> None:
    st.caption("Sentinel-2 images (every 2–5 days, 10 m pixels). For each image only the cloud-free part of the field is "
               "used. **Observations** are the measured index values; **interpretations** say what they may mean – "
               "always check in the field. A vegetation index is not a yield measurement.")
    s = st.session_state
    b, c = st.columns(2)
    period = b.selectbox("Period", list(PERIODS), index=1, key="sat_period")
    years = c.selectbox("Compare with earlier years", [0, 1, 2, 3], index=3, key="sat_years",
                        help="Same time of year in earlier years, to see if the field is greener or less green than usual.")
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
    if two:
        _compare(ser, geom, gkey)
        return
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
    every = pd.DataFrame(res["all"])[["date", "clear", "ndvi", "ndmi", "ndwi", "pixels"]].rename(columns={"clear": "share cloud-free"})
    with st.expander("All images in the period (including cloudy ones)"):
        st.dataframe(every, hide_index=True, use_container_width=True)
    downloads.buttons("sat", "satellite", downloads.excel({"Images": every, "Sources": pd.DataFrame({"Notes": [sat.SOURCE]})}))


def _compare(ser: list[dict], geom: dict, gkey: str) -> None:
    dates = [x["date"] for x in reversed(ser)]
    day = dt.date.fromisoformat(dates[0])
    ago = lambda x: abs((day - dt.date.fromisoformat(x)).days - 365)              # noqa: E731
    best = min(dates, key=ago)                                                     # the same time last year, if there is an image
    a, b = st.columns(2)
    d1 = a.selectbox("Date", dates, key="sat_d1")
    d2 = b.selectbox("Compare with", dates, index=dates.index(best) if ago(best) <= 45 else min(len(dates) - 1, 3), key="sat_d2")
    if d1 == d2:
        st.info("Choose two different dates.")
        return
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
    _change_part(r1, r2, gkey, geom)
    st.caption(f"Change between the two dates: NDVI {r1['ndvi'] - r2['ndvi']:+.2f}, NDMI {r1['ndmi'] - r2['ndmi']:+.2f}. "
               "Colours: red = little green, yellow = medium, green = dense. Each square is one 10 m satellite pixel.")


def _change_part(r1: dict, r2: dict, gkey: str, geom: dict) -> None:
    st.markdown("#### 🔀 Where did it change?")
    if r1["date"] < r2["date"]:
        r1, r2 = r2, r1                                                            # always from the older to the newer date
    try:
        with st.spinner("Comparing every pixel…"):
            c = _change((r1["id"], r1.get("offset", 0)), (r2["id"], r2.get("offset", 0)), gkey)
    except (requests.RequestException, ValueError, KeyError) as e:
        print("change map:", repr(e))
        st.info("The change map is not available right now. Try again in a few minutes.")
        return
    if not c["pixels"]:
        st.info("Clouds hide the field on one of the two dates. Choose another date.")
        return
    k = st.columns(4)
    k[0].metric("Less green", f"{100 * c['less']:.0f} %")
    k[1].metric("About the same", f"{100 * (1 - c['less'] - c['more']):.0f} %")
    k[2].metric("Greener", f"{100 * c['more']:.0f} %")
    k[3].metric("Seen on both dates", f"{100 * c['seen']:.0f} %")
    _map(geom, c["png"], f"sat_change_{r1['date']}_{r2['date']}_{gkey[-12:]}", 380)
    _legend(sl.CHANGE_COLOURS)
    st.caption(f"From {r2['date']} to {r1['date']}. A change counts from {sl.CHANGE:g} NDVI. Harvest, another planting date and another crop also change the colour: "
               "visit the brown parts before you decide.")


def _since(book: dict, name: str, geom: dict, today: dt.date) -> None:
    s = st.session_state
    st.caption("How green was this land each year since 2000? It uses the clearest Landsat images of each year. A long fall can be a sign of tired or eroded "
               "land, but also of new houses, another crop or drier years.")
    ring = geom["coordinates"][0]
    small = farm_map.area_ha(ring) * 10000 < sl.SMALL_M2
    a, b = st.columns(2)
    months = SEASONS[a.selectbox("Months", list(SEASONS), key="sat_months", help="The sky is clearest in the dry season, so the years compare better.")]
    where = b.selectbox("Land", ["The field and the land around it (300 m)", "Only the field"], index=0 if small else 1, key=f"sat_where_{small}")
    if where.startswith("The field"):
        geom = sat.square(*sl.middle(geom), 150)
    elif small:
        st.info("This field is small for Landsat (pixels of 30 m): the result is only a rough guide.")
    run = (sat.key(geom), months)
    if s.get("sat_since") != run:
        st.caption("The first time takes about one minute (about 100 images); after that it is instant.")
        if not st.button("📈 Read the years since 2000", type="primary"):
            return
    try:
        with st.spinner("Reading Landsat images since 2000…"):
            got = _history(run[0], months, today.replace(day=1).isoformat())
        s.sat_since = run
    except (requests.RequestException, RuntimeError, KeyError, ValueError) as e:
        print("landsat:", repr(e))
        st.error("The satellite service is not answering right now. Try again in a few minutes.")
        return
    ys = got["years"]
    if not ys:
        st.warning("No cloud-free image was found for this land.")
        return
    df = pd.DataFrame(ys)
    st.line_chart(df.set_index("year")[["ndvi"]].rename(columns={"ndvi": "NDVI (green cover)"}), x_label="Year", y_label="NDVI", color="#2e7d32")
    t = sl.trend(ys)
    if t is None:
        st.info(f"Only {len(ys)} years have a clear image: too few to speak of a trend.")
    elif t["word"] == "down":
        st.warning(f"Less green over the years: NDVI {t['per10']:+.3f} every 10 years, {t['from']} to {t['to']}.")
        st.write("Possible reasons: erosion or tired soil, fewer trees, new houses or roads, another crop, or drier years. Look at the land and ask the older neighbours.")
    elif t["word"] == "up":
        st.success(f"Greener over the years: NDVI {t['per10']:+.3f} every 10 years, {t['from']} to {t['to']}.")
    else:
        st.info(f"No clear change between {t['from']} and {t['to']}: the years go up and down.")
    table = df.rename(columns={"year": "Year", "ndvi": "NDVI", "images": "Images used"})
    with st.expander("See the numbers of each year"):
        st.dataframe(table.astype({"Year": str}), hide_index=True, use_container_width=True)
    downloads.buttons("since", "green_cover_since_2000", downloads.excel({"Years": table, "Sources": pd.DataFrame({"Notes": [sl.LANDSAT_SOURCE]})}))
    if t and st.button("💾 Keep this in the farm's record", key="sat_keep_trend"):
        _keep(book, {"kind": "trend", "field": name, "date": today.isoformat(), **t, "source": "Landsat Collection 2"})
    st.caption(f"{got['images']} images read. The value of a year is the middle of its clear images. " + sl.LANDSAT_SOURCE)
    st.caption("Landsat 5 and 7 (before 2013) are corrected to match Landsat 8 and 9. A trend is named only when a statistical test (Mann-Kendall) supports it and "
               "the newer satellites show the same direction.")


def _land(book: dict, name: str, geom: dict) -> None:
    st.caption("What covers the land: trees, crops, grass, water, buildings. Made by ESA from satellite images of 2021.")
    size = {"1 km around the field": 1000, "250 m around the field": 250, "Only the field": 0}
    half = size[st.radio("Land", list(size), key="sat_cover_size", horizontal=True)]
    if half:
        area = sat.square(*sl.middle(geom), half)
    else:
        area = geom
    try:
        with st.spinner("Reading the land cover map…"):
            got = _cover(sat.key(area))
    except (requests.RequestException, KeyError, ValueError) as e:
        print("land cover:", repr(e))
        st.error("The satellite service is not answering right now. Try again in a few minutes.")
        return
    if not got or not got["shares"]:
        st.info("No land cover map for this place.")
        return
    a, b = st.columns([3, 2])
    with a:
        _map(area, got["png"], f"sat_cover_{half}_{sat.key(geom)[-12:]}", 420)
        _legend([sl.CLASSES[k] for k in got["shares"] if k in sl.CLASSES])
    df = pd.DataFrame([{"Land cover": sl.CLASSES[k][0], "Share (%)": round(100 * v, 1)} for k, v in got["shares"].items() if k in sl.CLASSES])
    b.dataframe(df, hide_index=True, use_container_width=True)
    first, share = df.iloc[0]
    b.metric("Most of this land", first, f"{share:g} %", delta_color="off")
    downloads.buttons("cover", "land_cover", downloads.excel({"Land cover": df, "Sources": pd.DataFrame({"Notes": [sl.COVER_SOURCE]})}))
    if st.button("💾 Keep this in the farm's record", key="sat_keep_cover"):
        _keep(book, {"kind": "cover", "field": name, "date": "2021", "around_m": half, "first": first, "share": float(share), "source": "ESA WorldCover 2021"})
    st.caption("A model made this map: about 3 of 4 pixels are right. Small fields, trees between crops and new houses are often wrong. " + sl.COVER_SOURCE)


def _map(geom: dict, png: bytes | None, key: str, height: int = 300) -> None:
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
    farm_map.st_folium(m, key=key, height=height, use_container_width=True, returned_objects=[])
