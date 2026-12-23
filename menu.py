"""The menu: pages in groups on the left, a Home page with one card for each group, and the way back at the top.

To add a page: one line in GROUPS, and its screen in app.py. The short name is also the link: ...streamlit.app/?for=boq
"""
from __future__ import annotations

import streamlit as st

import design
import i18n
import places
import risk_maps
import workspace

HOME = "🏠 Home"
GROUPS: dict[str, dict[str, tuple[str, str]]] = {
    "🧑‍🌾 My farm": {
        "grow": ("🌱 Should I plant this?", "For a small farmer: six short questions, one clear answer and what to do next."),
        "manage": ("🧑‍🌾 Farm management", "Plots, tasks, workers, stock, money and harvest in one farm book."),
        "coop": ("🤝 Cooperative", "Members, their farms and the work of the group.")},
    "💧 Water": {
        "farm": ("🌾 Water for a farm", "Draw the field and see the water, solar pump and cost."),
        "design": ("📐 Irrigation design", "Drip, sprinkler or furrow: blocks, pipes, pressure, pump, drawing and report."),
        "terrain": ("⛰️ Terrain and catchment", "Touch a river: the land that feeds it, slopes, floods, a reservoir, maps and GIS files."),
        "works": ("🚧 Canals and roads", "Draw a line: long section, cross-sections, cut and fill, canal size, culverts, quantities and cost."),
        "water": ("🧮 Water calculator", "Type a water problem and see every step of the answer.")},
    "🌱 Crops and budget": {
        "boq": ("📋 Crop inputs & BOQ", "Seed, fertiliser, sprays and labour with quantities and prices."),
        "plan": ("💼 Profit or loss?", "Learn business planning and see if your plan brings income or loss."),
        "greenhouse": ("🌱 Greenhouse", "Best crops, water, energy, cost and profit under plastic.")},
    "🛒 Market": {
        "prices": ("📈 Market prices", "Real market prices, the good months to sell and the markets near you."),
        "market": ("🛒 Buy and sell", "Offer a harvest, find a buyer, a supplier or transport.")},
    "🗺️ Maps": {
        "first": ("🚩 Where to start", "For NGOs, government and field officers: which places come first, why, and what to do there."),
        "measure": ("📐 Measure on the map", "Draw on the satellite picture and get the area at once."),
        "risk": ("🗺️ Insight maps", "What is happening, where, why and what to do next: plants, rain, flood, risks and crops."),
        "countries": ("🌍 Countries side by side", "Compare 11 countries, one map over the borders, one crop everywhere, and places like yours.")},
    "⚡ Energy and projects": {
        "programme": ("🎯 Programme and donor report", "For NGOs and government: places, people, activities, budget, results, field visits, photos and the report."),
        "power": ("⚡ Electricity for a village", "Size a solar mini-grid with its money and management plan."),
        "org": ("🏢 My organisation", "Work as a team: people and roles, shared projects, plan, quotations and invoices."),
        "safety": ("🔐 Account and safety", "Your password and two-step sign-in. For the owner: events, backup and the launch list."),
        "gov": ("🏛️ Districts and projects", "Compare the districts of Malawi and plan a programme.")},
}
TOP = {"projects": ("📁 My projects", "Open a project, keep its data and switch between projects."),
       "ai": ("🤖 AI centre", "Ask the AI, see the risks of your farm, try “what if” and get your weekly report.")}
PAGE = {slug: name for g in (TOP, *GROUPS.values()) for slug, (name, _) in g.items()}
ONLY = {"gov": "Malawi"}                                    # pages about one country
# the main menu: name, icon, page, section of farm management, key
NAV = [("Dashboard", "home", None, None, "go_home"), ("Farm management", "agriculture", "manage", None, "nav_farm"),
       ("Satellite monitoring", "satellite_alt", "manage", "🛰️ Satellite", "nav_sat"), ("Climate intelligence", "partly_cloudy_day", "risk", None, "nav_climate"),
       ("AI crop advisor", "smart_toy", "ai", None, "go_ai"), ("Irrigation planner", "water_drop", "farm", None, "nav_water"),
       ("Market intelligence", "monitoring", "prices", None, "nav_prices"), ("Supply chain", "local_shipping", "market", None, "nav_market"),
       ("Reports", "description", "manage", "📈 Reports", "nav_reports"), ("Cooperative hub", "groups", "coop", None, "nav_coop"),
       ("Sustainability", "eco", "manage", "🌳 Trees & soil", "nav_trees"), ("My projects", "folder_open", "projects", None, "go_projects")]
