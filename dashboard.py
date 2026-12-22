"""Home = the dashboard. Every number comes from the app's own data, satellites, the weather forecast or the farms this person may see.

Nothing is invented: a card without data says what is missing and gives the button to add it."""
from __future__ import annotations

import datetime as dt
import html
import time

import folium
import streamlit as st

import areas
import design as ds
import farm_map
import farm_mgmt as fm
import farm_tables as ft
import hazards
import i18n
import market_prices as mp
import menu
import ndvi
import prices_tab
import risk_maps as rm
import risk_tab
import sustain as sn

NDVI = "Vegetation health (NDVI)"
RAIN = "Rain in a normal year"
TEMP = "Average temperature"
RAIN_LIMITS, TEMP_LIMITS = (900, 1100, 1300, 1500), (16, 18, 20, 22)
RAIN_COLOURS = [(222, 235, 247), (158, 202, 225), (107, 174, 214), (49, 130, 189), (8, 69, 148)]
TEMP_COLOURS = [(69, 117, 180), (145, 191, 219), (254, 224, 144), (252, 141, 89), (215, 48, 39)]
FIT_COLOURS = ["#e23c28", "#f4822b", "#facc28", "#96d032", "#189632"]
ALERT = {1: ("Watch", ds.AMBER), 2: ("Danger", ds.RED)}
ICON = {"rain": "rainy", "wind": "air", "heat": "device_thermostat", "dry": "water_drop"}
GREENNESS = ["Very little green", "Little green", "Some green", "Green", "Very green"]


# ---------------- data ----------------
@st.cache_data(ttl=3 * 3600, show_spinner=False, max_entries=300)
def _forecast(lat: float, lon: float) -> list[dict]:
    return hazards.forecast(lat, lon)


def forecast(lat: float, lon: float) -> list[dict]:
    """The next 16 days, or [] when the service does not answer (then it is asked again after five minutes)."""
    s = st.session_state
    if time.time() - s.get("db_down", 0) < 300:
        return []
    try:
        return _forecast(round(lat, 2), round(lon, 2))
    except Exception as e:
        print("dashboard forecast:", repr(e))
        s.db_down = time.time()
        return []


def farms(store, user: str | None, role: str | None, country: str) -> dict | None:
    """Totals this person may see (their own farms, or groups for an institution), read again after five minutes or a save."""
    if not (user and role):
        return None
    s, key = st.session_state, (user, role, country, (st.session_state.get("mg_project") or {}).get("updated_at"))
    if s.get("mg_db_key") != key or time.time() - s.get("mg_db_at", 0) > 300:
        try:
            s.mg_db_tot = ft.totals_for(store, user, role, country)
        except Exception as e:
            print("dashboard totals:", repr(e))
            s.mg_db_tot = None
        s.mg_db_key, s.mg_db_at = key, time.time()
    return s.mg_db_tot


def layer(country: str, what: str, crop: str) -> dict:
    """One map: class, colour and label of every sector or area."""
    codes = rm.codes(country)
    if what == NDVI:
        x = ndvi.load(country)["sectors"]
        cls = {c: ndvi.level(x[c]) if c in x else None for c in codes}
        return {"class": cls, "colours": ndvi.COLOURS, "names": ndvi.NAMES, "notes": GREENNESS,
                "text": {c: f"NDVI {x[c]:.2f} · {i18n.tr(GREENNESS[cls[c]])}" if c in x else i18n.tr("Not seen (cloud)") for c in codes}}
    if what in (RAIN, TEMP):
        rain = what == RAIN
        limits, colours, unit = (RAIN_LIMITS, RAIN_COLOURS, "mm") if rain else (TEMP_LIMITS, TEMP_COLOURS, "°C")
        value = {c: sum(rm.record(c)["rain"]) if rain else sum(rm.record(c)["temp"]) / 12 for c in codes}
        names = [f"< {limits[0]} {unit}", *(f"{a}–{b} {unit}" for a, b in zip(limits, limits[1:])), f"≥ {limits[-1]} {unit}"]
        return {"class": {c: sum(v >= x for x in limits) for c, v in value.items()}, "colours": colours, "names": names, "notes": [""] * 5,
                "text": {c: f"{v:,.0f} {unit}" for c, v in value.items()}}
    if what == risk_tab.CROP_MAP:
        fit = rm.crop_fit(crop, country)
        return {"class": {c: fit[c]["fit"] for c in codes}, "colours": risk_tab.FIT_COLOURS, "names": rm.FIT, "notes": [""] * 5,
                "text": {c: f"{i18n.tr(crop)}: {i18n.tr(rm.FIT[fit[c]['fit']])}" for c in codes}}
    risk = next(k for k, v in rm.RISKS.items() if v[0] == what)
    got = {c: rm.risks(c)[risk] for c in codes}
    n = len(rm.RISKS[risk][3]) + 1
    return {"class": {c: g[1] for c, g in got.items()}, "colours": risk_tab.RISK_COLOURS[:n], "names": rm.LEVELS[:n], "notes": risk_tab._limits(risk),
            "text": {c: f"{i18n.tr(rm.LEVELS[lv])} · {v:,} {rm.RISKS[risk][2]}".strip() for c, (v, lv) in got.items()}}


