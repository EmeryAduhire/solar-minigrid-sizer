"""Farm Management page: business plan, plots and map, seasons, crop plans, tasks, workers, stock, money,
irrigation and climate, harvest, performance and reports. Engine: farm_mgmt.py. Saved as a farm file or,
when signed in, as a project in the existing store."""
from __future__ import annotations

import datetime as dt
import io
import json
import math

import pandas as pd
import pydeck as pdk
import streamlit as st

import areas as rg
import auth
import crop_inputs as ci
import downloads
import farm_map
import farm_mgmt as fm
import farm_records
import farm_tables
import farm_twin
import greenhouse_tab
import hazards
import i18n
import manage_pdf
import market_tab
import doctor_tab
import places
import projects as prj
import records_tab
import satellite_tab
import site_people
import sustain_tab
from store import FarmChanged, TablesMissing

GROUPS = {"🏠 Overview": ["📊 Dashboard", "🌍 Whole farm", "🏅 Farm score", "📈 Reports"],
          "🌱 Fields": ["🗺️ Plots & seasons", "🌱 Crop plans", "📋 Field check", "🧺 Harvest"],
          "👷 Work": ["✅ Tasks & workers", "📍 Site & people", "📦 Stock"],
          "💵 Finance": ["💰 Money", "🛒 Sell", "🎯 Business plan"],
          "🔎 Monitoring": ["💧 Water & climate", "🚿 Water log", "🛰️ Satellite", "🩺 Plant doctor"],
          "🌳 Nature": ["🌳 Trees & soil", "📄 Impact report"]}
SECTIONS = [x for g in GROUPS.values() for x in g]


# ---------------- helpers ----------------
def _book() -> dict:
    return st.session_state["mg_book"]


def _bump() -> None:
    """The book was changed by code (not by a table): tables start again from the book."""
    s = st.session_state
    s.mg_ver = s.get("mg_ver", 0) + 1
    for k in [k for k in s.keys() if str(k).startswith("mg_base_")]:
        del s[k]


def _plan_names(book: dict) -> dict[str, str]:
    return {p["id"]: fm.plan_label(p) for p in book["crop_plans"]}


def _table(name: str, cols: dict, dates=(), plan_col: str | None = None, hide=("id",), dynamic=True,
           config: dict | None = None, rows: list | None = None, height="auto", sig: str = "") -> None:
    """Editable table bound to book[name]. cols: {field: label}. plan_col: field holding a crop plan id.

    The table starts from a fixed copy of the records (kept until the book is changed by code, see _bump),
    because Streamlit re-applies the user's edits to whatever data it is given on every rerun.
    """
    book = _book()
    ver = st.session_state.get("mg_ver", 0)
    names = _plan_names(book)
    back = {v: k for k, v in names.items()}
    tag = f"{name}_{ver}_{sig}"
    src = st.session_state.setdefault(f"mg_base_{tag}", json.loads(json.dumps(book[name] if rows is None else rows,
                                                                             default=str)))
    df = pd.DataFrame([{f: r.get(f) for f in cols} for r in src], columns=list(cols))
    for f in dates:
        df[f] = pd.to_datetime(df[f], errors="coerce").dt.date
    if plan_col:
        df[plan_col] = df[plan_col].map(lambda x: names.get(x, "Whole farm"))
    cfg = {f: None for f in hide if f in cols}
    for f in dates:
        cfg[f] = st.column_config.DateColumn(cols[f], format="DD MMM YYYY")
    if plan_col:
        cfg[plan_col] = st.column_config.SelectboxColumn(cols[plan_col], options=["Whole farm", *names.values()])
    cfg.update(config or {})
    for f, lab in cols.items():
        cfg.setdefault(f, st.column_config.Column(lab))
    out = st.data_editor(df, key=f"mg_ed_{tag}", hide_index=True,
                         use_container_width=True, num_rows="dynamic" if dynamic else "fixed", column_config=cfg,
                         height=height)
    recs = []
    for r in out.to_dict("records"):
        if all(v is None or v == "" or (isinstance(v, float) and pd.isna(v)) for k, v in r.items() if k != "id"):
            continue
        r = {k: (None if isinstance(v, float) and pd.isna(v) else v) for k, v in r.items()}
        for f in dates:
            r[f] = r[f].isoformat() if isinstance(r[f], (dt.date, pd.Timestamp)) else (r[f] or "")
        if plan_col:
            r[plan_col] = back.get(r[plan_col], "")
        r["id"] = r.get("id") or fm._id()
        recs.append(r)
    if rows is None:
        # keep fields the table does not show
        old = {r.get("id"): r for r in book[name]}
        book[name] = [{**old.get(r["id"], {}), **r} for r in recs]
    else:
        st.session_state[f"mg_rows_{name}"] = recs


def _money(v) -> str:
    b = _book()["farm"]
    return f"{b.get('currency', 'USD')} {fm.num(v):,.0f}"


@st.cache_data(ttl=3 * 3600, show_spinner=False, max_entries=200)
def _forecast(lat: float, lon: float) -> list[dict]:
    return hazards.forecast(lat, lon)


def _boqs(book: dict, clim, lat) -> dict:
    fx = fm.num(book["farm"].get("fx"), 1.0) or 1.0
    return {p["id"]: fm.plan_boq(p, clim, lat, fx) for p in book["crop_plans"]}


def _section() -> str:
    """Two short rows instead of 13 choices: first the group, then its parts."""
    s = st.session_state
    s.mg_sec = s.get("mg_sec") if s.get("mg_sec") in SECTIONS else SECTIONS[0]
    s.mg_grp = next(g for g, parts in GROUPS.items() if s.mg_sec in parts)
    st.radio("Group", list(GROUPS), key="mg_grp", horizontal=True, label_visibility="collapsed",
             on_change=lambda: s.update(mg_sec=GROUPS[s.mg_grp][0]))
    return st.radio("Section", GROUPS[s.mg_grp], key="mg_sec", horizontal=True, label_visibility="collapsed")