MORE = [("Should I plant this?", "potted_plant", "grow", None, "nav_grow"), ("Where to start", "flag", "first", None, "nav_first"), ("Programme and report", "assignment", "programme", None, "nav_prog"),
        ("Insight maps", "map", "risk", None, "nav_maps"), ("Crop budget", "receipt_long", "boq", None, "nav_boq"), ("Irrigation design", "plumbing", "design", None, "nav_design"),
        ("Terrain and catchment", "terrain", "terrain", None, "nav_terrain"), ("Canals and roads", "construction", "works", None, "nav_works"), ("Electricity for a village", "bolt", "power", None, "nav_power")]
# who uses the app: {key: (name, lines of the main menu, [(question, what you get, page, section of farm management)])}
WHO = {
    "farmer": ("🧑‍🌾 Small farmer", ["go_home", "nav_grow", "nav_prices", "nav_water", "nav_market", "go_ai", "go_projects"], [
        ("Should I plant this crop?", "Yes, be careful or no, and the money you need.", "grow", None), ("When and where do I sell?", "The good months and the markets near you.", "prices", None),
        ("How much water does my field need?", "The dry months, the water and a solar pump.", "farm", None), ("My plant is sick: what is it?", "Ask the AI and send a photo of the plant.", "ai", None)]),
    "coop": ("🤝 Cooperative or field officer", ["go_home", "nav_grow", "nav_coop", "nav_farm", "nav_first", "nav_prices", "nav_market", "go_ai", "go_projects"], [
        ("What should this farmer plant?", "One clear answer and a paper for the farmer.", "grow", None), ("Which places do I visit first?", "A short list in order, with the reason.", "first", None),
        ("How is my cooperative doing?", "Members, farms, harvest and money of the group.", "coop", None), ("When and where do we sell?", "The good months and the markets near you.", "prices", None)]),
    "ngo": ("🎯 NGO or project", ["go_home", "nav_first", "nav_prog", "nav_maps", "nav_sat", "nav_reports", "nav_trees", "go_ai", "go_projects"], [
        ("Where should our project start?", "A short list of places in order, with the reason.", "first", None), ("What do we report to the donor?", "Activities, people, budget, results, photos and the report.", "programme", None),
        ("What is happening now, and where?", "Plants, rain, flood and climate risk for every place.", "risk", None), ("What should our farmers plant?", "One clear answer for one field, with the money.", "grow", None)]),
    "gov": ("🏛️ Government", ["go_home", "nav_first", "nav_maps", "nav_prices", "nav_prog", "nav_terrain", "nav_works", "nav_power", "go_ai", "go_projects"], [
        ("Which places need help first?", "A short list of places in order, with the reason.", "first", None), ("What is happening now, and where?", "Plants, rain, flood and climate risk for every place.", "risk", None),
        ("How are the food prices?", "Real market prices and how they changed.", "prices", None), ("How do we follow our programme?", "Places, people, budget and results in one report.", "programme", None)]),
    "engineer": ("🏗️ Engineer or company", ["go_home", "nav_design", "nav_terrain", "nav_works", "nav_power", "nav_water", "nav_boq", "nav_maps", "go_projects"], [
        ("How do I design the irrigation?", "Blocks, pipes, pressure, pump, drawing and report.", "design", None), ("What does the land look like?", "Catchment, slopes, flood and a reservoir.", "terrain", None),
        ("How much do I dig, and what does it cost?", "Canals and roads: sections, cut and fill, quantities.", "works", None), ("How big must the solar system be?", "Panels, battery, cost and tariff for a village.", "power", None)])}
SITE = {PAGE["power"]: "Sample village,", PAGE["greenhouse"]: "Greenhouse near"}      # first name of a place; others "Farm near"
STYLE = """<style>
[class*="st-key-mg_grp"] [role=radiogroup], [class*="st-key-mg_sec"] [role=radiogroup], [class*="st-key-co_sec"] [role=radiogroup], [class*="st-key-ai_sec"] [role=radiogroup] {gap:.4rem}
[class*="st-key-mg_grp"] label[data-baseweb=radio], [class*="st-key-mg_sec"] label[data-baseweb=radio],
[class*="st-key-co_sec"] label[data-baseweb=radio], [class*="st-key-ai_sec"] label[data-baseweb=radio] {border:1px solid rgba(128,128,128,.4); border-radius:999px; padding:.25rem .85rem; margin:0}
[class*="st-key-mg_grp"] label[data-baseweb=radio] {border-radius:.5rem; font-weight:600}
[class*="st-key-mg_grp"] label[data-baseweb=radio]>div:first-child, [class*="st-key-mg_sec"] label[data-baseweb=radio]>div:first-child,
[class*="st-key-co_sec"] label[data-baseweb=radio]>div:first-child, [class*="st-key-ai_sec"] label[data-baseweb=radio]>div:first-child {display:none}
[class*="st-key-mg_grp"] label:has(input:checked), [class*="st-key-mg_sec"] label:has(input:checked),
[class*="st-key-co_sec"] label:has(input:checked), [class*="st-key-ai_sec"] label:has(input:checked) {background:rgba(46,125,50,.28); border-color:#2e7d32}
</style>"""