@st.cache_data(show_spinner=False)
def risk_shares(country: str) -> list[float]:
    """Share of all ratings (4 risks in every sector) that are low, medium, high, very high or extreme."""
    got = [lv for c in rm.codes(country) for _, lv in rm.risks(c).values()]
    return [got.count(i) / len(got) for i in range(5)]


def main_risk(country: str) -> tuple[str, int]:
    """The risk that is high or worse in the most places, and in how many."""
    codes = rm.codes(country)
    count = {k: sum(rm.risks(c)[k][1] >= 2 for c in codes) for k in rm.RISKS}
    k = max(count, key=count.get)
    return rm.RISKS[k][0], count[k]


def farm_state(book: dict, today: dt.date) -> dict:
    """How the open farm is doing, each number from its own records. None = nothing recorded yet."""
    boqs = ft.boqs_of(book)
    tot = fm.totals(book, boqs)
    due = sorted((x for x in book["tasks"] if x.get("status") != "Cancelled" and fm.d(x.get("due")) and fm.d(x["due"]) <= today), key=lambda x: fm.d(x["due"]))
    flags = [x.get("status") == "Done" for x in due]
    done = sum(flags)
    ready = [p["id"] for p in book["crop_plans"] if boqs.get(p["id"]) and boqs[p["id"]]["harvest"] <= today]
    plan = sum(boqs[i]["harvest_kg"] for i in ready)
    got = sum(fm.num(h.get("harvested_kg")) for h in book["harvests"] if h.get("plan_id") in ready)
    return {"tasks": done / len(due) if due else None, "done": done, "due": len(due), "line": [sum(flags[:i + 1]) / (i + 1) for i in range(len(flags))],
            "harvest": got / plan if plan else None, "got": got, "plan": plan, "income": tot["income"], "cost": tot["actual_cost"], "land": fm.plots_area(book) / 1e4}


def place(country: str, lat: float, lon: float, district: str) -> tuple[str | None, str]:
    at = areas.locate(lat, lon)
    code = at["code"] if at and at["country"] == country and rm.record(at["code"]) else None
    return code, f"{at['sector']}, {at['district']}" if code else str(district).split(" (")[0]