# ---------------- page ----------------
def render(lat: float, lon: float, site: str, store=None, user: str | None = None,
           role: str | None = None) -> None:
    s = st.session_state
    st.title("🧑‍🌾 Farm management")
    st.caption("Plan and run the whole farm: business plan, plots, seasons, crops, tasks and workers, stock, money, "
               "water, climate risks and harvest. The plans use this app's crop BOQ, NASA climate and the weather forecast.")
    today = dt.date.today()
    clim, near = greenhouse_tab._climate(lat, lon)

    if "mg_book" not in s:
        _start(lat, lon, site, clim, today, store, user)
        _totals(store, user, role)
        return
    book = _book()
    f = book["farm"]
    blat, blon = fm.num(f.get("lat"), lat) or lat, fm.num(f.get("lon"), lon) or lon
    if (blat, blon) != (lat, lon):
        clim, near = greenhouse_tab._climate(blat, blon)
    if near:
        st.warning(f"Climate from **{near}**, the nearest saved place (NASA is not answering).")
    if book["farm"]["name"].startswith("DEMO"):
        st.info("🧪 **DEMO farm with example data.** Numbers are examples, not records of a real farm. "
                "Start a new farm when you want to use your own data.")
    try:
        fc_days = _forecast(round(blat, 2), round(blon, 2))
    except Exception as e:
        print("forecast error:", repr(e))
        fc_days = []

    sec = _section()
    if fm.sync_task_uses(book):
        _bump()
    boqs = _boqs(book, clim, blat)
    {"📊 Dashboard": lambda: _dashboard(book, boqs, fc_days, today),
     "🌍 Whole farm": lambda: farm_twin.render(book, boqs, fc_days, today),
     "🏅 Farm score": lambda: records_tab.score(book, boqs, today),
     "📋 Field check": lambda: records_tab.checks(book, boqs, today, _table, _bump),
     "🚿 Water log": lambda: records_tab.water(book, boqs, fc_days, today, _table, _bump),
     "🎯 Business plan": lambda: _business(book, boqs),
     "🗺️ Plots & seasons": lambda: _plots(book, blat, blon),
     "🌱 Crop plans": lambda: _crops(book, boqs, clim, blat, today),
     "✅ Tasks & workers": lambda: _tasks(book, today),
     "📍 Site & people": lambda: site_people.render(book, store, user, s.get("mg_project") or {}, _may_edit(store, user, role), blat, blon),
     "📦 Stock": lambda: _stock(book, today),
     "💰 Money": lambda: _finance(book, boqs),
     "🛒 Sell": lambda: market_tab.sell(book, store, user, role, _may_edit(store, user, role), blat, blon, today, _bump),
     "💧 Water & climate": lambda: _climate(book, boqs, clim, blat, fc_days, today),
     "🛰️ Satellite": lambda: satellite_tab.render(book, blat, blon, today),
     "🩺 Plant doctor": lambda: doctor_tab.render(book, blat, blon, today),
     "🧺 Harvest": lambda: _harvest(book, boqs),
     "🌳 Trees & soil": lambda: sustain_tab.render(book, clim, today, _table),
     "📄 Impact report": lambda: sustain_tab.report(book, today),
     "📈 Reports": lambda: _reports(book, boqs, fc_days, today, store, user)}[sec]()
    st.divider()
    _save_bar(book, boqs, store, user, role)


def _start(lat, lon, site, clim, today, store, user) -> None:
    s = st.session_state
    st.subheader("Start")
    a, b, c = st.columns(3)
    with a:
        st.markdown("**🆕 New farm**")
        name = st.text_input("Farm name", value=site or "My farm", key="mg_new_name")
        cur = st.text_input("Currency", value=places.MONEY[s.get("ui_country", "Rwanda")][0],
                               key=f"mg_new_cur_{s.get('ui_country')}", max_chars=6)
        fx = st.number_input(f"1 USD = how many {cur}", value=dict(places.MONEY.values()).get(cur, 1.0), min_value=0.0001,
                             key=f"mg_new_fx_{cur}", help="Used only to turn the typical input prices into your currency. Check today's rate.")
        if st.button("Create farm", type="primary", use_container_width=True):
            bk = fm.new_book(name.strip() or "My farm", s.get("f_district", ""), lat, lon)
            bk["farm"].update(currency=cur.strip() or "USD", fx=fx)
            s.mg_book = bk
            _bump()
            st.rerun()
    with b:
        st.markdown("**🧪 See an example**")
        st.caption("A DEMO farm with 3 plots, beans, potatoes and cabbage, tasks, stock and costs. Clearly marked as example data.")
        if st.button("Open the DEMO farm", use_container_width=True):
            s.mg_book = fm.demo_book(clim, lat, lon, s.get("f_district", ""), today)
            _bump()
            st.rerun()
    with c:
        st.markdown("**📂 Open my farm file**")
        up = st.file_uploader("Farm file (.json)", type=["json"], key="mg_upload")
        if up is not None:
            try:
                bk = json.loads(up.getvalue().decode("utf-8"))
                base = fm.new_book()
                if not isinstance(bk, dict) or "farm" not in bk:
                    raise ValueError
                s.mg_book = {**base, **{k: v for k, v in bk.items() if k in base}}
                _bump()
                st.rerun()
            except (ValueError, UnicodeDecodeError):
                st.error("This is not a farm file from this app.")
        mine = _my_farms(store, user)
        if mine:
            pick = st.selectbox("Or open from my account", list(mine), key="mg_pick")
            if st.button("Open", use_container_width=True):
                _open_farm(store, user, mine[pick]["id"])


def _my_farms(store, user) -> dict:
    """{label: farm without content}, own farms and farms shared with me."""
    if not (store and user):
        return {}
    try:
        farms = store.list_farms(user)
    except Exception as e:
        print("list farms:", repr(e))
        st.warning("Your saved farms cannot be read right now. Try again in a minute.")
        return {}
    out: dict = {}
    for p in farms:
        lab = f"{prj.label(p, user)}  ·  {str(p.get('updated_at') or '')[:16].replace('T', ' ')}"
        while lab in out:
            lab += " "
        out[lab] = p
    return out


def _meta(p: dict) -> dict:
    return {k: p.get(k) for k in ("id", "name", "owner", "shared_with", "updated_at")}


def _open_farm(store, user, pid: str) -> None:
    s = st.session_state
    try:
        p = store.get_project(pid)
    except Exception as e:
        print("open farm:", repr(e))
        p = None
    if not p or not prj.visible([p], user, ""):          # the rights may have changed since the list was made
        st.error("This farm cannot be opened. It may have been deleted, or is no longer shared with you.")
        return
    s.mg_book = {**fm.new_book(), **p["data"]["book"]}
    s.mg_project = _meta(p)
    _bump()
    st.rerun()


def _save_farm(book, boqs, store, user, role, share=None) -> None:
    s = st.session_state
    try:
        s.mg_project = _meta(farm_tables.save(store, user, role, s.get("mg_project") or {}, book, boqs, share))
        s.pop("mg_totals", None)
        st.success("Saved to your account." if share is None else "Sharing saved.")
    except farm_tables.NotAllowed:
        st.error("You can read this farm but not change it. Download the farm file to keep your version.")
    except FarmChanged:
        st.error("Somebody else saved this farm after you opened it, so nothing was overwritten. Download your farm file, "
                 "then close this farm and open it again.")
    except Exception as e:
        print("save farm:", repr(e))
        st.error("Saving is not available right now. Download the farm file instead.")


def _may_edit(store, user, role) -> bool:
    cp = st.session_state.get("mg_project") or {}
    return not cp.get("id") or bool(store and user and prj.can_edit_farm(cp, user, role))