def site_name(mode: str, district: str) -> str:
    return f"{SITE.get(mode, 'Farm near')} {district}"


def go(slug: str | None, section: str | None = None) -> None:
    """Open a page (None = Home), if wanted at one section of farm management. The address follows, so a reload or a shared link opens the same page."""
    s = st.session_state
    old, s.f_mode = s.f_mode, PAGE.get(slug, HOME)
    if s.get("f_site") in {site_name(m, s.f_district) for m in (old, *SITE, "")}:        # a name made by the app, not typed
        s.f_site = site_name(s.f_mode, s.f_district)
    s.fm_country = False
    if s.get("ms_shapes"):                                  # the measuring map starts again on every visit: it shows these as finished shapes
        s.ms_loaded, s.ms_shapes = [*(s.get("ms_loaded") or []), *s.ms_shapes], []
    if s.get("loads_now"):                                  # appliances changed in the tables of the electricity page
        s.loads_src, s.loads_now, s.ed_ver = s.loads_now, None, s.get("ed_ver", 0) + 1
    if slug == "manage" and section:
        s.mg_sec = section
    if slug:
        st.query_params["for"] = slug
    else:
        st.query_params.pop("for", None)


def groups(country: str) -> dict:
    """The groups with the pages of this country."""
    return {g: {k: v for k, v in p.items() if ONLY.get(k, country) == country} for g, p in GROUPS.items()}


def country_box(country_changed) -> None:
    """The country, always in sight at the top of the page."""
    st.selectbox("🌍 Country", list(places.COUNTRIES), key="ui_country", on_change=country_changed, label_visibility="collapsed",
                 format_func=lambda c: f"🌍 {i18n.tr(c)}", help="Everything in the app follows this country: maps, districts, prices and money.")


def country_row(country_changed) -> None:
    """All countries as buttons, so that nobody has to open the box to see which ones there are."""
    s = st.session_state

    def there(c: str) -> None:
        s.ui_country = c
        country_changed()
    with st.container(horizontal=True, vertical_alignment="center", key="db_lands"):
        st.html(f"<b>🌍 {i18n.tr('Choose your country')} ({len(places.COUNTRIES)})</b>", width="content")
        for c in places.COUNTRIES:
            st.button(c, key=f"land_{c.replace(' ', '_')}", on_click=there, args=(c,), type="primary" if c == s.ui_country else "secondary")


def who() -> str | None:
    """Farmer, cooperative, NGO, government or engineer; None = everything is shown. ?who=farmer in the address keeps it for the next visit."""
    s = st.session_state
    if "ui_who" not in s:
        asked = st.query_params.get("who")
        s.ui_who = asked if asked in WHO else None
    return s.ui_who


def _set_who(key: str | None) -> None:
    st.session_state.ui_who, st.session_state.ui_all = key, False
    if key:
        st.query_params["who"] = key
    else:
        st.query_params.pop("who", None)


def who_row() -> None:
    now = who()
    with st.container(horizontal=True, vertical_alignment="center", key="db_who"):
        st.html(f"<b>👋 {i18n.tr('Who are you?')}</b>", width="content")
        for k, (name, _, _) in WHO.items():
            st.button(name, key=f"who_{k}", on_click=_set_who, args=(k,), type="primary" if k == now else "secondary")
        st.button("Show everything", key="who_all", on_click=_set_who, args=(None,), type="secondary" if now else "primary")


def _start() -> None:
    """The questions this kind of person comes with; each one opens the page that answers it."""
    st.subheader("👉 What do you want to know?")
    cards = WHO[who()][2]
    for k in range(0, len(cards), 2):
        for i, (col, (ask, what, slug, section)) in enumerate(zip(st.columns(2), cards[k:k + 2]), k):
            with col.container(border=True):
                st.button(ask, key=f"ask_{i}", on_click=go, args=(slug, section), use_container_width=True, type="primary")
                st.caption(what)


def lines() -> list[tuple]:
    """The main menu of this person."""
    every = {x[4]: x for x in (*NAV, *MORE)}
    return [every[k] for k in WHO[who()][1]] if who() else NAV


def _now() -> str | None:
    """The line of the main menu that is open."""
    s = st.session_state
    fits = [(section, key) for _, _, slug, section, key in lines() if PAGE.get(slug, HOME) == s.f_mode]
    return next((k for sec, k in fits if sec and sec == s.get("mg_sec")), None) or next((k for sec, k in fits if not sec), None)


