"""Three parts of Farm management: water log, field check and farm score. The rules are in farm_records.py."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

import copilot as cp
import design as ds
import downloads
import farm_mgmt as fm
import farm_records as fr
import i18n

COLOUR = [ds.GREEN, "#d9b310", "#f07f22", ds.RED]


def _tag(level: int | None) -> tuple[str, str]:
    return ("No data", ds.GREY) if level is None else (cp.LEVELS[level], COLOUR[level])


def _where(name: str) -> str:
    return cp.words([name], i18n.tr)


# ---------------- water log ----------------
def water(book: dict, boqs: dict, forecast: list[dict], today: dt.date, table, bump) -> None:
    s = st.session_state
    book.setdefault("watering", [])
    st.subheader("🚿 Water log")
    st.caption("Write each watering in one line. The app compares it with the need of the crop and says if it is too little, right or too much.")
    plans = {fm.plan_label(p): p for p, r in fr.growing(book, boqs, today) if r.get("water")}
    if not plans:
        st.info("No watered crop is in the field now. Crops with “Rain only” need no water log.")
    else:
        rows = fr.water_state(book, boqs, today, forecast)
        need, given = sum(x["need"] for x in rows), sum(x["given"] for x in rows)
        short = [x for x in rows if x["level"] and (x["pct"] or 0) < 100]
        ds.kpis([("water_drop", "Water given, last 14 days", f"{given:,.1f} m³", f"Times watered: {sum(x['times'] for x in rows)}", ds.BLUE),
                 ("calculate", "Water needed, last 14 days", f"{need:,.1f} m³", "By the usual climate of these weeks", ds.VIOLET),
                 ("priority_high", "Crops with too little water", str(len(short)), f"Watered crops in the field: {len(rows)}", COLOUR[2] if short else ds.GREEN)])
        with st.container(border=True, key="db_card_water"):
            ds.head("flag", "What to look at first")
            ds.show(*(ds.row(_where(x["name"]), x["what"], *_tag(x["level"]), "water_drop") for x in rows))
        for x in rows:
            if x["level"] or x["level"] is None:
                st.markdown(f"**{_where(x['name'])}**  \n{i18n.tr('Why it matters')}: {i18n.tr(fr.WATER_WHY)}  \n➡️ {i18n.tr(x['next'])}")
        st.markdown("#### ➕ Write a watering")
        unit = st.radio("How do you measure the water?", list(fr.UNITS), key="wl_unit", horizontal=True)
        with st.form("wl_add"):
            a, b, c = st.columns(3)
            plan = a.selectbox("Crop plan", list(plans), key="wl_plan")
            day = b.date_input("Date", value=today, max_value=today, key="wl_day")
            how = c.selectbox("How", fr.HOW, key="wl_how", help="Choose “Rain was enough” for a week without watering: then the app does not ask for water in those 7 days.")
            a, b, c = st.columns(3)
            amount = a.number_input(unit, min_value=0.0, value=0.0, step=1.0, key=f"wl_amount_{unit}")
            flow = b.number_input("Water of the pump (litres per minute)", min_value=0.0, value=float(s.get("wl_flow_last", 0.0)), step=5.0, key="wl_flow",
                                  help="Fill a 20 litre jerrycan and count the seconds: 20 × 60 ÷ seconds = litres per minute.") if fr.UNITS[unit] is None else 0.0
            note = c.text_input("Note", key="wl_note")
            go = st.form_submit_button("Save the watering", type="primary")
        if go:
            m3 = fr.to_m3(amount, unit, flow)
            if how != fr.RAIN and m3 <= 0:
                st.error("Write how much water was given, and the litres per minute when you count hours.")
            else:
                s.wl_flow_last = flow or s.get("wl_flow_last", 0.0)
                fr.add_water(book, plans[plan]["id"], day, how, m3, note.strip())
                bump()
                st.toast("Saved in the farm book.")
                st.rerun()
    if book["watering"]:
        st.markdown("#### 📒 Water written down")
        table("watering", {"id": "id", "date": "Date", "plan_id": "Crop plan", "how": "How", "m3": "Water (m³)", "note": "Note"}, dates=("date",), plan_col="plan_id",
              config={"how": st.column_config.SelectboxColumn("How", options=list(fr.HOW)), "m3": st.column_config.NumberColumn("Water (m³)", min_value=0, format="%.2f")})
    st.caption("The need is an estimate: FAO-56 crop water of an average year (NASA POWER) minus useful rain. In a wetter or cooler week the crop needs less, so feel the soil first. "
               "1 m³ = 1,000 litres = 50 jerrycans.")


# ---------------- field check ----------------
def checks(book: dict, boqs: dict, today: dt.date, table, bump) -> None:
    s = st.session_state
    book.setdefault("inspections", [])
    st.subheader("📋 Field check")
    st.caption("Walk through one plot, answer five questions and get the tasks. It takes about two minutes for each plot.")
    if not book["plots"]:
        st.info("Add your plots first: 🌱 Fields → 🗺️ Plots & seasons.")
        return
    late = fr.not_checked(book, boqs, today)
    if late:
        with st.container(border=True, key="db_card_look"):
            ds.head("search", "Plots to visit now")
            crop = {p.get("plot"): p.get("crop") for p, _ in fr.growing(book, boqs, today)}
            ds.show(*(ds.row(_where(f"{crop.get(p) or ''} · {p}"), "Nobody checked this plot yet." if n is None else f"The last look was {n} days ago.", *_tag(1), "footprint") for p, n in late))
            ds.show(ds.note("A disease or a pest seen in the first week costs little. Seen late, it can take a large part of the harvest."))
    names = [p.get("name") for p in book["plots"] if p.get("name")]
    first = late[0][0] if late and late[0][0] in names else names[0]
    with st.form("fc_add"):
        a, b, c = st.columns(3)
        plot = a.selectbox("Plot", names, index=names.index(first), key=f"fc_plot_{s.get('mg_ver', 0)}")
        day = b.date_input("Date", value=today, max_value=today, key="fc_day")
        who = c.selectbox("Checked by", ["", *(w["name"] for w in book["workers"] if w.get("name"))], key="fc_who")
        answers = {}
        cols = st.columns(2)
        for i, (key, (question, options)) in enumerate(fr.CHECKS.items()):
            answers[key] = cols[i % 2].radio(question, options, key=f"fc_{key}_{s.get('mg_ver', 0)}", horizontal=True)
        note = st.text_input("What else did you see?", key=f"fc_note_{s.get('mg_ver', 0)}")
        go = st.form_submit_button("Save the check", type="primary")
    if go:
        x = fr.add_check(book, boqs, plot, day, answers, who, note.strip())
        s.fc_last = x["id"]
        bump()
        st.rerun()
    last = next((x for x in book["inspections"] if x.get("id") == s.get("fc_last")), None)
    if last and not fr.findings(last):
        st.success(f"Saved. Nothing wrong was found on plot {last['plot']}. Look again in one week.")
    open_ = fr.open_findings(book, today)
    if open_:
        st.markdown("#### 🔎 What was found, and what to do next")
    for x, got in open_:
        with st.container(border=True):
            st.markdown(f"**{_where((x.get('crop') or i18n.tr('No crop')) + ' · ' + str(x['plot']))}** · {fm.d(x['date']):%d %b %Y}" + (f" · {x['by']}" if x.get("by") else ""))
            ds.show(*(ds.row(f["what"], f["why"], *_tag(f["level"]), "report") for f in got))
            for f in got:
                st.markdown(f"➡️ {i18n.tr(f['next'])}")
            have = {t.get("check_key") for t in book["tasks"] if t.get("check_id") == x["id"]}
            if all(f["key"] in have for f in got):
                st.caption("The tasks are in ✅ Tasks & workers. A finding goes away when its task is Done.")
            elif st.button("✅ Make tasks from this check", key=f"fc_do_{x['id']}"):
                fr.make_tasks(book, x, today, x.get("by") or "")
                bump()
                st.rerun()
    if book["inspections"]:
        st.markdown("#### 📒 All checks")
        table("inspections", {"id": "id", "date": "Date", "plot": "Plot", "crop": "Crop", "plants": "Plants", "leaves": "Leaves", "pests": "Insects", "weeds": "Weeds", "soil": "Soil", "by": "Checked by",
                              "note": "Note"}, dates=("date",), dynamic=True,
              config={**{k: st.column_config.SelectboxColumn(lab, options=list(fr.CHECKS[k][1])) for k, lab in
                         (("plants", "Plants"), ("leaves", "Leaves"), ("pests", "Insects"), ("weeds", "Weeds"), ("soil", "Soil"))},
                      "plot": st.column_config.SelectboxColumn("Plot", options=names)})
    st.caption("The advice comes from fixed rules, not from AI. For a sick plant take a photo in 🔎 Monitoring → 🩺 Plant doctor, and ask the extension officer before you spray.")


# ---------------- farm score ----------------
def score(book: dict, boqs: dict, today: dt.date) -> None:
    st.subheader("🏅 Farm score")
    st.caption("How well the farm is run, from 0 to 100, counted from your own records. You can see where each point comes from.")
    x = fr.score(book, boqs, today)
    paint = lambda p: ds.GREY if p is None else ds.GREEN if p >= 80 else COLOUR[1] if p >= 60 else COLOUR[2] if p >= 40 else ds.RED  # noqa: E731
    a, b = st.columns([1, 1.8])
    with a, st.container(border=True, key="db_card_score", height="stretch"):
        ds.head("workspace_premium", "Farm score")
        if x["total"] is None:
            ds.show("<div style='text-align:center'>", ds.donut([(0, ds.GREY)], "–", 170), "</div>")
            st.write(f"There are records for {x['known']} of 8 parts. The score starts with {fr.MIN_PARTS} parts.")
        else:
            ds.show("<div style='text-align:center'>", ds.donut([(x["total"] / 100, paint(x["total"]))], str(x["total"]), 170), "</div>")
            st.markdown(f"<div style='text-align:center'><b>{i18n.tr(x['grade'])}</b></div>", unsafe_allow_html=True)
            st.caption(f"Average of the {x['known']} parts that have records, all with the same weight.")
    with b, st.container(border=True, key="db_card_parts", height="stretch"):
        ds.head("checklist", "Where the points come from")
        ds.show(*(ds.row(p["name"], p["fact"], "No data" if p["points"] is None else f"{p['points']} / 100", paint(p["points"]), p["symbol"]) for p in x["parts"]))
    up = fr.raise_score(x)
    if up:
        st.markdown("#### ⬆️ How to raise the score")
        for i, p in enumerate(up, 1):
            st.markdown(f"**{i}. {i18n.tr(p['name'])}** ({i18n.tr('up to')} +{p['gain']})  \n➡️ {i18n.tr(p['next'])}")
    none = [p for p in x["parts"] if p["points"] is None]
    if none:
        st.markdown(f"**{i18n.tr('Not counted, because there are no records')}:** " + ", ".join(i18n.tr(p["name"]) for p in none))
    df = pd.DataFrame([{"Part": p["name"], "Points": p["points"], "What the records say": p["fact"], "How it is counted": p["how"], "What to do next": p["next"]} for p in x["parts"]])
    with st.expander("How each part is counted"):
        st.dataframe(df[["Part", "How it is counted"]], hide_index=True, use_container_width=True)
    downloads.buttons("score", f"farm_score_{today}", downloads.excel({"Farm score": df}))
    st.caption("The score is only as good as the records, and nobody has checked them. It helps you to improve the farm; it is not a certificate and not a credit rating. "
               "Two farms can only be compared when they keep the same records.")