def _save_bar(book, boqs, store, user, role) -> None:
    s = st.session_state
    cp = s.get("mg_project") or {}
    can = bool(store and user) and (not cp.get("id") or prj.can_edit_farm(cp, user, role))
    a, b, c = st.columns(3)
    name = book["farm"]["name"].replace(" ", "_")[:40]
    a.download_button("💾 Save farm file (.json)", data=json.dumps(book, indent=1, default=str),
                      file_name=f"{name}_farm.json", mime="application/json", use_container_width=True,
                      help="Keep this file: open it next time to continue. It works without an account.")
    save = can and b.button("☁️ Save to my account" if cp.get("owner", user) == user else "☁️ Save this shared farm",
                            use_container_width=True)
    if not user:
        b.caption("Sign in (👤 Account, left panel) to also save farms to your account.")
    elif not can:
        b.caption(f"👁️ Shared by {cp.get('owner')}: you can read this farm, not change it.")
    if c.button("Close this farm", use_container_width=True):
        for k in ("mg_book", "mg_project"):
            s.pop(k, None)
        st.rerun()
    if save:
        _save_farm(book, boqs, store, user, role)
        cp = s.get("mg_project") or {}
    if can:
        st.caption("Saved farms count in the totals that institutions see. They never see names or single farms, only "
                   f"groups of {farm_tables.MIN_PEOPLE} or more farm owners. The app's owner and admins see all totals.")
    if can and cp.get("id") and cp.get("owner") == user:
        with st.expander(f"🤝 Share this farm ({len(cp.get('shared_with') or [])} people)"):
            st.caption("People you add can read **everything** in this farm, also workers and money. An agronomist can also "
                       "change it. Remove an email to stop sharing.")
            txt = st.text_area("Emails, one per line", value="\n".join(cp.get("shared_with") or []),
                               key=f"mg_share_{cp['id']}_{cp.get('updated_at')}")
            if st.button("Save sharing"):
                emails = list(dict.fromkeys(auth.normalise(x) for x in txt.replace(",", "\n").split("\n") if x.strip()))
                bad = [x for x in emails if not auth.valid_email(x)]
                if bad:
                    st.error(f"Not an email address: {', '.join(bad)}")
                else:
                    _save_farm(book, boqs, store, user, role, [x for x in emails if x != user])


def _totals(store, user, role) -> None:
    """Totals over many farms, as far as this role may see them."""
    s = st.session_state
    if not (store and user and role):
        return
    sc, here = farm_tables.scope(role), s.get("ui_country", "Rwanda")
    title = {"all": "all farms", "groups": "all farms, without names"}.get(sc, "my farms and farms shared with me")
    with st.expander(f"📊 Totals: {title}", expanded=role == "institution"):
        if st.button("Show totals"):
            try:
                s.mg_totals = {"user": user, "role": role, "country": here,
                               "data": farm_tables.totals_for(store, user, role, here)}
            except TablesMissing:
                s.pop("mg_totals", None)
                st.info("The farm tables are not set up in the database yet." + (
                    " Run supabase_farm_management.sql in Supabase (SQL Editor)." if sc == "all" else ""))
            except Exception as e:
                print("totals:", repr(e))
                st.error("Totals are not available right now.")
        got = s.get("mg_totals") or {}
        if (got.get("user"), got.get("role"), got.get("country")) == (user, role, here):
            d = got["data"]
            st.markdown(f"**{here}**")
            if d["total"]:
                k = st.columns(4)
                k[0].metric("Farms", d["total"]["Farms"])
                k[1].metric("Land", f"{d['total']['Land (ha)']:,.2f} ha")
                k[2].metric("Harvest so far", f"{d['total']['Actual harvest (kg)']:,.0f} kg",
                            f"plan {d['total']['Planned harvest (kg)']:,.0f} kg", delta_color="off")
                k[3].metric("Income so far", f"USD {d['total']['Income (USD)']:,.0f}",
                            f"cost USD {d['total']['Cost (USD)']:,.0f}", delta_color="off")
                st.dataframe(pd.DataFrame(d["districts"]), hide_index=True, use_container_width=True)
                if d["sectors"]:
                    _sectors(d)
                if d["crops"]:
                    st.markdown("**By crop**")
                    st.dataframe(pd.DataFrame(d["crops"]), hide_index=True, use_container_width=True)
            else:
                st.info("No farms to add up yet.")
            if d.get("elsewhere"):
                st.caption(f"{d['elsewhere']} more farms are outside this country. Change 🌍 Country at the top to see theirs.")
            if d["hidden"] or d["sectors_hidden"] or d["crops_hidden"]:
                st.caption(f"Left out to protect privacy: {d['hidden']} districts (also not in the totals above), "
                           f"{d['sectors_hidden']} sectors and {d['crops_hidden']} crops. Groups need {farm_tables.MIN_PEOPLE} farm "
                           "owners, and nobody may be found by subtracting.")
            st.caption("From the farms saved in this app only: not official statistics. Farmers type these numbers. Example "
                       "farms are not counted. Money is changed to USD at each farm's own rate.")
        if role == "owner":
            st.caption("Farms saved before the tables existed are added here once:")
            if st.button("Fill the tables from saved farms"):
                try:
                    store.farm_rows("farms")                # stops here when the tables are missing
                    n, failed = farm_tables.refresh_all(store)
                    s.pop("mg_totals", None)
                    st.success(f"{n} farms are in the tables.")
                    if failed:
                        st.warning("Not added: " + ", ".join(failed))
                except TablesMissing:
                    st.info("Run supabase_farm_management.sql in Supabase first.")
                except Exception as e:
                    print("fill tables:", repr(e))
                    st.error("This is not available right now.")


def _sectors(d: dict) -> None:
    """Totals by sector or area: filter, map, table and, for my own scope, the farms by name."""
    st.markdown("**By sector or area**")
    a, b = st.columns(2)
    dist = a.selectbox("District", ["All districts", *dict.fromkeys(r["District"] for r in d["sectors"])], key="mg_tot_d")
    rows = [r for r in d["sectors"] if dist in ("All districts", r["District"])]
    show = b.selectbox("Show on the map", ["Farms", "Land (ha)", "Planned harvest (kg)", "Actual harvest (kg)"], key="mg_tot_m")
    by = {rg.districts().get(r["District"], {}).get(r["Sector"]): r for r in rows}
    by.pop(None, None)
    if by:
        top = max(r[show] for r in by.values()) or 1
        feats = []
        for f in (x for name in dict.fromkeys(r["District"] for r in by.values()) for x in rg.features(district=name)):
            r, p = by.get(f["properties"]["code"]), f["properties"]
            c = [round(226 + (16 - 226) * r[show] / top), round(238 + (78 - 238) * r[show] / top),
                 round(246 + (122 - 246) * r[show] / top), 220] if r else [150, 150, 150, 40]
            feats.append({**f, "label": f"{p['sector']}, {p['district']}: " + (f"{show} {r[show]:,}" if r else "no data shown"), "fill": c})
        xs = [q for f in feats for poly in f["geometry"]["coordinates"] for q in poly[0]]
        w = max(max(x for x, _ in xs) - min(x for x, _ in xs), max(y for _, y in xs) - min(y for _, y in xs))
        st.pydeck_chart(pdk.Deck(map_style=None, tooltip={"text": "{label}"}, initial_view_state=pdk.ViewState(
            latitude=(min(y for _, y in xs) + max(y for _, y in xs)) / 2, longitude=(min(x for x, _ in xs) + max(x for x, _ in xs)) / 2,
            zoom=max(3.5, min(11, 9.6 - 1.45 * math.log(max(w, .15) / .35)))),
            layers=[pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": feats}, pickable=True,
                              get_fill_color="fill", get_line_color=[120, 120, 120], line_width_min_pixels=1)]),
            use_container_width=True, height=420)
        st.caption(f"Darker = more ({show.lower()}, up to {top:,}). Grey = no data shown. {rg.source(r['District'] for r in by.values())}")
    names = {"Sector": "Sector / area"}
    st.dataframe(pd.DataFrame(rows).rename(columns=names), hide_index=True, use_container_width=True)
    if any(r["Sector"] == "Not given" for r in rows):
        st.caption("*Not given*: open the farm, go to 🗺️ Plots & seasons, set the 📍 sector or area and save.")
    if d.get("farms"):
        with st.expander("Farms by sector or area"):
            st.dataframe(pd.DataFrame([r for r in d["farms"] if dist in ("All districts", r["District"])]).rename(columns=names), hide_index=True,
                         use_container_width=True)


