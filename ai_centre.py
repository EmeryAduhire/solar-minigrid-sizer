"""Page "AI centre": ask the AI, risk radar, what if and weekly report, all about the farm that is open. The thinking is in copilot.py."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

import ai_chat
import areas
import copilot as cp
import copilot_pdf
import dashboard
import design as ds
import downloads
import farm_mgmt as fm
import greenhouse_tab
import i18n
import manage_tab
import menu
import projects as prj

SECTIONS = ["💬 Ask", "🎯 Risk radar", "🔮 What if", "📰 Weekly report"]
COLOUR = [ds.GREEN, "#d9b310", "#f07f22", ds.RED]
NONE = ds.GREY
DEFAULTS = {"ai_sec": SECTIONS[0], "wi_case": "My own numbers", "wi_rain": 0, "wi_warm": 0.0, "wi_price": 0, "wi_cost": 0}
MAX_FARMS = 25


def farm(lat: float, lon: float, country: str) -> dict:
    """The open farm with everything the rules need. 'open' is False when there is none: then only the place is known."""
    s = st.session_state
    book = s.get("mg_book")
    return _farm(book or fm.new_book("", "", lat, lon), bool(book), lat, lon, country)


def _farm(book: dict, is_open: bool, lat: float, lon: float, country: str) -> dict:
    f = book["farm"]
    lat, lon = fm.num(f.get("lat")) or lat, fm.num(f.get("lon")) or lon
    at = areas.locate(lat, lon)
    code = f.get("sector_code") if areas.info(f.get("sector_code")) else at["code"] if at else None
    clim = greenhouse_tab._climate(lat, lon)[0] if book["crop_plans"] else None
    return {"book": book, "open": is_open, "lat": lat, "lon": lon, "code": code, "country": areas.info(code)["country"] if code else country,
            "clim": clim, "boqs": manage_tab._boqs(book, clim, lat), "days": dashboard.forecast(lat, lon), "today": dt.date.today()}


def args(f: dict) -> tuple:
    return f["book"], f["boqs"], f["days"], f["today"], f["code"], f["country"]


def _demo(lat: float, lon: float) -> None:
    s = st.session_state
    s.mg_book = fm.demo_book(greenhouse_tab._climate(lat, lon)[0], lat, lon, s.get("f_district", ""), dt.date.today())


def _go_ask(text: str) -> None:
    st.session_state.ai_sec = SECTIONS[0]
    ai_chat._say(text)


def render(lat: float, lon: float, country: str, store=None, user: str | None = None) -> None:
    s = st.session_state
    for k, v in DEFAULTS.items():
        s[k] = s.get(k, v)                                   # keep the choices when a part is hidden
    if s.ai_sec not in SECTIONS:
        s.ai_sec = SECTIONS[0]
    st.title("🤖 AI centre")
    sec = st.radio("Section", SECTIONS, key="ai_sec", horizontal=True, label_visibility="collapsed")
    book = s.get("mg_book")
    if book:
        name = book["farm"]["name"]
        st.caption(f"🧑‍🌾 {i18n.tr('Open farm')}: **{name}**" + (f" · {i18n.tr('example data, not a real farm')}" if name.startswith("DEMO") else ""))
    else:
        with st.container(border=True):
            a, b, c = st.columns([2.4, 1.3, 1.3], vertical_alignment="center")
            a.write("**No farm is open.** Open your farm and this page works with your own plots, tasks, stores and money.")
            b.button("🧑‍🌾 Open or create my farm", key="ai_open_farm", on_click=menu.go, args=("manage",), use_container_width=True, type="primary")
            c.button("🧪 Try with the DEMO farm", key="ai_demo", on_click=_demo, args=(lat, lon), use_container_width=True)
    if sec == SECTIONS[0]:
        ai_chat.render(lat, lon, country, {"book": book, "full": lambda: farm(lat, lon, country)} if book else None)      # forecast and climate only when a question needs them
        return
    with st.spinner("Looking at the farm, the forecast and the satellite data..."):
        f = farm(lat, lon, country)
    if sec == SECTIONS[1]:
        _radar(f, store, user)
    elif sec == SECTIONS[2]:
        _what_if(f)
    else:
        _week(f)


# ---------------- risk radar ----------------
def _place(f: dict) -> str:
    i = areas.info(f["code"]) if f["code"] else None
    return f"{i['sector']}, {i['district']}" if i else ""


def _radar(f: dict, store, user: str | None) -> None:
    rows = cp.radar(*args(f))
    count = [sum(x["level"] == i for x in rows) for i in range(4)]
    ds.kpis([(icon, cp.LEVELS[i], str(count[i]), note, COLOUR[i]) for i, icon, note in (
        (3, "crisis_alert", "Do it today"), (2, "priority_high", "Do it in the next days"), (1, "visibility", "Look again next week"), (0, "check_circle", "Nothing found"))])
    a, b = st.columns([1, 1.6])
    with a, st.container(border=True, key="db_card_dial", height="stretch"):
        ds.head("radar", "Risk radar", _place(f))
        ds.show("<div style='text-align:center'>", ds.dial([(i18n.tr(x["name"]), x["level"], NONE if x["level"] is None else COLOUR[x["level"]])
                                                            for k in cp.PARTS for x in rows if x["key"] == k]), "</div>")
        ds.show(ds.legend([*((cp.LEVELS[i], COLOUR[i]) for i in (3, 2, 1, 0)), ("No data", NONE)]))
    with b, st.container(border=True, key="db_card_first", height="stretch"):
        ds.head("flag", "What to look at first")
        ds.show(*(ds.row(x["name"], x["signs"][0]["what"] if x["signs"] else cp.EMPTY[x["key"]] if x["level"] is None else "No warning found in your data.",
                         "No data" if x["level"] is None else cp.LEVELS[x["level"]], NONE if x["level"] is None else COLOUR[x["level"]], x["symbol"]) for x in rows))
    todo = [x for x in rows if x["level"]]
    if todo:
        st.subheader("Why, and what to do next")
    for n, x in enumerate(todo):
        with st.expander(f"{i18n.tr(x['name'])}: {i18n.tr(cp.LEVELS[x['level']]).lower()}", expanded=n < 2):
            for z in x["signs"]:
                st.markdown(f"**{i18n.tr(z['what'])}**" + (f"  \n🔹 {cp.words(z['where'], i18n.tr)}" if z["where"] else "") + f"  \n➡️ {i18n.tr(z['next'])}")
            st.caption(f"{i18n.tr('Why it matters')}: {i18n.tr(x['why'])}")
    st.button("💬 Ask the AI about these risks", key="ai_ask_risk", on_click=_go_ask, args=(i18n.tr("Which of my farm's risks should I solve first, and how?"),))
    st.caption("Fixed rules on your farm book, the forecast of the next 16 days (Open-Meteo), satellite greenness (NASA MODIS), rain (CHIRPS) and market prices (WFP). "
               "“No warning” means that nothing was found in the data, not that there is no danger. Go and look before you decide.")
    if user:
        _all_farms(store, user, f["country"])


def _all_farms(store, user: str, country: str) -> None:
    s = st.session_state
    mine = manage_tab._my_farms(store, user)
    if not mine:
        return
    st.subheader("🚜 All my farms")
    st.caption("Farms in your account and farms shared with you, the most urgent first.")
    if st.button(f"Check {min(len(mine), MAX_FARMS)} farms now", key="ai_all"):
        out = []
        with st.spinner("Checking the farms..."):
            for label, p in list(mine.items())[:MAX_FARMS]:
                try:
                    full = store.get_project(p["id"])
                    if not full or not prj.visible([full], user, ""):
                        continue
                    f = _farm({**fm.new_book(), **full["data"]["book"]}, True, 0.0, 0.0, country)
                    top = [x for x in cp.radar(*args(f)) if x["level"]]
                    out.append({"level": top[0]["level"] if top else 0, "Farm": p.get("name") or label, "Place": _place(f) or f["book"]["farm"].get("district") or "–",
                                "State": cp.LEVELS[top[0]["level"] if top else 0], "First reason": top[0]["signs"][0]["what"] if top else "–",
                                "Warnings": len(top), "Late tasks": len(fm.task_alerts(f["book"], f["today"])["overdue"])})
                except Exception as e:                       # one broken farm must not hide the others
                    print("radar of a farm:", repr(e))
                    out.append({"level": -1, "Farm": p.get("name") or label, "Place": "–", "State": "Could not be read", "First reason": "–", "Warnings": 0, "Late tasks": 0})
        s.ai_farms = (user, sorted(out, key=lambda x: -x["level"]))
    got = s.get("ai_farms")
    if got and got[0] == user and got[1]:
        df = pd.DataFrame(got[1]).drop(columns="level")
        st.dataframe(df, hide_index=True, use_container_width=True)
        downloads.buttons("ai_farms", "my_farms_radar", downloads.excel({"Farms": df}))


# ---------------- what if ----------------
def _need_plan(f: dict) -> bool:
    if f["book"]["crop_plans"]:
        return False
    st.info("This part needs a crop plan: open your farm and add one in 🌱 Fields → 🌱 Crop plans.")
    return True


def _what_if(f: dict) -> None:
    s, cur = st.session_state, f["book"]["farm"].get("currency", "USD")
    st.write("Try a bad season on paper before it comes. Move the sliders and see what happens to the harvest, the water and the money.")
    if _need_plan(f):
        return
    ready = cp.cases(f["code"])
    if s.wi_case not in ready:
        s.wi_case = "My own numbers"

    def fill() -> None:
        for k, v in ready[s.wi_case].items():
            s[f"wi_{k}"] = v

    def own() -> None:
        s.wi_case = "My own numbers"
    st.selectbox("Example", list(ready), key="wi_case", on_change=fill)
    a, b, c, d = st.columns(4)
    a.slider("🌧️ Rain (%)", -80, 60, key="wi_rain", step=1, on_change=own, disabled=not f["clim"])
    b.slider("🌡️ Warmer by (°C)", 0.0, 4.0, key="wi_warm", step=.5, on_change=own, disabled=not f["clim"])
    c.slider("💰 Selling price (%)", -60, 60, key="wi_price", step=1, on_change=own)
    d.slider("🧾 Cost of inputs (%)", -30, 100, key="wi_cost", step=1, on_change=own)
    dry = cp.driest(f["code"])
    if dry:
        st.caption(f"The driest year of 2016–2025 here had {dry[1]:,} mm of rain, {-dry[0]} % less than the average of {dry[2]:,} mm.")
    if not f["clim"]:
        st.warning("NASA climate is not answering, so rain and heat cannot be tried now. Price and cost work.")
    w = cp.what_if(f["book"], f["clim"], f["lat"], f["today"], s.wi_rain, s.wi_warm, s.wi_price, s.wi_cost)
    if not w["rows"]:
        st.info("All crop plans are finished. Add the plan of the next season to try it here.")
        return
    t = w["total"]
    bad = COLOUR[3] if t["profit2"] < 0 else COLOUR[2] if t["profit2"] < .8 * t["profit"] else ds.GREEN
    ds.kpis([("payments", "Profit in this case", f"{cur} {t['profit2']:,.0f}", f"As planned: {cur} {t['profit']:,.0f}", bad),
             ("grass", "Harvest in this case", f"{t['kg2']:,} kg", f"As planned: {t['kg']:,} kg", ds.AMBER),
             ("water_drop", "Water to give", f"{t['water2']:,.0f} m³", f"As planned: {t['water']:,.0f} m³", ds.BLUE),
             ("price_check", "Room before a loss", f"{w['room']} %" if w["room"] is not None and w["room"] > 0 else "–", "How far prices can still fall in this case", ds.VIOLET)])
    with st.container(border=True):
        for title, text in cp.meaning(w, cur):
            st.markdown(f"**{i18n.tr(title)}:** {i18n.tr(text)}")
    df = pd.DataFrame([{"Crop": r["crop"], "Plot": r["plot"], "Harvest planned (kg)": r["kg"], "Harvest in this case (kg)": r["kg2"], f"Profit planned ({cur})": r["profit"],
                        f"Profit in this case ({cur})": r["profit2"], "Water planned (m³)": r["water"], "Water in this case (m³)": r["water2"]} for r in w["rows"]])
    st.dataframe(df, hide_index=True, use_container_width=True)
    weak = [r for r in w["rows"] if r["rainfed"] and (r["served"] or 100) < 60]
    if weak:
        st.warning(f"{i18n.tr('Even in a usual year the rain gives only a part of the water')}: " + ", ".join(f"{i18n.tr(r['crop'])} ({r['plot']}) {r['served']} %" for r in weak)
                   + ". " + i18n.tr("The planned harvest is probably too high without watering."))
    downloads.buttons("what_if", "what_if", downloads.excel({"What if": df}))
    st.caption("An estimate, not a forecast. Water: NASA POWER climate and FAO crop water. Harvest of crops without watering: FAO yield response (Irrigation and Drainage Paper 56, table 24); "
               "less sure when much water is missing. More rain is not counted as more harvest, and too much rain, pests and disease are not in it.")


# ---------------- weekly report ----------------
@st.cache_data(show_spinner=False, max_entries=20)
def _files(key: str, _w: dict, name: str, period: str) -> tuple[bytes, bytes]:
    """Excel and PDF, made once for the same report and language."""
    return downloads.excel({k: pd.DataFrame(v) for k, v in cp.week_tables(_w, name, period, i18n.tr).items()}), copilot_pdf.build(_w, name, period)


def _week(f: dict) -> None:
    w = cp.week(*args(f))
    cur, name = w["currency"], f["book"]["farm"]["name"] or _place(f)
    period = f"{i18n.tr(format(w['from'], '%d %b %Y'))} – {i18n.tr(format(w['to'], '%d %b %Y'))}"
    ds.head("calendar_month", "The week", period)
    ds.kpis([("task_alt", "Tasks this week", str(len(w["jobs"])), f"Late: {len(w['late'])}", COLOUR[3] if w["late"] else ds.GREEN),
             ("rainy", "Rain, next 7 days (forecast)", f"{w['rain']:.0f} mm" if w["rain"] is not None else "–",
              f"Wettest day: {fm.d(w['wettest']['date']):%d %b %Y}" if w["wettest"] and w["wettest"]["rain"] >= 1 else "No rainy day in sight" if w["wettest"] else cp.EMPTY["weather"], ds.BLUE),
             ("shopping_cart", "Inputs to buy", str(len(w["buy"])), f"Needed this week: {len(w['buy_now'])}", ds.AMBER),
             ("payments", "Earned in the last 7 days", f"{cur} {w['earned']:,.0f}", f"Spent: {cur} {w['spent']:,.0f}", ds.VIOLET)])
    top = cp.first_jobs(w)
    with st.container(border=True):
        st.markdown(f"**{i18n.tr('First things this week')}**")
        if not top:
            st.write("No warning found in your data. Do the planned tasks and look at the plants once.")
        for i, x in enumerate(top, 1):
            st.markdown(f"**{i}. {i18n.tr(x['part'])}:** {i18n.tr(x['what'])}" + (f" 🔹 {cp.words(x['where'], i18n.tr)}" if x["where"] else "")
                        + f"  \n{i18n.tr('Why it matters')}: {i18n.tr(x['why'])}  \n➡️ {i18n.tr(x['next'])}")
    a, b = st.columns(2)
    with a:
        st.markdown(f"**{i18n.tr('Tasks')}**")
        jobs = [{"Date": f"{fm.d(t['due']):%d %b %Y}", "Task": t["task"], "How much": t.get("how_much") or "", "State": "Late" if t in w["late"] else "This week"} for t in [*w["late"], *w["jobs"]]]
        if jobs:
            st.dataframe(pd.DataFrame(jobs), hide_index=True, use_container_width=True)
        else:
            st.caption("No task is written for this week.")
        if w["water"]:
            st.markdown(f"**{i18n.tr('Water to give this week')}**")
            for plot, crop, m3 in w["water"]:
                st.write(f"- {plot}, {i18n.tr(crop)}: {m3:,.1f} m³")
    with b:
        st.markdown(f"**{i18n.tr('To buy for the next 30 days')}**")
        if w["buy"]:
            st.dataframe(pd.DataFrame([{"Item": r["Item"], "Quantity": r["To buy now"], "Unit": r["Unit"], "When": "This week" if r["Item"] in w["buy_now"] else "Later"} for r in w["buy"]]),
                         hide_index=True, use_container_width=True)
        else:
            st.caption("Nothing to buy for the next 30 days.")
        st.markdown(f"**{i18n.tr('Done in the last 7 days')}**")
        done = [f"- {i18n.tr(t['task'])}" for t in w["done"][:8]] + ([f"- {i18n.tr('Harvest')}: {w['harvest']:,.0f} kg"] if w["harvest"] else [])
        if done:
            st.markdown("\n".join(done))
        else:
            st.caption("No finished task is written down for these days.")
    text = cp.week_text(w, name, period, i18n.tr)
    with st.expander("📱 Text for WhatsApp"):
        st.caption("Press the copy sign at the corner, then paste it in your group.")
        st.code(text, language=None, wrap_lines=True)
    st.markdown(f"**{i18n.tr('Take the report with you')}**")
    x, y, z = st.columns(3)
    downloads.buttons("ai_week", f"week_{w['from']}", *_files(i18n.lang() + repr(w), w, name, period), columns=(x, y))
    z.button("💬 Ask the AI to explain this week", key="ai_ask_week", on_click=_go_ask, args=(i18n.tr("Explain my week: what must I do first, and why?"),), use_container_width=True)
    st.caption("Made by fixed rules from your farm book, the forecast (Open-Meteo), satellites and market prices. It is not sent by itself: open this page once a week.")