def notices(country: str, days: list[dict], code: str | None, here: str) -> list[dict]:
    """Rows for the alerts card and the bell: the forecast first, then the long-term risk of the place, then the market."""
    out = [{"text": i18n.tr(a["text"]), "small": f"{i18n.tr('Forecast')} · {here}", "tag": ALERT[a["level"]][0], "colour": ALERT[a["level"]][1], "symbol": ICON[a["kind"]],
            "when": _when(a["dates"]), "alert": True} for a in sorted(hazards.alerts(days), key=lambda a: -a["level"])] if days else []
    if not days:
        out.append({"text": "The forecast is not answering now", "small": "Try again in a few minutes.", "tag": "Info", "colour": ds.GREY, "symbol": "cloud_off"})
    elif not out:
        out.append({"text": "No dangerous weather expected", "small": f"{here} · {i18n.tr('forecast of the next 16 days')}", "tag": "Good", "colour": ds.GREEN, "symbol": "check"})
    if code:
        k, (v, lv) = max(rm.risks(code).items(), key=lambda x: x[1][1])
        if lv >= 2:
            out.append({"text": f"{i18n.tr(rm.RISKS[k][0])}: {i18n.tr(rm.LEVELS[lv]).lower()}", "small": f"{here} · {i18n.tr('usual climate, not today')}", "tag": "Long-term",
                        "colour": ds.AMBER, "symbol": "warning"})
        green = ndvi.load(country)["sectors"].get(code)
        if green is not None:
            out.append({"text": f"{i18n.tr('Satellite greenness')}: {green:.2f}", "small": f"{here} · {i18n.tr(GREENNESS[ndvi.level(green)])}", "tag": "Info", "colour": ds.BLUE,
                        "symbol": "satellite_alt", "when": _day(ndvi.load(country)["to"])})
    return out


# ---------------- page ----------------
def _open(label: str, slug: str, key: str, section: str | None = None, **more) -> None:
    st.button(label, key=f"db_go_{key}", on_click=menu.go, args=(slug, section), **more)


def _card(name: str, height="stretch"):
    return st.container(border=True, height=height, key=f"db_card_{name}")


def _end():
    """Buttons at the lower right of a card, as in the design."""
    return st.container(horizontal=True, horizontal_alignment="right", vertical_alignment="bottom")


def _day(x: str) -> str:
    return i18n.tr(f"{dt.date.fromisoformat(x):%d %b %Y}")


def _when(days: list[str]) -> str:
    return _day(days[0]) if days[0] == days[-1] else f"{_day(days[0])} – {_day(days[-1])}"


def bell(rows: list[dict]) -> None:
    n = sum(bool(r.get("alert")) for r in rows)
    with st.popover(f":red[**{n}**]" if n else " ", icon=":material/notifications:", use_container_width=True, help="Alerts"):
        _rows(rows)


def _rows(rows: list[dict]) -> None:
    ds.show(*(ds.row(r["text"], r["small"], r["tag"], r["colour"], r["symbol"], r.get("when", "")) for r in rows))


def render(store, user: str | None, role: str | None, bell_box) -> None:
    s = st.session_state
    country, today = s.ui_country, dt.date.today()
    days, tot = forecast(s.f_lat, s.f_lon), farms(store, user, role, country)
    code, here = place(country, s.f_lat, s.f_lon, s.f_district)
    rows, book = notices(country, days, code, here), s.get("mg_book")
    with bell_box.container():
        bell(rows)

    ds.kpis([*_numbers(country, tot, role), _weather(days, here)])
    a, b = st.columns([2.35, 1])
    _show(a, "map", _map, country, code)
    _show(b, "advice", _advice, days, code, here)
    c = st.columns([1.05, 1.05, 1.1, 1])
    _show(c[0], "crops", _crops, country, code)
    _show(c[1], "risk", _risk, country)
    _show(c[2], "farm", _farm, book, today)
    _show(c[3], "market", _market, country, today)
    c = st.columns([1.5, 1, 1.2])
    _show(c[0], "alerts", _insights, rows)
    _show(c[1], "farms", _farms, tot, user, role)
    _show(c[2], "trees", _trees, book, today)


def _show(column, name: str, card, *args) -> None:
    """One card. If it fails, only this card says so."""
    with column, _card(name):
        try:
            card(*args)
        except Exception as e:
            print(f"dashboard card {name}:", repr(e))
            ds.show(ds.note("This card is not available right now."))


def _insights(rows: list[dict]) -> None:
    ds.head("notifications", "Key insights and alerts", colour=ds.AMBER)
    _rows(rows[:4])
    with _end():
        _open("Weather and water plan →", "farm", "weather")


