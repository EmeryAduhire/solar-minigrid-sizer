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
TOP = {"projects": ("📁 My projects", "Create a project, keep its data and switch between projects."),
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


def _now() -> str | None:
    """The line of the main menu that is open."""
    s = st.session_state
    fits = [(section, key) for _, _, slug, section, key in NAV if PAGE.get(slug, HOME) == s.f_mode]
    return next((k for sec, k in fits if sec and sec == s.get("mg_sec")), None) or next((k for sec, k in fits if not sec), None)


def show(country_changed) -> None:
    """The side menu and, on every page except Home, the line at the top."""
    s = st.session_state
    st.html(STYLE + design.style())
    with st.sidebar:
        design.brand()
        now = _now()
        for name, icon, slug, section, key in NAV:
            st.button(name, key=key, icon=f":material/{icon}:", on_click=go, args=(slug, section), use_container_width=True, type="primary" if key == now else "tertiary")
        workspace.sidebar()
        st.caption("All tools")
        for g, pages in groups(s.ui_country).items():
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
        who = s.get("user")
        with c.popover(who.split("@")[0] if who else "Sign in", icon=":material/account_circle:", use_container_width=True):
            role = account(st.container())
    country_row(country_changed)
    with st.container(border=True, key="db_strip"):
        workspace.strip()
    workspace.message()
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