def show(country_changed) -> None:
    """The side menu and, on every page except Home, the line at the top."""
    s = st.session_state
    st.html(STYLE + design.style())
    with st.sidebar:
        design.brand()
        now = _now()
        for name, icon, slug, section, key in lines():
            st.button(name, key=key, icon=f":material/{icon}:", on_click=go, args=(slug, section), use_container_width=True, type="primary" if key == now else "tertiary")
        workspace.sidebar()
        everything = st.toggle("Show all tools", key="ui_all") if who() else st.caption("All tools") is not None
        for g, pages in groups(s.ui_country).items() if everything else ():
            with st.expander(g, expanded=s.f_mode in [n for n, _ in pages.values()]):
                for slug, (name, _) in pages.items():
                    st.button(name, key=f"go_{slug}", on_click=go, args=(slug,), use_container_width=True,
                              type="primary" if s.f_mode == name else "tertiary")
        design.show(f"<div class='ac-promo'>{design.icon('eco')}<span>{design.t('Building a climate-resilient Africa')}</span></div>")
        if s.f_mode != HOME:
            with st.expander("⚙️ Settings"):
                i18n.switch()
    if s.f_mode != HOME:
        g = next((g for g, p in GROUPS.items() if s.f_mode in [n for n, _ in p.values()]), None)
        with st.container(key="top_line"):
            a, c, b = st.columns([1, 1.5, 3.5], vertical_alignment="center")
        a.button(HOME, key="top_home", on_click=go, args=(None,), use_container_width=True)
        with c:
            country_box(country_changed)
        b.caption("  ›  ".join(i18n.tr(x) for x in (g, s.f_mode) if x))
        if s.f_mode != PAGE["projects"]:                     # that page has its own, longer form
            workspace.bar()
        workspace.message()


def _search(place_chosen) -> None:
    """Type a district, a crop or a tool; choosing it opens it."""
    s = st.session_state
    found = {**{f"📍 {d}": ("place", d) for d in places.COUNTRIES[s.ui_country]}, **{f"🌱 {i18n.tr(c)}": ("crop", c) for c in risk_maps.CROPS},
             **{i18n.tr(n): ("tool", k) for k, n in PAGE.items() if ONLY.get(k, s.ui_country) == s.ui_country}}

    def there() -> None:
        kind, what = found.get(s.db_find, (None, None))
        s.db_find = None
        if kind == "place":
            s.f_district = what
            place_chosen()
        elif kind == "crop":
            s.db_crop, s.db_layer = what, "Crop suitability"
        elif kind == "tool":
            go(what)
    st.selectbox("Search", list(found), index=None, key="db_find", placeholder=i18n.tr("Search districts, crops or tools…"), label_visibility="collapsed", on_change=there)


def home(country_changed, place_chosen, account, body) -> None:
    """Name, place and project; then the dashboard (body); then one card for each group of pages."""
    s = st.session_state
    with st.container(key="db_top"):
        design.brand(phone=True)
        a, land, b, bell, c = st.columns([2.5, 1.5, 1.5, .7, 1.4], vertical_alignment="center")
        with a:
            _search(place_chosen)
        with land:
            country_box(country_changed)
        with b.popover(str(s.f_district).split(" (")[0], icon=":material/location_on:", use_container_width=True, help="District and language"):
            st.selectbox("📍 District", list(places.COUNTRIES[s.ui_country]), key="f_district", on_change=place_chosen)
            i18n.switch()
        bell = bell.empty()
        me = s.get("user")
        with c.popover(me.split("@")[0] if me else "Sign in", icon=":material/account_circle:", use_container_width=True):
            role = account(st.container())
    country_row(country_changed)
    who_row()
    if who():
        _start()
    simple = who() == "farmer" and not s.get("ui_all")       # a farmer sees the questions, not the whole dashboard
    if not simple:
        with st.container(border=True, key="db_strip"):
            workspace.strip()
    workspace.message()
    if simple:
        st.caption("To see the maps and all other pages, press “Show all tools” in the menu on the left.")
        return
    body(role, bell)
    st.subheader("🧰 All tools")
    for c, (slug, (name, what)) in zip(st.columns(2), TOP.items()):
        with c.container(border=True):
            st.button(name, key=f"hm_{slug}", on_click=go, args=(slug,), use_container_width=True, type="primary")
            st.caption(what)
    cols = st.columns(3)
    for i, (g, pages) in enumerate(groups(st.session_state.ui_country).items()):
        with cols[i % 3].container(border=True):
            st.subheader(g)
            for slug, (name, what) in pages.items():
                st.button(name, key=f"hm_{slug}", on_click=go, args=(slug,), use_container_width=True)
                st.caption(what)