def _numbers(country: str, tot: dict | None, role: str | None) -> list[tuple]:
    if tot and tot["total"]:
        x, scope = tot["total"], ft.scope(role)
        who = {"all": "All farms saved in this country", "groups": "Only districts with 5 or more farm owners", "mine": "My farms and farms shared with me"}[scope]
        return [("groups", "Farms", f"{x['Farms']:,}", who, ds.GREEN), ("landscape", "Land mapped", f"{x['Land (ha)']:,.2f} ha", "Drawn or typed plots", ds.BLUE),
                ("grass", "Harvest recorded", f"{x['Actual harvest (kg)']:,} kg", f"Planned: {x['Planned harvest (kg)']:,} kg", ds.AMBER),
                ("monitoring", "Income recorded", f"USD {x['Income (USD)']:,}", f"Cost: USD {x['Cost (USD)']:,}", ds.VIOLET)]
    (risk, n), every, green = main_risk(country), len(rm.codes(country)), ndvi.load(country)
    unit = "Sectors analysed" if country == "Rwanda" else "Areas analysed"
    return [("map", unit, f"{every}", "Climate, slope, soil and satellite", ds.GREEN),
            ("satellite_alt", "Average greenness (NDVI)", f"{green['mean']:.2f}", f"Satellite, up to {_day(green['to'])}", ds.BLUE),
            ("grass", "Crops checked", f"{len(rm.CROPS)}", "Suitability in every place", ds.AMBER),
            ("warning", "Main climate risk", risk, f"High or worse in {n} of {every} places", ds.VIOLET)]


def _weather(days: list[dict], here: str) -> tuple:
    if not days:
        return "cloud_off", "Weather today", "–", "The forecast is not answering now", None
    d = days[0]
    symbol = "rainy" if d["rain"] >= 5 else "partly_cloudy_day" if d["rain"] >= 1 else "sunny"
    return symbol, here, f"{d['tmax']:.0f} °C", f"Forecast today: highest. Rain {d['rain']:.0f} mm", None


@st.cache_data(show_spinner=False, max_entries=60)
def _map_html(country: str, what: str, crop: str, code: str | None, lang: str, stamp: str) -> str:
    """The map as one page: satellite picture, coloured layer, name and value under the finger, legend."""
    x, shapes, green = layer(country, what, crop), rm.light_shapes(), ndvi.load(country) if what == NDVI else None
    b = ndvi._box(country)
    m = folium.Map(tiles=None, zoom_control=True, zoom_snap=.25, scrollWheelZoom=False, control_scale=False)
    folium.TileLayer(farm_map.ESRI.format("World_Imagery"), attr="Imagery © Esri, Maxar, Earthstar Geographics", max_zoom=19).add_to(m)
    if green:
        folium.raster_layers.ImageOverlay("data:image/png;base64," + green["png"], [[green["box"][1], green["box"][0]], [green["box"][3], green["box"][2]]], opacity=.92).add_to(m)
    feats = [{"type": "Feature", "geometry": shapes[c], "properties": {
        "n": html.escape(f"{areas.info(c)['sector']}, {areas.info(c)['district']}"), "v": html.escape(x["text"][c]),
        "f": "none" if green else "rgb" + str(tuple(x["colours"][x["class"][c]])), "me": c == code}} for c in sorted(x["class"], key=lambda c: c == code)]
    folium.GeoJson({"type": "FeatureCollection", "features": feats}, style_function=lambda f: {
        "fill": True, "fillColor": "#000" if green else f["properties"]["f"], "fillOpacity": .01 if green else .85, "color": "#ffffff",
        "weight": 3 if f["properties"]["me"] else .4, "opacity": 1 if f["properties"]["me"] else .45},
        highlight_function=lambda f: {"weight": 2.5, "opacity": 1}, tooltip=folium.GeoJsonTooltip(["n", "v"], labels=False, sticky=True, style=(
            "background:#06182a;color:#fff;border:1px solid #2a5a45;border-radius:8px;font:600 13px sans-serif;padding:6px 10px"))).add_to(m)
    m.fit_bounds([[b[1], b[0]], [b[3], b[2]]], padding=(4, 4))
    lines = "".join(f"<div style='display:flex;align-items:center;gap:9px;height:25px'><i style='width:20px;height:25px;background:rgb{tuple(c)}'></i>{html.escape(i18n.tr(n))}"
                    f"{f'<small style=opacity:.75>{html.escape(i18n.tr(k))}</small>' if k and what != NDVI else ''}</div>"
                    for n, c, k in reversed(list(zip(x["names"], x["colours"], x["notes"]))))
    title = html.escape(i18n.tr(what) + (f": {i18n.tr(crop)}" if crop else ""))
    if green:
        lines += f"<div style='margin-top:6px'>{html.escape(i18n.tr('Average'))}: <b>{green['mean']:.2f}</b></div>"
    m.get_root().html.add_child(folium.Element(
        "<style>@media (max-width:480px) { #legend {transform:scale(.62); transform-origin:top right} }</style>"
        f"<div id='legend' style='position:absolute;right:10px;top:10px;z-index:900;background:rgba(5,20,34,.88);color:#fff;border-radius:10px;padding:10px 12px;font:500 12.5px sans-serif;max-width:185px'>"
        f"<b style='display:block;margin-bottom:7px;font-size:13px'>{title}</b>{lines}</div>"))
    return m.get_root().render()