# ---------------- sections ----------------
def _dashboard(book, boqs, fc_days, today) -> None:
    t = fm.totals(book, boqs)
    st.subheader(f"{book['farm']['name']}")
    k = st.columns(4)
    k[0].metric("Farm land", f"{fm.plots_area(book) / 10000:,.2f} ha", f"{len(book['plots'])} plots", delta_color="off")
    k[1].metric("Crop plans", len(book["crop_plans"]), f"{len(book['seasons'])} seasons", delta_color="off")
    k[2].metric("Spent / planned", _money(t["actual_cost"]), f"plan {_money(t['planned_cost'])}", delta_color="off")
    k[3].metric("Net profit so far", _money(t["net_profit"]), f"plan {_money(t['planned_income'] - t['planned_cost'])}",
                delta_color="off")
    k = st.columns(4)
    k[0].metric("Harvest", f"{t['actual_kg']:,.0f} kg", f"plan {t['planned_kg']:,.0f} kg", delta_color="off")
    k[1].metric("Income", _money(t["income"]), f"plan {_money(t['planned_income'])}", delta_color="off")
    al = fm.task_alerts(book, today)
    k[2].metric("Tasks this week", len(al["soon"]), f"{len(al['overdue'])} late", delta_color="inverse" if al["overdue"] else "off")
    low = [r for r in fm.stock_report(book, today) if r["Status"].startswith(("🔴", "🟠", "❌"))]
    k[3].metric("Stock to buy now", len(low))

    st.markdown("#### 🔔 Alerts")
    n = 0
    for tk in al["overdue"][:6]:
        st.error(f"Late since {fm.d(tk['due']):%d %b}: **{tk['task']}** – {_plan_names(book).get(tk['plan_id'], '')}")
        n += 1
    for tk in al["soon"][:6]:
        st.warning(f"Due {fm.d(tk['due']):%a %d %b}: **{tk['task']}** {tk.get('how_much') or ''} – "
                   f"{_plan_names(book).get(tk['plan_id'], '')}" + (f" · 👤 {tk['worker']}" if tk.get("worker") else ""))
        n += 1
    for r in low[:6]:
        st.warning(f"📦 {r['Status']}: **{r['Item']}** – buy about {r['To buy now']:g} {r['Unit']}")
        n += 1
    for r in fm.weather_task_risks(book, fc_days, today)[:6]:
        st.warning(f"🌦️ {fm.d(r['Due']):%a %d %b}, **{r['Task']}**: {r['Weather risk']}")
        n += 1
    for a in hazards.alerts(fc_days) if fc_days else []:
        st.warning(f"⚠️ Forecast: {a['text']} ({', '.join(fm.d(x).strftime('%d %b') for x in a['dates'][:4])})")
        n += 1
    for x in farm_records.water_state(book, boqs, today, fc_days):
        if x["level"]:
            st.warning(f"🚿 **{i18n.tr(x['crop'])}** ({x['plot']}): {i18n.tr(x['what'])} {i18n.tr(x['next'])}")
            n += 1
    for x, got in farm_records.open_findings(book, today):
        for f in got:
            st.warning(f"📋 **{x['plot']}**, {fm.d(x['date']):%d %b %Y}: {i18n.tr(f['what'])} {i18n.tr(f['next'])}")
            n += 1
    latest: dict = {}
    for x in book.get("satellite", []):
        if x.get("date", "") >= latest.get(x.get("field"), {}).get("date", ""):
            latest[x.get("field")] = x
    for x in latest.values():
        if x.get("level") == "watch":
            st.warning(f"🛰️ {x['field']}, image of {x['date']} (NDVI {x['ndvi']:.2f}): {x['interpretation']}")
            n += 1
    for r in book.get("disease_reports", []):
        if r.get("status") == "Suspected" and fm.d(r.get("date")) and (today - fm.d(r["date"])).days <= 21:
            st.warning(f"🩺 {fm.d(r['date']):%d %b}, {r.get('plot') or 'farm'} · {r['crop']}: possible {r['problem']} – "
                       "check the field and confirm with an expert.")
            n += 1
    for r in fm.rotation_check(book):
        if r["Level"] == "🔴":
            st.error(f"🔄 {i18n.tr('Plot')} {r['Plot']}: {i18n.tr(r['Finding'])} {i18n.tr(r['Advice'])}")
            n += 1
    if not n:
        st.success("Nothing urgent. Good work!")
    st.caption("Alerts show here in the app. The forecast is Open-Meteo (a model forecast, not an observation).")

    bud = fm.budget(book, boqs)
    if bud:
        st.markdown("#### Planned and actual cost by category")
        st.bar_chart(pd.DataFrame(bud).set_index("Category")[["Planned", "Actual"]], stack=False)
    perf = fm.performance(book, boqs)
    if perf:
        st.markdown("#### Crop plans: planned and actual income")
        st.bar_chart(pd.DataFrame(perf).set_index("Crop plan")[["Planned income", "Actual income"]], stack=False)


def _business(book, boqs) -> None:
    f = book["farm"]
    st.subheader("Farm details")
    a, b, c = st.columns(3)
    f["name"] = a.text_input("Farm name", value=f.get("name", ""), key=f"mg_fn_{st.session_state.get('mg_ver', 0)}")
    f["owner"] = b.text_input("Owner / cooperative / company", value=f.get("owner", ""),
                              key=f"mg_fo_{st.session_state.get('mg_ver', 0)}")
    c.text_input("Currency (set when the farm was created)", value=f.get("currency", "USD"), disabled=True)
    st.subheader("🎯 Goals and targets")
    st.caption("Income, net profit, harvest and land are measured by the app from your records; for other goals type what is achieved.")
    _table("goals", {"id": "id", "goal": "Goal", "measure": "Measure", "target": "Target", "achieved": "Achieved (other goals)",
                     "by": "By"}, dates=("by",),
           config={"measure": st.column_config.SelectboxColumn("Measure", options=list(fm.GOAL_MEASURES)),
                   "target": st.column_config.NumberColumn("Target", min_value=0)})
    g = fm.goal_progress(book, boqs)
    if g:
        st.dataframe(pd.DataFrame(g), hide_index=True, use_container_width=True,
                     column_config={"Progress %": st.column_config.ProgressColumn("Progress", min_value=0, max_value=100,
                                                                                    format="%d%%")})
    st.subheader("💼 Business plan (from your crop plans)")
    perf = fm.performance(book, boqs)
    if not perf:
        st.info("Add crop plans (🌱 Crop plans) to see the expected costs, harvest and profit.")
        return
    t = fm.totals(book, boqs)
    k = st.columns(4)
    k[0].metric("Planned production cost", _money(t["planned_cost"]))
    k[1].metric("Expected harvest", f"{t['planned_kg']:,.0f} kg")
    k[2].metric("Expected income", _money(t["planned_income"]))
    k[3].metric("Expected profit (before whole-farm costs)", _money(t["planned_income"] - t["planned_cost"]))
    df = pd.DataFrame(perf)[["Crop plan", "Area (ha)", "Planned harvest (kg)", "Planned cost", "Planned income"]]
    df["Planned profit"] = df["Planned income"] - df["Planned cost"]
    df["Cost per ha"] = (df["Planned cost"] / df["Area (ha)"]).round(0)
    st.dataframe(df, hide_index=True, use_container_width=True)
    st.caption("Costs come from the crop BOQ (typical quantities and prices turned into your currency); yields and "
               "prices can be changed in 🌱 Crop plans. Track the real numbers in 💰 Money and 🧺 Harvest.")


