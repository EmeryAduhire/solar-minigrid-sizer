"""🩺 Plant doctor section of Farm management: photo check (AI), symptom check (no AI), saved reports and map."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

import crop_inputs as ci
import farm_ai
import farm_map
import farm_mgmt as fm
import plant_doctor as pdr

STATUS = ("Suspected", "Confirmed by expert", "Ruled out")
COLOURS = {"Disease": "red", "Pest": "orange", "Nutrient": "blue", "Water or weather": "cadetblue", "Other": "gray"}
EXTRA_CROPS = ["Banana", "Coffee", "Tea", "Avocado", "Other"]


def render(book: dict, lat: float, lon: float, today: dt.date) -> None:
    s = st.session_state
    book.setdefault("disease_reports", [])
    st.subheader("🩺 Plant doctor")
    st.caption("Find **possible** causes of a sick crop from a photo or from what you see. The result is never a sure "
               "diagnosis: check in the field and ask the extension officer or agronomist before spraying.")
    plots = [p.get("name") for p in book["plots"] if p.get("name")]
    crops_on = {p.get("plot"): p.get("crop") for p in sorted(book["crop_plans"], key=lambda p: str(p.get("plant")))}
    a, b = st.columns(2)
    plot = a.selectbox("Plot", ["(not on a plot)", *plots], key="doc_plot")
    crop_list = list(ci.BOOK) + EXTRA_CROPS
    default = crops_on.get(plot)
    crop = b.selectbox("Crop", crop_list, index=crop_list.index(default) if default in crop_list else 0,
                       key=f"doc_crop_{plot}")

    t1, t2 = st.tabs(["📷 Photo check (AI)", "📝 Symptom check (no internet AI)"])
    with t1:
        _photo(book, plot, crop, today)
    with t2:
        _symptoms(book, plot, crop, today)
    _reports(book, lat, lon, today)


def _photo(book, plot, crop, today) -> None:
    s = st.session_state
    cfg = farm_ai.config()
    if not cfg:
        st.info("The photo check needs the AI, which is switched on only on the online app. Use the symptom check.")
        return
    ok = st.checkbox("Use the AI. I am 18 or older and I am not in the EU, EEA, UK or Switzerland.", key="doc_ai_ok")
    st.caption("The photo and your note go to Google Gemini, and people there may read them. The app removes the "
               "photo's location data first. Do not show people or documents in the photo.")
    if not ok:
        return
    st.markdown("**Good photo:** close to the sick part, in daylight, sharp, one leaf or fruit filling the picture; "
                "take a second photo of the whole plant if you can.")
    up = st.file_uploader("Photo of the sick plant", type=["jpg", "jpeg", "png", "webp"], key="doc_up")
    cam = st.camera_input("Or take a photo now", key="doc_cam") if st.toggle("Use the camera", key="doc_cam_on") else None
    note = st.text_input("What do you see? (optional)", key="doc_note", max_chars=300,
                         placeholder="Example: leaves turned black in 3 days after rain; many plants")
    src = cam or up
    if src is None:
        return
    try:
        jpeg = pdr.prepare_photo(src.getvalue())
    except ValueError as e:
        st.error(str(e))
        return
    st.image(jpeg, width=260)
    log = s.setdefault("doc_log", {})
    k = (hash(jpeg), crop, note)
    if k not in log:
        if not st.button("🔍 Check this photo", type="primary"):
            return
        used = len(s.get("fm_ai_log", {})) + len(log)
        if used >= farm_ai.PER_VISIT:
            st.warning("You reached the AI limit for this visit. Use the symptom check.")
            return
        try:
            with st.spinner("Looking at the photo…"):
                log[k] = pdr.ask_photo(jpeg, crop, note, cfg)
        except RuntimeError as e:
            st.warning(f"{e} You can use the symptom check instead.")
            return
    res = log[k]
    _show_photo_result(res)
    if res["possible"] and st.button("💾 Save this report", key="doc_save_photo"):
        _save(book, plot, crop, "Photo (AI)", res["possible"], today, note)
        st.success("Saved in the farm's plant health records.")


def _show_photo_result(res: dict) -> None:
    if not res["is_plant"]:
        st.warning("The AI does not see a plant in this photo. Take a photo of the sick leaves, stem or fruit.")
        return
    if res["photo_quality"] == "poor":
        st.warning(f"Photo quality is poor{': ' + res['quality_note'] if res['quality_note'] else ''}. "
                   "Results are less reliable: take a sharper, closer photo in daylight.")
    if res["crop_seen"]:
        st.caption(f"Crop the AI sees: {res['crop_seen']}")
    if not res["possible"]:
        st.success("The AI found no clear sign of a problem in this photo.")
    for i, p in enumerate(res["possible"], 1):
        with st.container(border=True):
            st.markdown(f"**{i}. Possible {p['type'].lower()}: {p['name']}**")
            st.progress(p["confidence_pct"] / 100,
                        text=f"AI's own confidence: {p['confidence_pct']}% ({pdr.confidence_word(p['confidence_pct'])})")
            if p["signs_seen"]:
                st.markdown(f"👀 **Signs in the photo:** {p['signs_seen']}")
            if p["how_to_confirm"]:
                st.markdown(f"🔎 **Check in the field:** {p['how_to_confirm']}")
            for a in p["actions"]:
                st.markdown(f"- {a}")
    if res["healthy_chance_pct"]:
        st.caption(f"AI's estimate that the plant is healthy: {res['healthy_chance_pct']}%.")
    if res["ask_farmer"]:
        st.info(f"❓ To be more sure: {res['ask_farmer']}")
    st.caption("The confidence is the AI's own estimate from one photo; it has not been measured against lab tests, so "
               "it can be wrong. Several problems look alike. Confirm with the extension officer, RAB or a plant clinic "
               "before buying chemicals. Never give pesticide doses that are not on the label.")


def _symptoms(book, plot, crop, today) -> None:
    opts = pdr.symptom_options(crop)
    if not opts:
        st.info("No symptom list for this crop yet. Use the photo check or ask the extension officer.")
        return
    ticked = st.multiselect("What do you see? (choose all that fit)", opts, key=f"doc_sym_{crop}")
    if not ticked:
        st.caption("The list covers common problems in East Africa; it is a guide, not a full list.")
        return
    res = pdr.symptom_check(crop, ticked)
    for i, p in enumerate(res, 1):
        with st.container(border=True):
            st.markdown(f"**{i}. Possible {p['type'].lower()}: {p['name']}**")
            st.progress(p["match_pct"] / 100, text=f"Your signs match {p['match_pct']}% of its usual signs")
            st.markdown(f"🔎 **Check in the field:** {p['how_to_confirm']}")
            for a in p["actions"]:
                st.markdown(f"- {a}")
    st.caption("Match % only counts how many usual signs you ticked; it is not a probability.")
    if res and st.button("💾 Save this report", key="doc_save_sym"):
        _save(book, plot, crop, "Symptoms", [{**p, "confidence_pct": p["match_pct"]} for p in res], today,
              "; ".join(ticked))
        st.success("Saved in the farm's plant health records.")


def _save(book, plot, crop, method, possible, today, note) -> None:
    top = possible[0]
    book["disease_reports"].append({
        "id": fm._id(), "date": today.isoformat(), "plot": "" if plot.startswith("(") else plot, "crop": crop,
        "method": method, "problem": top["name"], "type": top["type"], "score_pct": top.get("confidence_pct", 0),
        "other_possible": "; ".join(p["name"] for p in possible[1:]), "status": "Suspected",
        "notes": (note or "")[:300]})


def _reports(book, lat, lon, today) -> None:
    reps = book["disease_reports"]
    st.markdown("#### 📒 Plant health records")
    if not reps:
        st.caption("No reports saved yet.")
        return
    df = pd.DataFrame(reps)
    cols = ["id", "date", "plot", "crop", "problem", "type", "method", "score_pct", "status", "other_possible", "notes"]
    df = df[[c for c in cols if c in df.columns]]
    out = st.data_editor(df, key=f"doc_ed_{len(reps)}", hide_index=True, use_container_width=True, disabled=cols[:8],
                         column_config={"id": None, "score_pct": st.column_config.NumberColumn("AI or match %"),
                                        "status": st.column_config.SelectboxColumn("Status", options=list(STATUS))})
    st.caption("When an expert confirms or rules out a problem, change the status: the summary below counts both.")
    new = {r["id"]: r for r in out.to_dict("records")}
    for r in reps:
        if r["id"] in new:
            r["status"], r["notes"] = new[r["id"]].get("status") or "Suspected", new[r["id"]].get("notes") or ""
    sm = (pd.DataFrame(reps).groupby(["problem", "type", "status"]).size().reset_index(name="reports")
          .sort_values("reports", ascending=False))
    st.dataframe(sm, hide_index=True, use_container_width=True)

    if farm_map.folium is None:
        return
    rings = {p.get("name"): p.get("ring") for p in book["plots"]}
    m = farm_map.folium.Map(location=[lat, lon], zoom_start=16, tiles=None, max_zoom=19)
    farm_map.folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                              attr="© Esri", max_zoom=19, max_native_zoom=18).add_to(m)
    pts = []
    for i, r in enumerate(reps):
        ring = rings.get(r.get("plot"))
        if ring:
            y, x = farm_map.centroid(ring)
            farm_map.folium.Polygon([(b, a) for a, b in ring], color="#ffffff", weight=1, fill=False).add_to(m)
        else:
            y, x = lat, lon
        y, x = y + (i % 5) * 0.00004, x + (i // 5 % 5) * 0.00004       # keep markers apart
        pts.append((y, x))
        colour = "green" if r.get("status") == "Ruled out" else COLOURS.get(r.get("type"), "gray")
        farm_map.folium.Marker([y, x], tooltip=f"{r['date']} · {r.get('plot') or 'farm'} · {r['crop']}: {r['problem']} "
                                               f"({r.get('status')})",
                               icon=farm_map.folium.Icon(color=colour, icon="leaf")).add_to(m)
    if pts:
        m.fit_bounds([[min(p[0] for p in pts) - .0004, min(p[1] for p in pts) - .0004],
                      [max(p[0] for p in pts) + .0004, max(p[1] for p in pts) + .0004]])
    st.markdown("**Where problems were seen** (red disease · orange pest · blue nutrient · teal water/weather · "
                "green ruled out)")
    farm_map.st_folium(m, key=f"doc_map_{len(reps)}", height=320, use_container_width=True, returned_objects=[])
    st.caption("Reports stay in this farm's records. A district disease map needs many farms' reports in the "
               "database (roadmap: institutional dashboard), shown only as totals.")