def _map(country: str, code: str | None) -> None:
    s, green = st.session_state, ndvi.load(country)
    a, b = st.columns([2.6, 1], vertical_alignment="center")
    what = b.selectbox("Layer", [NDVI, *(v[0] for v in rm.RISKS.values()), RAIN, TEMP, risk_tab.CROP_MAP], key="db_layer", label_visibility="collapsed")
    crop = s.get("db_crop") or "Maize"
    if what != risk_tab.CROP_MAP:
        crop = ""
    with a:
        ds.head("location_on", "Satellite and climate map", f"<span class='ac-dot'>●</span> {ds.t('Images')}: {_day(green['from'])} – {_day(green['to'])}" if what == NDVI else "", ds.BLUE)
    st.components.v1.html(_map_html(country, what, crop, code, i18n.lang(), green["to"]), height=350)
    st.caption("Touch a place to see its value. Thick white line = your place. NDVI = how green the plants are, seen by NASA MODIS, best days of the period. Grey = cloud or lake."
               if what == NDVI else "Touch a place to see its value. Thick white line = your place. Observed climate 2016–2025; soil and crop fit are estimates.")
    with _end():
        _open("Satellite of my field →", "manage", "sat", "🛰️ Satellite")
        _open("Open the full map →", "risk", "risk")


def _advice(days: list[dict], code: str | None, here: str) -> None:
    ds.head("auto_awesome", "AI agricultural advisor", colour=ds.AMBER)
    warn = sorted(hazards.alerts(days), key=lambda a: -a["level"]) if days else []
    said = [i18n.tr("The forecast is not answering now. Try again in a few minutes.")] if not days else [
        i18n.tr(f"Rain expected in the next 7 days: {sum(d['rain'] for d in days[:7]):.0f} mm."),
        *([f"{i18n.tr(a['text'])}. {i18n.tr(hazards.ACTIONS[a['kind']][1][0])}" for a in warn[:2]] or [i18n.tr("No dangerous rain, wind, heat or dry time in the forecast of the next 16 days.")])]
    if code and len(warn) < 2:
        said += [i18n.tr(x) for x in rm.advice(code)[:1]]
    ds.show(f"<div class='ac-flex' style='align-items:flex-end'><img alt='' src='{ds.pic('robot')}' style='width:30%;max-width:112px;border-radius:12px;flex:none'>"
            f"<div class='ac-bubble'><b>📍 {html.escape(here)}</b><br>{'<br>'.join(html.escape(x) for x in said)}</div></div>",
            f"<div class='ac-note' style='margin-top:10px;color:#fff'>{ds.t('Rain forecast, mm a day')} · {_when([days[0]['date'], days[-1]['date']])}</div>{ds.rain_bars(days)}" if days else "",
            ds.note("This short advice comes from fixed rules on the forecast and the climate record. Ask the AI for a full answer."))
    with _end():
        _open("Ask the AI advisor →", "ai", "ai", type="primary")