def _location(book) -> None:
    """The farm's official district and sector (Malawi: area): from the drawn plots, or chosen by hand."""
    f, v = book["farm"], st.session_state.get("mg_ver", 0)
    now, guess = rg.info(f.get("sector_code")), rg.of_farm(book)
    if not now and not guess and places.country(None, fm.num(f.get("lat")), fm.num(f.get("lon"))) is None:
        return                                              # a country without official areas in the app

    def put(at: dict, how: str) -> None:
        f.update(sector_code=at["code"], place_how=how, district=at["district"])
    if guess and guess["how"] == "plot" and f.get("place_how") != "hand" and guess["code"] != f.get("sector_code"):
        put(guess, "plot")
        now = rg.info(guess["code"])
    st.subheader("📍 Official sector or area")
    if now:
        st.success(f"{rg.KIND[now['country']][1]} **{now['sector']}**, district **{now['district']}**, "
                   f"{now['province']} · "
                   + ("found from your drawn plots" if f.get("place_how") == "plot" else "chosen by you"))
    else:
        st.info("Not set yet. Draw a plot on the map, or choose it here from the list. Totals by sector or area need it.")
    if guess and guess["how"] == "plot" and guess["border_m"] < rg.NEAR_M:
        st.caption(f"Your plot is about {guess['border_m']} m from the border of {guess['sector']}. Check that it is right.")
    if now and guess and guess["how"] == "plot" and guess["code"] != now["code"]:
        st.warning(f"Your drawn plots are in **{guess['sector']}**, {guess['district']}, not in the one you chose.")
    with st.expander("Choose or change it", expanded=not now):
        mine = (now or {}).get("district") or rg.district_name(f.get("district")) or (guess or {}).get("district")
        ds = [d for d in rg.districts() if rg.country(d) == (rg.country(mine) or st.session_state.get("ui_country", "Rwanda"))]
        first = mine or ds[0]
        a, b, c = st.columns([2, 2, 1], vertical_alignment="bottom")
        dist = a.selectbox("District", ds, index=ds.index(first), key=f"mg_loc_d_{v}")
        ss = rg.districts()[dist]
        sec = b.selectbox(rg.KIND[rg.country(dist)][1], list(ss), index=list(ss).index(now["sector"]) if now and now["district"] == dist else None,
                          key=f"mg_loc_s_{v}_{dist}", placeholder="Choose")
        if c.button("Use it", use_container_width=True, disabled=sec is None):
            put(rg.info(ss[sec]), "hand")
            st.rerun()
        if f.get("place_how") == "hand" and guess and guess["how"] == "plot" and st.button("Take it from my drawn plots again"):
            put(guess, "plot")
            st.rerun()
        st.caption(rg.source([dist]))


def _plots(book, lat, lon) -> None:
    s = st.session_state
    _location(book)
    st.subheader("🗺️ Plots")
    st.caption("Draw each plot on the map (⬟ button, touch each corner, then the first corner again), give it a name and "
               "press Add. The area is measured from the drawing. Or type plots in the table.")
    if farm_map.folium is not None:
        try:
            m = farm_map._base_map([lat, lon])
            fg = farm_map.folium.FeatureGroup(name="My plots")
            at = rg.info(book["farm"].get("sector_code"))
            if at:
                farm_map.folium.GeoJson({"type": "Feature", "properties": {}, "geometry": rg.shape(at["code"])}, interactive=False,
                                        style_function=lambda _: {"color": "#ffb300", "weight": 2, "fill": False}).add_to(fg)
            for p in book["plots"]:
                ring = p.get("ring")
                if ring:
                    farm_map.folium.Polygon([(y, x) for x, y in ring], color="#2e7d32", weight=3, fill=True, fill_opacity=.2,
                                            tooltip=f"Plot {p.get('name')}: {fm.num(p.get('area_m2')):,.0f} m²").add_to(fg)
            out = farm_map.st_folium(m, key=f"mg_map_{s.get('mg_map_ver', 0)}", height=430, use_container_width=True,
                                     returned_objects=["all_drawings"], feature_group_to_add=fg)
            rings = [r for f_ in (out or {}).get("all_drawings") or [] for r in farm_map._rings(f_.get("geometry"))]
            if rings:
                ring = rings[-1]
                area = farm_map.area_ha(ring) * 10000
                a, b, c = st.columns([2, 1, 1])
                nm = a.text_input("Name of the plot you drew", value=f"P{len(book['plots']) + 1}", key="mg_plot_nm")
                b.metric("Area", f"{area:,.0f} m²")
                if c.button("➕ Add plot", type="primary", use_container_width=True):
                    p = {"id": fm._id(), "name": nm.strip() or f"P{len(book['plots']) + 1}", "area_m2": round(area),
                         "soil": "", "notes": "", "ring": ring}
                    try:
                        pts = tuple((y, x) for x, y in ring[:12])
                        hs = farm_map.heights(pts)
                        span = max(farm_map.perimeter_m(ring) / 3, 1)
                        p["elevation_m"] = round(sum(hs) / len(hs))
                        p["slope_pct"] = round(100 * (max(hs) - min(hs)) / span, 1)
                    except Exception as e:
                        print("plot heights:", repr(e))
                    book["plots"].append(p)
                    s.mg_map_ver = s.get("mg_map_ver", 0) + 1
                    _bump()
                    st.rerun()
        except Exception as e:
            print("plots map:", repr(e))
            st.info("The map is not available right now. Type the plots in the table.")
    _table("plots", {"id": "id", "name": "Plot", "area_m2": "Area (m²)", "soil": "Soil", "elevation_m": "Height (m)",
                     "slope_pct": "Slope % (estimate)", "notes": "Notes"},
           config={"area_m2": st.column_config.NumberColumn("Area (m²)", min_value=0),
                   "elevation_m": st.column_config.NumberColumn("Height (m)", disabled=True),
                   "slope_pct": st.column_config.NumberColumn("Slope % (estimate)", disabled=True)})
    st.caption("Height and slope: Copernicus 90 m elevation via Open-Meteo, an estimate for small plots, not a survey. "
               "Soil: type what you know (a soil test is best).")
    st.subheader("📅 Seasons")
    land = rg.country(rg.district_name(book["farm"].get("district"))) or places.country(None, book["farm"].get("lat"), book["farm"].get("lon"))
    st.caption(rg.SEASONS.get(land, rg.OTHER_SEASONS))
    _table("seasons", {"id": "id", "name": "Season", "start": "Start", "end": "End", "notes": "Notes"}, dates=("start", "end"))
    st.subheader("🔄 Crops grown before (for rotation)")
    _table("history", {"id": "id", "plot": "Plot", "season": "Season", "crop": "Crop"},
           config={"crop": st.column_config.SelectboxColumn("Crop", options=list(ci.BOOK)),
                   "plot": st.column_config.SelectboxColumn("Plot", options=[p.get("name") for p in book["plots"]])})


