"""Page 🎯 Programme and donor report: places, activities, budget, results, field visits, photos and the report of one programme.

The sums, checks and privacy rules are in programme.py. Everything is kept in one value (pg_book), saved with the open project.
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import uuid

import pandas as pd
import streamlit as st

import areas
import design as ds
import downloads
import farm_map
import gis_files as gf
import i18n
import places
import programme as pg
import site_people

STEPS = ["👀 Overview", "📋 Programme and places", "🧱 Activities and budget", "🎯 Results", "📝 Field visits", "📷 Photos", "⬇️ Donor report"]
LEVEL = {"good": ("Good", ds.GREEN, "check_circle"), "look": ("Look at it", ds.AMBER, "visibility"), "bad": ("Act now", ds.RED, "error")}
STATE = {pg.STATES[0]: (ds.GREEN, "check_circle"), pg.STATES[1]: (ds.BLUE, "trending_up"), pg.STATES[2]: (ds.AMBER, "visibility"), pg.STATES[3]: (ds.VIOLET, "help")}
COLS = {"places": {"name": "Name of the place", "lat": "Latitude", "lon": "Longitude", "exact": "Exact position", "code": "Code"},
        "work": {"what": "Activity", "place": "Place", "start": "First day", "end": "Last day", "done": "Done (%)", "line": "Budget line"},
        "budget": {"line": "Budget line", "plan": "Planned amount"},
        "spent": {"date": "Date", "line": "Budget line", "amount": "Amount", "note": "What for"},
        "targets": {"name": "Result", "unit": "Unit", "kind": "How to count", "base": "Value at the start", "goal": "Goal"},
        "visits": {k: pg.FORM[k] for k in ("date", "place", "work", "women", "men", "young", "disabled", "target", "value", "seen", "next")}}
DATES = {"start", "end", "date"}
PRIVACY = "Only count people. Never write names, phone numbers, e-mail or ID numbers of farmers here."
COUNTED = ("People: every meeting is counted, so one person who comes three times counts three times. The smallest possible number of different people is the largest meeting of each place, added up.",
           "Work done: the share of each activity counts as much as its budget line. When an activity has no budget line, all activities count the same.",
           "Results: (value now − value at the start) ÷ (goal − value at the start). “On the way” means not more than 10 points under a straight line from the first to the last day.",
           "Money: payments added up for each budget line. The forecast is the money spent ÷ the share of time that has passed; it only shows from 10 % of the time on.",
           "All numbers come from what the team wrote here. The app did not check them in the field.")


def _book() -> dict:
    s = st.session_state
    if not s.get("pg_ver") or not isinstance(s.get("pg_book"), dict):
        s.pg_ver, s.pg_book = uuid.uuid4().hex[:6], pg.clean(s.get("pg_book") or {})
    return s.pg_book


def _put(book: dict) -> None:
    st.session_state.update(pg_book=book, pg_ver=None)


def _again(t: str) -> None:
    """The table t starts again from the book: a line was added by a form."""
    s = st.session_state
    s[f"pg_v_{t}"] = s.get(f"pg_v_{t}", 0) + 1


def _table(t: str, config: dict | None = None, lists: dict | None = None, hide: tuple = ()) -> list[dict]:
    """One table of the book to fill in. lists = {column: names to choose from}"""
    s, book, cols = st.session_state, st.session_state.pg_book, COLS[t]
    lists = {k: list(dict.fromkeys([x for x in v if x] + [r[k] for r in book[t] if r[k]])) for k, v in (lists or {}).items()}
    if s.get(f"pg_o_{t}") != lists:                          # other names to choose from: a new table, filled from the book
        s[f"pg_o_{t}"] = lists
        _again(t)
    key, base = f"pg_ed_{t}_{s.pg_ver}_{s.get(f'pg_v_{t}', 0)}", f"pg_base_{t}"
    if key not in s or base not in s:
        s[base] = pd.DataFrame([{v: pg.day(r[k]) if k in DATES else r[k] for k, v in cols.items()} for r in book[t]], columns=list(cols.values()))
        for k, v in cols.items():
            if k in pg.NUMBER[t]:
                s[base][v] = pd.to_numeric(s[base][v])
            elif k in DATES:
                s[base][v] = pd.to_datetime(s[base][v])
            else:
                s[base][v] = s[base][v].astype(bool if k == "exact" else object)
    c = {cols[k]: st.column_config.DateColumn(format="YYYY-MM-DD") for k in cols if k in DATES} | {cols[k]: st.column_config.SelectboxColumn(options=["", *v]) for k, v in lists.items()} | (config or {})
    out = st.data_editor(s[base], key=key, num_rows="dynamic", hide_index=True, use_container_width=True, column_config=c, column_order=[v for k, v in cols.items() if k not in hide])
    back, rows = {v: k for k, v in cols.items()}, []
    for r in out.rename(columns=back).to_dict("records"):
        r = {k: None if v is None or v is pd.NaT or v != v else v for k, v in r.items()}
        if any(v not in (None, "", False) for v in r.values()):
            rows.append(r | {k: pg.day(r[k]).isoformat() if r.get(k) else "" for k in DATES if k in r})
    book[t] = pg.clean({t: rows})[t]
    return book[t]


def render(country: str, district: str) -> None:
    st.title("🎯 Programme and donor report")
    st.caption("For NGOs, cooperatives and government offices: where the programme works, how many people it reaches, what is done, what it costs, which results it has, and the report for the donor.")
    book, today = _book(), dt.date.today()
    if book["about"]["example"]:
        st.warning("This is an example. All its numbers are invented, to show how the page works.")
        st.button("🗑️ Remove the example and start with my programme", key="pg_wipe", on_click=_put, args=(pg.empty(),))
    elif not st.session_state.get("pj"):
        st.info("Open a project at the top of the page, for example Test, and save it, or your programme is gone when you close the app.")
    steps = st.tabs(STEPS)
    with steps[1]:
        _about(book)
        _places(book, country, district)
    with steps[2]:
        _work(book)
    with steps[3]:
        _results(book, today)
    with steps[4]:
        _visits(book, today)
    with steps[5]:
        _photos(book, today)
    found = pg.private_in(book)
    with steps[0]:
        _overview(book, today, country, district, found)
    with steps[6]:
        _report(book, today, found)


# ---------------- 1. overview ----------------
def _overview(book: dict, today: dt.date, country: str, district: str, found: list) -> None:
    if not any(book[t] for t in ("places", "work", "budget", "targets", "visits")):
        st.subheader("Start here")
        st.markdown(i18n.tr("Fill in the tabs from left to right: the programme and its places, the activities and the budget, the results you promised. After that the field team only fills in the short form **Field visits**, also on a phone."))
        st.button("👀 Show me an example first", key="pg_example", type="primary", on_click=lambda: _put(pg.example(country, district, dt.date.today(), places.MONEY[country][0])))
        st.caption("The example has invented numbers. You can remove it with one button.")
        return
    p, m, res, share, time = pg.people(book), pg.money(book, today), pg.results(book, today), pg.work_share(book), pg.time_share(book, today)
    cur = book["about"]["money"]
    st.subheader(book["about"]["name"] or "My programme")
    ds.kpis([("groups", "People at the meetings", f"{p['seats']:,.0f}", f"At least {p['least']:,.0f} different people", ds.BLUE), ("woman", "Women", f"{100 * p['share']:.0f} %" if p["share"] is not None else "–", f"Meetings: {p['meetings']}", ds.VIOLET),
             ("construction", "Work done", f"{100 * share:.0f} %" if share is not None else "–", f"Time passed: {100 * time:.0f} %" if time is not None else "Write the first and last day", ds.GREEN),
             ("payments", "Money spent", f"{100 * m['share']:.0f} %" if m["share"] is not None else "–", f"Spent: {m['spent']:,.0f} / {m['plan']:,.0f} {cur}", ds.RED if m["left"] < 0 else ds.AMBER),
             ("flag", "Results reached", f"{sum(r['state'] == pg.STATES[0] for r in res)} / {len(res)}", f"Behind: {sum(r['state'] == pg.STATES[2] for r in res)}", ds.GREEN)])
    for t in pg.problems(book):
        st.error(t)
    _private(found)
    st.subheader("What needs attention")
    ds.show(*(ds.row(what, f"{i18n.tr(why)} {i18n.tr('Next')}: {i18n.tr(nxt)}", *LEVEL[state]) for state, what, why, nxt in pg.checks(book, today)))
    _map(book, p)
    with st.expander("🧮 How these numbers are counted"):
        for t in COUNTED:
            st.markdown("- " + i18n.tr(t))


def _private(found: list) -> None:
    if found:
        where = {"about": "Programme", "places": "Places", "work": "Activities", "budget": "Budget", "spent": "Payments", "targets": "Results", "visits": "Field visits", "photos": "Photos"}
        st.error(i18n.tr("Take private data out before you save or share this programme:") + " " + "; ".join(f"{i18n.tr(where[t])}: {i18n.tr(w)}" for t, w in dict.fromkeys(found)))


def _map(book: dict, p: dict) -> None:
    at = [x for x in book["places"] if x["lat"] is not None and x["lon"] is not None]
    if not at or farm_map.folium is None:
        return
    st.subheader("Where the programme works")
    f = farm_map.folium
    by = {r["place"]: r for r in p["by_place"]}
    pts = [(x["lat"], x["lon"]) for x in at] + [(x["lat"], x["lon"]) for x in book["photos"] if x["lat"] is not None]
    m = farm_map._base_map([sum(a for a, _ in pts) / len(pts), sum(b for _, b in pts) / len(pts)], draw=False)
    fg = f.FeatureGroup(name="Programme")
    for c in pg.codes(book):
        f.GeoJson(areas.shape(c), style_function=lambda _: {"color": "#ffd400", "weight": 2, "fillColor": "#35c759", "fillOpacity": .12}).add_to(fg)
    for x in at:
        r = by.get(x["name"]) or {"women": 0, "men": 0, "meetings": 0}
        n = r["women"] + r["men"]
        words = f"<b>{html.escape(x['name'])}</b><br>{html.escape(i18n.tr('People at the meetings'))}: {n:,.0f}<br>{html.escape(i18n.tr('Meetings'))}: {r['meetings']}"
        f.CircleMarker((x["lat"], x["lon"]), radius=7 + min(n, 400) ** .5 / 1.5, color="#fff", weight=2, fill_color="#2a78d6" if n else "#8a8a8a", fill_opacity=.9, tooltip=words).add_to(fg)
    for x in book["photos"]:
        if x["lat"] is not None:
            f.CircleMarker((x["lat"], x["lon"]), radius=5, color="#fff", weight=1.5, fill_color="#d98a00", fill_opacity=1, tooltip=f"📷 {html.escape(x['place'])} {html.escape(x['date'])}").add_to(fg)
    a, b = zip(*pts, *((y, x) for c in pg.codes(book) for x0, y0, x1, y1 in [areas.index()[c]["box"]] for x, y in ((x0, y0), (x1, y1))))
    pad = .02 if max(max(a) - min(a), max(b) - min(b)) < .02 else 0
    m.fit_bounds([[min(a) - pad, min(b) - pad], [max(a) + pad, max(b) + pad]], max_zoom=14)
    farm_map.st_folium(m, feature_group_to_add=fg, height=440, use_container_width=True, returned_objects=[], key=f"pg_map_{st.session_state.pg_ver}")
    st.caption("Blue circles: places with meetings, larger = more people. Grey: no meeting yet. Orange: photos. A place without an exact position is shown in the middle of its area.")


# ---------------- 2. programme and places ----------------
def _about(book: dict) -> None:
    s, a = st.session_state, book["about"]
    st.header("1. The programme")

    def text(where, label, k, most, **more):
        key = f"pg_a_{k}_{s.pg_ver}"
        s.setdefault(key, a[k])
        a[k] = where.text_input(label, key=key, max_chars=most, **more)
    x, y = st.columns(2)
    text(x, "Name of the programme", "name", 80)
    text(y, "What should change for the people?", "goal", 300, placeholder=i18n.tr("e.g. Farm families grow vegetables in the dry season"))
    text(x, "Organisation", "owner", 80)
    text(y, "Donor", "donor", 80)
    c = st.columns(3)
    for where, label, k in ((c[0], "First day", "start"), (c[1], "Last day", "end")):
        key = f"pg_a_{k}_{s.pg_ver}"
        if key not in s and pg.day(a[k]):
            s[key] = pg.day(a[k])
        got = where.date_input(label, value=None, key=key, format="YYYY-MM-DD", min_value=dt.date(2000, 1, 1), max_value=dt.date(2060, 1, 1))
        a[k] = got.isoformat() if got else ""
    a["money"] = a["money"] or places.MONEY[s.ui_country][0]
    text(c[2], "Money of the budget", "money", 6, help="For example RWF, USD or EUR. The app does not change one money into another.")


def _places(book: dict, country: str, district: str) -> None:
    s = st.session_state
    st.header("2. The places")
    by = {d: v for d, v in areas.districts().items() if areas.country(d) == country}
    here = areas.district_name(district)
    a, b, c = st.columns([1.2, 2, 1], vertical_alignment="bottom")
    d = a.selectbox(areas.KIND[country][0], list(by), index=list(by).index(here) if here in by else 0, key=f"pg_d_{country}")
    pick = b.multiselect(areas.KIND[country][2], list(by[d]), key=f"pg_s_{d}", placeholder="Choose one or more")

    def add():
        have, codes = {x["name"] for x in book["places"]}, {x["code"] for x in book["places"]}
        for n in s[f"pg_s_{d}"]:
            code = by[d][n]
            if code not in codes and len(book["places"]) < pg.MOST["places"]:
                lat, lon = areas.index()[code]["at"]
                book["places"].append({"name": n if n not in have else f"{n}, {d.split(' (')[0]}", "code": code, "lat": lat, "lon": lon, "exact": False})
        s[f"pg_s_{d}"] = []
        _again("places")
    c.button("➕ Add these places", key="pg_add", on_click=add, disabled=not pick, use_container_width=True)
    rows = _table("places", {"Latitude": st.column_config.NumberColumn(format="%.5f", min_value=-40.0, max_value=40.0), "Longitude": st.column_config.NumberColumn(format="%.5f", min_value=-30.0, max_value=60.0),
                             "Exact position": st.column_config.CheckboxColumn(disabled=True, help="No = the middle of the area")}, hide=("code",))
    changed = False
    for r in rows:                                          # the position decides the area; without a position the middle of the area is used
        old, middle = dict(r), areas.index().get(r["code"], {}).get("at")
        if (r["lat"] is None) != (r["lon"] is None):
            continue
        if r["lat"] is None and middle:
            r["lat"], r["lon"], r["exact"] = *middle, False
        elif r["lat"] is not None and not (middle and abs(r["lat"] - middle[0]) < 1e-6 and abs(r["lon"] - middle[1]) < 1e-6):
            r["code"], r["exact"] = (areas.locate(r["lat"], r["lon"]) or {}).get("code", ""), True
        changed |= old != r
    if changed:
        _again("places")
        st.rerun()
    lost = [r["name"] for r in rows if r["lat"] is None]
    if lost:
        st.warning(f"Places without a position: {', '.join(lost[:5])}. They are missing on the map.")
    st.caption("You can also write a place of your own in the last line, with the position from Google Maps.")
    if rows:
        with st.expander("📍 I am at the place now: use the position of my phone"):
            i = st.selectbox("Place", range(len(rows)), format_func=lambda i: rows[i]["name"] if i < len(rows) else "–", key=f"pg_here_{len(rows)}")
            pos = site_people.my_position("📍 Use my position for this place", "pg_pos")
            if pos:
                rows[i].update(lat=pos["lat"], lon=pos["lon"], exact=True, code=(areas.locate(pos["lat"], pos["lon"]) or {}).get("code", ""))
                _again("places")
                st.rerun()


# ---------------- 3. activities and budget ----------------
def _work(book: dict) -> None:
    today, cur = dt.date.today(), book["about"]["money"]
    st.header("3. Budget and activities")
    st.markdown(f"**{i18n.tr('Budget')}** ({cur})")
    lines = _table("budget", {"Planned amount": st.column_config.NumberColumn(min_value=0.0, format="localized")})
    names = [r["line"] for r in lines]
    st.markdown(f"**{i18n.tr('Activities')}**")
    _table("work", {"Done (%)": st.column_config.NumberColumn(min_value=0, max_value=100, step=5, help="How much of this activity is finished today?")}, {"place": [x["name"] for x in book["places"]], "line": names})
    if book["work"]:
        colour = {"Done": ds.GREEN, "Running": ds.BLUE, "Planned": ds.VIOLET, "Late": ds.RED, "Should have started": ds.AMBER}
        ds.show(*(ds.row(x["what"] or "–", i18n.tr(f"{x['start'] or '–'} to {x['end'] or '–'}, {x['done']:.0f} % done"), x["state"], colour[x["state"]], "construction") + ds.bar(x["done"] / 100, colour[x["state"]]) for x in pg.work(book, today)))
    st.markdown(f"**{i18n.tr('Payments')}** ({cur})")
    _table("spent", {"Amount": st.column_config.NumberColumn(format="localized")}, {"line": names})
    m = pg.money(book, today)
    if m["rows"]:
        st.subheader("Planned and spent")
        ds.show(*(ds.row(r["line"], i18n.tr(f"{r['spent']:,.0f} of {r['plan']:,.0f} spent, {r['left']:,.0f} left"), f"{100 * r['share']:.0f} %" if r["share"] is not None else "–", c, "payments") + ds.bar(r["share"] or 0, c)
                  for r in m["rows"] for c in [ds.RED if r["spent"] > r["plan"] else ds.GREEN]))
        if m["end"]:
            text = f"At this speed the programme costs {m['end']:,.0f} {cur} at its end; the plan is {m['plan']:,.0f} {cur}."
            (st.warning if m["plan"] and m["end"] > 1.1 * m["plan"] else st.caption)(i18n.tr(text) + " " + i18n.tr("Large purchases at the beginning make this number too high."))


# ---------------- 4. results ----------------
@st.cache_data(ttl=24 * 3600, show_spinner=False, max_entries=30)
def _satellite(codes: tuple, start: str, _book: dict) -> dict | None:
    return pg.satellite(_book)


def _number(x: float | None) -> str:
    return "–" if x is None else f"{x:,.0f}" if abs(x) >= 100 or x == int(x) else f"{x:,.2f}"


def _results(book: dict, today: dt.date) -> None:
    st.header("4. The results you promised")
    st.caption("Write what you will measure, its value before the programme, and the goal. The values come from the field visits.")
    _table("targets", {"How to count": st.column_config.SelectboxColumn(options=[pg.ADD, pg.NEWEST], default=pg.ADD, required=True)})
    st.caption("Add up all reports: for things you count, such as trees planted or people trained. Newest value of each place: for things you measure again, such as harvest or income; the app takes the average of the places.")
    res = pg.results(book, today)
    if res:
        st.subheader("Where the results are now")
        ds.show(*(ds.row(r["name"], i18n.tr(f"Start {_number(r['base'] or 0)}, now {_number(r['now'])}, goal {_number(r['goal'])}") + (f" ({r['unit']})" if r["unit"] else ""), r["state"], *STATE[r["state"]], f"{100 * r['share']:.0f} %" if r["share"] is not None else "") + ds.bar(r["share"] or 0, STATE[r["state"]][0]) for r in res))
        if pg.time_share(book, today) is None:
            st.info("Write the first and the last day of the programme: only then the app can say which results are behind.")
    st.subheader("Seen from the satellite")
    x = _satellite(tuple(pg.codes(book)), book["about"]["start"], book) if pg.codes(book) and pg.day(book["about"]["start"]) else None
    if not x:
        st.info("Choose places and a first day of the programme. The app then compares the greenness of these places with similar places, before and after. At least two years before the start are needed.")
        return
    _sat_words(x)
    st.caption("A first signal, not a proof. Whole areas are compared: a project on a few small fields cannot be seen here. Forest and grass count too.")


def _sat_words(x: dict) -> None:
    a, b, c = st.columns(3)
    a.metric("Change in the project places", f"{x['project']:+.3f}", help="Average NDVI after the start minus before")
    b.metric("Change in similar places", f"{x['similar']:+.3f}")
    c.metric("Difference", f"{x['difference']:+.3f}")
    if not x["clear"]:
        st.info(f"**{i18n.tr('No clear effect')}.** " + i18n.tr(f"The difference is not larger than the usual difference between such places (±{x['usual']:.3f}). It can be chance."))
    elif x["difference"] > 0:
        st.success(f"**{i18n.tr('The project places became greener than similar places')}.** " + i18n.tr(f"The difference is larger than usual (±{x['usual']:.3f}). The project may be a reason: check it in the field."))
    else:
        st.warning(f"**{i18n.tr('The project places became less green than similar places')}.** " + i18n.tr(f"The difference is larger than usual (±{x['usual']:.3f}). Find out why: cleared land, new buildings, drought or pests."))


# ---------------- 5. field visits ----------------
def _visits(book: dict, today: dt.date) -> None:
    s = st.session_state
    st.header("5. Field visits")
    if not book["places"]:
        st.info("First write the places of the programme in the second tab.")
        return
    st.warning(PRIVACY, icon="🔒")
    msg = s.pop("pg_msg", None)
    if msg:
        getattr(st, msg[0])(msg[1])
    names, acts, res = ([x[k] for x in book[t] if x[k]] for t, k in (("places", "name"), ("work", "what"), ("targets", "name")))
    with st.form("pg_form", clear_on_submit=True):
        a, b, c = st.columns(3)
        day = a.date_input("Date", value=today, max_value=today, format="YYYY-MM-DD", key="pg_f_date")
        place = b.selectbox("Place", names, key="pg_f_place")
        act = c.selectbox("Activity", ["", *acts], key="pg_f_work", format_func=lambda x: x or "–")
        n = st.columns(4)
        women, men, young, disabled = (n[i].number_input(pg.FORM[k], min_value=0, max_value=100_000, step=1, key=f"pg_f_{k}") for i, k in enumerate(("women", "men", "young", "disabled")))
        a, b = st.columns(2)
        target = a.selectbox("Result measured", ["", *res], key="pg_f_target", format_func=lambda x: x or "–")
        value = b.number_input("Value", value=None, key="pg_f_value", help="For “Add up all reports” write only what is new since the last visit.")
        seen = st.text_area("What did you see?", max_chars=400, key="pg_f_seen", height=80)
        nxt = st.text_input("What must be done next?", max_chars=300, key="pg_f_next")
        go = st.form_submit_button("💾 Save this visit", type="primary", use_container_width=True)
    if go:
        why = next((w for t in (seen, nxt) if (w := pg.private(t))), None)
        wrong = ("The text contains private data. Take it out and save again:" if why else "More young or disabled people than people in all." if max(young, disabled) > women + men else
                 "Choose the result that you measured." if value is not None and not target else "Write the value that you measured." if target and value is None else
                 "Write the people, a value or what you saw." if not (women + men or value is not None or seen.strip() or nxt.strip()) else "The table is full. Start a new project for the next period." if len(book["visits"]) >= pg.MOST["visits"] else "")
        if wrong:                                           # the form was emptied: show what was written, so nothing is lost
            st.error(i18n.tr(wrong) + (f" {i18n.tr(why)}" if why else ""))
            st.code(f"{day} · {place} · {women} / {men} · {value if value is not None else '–'}\n{seen}\n{nxt}", language=None)
        else:
            book["visits"] += pg.clean({"visits": [{"date": day.isoformat(), "place": place, "work": act, "women": women, "men": men, "young": young, "disabled": disabled, "target": target, "value": value, "seen": seen.strip(), "next": nxt.strip()}]})["visits"]
            _again("visits")
            s.pg_msg = ("success", "The visit is written down. Save the project at the top of the page to keep it.")
            st.rerun()
    with st.expander("📴 No internet in the field? Use the Excel form"):
        a, b = st.columns(2, vertical_alignment="bottom")
        a.download_button("⬇️ Excel form for the field team", downloads.excel(pg.template(book)), "field_visits.xlsx", downloads.XLSX, key="pg_form_x", use_container_width=True)
        up = b.file_uploader("Filled form (Excel or CSV)", type=["xlsx", "csv"], key=f"pg_up_{s.get('pg_upn', 0)}")
        if up:
            try:
                if up.size > 5_000_000:
                    raise pg.BadFile("The file is too big (5 MB maximum).")
                good, bad = pg.read_visits(up.getvalue(), book)
                new = [r for r in good if r not in book["visits"]]
                for t in bad[:8]:
                    st.warning(t)
                st.write(f"New visits: {len(new)}. Already here: {len(good) - len(new)}. With mistakes: {len(bad)}.")

                def take():
                    book["visits"] = (book["visits"] + new)[:pg.MOST["visits"]]
                    s.pg_upn = s.get("pg_upn", 0) + 1
                    s.pg_msg = ("success", "The visits are written down. Save the project at the top of the page to keep them.")
                    _again("visits")
                st.button("➕ Add the new visits", key="pg_take", type="primary", on_click=take, disabled=not new)
            except pg.BadFile as e:
                st.error(str(e))
    if book["visits"]:
        st.subheader("All visits")
        _table("visits", {pg.FORM[k]: st.column_config.NumberColumn(min_value=0, step=1) for k in ("women", "men", "young", "disabled")}, {"place": names, "work": acts, "target": res})


# ---------------- 6. photos ----------------
def _photos(book: dict, today: dt.date) -> None:
    s = st.session_state
    st.header("6. Photos")
    if not book["places"]:
        st.info("First write the places of the programme in the second tab.")
        return
    st.caption(f"At most {pg.MOST['photos']} photos. They are made small, and the hidden data of the camera is taken out. The day and the position are read first, if the phone wrote them.")
    room = pg.MOST["photos"] - len(book["photos"])
    if room > 0:
        with st.form("pg_ph", clear_on_submit=True):
            ups = st.file_uploader("Photos (JPG or PNG)", type=["jpg", "jpeg", "png"], accept_multiple_files=True, key="pg_p_files")
            a, b = st.columns(2)
            place = a.selectbox("Place", [x["name"] for x in book["places"] if x["name"]], key="pg_p_place")
            words = b.text_input("What does the photo show?", max_chars=120, key="pg_p_words")
            keep = st.checkbox("Show the position of the photos on the map", value=True, key="pg_p_keep", help="Switch it off for photos of a private home.")
            ok = st.checkbox("The people in these photos agreed that they are shown in the report", key="pg_p_ok")
            go = st.form_submit_button("➕ Add the photos", type="primary")
        if go:
            if not ups or not ok or pg.private(words):
                st.error("Choose photos first." if not ups else "Ask the people first, then tick the box." if not ok else "The text contains private data. Take it out.")
            else:
                bad = []
                for u in ups[:room]:
                    try:
                        if u.size > 25_000_000:
                            raise pg.BadFile("The file is too big (25 MB maximum).")
                        got = pg.photo(u.getvalue())
                        book["photos"].append({**got, "date": got["date"] or today.isoformat(), "place": place, "words": words.strip(), **({} if keep else {"lat": None, "lon": None})})
                    except pg.BadFile as e:
                        bad.append(f"{u.name}: {i18n.tr(str(e))}")
                for t in bad:
                    st.error(t)
                if len(ups) > room:
                    st.warning(f"Photos left out because the programme is full: {len(ups) - room}")
                if not bad and len(ups) <= room:
                    st.rerun()
    else:
        st.info("The programme is full. Remove a photo to add another one.")
    cols = st.columns(3)
    for i, x in enumerate(book["photos"]):
        with cols[i % 3].container(border=True):
            st.image(base64.b64decode(x["jpg"]), use_container_width=True)
            st.caption(" · ".join(t for t in (x["place"], x["date"], x["words"], f"{x['lat']:.4f}, {x['lon']:.4f}" if x["lat"] is not None else i18n.tr("no position in the photo")) if t))
            st.button("🗑️ Remove", key=f"pg_rm_{i}_{len(book['photos'])}", on_click=book["photos"].pop, args=(i,))


# ---------------- 7. report ----------------
def tables(book: dict, today: dt.date) -> dict[str, pd.DataFrame]:
    """The sheets of the Excel report."""
    a, p, m = book["about"], pg.people(book), pg.money(book, today)
    name = lambda t, rows: pd.DataFrame([{v: r[k] for k, v in COLS[t].items()} for r in rows], columns=list(COLS[t].values()))                  # noqa: E731
    head = {"Programme": a["name"], "Aim": a["goal"], "Organisation": a["owner"], "Donor": a["donor"], "First day": a["start"], "Last day": a["end"], "Report until": today.isoformat(), "People at the meetings": p["seats"], "Different people, at least": p["least"], "Women": p["women"], "Men": p["men"],
            "Of them under 30": p["young"], "Of them with a disability": p["disabled"], "Planned amount": m["plan"], "Spent": m["spent"], "Money": a["money"], "Changes, problems and lessons": a["story"], **({"Attention": "EXAMPLE: invented numbers"} if a["example"] else {})}
    money = pd.DataFrame([{"Budget line": r["line"], "Planned amount": r["plan"], "Spent": r["spent"], "Left": r["left"], "Spent (%)": round(100 * r["share"], 1) if r["share"] is not None else None} for r in m["rows"]])
    x = pg.satellite(book)
    return {"Programme": downloads.pairs(head), "Results": pd.DataFrame([{"Result": r["name"], "Unit": r["unit"], "How to count": r["kind"], "Value at the start": r["base"], "Now": r["now"], "Goal": r["goal"], "Way to the goal (%)": round(100 * r["share"], 1) if r["share"] is not None else None, "State": r["state"], "Last report": r["last"]} for r in pg.results(book, today)]),
            "Activities": pd.DataFrame([{**{v: r[k] for k, v in COLS["work"].items()}, "State": r["state"]} for r in pg.work(book, today)]), "Budget": downloads.with_total(money, "Budget line", ["Planned amount", "Spent", "Left"]) if len(money) else money, "Payments": name("spent", book["spent"]),
            "People by place": pd.DataFrame([{"Place": r["place"], "Meetings": r["meetings"], "Women": r["women"], "Men": r["men"], "Different people, at least": r["least"]} for r in p["by_place"]]), "Field visits": name("visits", book["visits"]), "Places": name("places", book["places"]),
            "What needs attention": pd.DataFrame([{"What": b, "Why": c, "Next": d} for _, b, c, d in pg.checks(book, today)]),
            **({"Satellite": downloads.pairs({"Change in the project places": x["project"], "Change in similar places": x["similar"], "Difference": x["difference"], "Usual difference (±)": x["usual"], "Larger than usual": "yes" if x["clear"] else "no"})} if x else {}),
            "How it is counted": pd.DataFrame({"Notes": COUNTED})}


def _report(book: dict, today: dt.date, found: list) -> None:
    s = st.session_state
    st.header("7. Donor report")
    if not (book["places"] and (book["work"] or book["targets"] or book["visits"])):
        st.info("The report needs places and at least activities, results or field visits.")
        return
    until = st.date_input("Report until this day", value=today, max_value=today, format="YYYY-MM-DD", key="pg_until", help="Visits, payments and photos after this day are left out. How much of each activity is done is as written today.")
    key = f"pg_a_story_{s.pg_ver}"
    s.setdefault(key, book["about"]["story"])
    book["about"]["story"] = st.text_area("What changed for the people, which problems came up, what did you learn?", key=key, max_chars=2500, height=160, placeholder=i18n.tr("Write it in your own words. The numbers, tables, map and photos are added by the app."))
    _private(found := pg.private_in(book) or found)
    b = pg.until(book, until)
    if pg.problems(b):
        st.warning("The tables have mistakes. See the first tab before you send the report.")
    if found:
        return
    if st.toggle("Prepare the report and the files", key="pg_ready", help="This takes some seconds."):
        name, pdf = "donor_report_" + "".join(x if x.isalnum() else "_" for x in b["about"]["name"] or "programme")[:40], None
        try:
            import programme_pdf
            pdf = programme_pdf.build(b, until, COUNTED)
        except Exception as e:
            print("programme pdf:", repr(e))
            st.caption("The PDF is not available right now; the Excel report still works.")
        downloads.buttons("programme", name, downloads.excel(tables(b, until)), pdf)
        la = pg.layers(b)
        if la:
            x, y = st.columns(2)
            x.download_button("🗂️ Shapefiles (zip)", gf.shapefile(la), f"{name}_shapefiles.zip", "application/zip", key="pg_shp", use_container_width=True)
            y.download_button("🗂️ GeoPackage", gf.geopackage(la), f"{name}.gpkg", "application/geopackage+sqlite3", key="pg_gpkg", use_container_width=True)
        st.caption("Read the report before you send it. The donor may ask for its own form: copy the numbers from the Excel file.")