@st.cache_data(show_spinner=False, max_entries=60)
def _fit_map(country: str, crop: str) -> str:
    fit, shapes = rm.crop_fit(crop, country), rm.light_shapes()
    return ds.shape_map([(shapes[c], FIT_COLOURS[fit[c]["fit"]]) for c in rm.codes(country)])


def _crops(country: str, code: str | None) -> None:
    a, b = st.columns([1.5, 1], vertical_alignment="center")
    crop = b.selectbox("Crop", list(rm.CROPS), key="db_crop", label_visibility="collapsed")
    with a:
        ds.head("eco", "Crop suitability")
    ds.show("<div class='ac-flex'>", _fit_map(country, crop), ds.legend(list(zip(rm.FIT, FIT_COLOURS))[::-1]), "</div>",
            ds.note("Best at my place: " + ", ".join(i18n.tr(c["crop"]) for c in rm.best_crops(code)[:3])) if code else "")

    def there():
        st.session_state.rk_map, st.session_state.rk_crop = f"🌱 {risk_tab.CROP_MAP}", st.session_state.db_crop
        menu.go("risk")
    with _end():
        st.button("Explore the map →", key="db_go_fit", on_click=there)


def _risk(country: str) -> None:
    ds.head("shield", "Climate risk overview", colour=ds.AMBER)
    x = risk_shares(country)
    last = sum(x[3:])
    ds.show("<div class='ac-flex'>", ds.donut([*zip(x[:3], ds.LEVEL), (last, ds.LEVEL[3])], f"{100 * sum(x[2:]):.0f}%"),
            ds.legend([(f"{i18n.tr(n)} · {100 * v:.0f} %", c) for n, v, c in zip([*rm.LEVELS[:3], "Very high or extreme"], [*x[:3], last], ds.LEVEL)]), "</div>",
            ds.note(f"In the ring: high or worse. All ratings of drought, heavy rain, erosion and heat in {len(rm.codes(country))} places."))
    with _end():
        _open("View details →", "risk", "risk2")


def _farm(book: dict | None, today: dt.date) -> None:
    ds.head("bar_chart", "Farm performance")
    if not book:
        ds.show("<div class='ac-flex'>", ds.donut([], "–", 96), f"<div>{ds.note('No farm is open. Open your farm and its score, harvest and money appear here.')}</div></div>")
        with _end():
            _open("Open a farm →", "manage", "farm0", type="primary")
        return
    x, cur = farm_state(book, today), book["farm"].get("currency") or "USD"
    demo = book["farm"]["name"].startswith("DEMO")
    ds.show("<div class='ac-flex'><div style='flex:0 0 42%'>", f"<div class='ac-big'>{x['tasks']:.0%}</div>" if x["tasks"] is not None else "<div class='ac-big'>–</div>",
            ds.note(f"Work done: {x['done']} of {x['due']} tasks" if x["due"] else "No task is due yet"), "</div><div>", ds.spark(x["line"], limits=(0, 1)), "</div></div>",
            ds.note("DEMO farm (example data)" if demo else book["farm"]["name"]),
            ds.note(f"Harvest: {x['got']:,.0f} of {x['plan']:,.0f} kg planned" if x["plan"] else "No crop is ready yet"), ds.note(f"Income minus cost: {cur} {x['income'] - x['cost']:,.0f}"))
    with _end():
        _open("View report →", "manage", "farm1", "📈 Reports")


def _market(country: str, today: dt.date) -> None:
    names, cur = mp.crops(country), mp.currency(country)
    a, b = st.columns([1.35, 1], vertical_alignment="center")
    crop = b.selectbox("Crop", names, index=names.index("Maize (hybrid)") if "Maize (hybrid)" in names else 0, key=f"db_price_{country}", label_visibility="collapsed")
    with a:
        ds.head("shopping_cart", "Market")
    now = mp.latest(country, crop)
    last = [p for m, p, n in mp.series(country, crop) if n >= 3][-24:]
    ch = now["year_change"]
    left = f"<img alt='' src='{ds.pic('maize')}' style='width:100%;border-radius:8px'>" if crop.startswith("Maize") else ds.spark(last)
    ds.show(f"<div class='ac-flex'><div>{left}</div><div>{ds.note(crop)}<div class='ac-big' style='font-size:1.3rem'>{cur} {now['price']:,.0f}/kg</div>",
            f"<div class='{'ac-up' if ch >= 0 else 'ac-down'}'>{'↑' if ch >= 0 else '↓'} {ch:+.1%} <small>{ds.t('in one year')}</small></div>" if ch is not None else "", "</div></div>",
            ds.note(f"Retail, middle of {now['markets']} markets, {prices_tab.when(now['month'])}."), ds.note("Old price: ask at the market.") if mp.is_old(now["month"], today) else "")
    with _end():
        _open("Market trends →", "prices", "prices")