def _crops(book, boqs, clim, lat, today) -> None:
    s = st.session_state
    st.subheader("➕ Add a crop to a plot")
    if not book["plots"] or not book["seasons"]:
        st.info("First add at least one plot and one season (🗺️ Plots & seasons).")
        if not book["seasons"] and st.button(f"Add {fm.season_name(today)} for me"):
            book["seasons"].append({"id": fm._id(), "name": fm.season_name(today), "start": today.isoformat(),
                                    "end": (today + dt.timedelta(days=150)).isoformat(), "notes": ""})
            _bump()
            st.rerun()
        if not book["plots"]:
            return
    plots = {p["name"]: p for p in book["plots"]}
    with st.form("mg_add_plan"):
        a, b, c = st.columns(3)
        season = a.selectbox("Season", [x["name"] for x in book["seasons"]] or [fm.season_name(today)])
        plot = b.selectbox("Plot", list(plots))
        crop = c.selectbox("Crop", list(ci.BOOK))
        a, b, c, e = st.columns(4)
        area = a.number_input("Area (m²); 0 = whole plot", min_value=0.0, value=0.0, step=100.0)
        plant = b.date_input("Planting date", value=today + dt.timedelta(days=14))
        water = c.selectbox("Watering", fm.WATERING)
        acid = e.checkbox("Acid soil (add lime)")
        go = st.form_submit_button("Add crop plan, tasks and stock list", type="primary")
    if go:
        area = area or fm.num(plots[plot].get("area_m2"))
        if area <= 0:
            st.error("Give the area, or the plot's area in 🗺️ Plots.")
        else:
            fm.add_plan(book, season, plot, crop, area, plant, water, acid, clim, lat)
            _bump()
            st.success(f"Added {crop} on plot {plot}: tasks and the stock list are ready.")
            st.rerun()

    if book["crop_plans"]:
        st.subheader("🌱 Crop plans")
        st.caption("Change the expected yield and selling price to yours. Area and dates: delete the plan and add it again "
                   "so the tasks follow.")
        _table("crop_plans", {"id": "id", "season": "Season", "plot": "Plot", "crop": "Crop", "area_m2": "Area (m²)",
                              "plant": "Planting", "watering": "Watering", "yield_t_ha": "Yield (t/ha)",
                              "price_kg": f"Price per kg ({book['farm'].get('currency')})"},
               dates=("plant",), dynamic=False,
               config={k: st.column_config.Column(disabled=True) for k in ("season", "plot", "crop", "area_m2", "plant", "watering")})
        names = _plan_names(book)
        a, b = st.columns([3, 1])
        gone = a.selectbox("Delete a crop plan (with its open tasks)", ["—", *names.values()], key="mg_del_plan")
        if b.button("🗑️ Delete", use_container_width=True) and gone != "—":
            pid = {v: k for k, v in names.items()}[gone]
            book["crop_plans"] = [p for p in book["crop_plans"] if p["id"] != pid]
            book["tasks"] = [t for t in book["tasks"] if t.get("plan_id") != pid or t.get("status") == "Done"]
            _bump()
            st.rerun()
        for p in book["crop_plans"]:
            r = boqs.get(p["id"])
            if r:
                with st.expander(f"{fm.plan_label(p)} – cost {_money(r['total'])}, harvest about {r['harvest_kg']:,} kg "
                                 f"from {r['harvest']:%d %b %Y}"):
                    df = pd.DataFrame(r["rows"])[["Category", "Item", "Quantity", "Unit", "Rate", "Amount", "To buy", "When"]]
                    st.dataframe(df, hide_index=True, use_container_width=True)
                    downloads.buttons(f"mg_{p['id']}", "BOQ_" + "".join(ch if ch.isalnum() else "_" for ch in fm.plan_label(p)),
                                      downloads.excel({"BOQ": downloads.with_total(df, "Item", ["Amount"])}))

    st.subheader("🔄 Rotation check")
    rot = fm.rotation_check(book)
    if rot:
        st.dataframe(pd.DataFrame(rot), hide_index=True, use_container_width=True)
    else:
        st.caption("No rotation problem found. Add past crops in 🗺️ Plots & seasons for a full check.")
    adv = fm.rotation_advice(book)
    if adv:
        st.markdown("**Next season, suggested by plot**")
        st.dataframe(pd.DataFrame(adv), hide_index=True, use_container_width=True)
    st.subheader("📐 Land use")
    lu = fm.land_use(book)
    if lu:
        st.dataframe(pd.DataFrame(lu), hide_index=True, use_container_width=True)
    for w in fm.plot_overuse(book):
        st.warning(w)
    st.caption("Intercropping (for example maize with beans) can use more than 100% of the land.")


def _tasks(book, today) -> None:
    st.subheader("👥 Workers")
    _table("workers", {"id": "id", "name": "Name", "role": "Role", "phone": "Phone", "daily_rate":
                       f"Pay per day ({book['farm'].get('currency')})"},
           config={"daily_rate": st.column_config.NumberColumn(min_value=0)})
    st.subheader("✅ Tasks")
    names = _plan_names(book)
    a, b, c = st.columns(3)
    show = a.selectbox("Show", ["Open tasks", "Next 14 days", "Late", "Done", "All"], key="mg_tshow")
    pl = b.selectbox("Crop plan", ["All", *names.values()], key="mg_tplan")
    a_ = fm.task_alerts(book, today, 14)
    c.metric("Late / next 14 days", f"{len(a_['overdue'])} / {len(a_['soon'])}")

    def keep(t):
        due = fm.d(t.get("due"))
        if pl != "All" and names.get(t.get("plan_id")) != pl:
            return False
        if show == "Open tasks":
            return t.get("status") not in ("Done", "Cancelled")
        if show == "Next 14 days":
            return t.get("status") not in ("Done", "Cancelled") and due and today <= due <= today + dt.timedelta(days=14)
        if show == "Late":
            return t.get("status") not in ("Done", "Cancelled") and due and due < today
        if show == "Done":
            return t.get("status") == "Done"
        return True
    sig = f"{show}|{pl}"
    base = st.session_state.get(f"mg_base_tasks_{st.session_state.get('mg_ver', 0)}_{sig}")
    rows = base if base is not None else sorted([t for t in book["tasks"] if keep(t)], key=lambda t: str(t.get("due")))
    workers = [w.get("name") for w in book["workers"] if w.get("name")]
    _table("tasks", {"id": "id", "due": "Due", "task": "Task", "plan_id": "Crop plan", "category": "Type",
                     "how_much": "How much", "worker": "Worker", "status": "Status", "done_on": "Done on",
                     "person_days": "Person-days", "notes": "Notes"},
           dates=("due", "done_on"), plan_col="plan_id", rows=rows, height=420, sig=sig,
           config={"worker": st.column_config.SelectboxColumn("Worker", options=["", *workers]),
                   "status": st.column_config.SelectboxColumn("Status", options=list(fm.STATUSES), required=True),
                   "category": st.column_config.SelectboxColumn("Type", options=["Labour", "Seed", "Soil", "Fertiliser",
                                                                               "Crop protection", "Materials", "Harvest",
                                                                               "Water", "Other"]),
                   "how_much": st.column_config.Column(disabled=True)})
    edited = st.session_state.get("mg_rows_tasks", rows)
    ids = {t["id"] for t in rows}
    old = {t["id"]: t for t in book["tasks"]}
    stamped = False
    for t in edited:
        if t.get("status") == "Done" and not t.get("done_on"):
            t["done_on"] = today.isoformat()
            stamped = True
    book["tasks"] = [t for t in book["tasks"] if t["id"] not in ids] + [{**old.get(t["id"], {}), **t} for t in edited]
    if stamped or fm.sync_task_uses(book):
        _bump()
        st.rerun()
    st.caption("Mark a task **Done**: its fertiliser, seed or spray is taken out of 📦 Stock by itself. "
               "Add your own tasks in the last empty row.")
    st.subheader("📈 Worker productivity")
    ws = fm.worker_stats(book)
    if ws:
        st.dataframe(pd.DataFrame(ws), hide_index=True, use_container_width=True)


