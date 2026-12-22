"""🌍 Whole farm on one page: every plot with its crop, stage, work, water, satellite reading and plant health, on one map.
It only brings together what the other sections already know; nothing is guessed. state() has no page code."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

import downloads
import farm_map
import farm_mgmt as fm
import i18n
import risk_maps as rm
import satellite as sat

STATES = {"red": ("🔴 Act now", "#c62828"), "orange": ("🟠 Look at it", "#ef6c00"), "green": ("🟢 No warning", "#2e7d32"), "none": ("⚪ No crop now", "#78909c")}
STEEP = 16                  # %, the same limit as in the risk maps
OLD_DAYS = 45               # an older satellite reading says little about today


def last_reading(book: dict, plot: str) -> dict | None:
    got = [x for x in book.get("satellite", []) if str(x.get("field", "")).startswith(f"Plot {plot} (")]
    return max(got, key=lambda x: str(x.get("date")), default=None)


def state(book: dict, boqs: dict, forecast: list[dict], today: dt.date) -> list[dict]:
    """One dict for each plot. 'signs' = [(colour, text)], the worst colour is the colour of the plot."""
    harvested = {h.get("plan_id") for h in book["harvests"]}
    late = {t["id"] for t in fm.task_alerts(book, today)["overdue"]}
    out = []
    for p in book["plots"]:
        name = p.get("name") or "?"
        plans = [(x, boqs[x["id"]]) for x in book["crop_plans"] if x.get("plot") == name and boqs.get(x["id"])]
        now = [(x, r) for x, r in plans if r["plant"] <= today and not (r["harvest"] <= today and x["id"] in harvested)
               and today <= r["harvest"] + dt.timedelta(days=45)]
        x, r = max(now, key=lambda z: z[1]["plant"], default=(None, None))
        nxt = min((z for z in plans if z[1]["plant"] > today), key=lambda z: z[1]["plant"], default=None)
        ids = {z[0]["id"] for z in ([(x, r)] if x else []) + ([nxt] if nxt else [])}
        tasks = sorted((t for t in book["tasks"] if t.get("plan_id") in ids and t.get("status") not in ("Done", "Cancelled") and fm.d(t.get("due"))),
                       key=lambda t: t["due"])
        n_late = sum(t["id"] in late for t in tasks)
        coming = next((t for t in tasks if t["id"] not in late), None)
        water = next(iter(fm.irrigation_schedule(r, forecast, today)), None) if r and r["harvest"] > today else None
        s = last_reading(book, name)
        old = s and (today - (fm.d(s["date"]) or today)).days > OLD_DAYS
        sick = [z for z in book.get("disease_reports", []) if z.get("plot") == name and z.get("status") == "Suspected"
                and fm.d(z.get("date")) and (today - fm.d(z["date"])).days <= 21]
        slope = fm.num(p.get("slope_pct"))
        signs = []
        if n_late:
            signs.append(("red", f"{n_late} tasks are late."))
        if r and r["harvest"] <= today:
            signs.append(("red", "The crop should be ready: harvest it and write the harvest down."))
        for z in sick:
            signs.append(("orange", f"Possible {z['problem']}: check the plants."))
        if s and s.get("level") == "watch" and not old:
            signs.append(("orange", "The satellite saw something unusual: visit the plot."))
        if slope >= STEEP:
            signs.append(("orange", "Steep land: terraces, grass strips or trees protect the soil."))
        colour = "red" if any(c == "red" for c, _ in signs) else "orange" if signs else "green" if x else "none"
        out.append({"name": name, "ring": p.get("ring"), "area_m2": fm.num(p.get("area_m2")), "height": p.get("elevation_m"), "slope": p.get("slope_pct"),
                    "soil": p.get("soil") or "", "crop": x["crop"] if x else None, "day": (today - r["plant"]).days if r else None,
                    "days": (r["harvest"] - r["plant"]).days if r else None, "harvest": r["harvest"] if r else None, "kg": r["harvest_kg"] if r else None,
                    "next": (nxt[0]["crop"], nxt[1]["plant"]) if nxt else None, "late": n_late,
                    "task": (coming["task"], fm.d(coming["due"])) if coming else None, "water_m3": water["Water (m³)"] if water else None,
                    "sat": s, "old": bool(old), "signs": signs, "colour": colour})
    return out


def table(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([{"Plot": r["name"], "State": STATES[r["colour"]][0], "Area (m²)": round(r["area_m2"]), "Crop": r["crop"] or "–",
                          "Day of the crop": f"{r['day']} / {r['days']}" if r["crop"] else "–", "Harvest from": f"{r['harvest']:%d %b %Y}" if r["harvest"] else "–",
                          "Late tasks": r["late"], "Water this week (m³)": r["water_m3"], "NDVI": r["sat"]["ndvi"] if r["sat"] else None,
                          "Image of": r["sat"]["date"] if r["sat"] else "–"} for r in rows])


def _map(rows: list[dict]) -> None:
    drawn = [r for r in rows if r["ring"]]
    if not drawn or farm_map.folium is None:
        st.info("Draw your plots in 🌱 Fields → 🗺️ Plots & seasons to see them on the map.")
        return
    fl, pts = farm_map.folium, [(y, x) for r in drawn for x, y in r["ring"]]
    m = fl.Map(location=pts[0], zoom_start=17, tiles=None, max_zoom=19, control_scale=True)
    fl.TileLayer(farm_map.ESRI.format("World_Imagery"), attr="© Esri", name="Satellite photo", max_zoom=19, max_native_zoom=18).add_to(m)
    for r in drawn:
        word, colour = STATES[r["colour"]]
        text = f"{r['name']} · {i18n.tr(r['crop'] or 'No crop now')} · {i18n.tr(word)}"
        fl.Polygon([(y, x) for x, y in r["ring"]], color=colour, weight=4, fill=True, fill_opacity=.3, tooltip=fl.Tooltip(farm_map_text(text))).add_to(m)
        y, x = farm_map.centroid(r["ring"])
        fl.Marker([y, x], icon=fl.DivIcon(icon_size=(120, 20), icon_anchor=(60, 10), html=(
            "<div style='text-align:center;font:600 13px sans-serif;color:#fff;text-shadow:0 0 3px #000,0 0 3px #000,0 0 3px #000;white-space:nowrap;"
            f"pointer-events:none'>{farm_map_text(r['name'])} {word.split()[0]}</div>"))).add_to(m)
    m.fit_bounds([[min(y for y, _ in pts), min(x for _, x in pts)], [max(y for y, _ in pts), max(x for _, x in pts)]])
    try:
        farm_map.st_folium(m, key="tw_map", height=420, use_container_width=True, returned_objects=[])
    except (ValueError, KeyError, TypeError) as e:
        print("twin map:", repr(e))
        st.info("The map is not available right now.")


def farm_map_text(s: str) -> str:
    """Typed names can hold < or &: they must stay text on the map."""
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render(book: dict, boqs: dict, forecast: list[dict], today: dt.date) -> None:
    st.subheader("🌍 The whole farm on one page")
    st.caption("Every plot with its crop, work, water and last satellite reading. It uses only what you wrote or measured in the other sections.")
    rows = state(book, boqs, forecast, today)
    if not rows:
        st.info("Add your plots first: 🌱 Fields → 🗺️ Plots & seasons.")
        return
    k = st.columns(4)
    for c, (name, (word, _)) in zip(k, STATES.items()):
        c.metric(word, sum(r["colour"] == name for r in rows))
    _map(rows)
    df = table(rows)
    st.dataframe(df, hide_index=True, use_container_width=True)
    downloads.buttons("twin", "whole_farm", downloads.excel({"Plots": df, "Signs": pd.DataFrame(
        [{"Plot": r["name"], "State": STATES[c][0], "Sign": t} for r in rows for c, t in r["signs"]])}))
    names = [r["name"] for r in rows]
    if st.session_state.get("tw_plot") not in names:
        st.session_state["tw_plot"] = names[0]
    st.markdown("#### 🔎 One plot")
    _plot(rows[names.index(st.selectbox("Plot", names, key="tw_plot"))])
    _around(book, forecast)


def _plot(r: dict) -> None:
    for colour, text in r["signs"]:
        (st.error if colour == "red" else st.warning)(text)
    if not r["signs"]:
        st.success("No warning for this plot.")
    k = st.columns(4)
    k[0].metric("Area", f"{r['area_m2']:,.0f} m²")
    k[1].metric("Crop now", r["crop"] or "–")
    k[2].metric("Harvest from", f"{r['harvest']:%d %b %Y}" if r["harvest"] else "–")
    k[3].metric("Water this week", f"{r['water_m3']:g} m³" if r["water_m3"] is not None else "–")
    if r["crop"]:
        st.progress(min(max(r["day"] / max(r["days"], 1), 0), 1.0), text=f"Day {r['day']} of about {r['days']}")
    if r["task"]:
        st.write(f"{i18n.tr('**Next work:**')} {i18n.tr(r['task'][0])} ({r['task'][1]:%d %b %Y})")
    if r["next"]:
        st.write(f"**Next crop:** {r['next'][0]}, planting {r['next'][1]:%d %b %Y}")
    s = r["sat"]
    if s:
        st.write(f"**Satellite, image of {s['date']}:** NDVI {s['ndvi']:.2f} ({sat.ndvi_class(s['ndvi'])})")
        if r["old"]:
            st.caption("This reading is old. Get a new one in 🔎 Monitoring → 🛰️ Satellite.")
    else:
        st.caption("No satellite reading kept for this plot. Get one in 🔎 Monitoring → 🛰️ Satellite and press 💾.")
    land = [f"{i18n.tr('Height')}: {r['height']:,.0f} m" if r["height"] else "", f"{i18n.tr('Slope')}: {r['slope']:g} %" if r["slope"] else "",
            f"{i18n.tr('Soil')}: {r['soil']}" if r["soil"] else ""]
    if any(land):
        st.caption(" · ".join(x for x in land if x))


def _around(book: dict, forecast: list[dict]) -> None:
    st.markdown("#### 🌦️ Around the farm")
    k = st.columns(4)
    week = forecast[:7]
    k[0].metric("Rain, next 7 days (forecast)", f"{sum(fm.num(x['rain']) for x in week):.0f} mm" if week else "–")
    k[1].metric("Hottest day, next 7 days (forecast)", f"{max(fm.num(x['tmax']) for x in week):.0f} °C" if week else "–")
    land = {x["kind"]: x for x in book.get("land", [])}         # the last one kept of each kind
    t, c = land.get("trend"), land.get("cover")
    k[2].metric("Green cover since 2000", {"up": "Greener", "down": "Less green", "none": "No clear change"}[t["word"]] if t else "–")
    k[3].metric("Most of the land around", c["first"] if c else "–", f"{c['share']} %" if c else None, delta_color="off")
    code = book["farm"].get("sector_code")
    if rm.record(code):
        got = rm.risks(code)
        st.markdown("**Climate risk of the sector or area**")
        for col, (x, (_, lv)) in zip(st.columns(4), got.items()):
            col.metric(rm.RISKS[x][0], rm.LEVELS[lv])
    if not t or not c:
        st.caption("Green cover since 2000 and land around: 🔎 Monitoring → 🛰️ Satellite, then press 💾.")