def _thumb(f: dict) -> str:
    """Satellite picture of the middle of the sector of a farm."""
    code = areas.districts().get(f["District"], {}).get(f["Sector"])
    if not code:
        return ""
    w, s, e, n = areas._all()[code]["box"]
    x, y = (w + e) / 2, (s + n) / 2
    return (f"<figure><img alt='' src='https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/export?bbox={x - .012:.4f},{y - .0096:.4f},{x + .012:.4f},{y + .0096:.4f}"
            f"&bboxSR=4326&size=250,200&format=jpg&f=image'><figcaption>{html.escape(f['Farm'])}</figcaption></figure>")


def _farms(tot: dict | None, user: str | None, role: str | None) -> None:
    ds.head("agriculture", "Farm portfolio")
    mine = sorted((tot or {}).get("farms") or [], key=lambda f: -f["Land (ha)"])
    pics = "".join(_thumb(f) for f in mine[:3])
    ds.show("<div class='ac-pics'>", pics or "".join(f"<figure><img alt='' src='{ds.pic(f'field{i}')}'></figure>" for i in (1, 2, 3)), "</div>")
    if not (user and role):
        ds.show(ds.note("Sign in (top right) to see your saved farms and their totals. Pictures: decoration."))
    elif tot and tot["total"]:
        x = tot["total"]
        plan, got = x["Planned harvest (kg)"], x["Actual harvest (kg)"]
        ds.show(f"<div style='color:#fff;font-size:.9rem'>{ds.t(str(x['Farms']) + ' farms')} • {x['Land (ha)']:,.2f} ha</div>",
                ds.bar(got / plan) + ds.note(f"Harvest recorded: {got / plan:.0%} of the plan") if plan else "",
                ds.note("Satellite pictures of the sectors of the farms. © Esri" if pics else "Pictures: decoration."))
    else:
        ds.show(ds.note("No saved farm in this country yet. Pictures: decoration."))
    with _end():
        _open("Manage farms →", "manage", "farms", "📊 Dashboard")


def _trees(book: dict | None, today: dt.date) -> None:
    ds.head("eco", "Sustainability impact")
    x = sn.trees(book) if book else {"groups": 0}
    if not x["groups"]:
        ds.show("<div class='ac-flex'>", ds.donut([], "–"), "<div>", *(ds.row(n, "Not written yet", "", ds.GREY, "check") for n in ("Trees planted", "CO₂ stored, estimate", "Trees alive")), "</div></div>")
    else:
        c = sn.carbon(book, today)["total"]
        alive = x["survival"]
        ds.show("<div class='ac-flex'>", ds.donut([(alive, ds.GREEN)], f"{alive:.0%}") if alive is not None else ds.donut([], "–"), "<div>",
                ds.row("Trees planted", f"{x['planted']:,.0f}", symbol="check"), ds.row("CO₂ stored, estimate", f"{c['low']:,.1f} to {c['high']:,.1f} t" if c["used"] else "–", symbol="check"),
                ds.row("Trees alive", f"{x['alive']:,.0f}" if x["counted"] else "–", symbol="check"), "</div></div>",
                ds.note("Ring: share of the trees that survived." + (" Example data." if book["farm"]["name"].startswith("DEMO") else "")))
    with _end():
        _open("View impact report →", "manage", "trees", "📄 Impact report" if x["groups"] else "🌳 Trees & soil")