def _stock(book, today) -> None:
    st.subheader("📦 Stock levels")
    rep = fm.stock_report(book, today)
    if rep:
        st.dataframe(pd.DataFrame(rep), hide_index=True, use_container_width=True)
    else:
        st.info("Add a crop plan: its inputs appear here. You can also add items yourself below.")
    st.caption("In stock = purchases − use ± adjustments. Needed = inputs of open tasks (late ones included).")
    st.subheader("🧾 Purchases and use")
    items = [x.get("item") for x in book["stock_items"] if x.get("item")]
    _table("moves", {"id": "id", "date": "Date", "item": "Item", "type": "Type", "qty": "Quantity",
                     "cost": f"Cost paid ({book['farm'].get('currency')})", "plan_id": "For crop plan", "note": "Note",
                     "task_id": "task"},
           dates=("date",), plan_col="plan_id", hide=("id", "task_id"),
           config={"item": st.column_config.SelectboxColumn("Item", options=items),
                   "type": st.column_config.SelectboxColumn("Type", options=list(fm.MOVES), required=True),
                   "qty": st.column_config.NumberColumn("Quantity")})
    st.caption("A purchase with a cost also counts as spending in 💰 Money. 'auto: task done' lines come from finished tasks.")
    with st.expander("Items and minimum stock (equipment and other inputs too)"):
        _table("stock_items", {"id": "id", "item": "Item", "category": "Category", "unit": "Unit", "min_stock": "Minimum stock"},
               config={"category": st.column_config.SelectboxColumn("Category", options=list(fm.STOCK_CATS))})


def _finance(book, boqs) -> None:
    cur = book["farm"].get("currency")
    t = fm.totals(book, boqs)
    k = st.columns(4)
    k[0].metric("Income", _money(t["income"]))
    k[1].metric("Crop costs", _money(t["direct_cost"]))
    k[2].metric("Gross profit", _money(t["gross_profit"]), help="Income minus costs linked to a crop plan.")
    k[3].metric("Net profit", _money(t["net_profit"]), help="Gross profit minus whole-farm costs.")
    st.subheader(f"Expenses ({cur})")
    _table("expenses", {"id": "id", "date": "Date", "category": "Category", "item": "What", "amount": f"Amount ({cur})",
                        "plan_id": "For crop plan", "note": "Note"}, dates=("date",), plan_col="plan_id",
           config={"category": st.column_config.SelectboxColumn("Category", options=list(fm.EXPENSE_CATS)),
                   "amount": st.column_config.NumberColumn(min_value=0)})
    st.caption("Input purchases are recorded in 📦 Stock and counted here automatically; do not enter them twice.")
    st.subheader(f"Income ({cur})")
    _table("income", {"id": "id", "date": "Date", "plan_id": "Crop plan", "buyer": "Buyer", "qty_kg": "Sold (kg)",
                      "amount": f"Amount ({cur})", "note": "Note"}, dates=("date",), plan_col="plan_id",
           config={"amount": st.column_config.NumberColumn(min_value=0), "qty_kg": st.column_config.NumberColumn(min_value=0)})
    st.subheader("Budget: planned and actual")
    bud = fm.budget(book, boqs)
    if bud:
        st.dataframe(pd.DataFrame(bud), hide_index=True, use_container_width=True)
        st.bar_chart(pd.DataFrame(bud).set_index("Category")[["Planned", "Actual"]], stack=False)
    perf = fm.performance(book, boqs)
    if perf:
        st.subheader("By crop plan")
        st.dataframe(pd.DataFrame(perf).drop(columns=["id"]), hide_index=True, use_container_width=True)


def _climate(book, boqs, clim, lat, fc_days, today) -> None:
    st.subheader("🗓️ Best planting months (rain-fed)")
    crop = st.selectbox("Crop", list(ci.BOOK), key="mg_win_crop")
    if clim:
        st.dataframe(pd.DataFrame(fm.planting_windows(crop, clim, lat, today.year + 1)), hide_index=True,
                     use_container_width=True)
        st.caption("Share of the crop's water that average rain gives if planted mid-month (NASA POWER, average year). "
                   "Check the official season forecast (Meteo Rwanda / ICPAC) before planting: a dry or wet year changes this.")
    st.subheader("💧 Irrigation schedule")
    plans = {fm.plan_label(p): p for p in book["crop_plans"] if boqs.get(p["id"]) and boqs[p["id"]].get("water")}
    if plans:
        pick = st.selectbox("Crop plan", list(plans), key="mg_irr")
        r = boqs[plans[pick]["id"]]
        sch = fm.irrigation_schedule(r, fc_days, today)
        if sch:
            st.dataframe(pd.DataFrame(sch), hide_index=True, use_container_width=True)
            st.bar_chart(pd.DataFrame(sch).set_index("Week from")["Water (m³)"])
        st.caption(f"Crop water need: FAO-56 crop factor × reference evaporation (average of Penman-Monteith and Hargreaves, NASA POWER), minus useful rain, "
                   f"for {r['water']['method'].lower()} watering. The next 2 weeks use the Open-Meteo rain forecast. "
                   "Feel the soil: water when it is dry at finger depth.")
    else:
        st.info("No irrigated crop plan yet (rain-only plans need no schedule).")
    st.subheader("🌦️ Weather and planned tasks (next 16 days)")
    wr = fm.weather_task_risks(book, fc_days, today)
    if wr:
        st.dataframe(pd.DataFrame(wr), hide_index=True, use_container_width=True)
    elif fc_days:
        st.success("No weather problem found for the tasks of the next 16 days.")
    else:
        st.info("The forecast is not available right now.")
    rp = fm.risk_plan(book, boqs, hazards.alerts(fc_days) if fc_days else [])
    st.subheader("🛡️ Climate-risk plan")
    for a in rp["alerts"]:
        st.warning(f"Forecast: {a['text']}")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**☀️ Drought preparedness**")
        for x in rp["dry_months"]:
            st.markdown(f"- {x}")
        for x in rp["drought"]:
            st.markdown(f"- {x}")
        st.markdown("**💧 Save water**")
        for x in rp["water_saving"]:
            st.markdown(f"- {x}")
    with c2:
        st.markdown("**🌧️ Flood preparedness**")
        for x in rp["wet_months"]:
            st.markdown(f"- {x}")
        for x in rp["flood"]:
            st.markdown(f"- {x}")
        st.markdown("**⛰️ Erosion**")
        steep = [p for p in book["plots"] if fm.num(p.get("slope_pct")) >= 15]
        for p in steep:
            st.markdown(f"- Plot {p['name']} slope about {p['slope_pct']}%: terraces or grass strips needed.")
        for x in rp["erosion"]:
            st.markdown(f"- {x}")
    st.markdown("**🌳 Agroforestry ideas**")
    for x in rp["trees"]:
        st.markdown(f"- {x}")


def _harvest(book, boqs) -> None:
    st.subheader("🧺 Expected harvest")
    perf = {r["id"]: r for r in fm.performance(book, boqs)}
    rows = []
    for p in book["crop_plans"]:
        r = boqs.get(p["id"])
        if r:
            rows.append({"Crop plan": fm.plan_label(p), "Harvest from": f"{r['harvest']:%d %b %Y}",
                         "Expected (kg)": r["harvest_kg"], "Harvested (kg)": perf[p["id"]]["Actual harvest (kg)"],
                         "Achieved %": perf[p["id"]]["Yield achieved %"], "Loss %": perf[p["id"]]["Post-harvest loss %"]})
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    else:
        st.info("Add crop plans first.")
        return
    st.subheader("Record harvests")
    _table("harvests", {"id": "id", "date": "Date", "plan_id": "Crop plan", "harvested_kg": "Harvested (kg)",
                        "lost_kg": "Lost after harvest (kg)", "stored_kg": "Stored (kg)", "note": "Note"},
           dates=("date",), plan_col="plan_id",
           config={k: st.column_config.NumberColumn(min_value=0) for k in ("harvested_kg", "lost_kg", "stored_kg")})
    st.caption("Losses: rotting, pests in store, damage in transport. Sales go in 💰 Money → Income. "
               "To find a buyer, offer the harvest in 💵 Finance → 🛒 Sell.")


def _reports(book, boqs, fc_days, today, store, user) -> None:
    st.subheader("📈 Seasons compared")
    perf = fm.performance(book, boqs)
    if perf:
        df = pd.DataFrame(perf)
        ss = df.groupby("Season")[["Area (ha)", "Planned harvest (kg)", "Actual harvest (kg)", "Planned cost", "Actual cost",
                                   "Planned income", "Actual income", "Gross profit", "Water planned (m³)"]].sum().reset_index()
        st.dataframe(ss, hide_index=True, use_container_width=True)
        st.subheader("Crop performance")
        st.dataframe(df.drop(columns=["id"]), hide_index=True, use_container_width=True)
    st.subheader("⬇️ Download reports")
    xb = io.BytesIO()
    with pd.ExcelWriter(xb, engine="openpyxl") as xw:
        sheets = {"Crop plans": pd.DataFrame(perf).drop(columns=["id"]) if perf else pd.DataFrame(),
                  "Budget": pd.DataFrame(fm.budget(book, boqs)), "Tasks": pd.DataFrame(book["tasks"]),
                  "Workers": pd.DataFrame(fm.worker_stats(book)), "Stock": pd.DataFrame(fm.stock_report(book, today)),
                  "Stock moves": pd.DataFrame(book["moves"]), "Expenses": pd.DataFrame(book["expenses"]),
                  "Income": pd.DataFrame(book["income"]), "Harvests": pd.DataFrame(book["harvests"]),
                  "Plots": pd.DataFrame([{k: v for k, v in p.items() if k != "ring"} for p in book["plots"]]),
                  "Rotation": pd.DataFrame(fm.rotation_check(book)), "Goals": pd.DataFrame(fm.goal_progress(book, boqs)),
                  "Weather risks": pd.DataFrame(fm.weather_task_risks(book, fc_days, today)),
                  "Satellite record": pd.DataFrame(book.get("satellite", [])), "Trees": pd.DataFrame(book.get("trees", [])),
                  "Land work": pd.DataFrame(book.get("practices", [])),
                  "Plant health": pd.DataFrame(book.get("disease_reports", [])),
                  "Water given": pd.DataFrame([{"date": x.get("date"), "crop plan": _plan_names(book).get(x.get("plan_id"), ""), "how": x.get("how"), "m3": x.get("m3"),
                                                "note": x.get("note")} for x in book.get("watering", [])]),
                  "Field checks": pd.DataFrame([{k: v for k, v in x.items() if k not in ("id", "plan_id")} for x in book.get("inspections", [])]),
                  "Farm score": pd.DataFrame([{"Part": p["name"], "Points": p["points"], "What the records say": p["fact"], "How it is counted": p["how"]}
                                              for p in farm_records.score(book, boqs, today)["parts"]])}
        for nm, d_ in sheets.items():
            (d_ if not d_.empty else pd.DataFrame({"": ["no records yet"]})).to_excel(xw, sheet_name=nm[:31], index=False)
        downloads.polish(xw)
    name = book["farm"]["name"].replace(" ", "_")[:40]
    try:
        pdf = downloads.later(manage_pdf.build, book, boqs, fc_days, today)
    except Exception as e:
        print("farm pdf:", repr(e))
        pdf = None
    a, b = st.columns(2)
    if pdf:
        a.download_button("📄 Farm management report (PDF)", data=pdf, file_name=f"{name}_management_report.pdf",
                          mime="application/pdf", type="primary", use_container_width=True)
    b.download_button("⬇️ All records (Excel)", data=xb.getvalue(), file_name=f"{name}_records.xlsx",
                      mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", use_container_width=True)
    st.caption("The PDF has the business plan, season plan, budget, tasks for the next 60 days, stock, harvest and the "
               "climate-risk plan. The Excel file has every table.")
    st.subheader("🗺️ Files for other programs and maps")
    st.write("One zip with every table as CSV, and your drawn plots as GeoJSON (QGIS, ArcGIS) and KML (Google Earth).")
    people = st.checkbox("With names and phone numbers of people", key="mg_zip_people", help="Leave this off when you share the file with a buyer, a bank or a project.")
    st.download_button("🗜️ CSV and map files (zip)", data=farm_records.package(book, boqs, today, people), file_name=f"{name}_data.zip", mime="application/zip", key="mg_zip")
    missing = sum(not p.get("ring") for p in book["plots"])
    if missing:
        st.caption(f"Plots that are not drawn on the map, and so not in the map files: {missing}.")
