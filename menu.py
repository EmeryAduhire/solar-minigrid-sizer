"""The menu: pages in groups on the left, a Home page with one card for each group, and the way back at the top.

To add a page: one line in GROUPS, and its screen in app.py. The short name is also the link: ...streamlit.app/?for=boq
"""
from __future__ import annotations

import streamlit as st

import i18n
import places
import workspace

HOME = "🏠 Home"
GROUPS: dict[str, dict[str, tuple[str, str]]] = {
    "🧑‍🌾 My farm": {
        "manage": ("🧑‍🌾 Farm management", "Plots, tasks, workers, stock, money and harvest in one farm book."),
        "coop": ("🤝 Cooperative", "Members, their farms and the work of the group.")},
    "💧 Water": {
        "farm": ("🌾 Water for a farm", "Draw the field and see the water, solar pump and cost."),
        "water": ("🧮 Water calculator", "Type a water problem and see every step of the answer.")},
    "🌱 Crops and budget": {
        "boq": ("📋 Crop inputs & BOQ", "Seed, fertiliser, sprays and labour with quantities and prices."),
        "plan": ("💼 Profit or loss?", "Learn business planning and see if your plan brings income or loss."),
        "greenhouse": ("🌱 Greenhouse", "Best crops, water, energy, cost and profit under plastic.")},
    "🗺️ Maps": {
        "measure": ("📐 Measure on the map", "Draw on the satellite picture and get the area at once."),
        "risk": ("🗺️ Risk and crop maps", "Drought, heavy rain, erosion, heat and the crops that fit.")},
    "⚡ Energy and projects": {
        "power": ("⚡ Electricity for a village", "Size a solar mini-grid with its money and management plan."),
        "gov": ("🏛️ Districts and projects", "Compare the districts of Malawi and plan a programme.")},
}
TOP = {"projects": ("📁 My projects", "Create a project, keep its data and switch between projects."),
       "ai": ("🤖 Ask AI", "Chat with the AI: any question, as many as you like.")}
PAGE = {slug: name for g in (TOP, *GROUPS.values()) for slug, (name, _) in g.items()}
ONLY = {"gov": "Malawi"}                                    # pages about one country
SITE = {PAGE["power"]: "Sample village,", PAGE["greenhouse"]: "Greenhouse near"}      # first name of a place; others "Farm near"
STYLE = """<style>
[class*="st-key-mg_grp"] [role=radiogroup], [class*="st-key-mg_sec"] [role=radiogroup], [class*="st-key-co_sec"] [role=radiogroup] {gap:.4rem}
[class*="st-key-mg_grp"] label[data-baseweb=radio], [class*="st-key-mg_sec"] label[data-baseweb=radio],
[class*="st-key-co_sec"] label[data-baseweb=radio] {border:1px solid rgba(128,128,128,.4); border-radius:999px; padding:.25rem .85rem; margin:0}
[class*="st-key-mg_grp"] label[data-baseweb=radio] {border-radius:.5rem; font-weight:600}
[class*="st-key-mg_grp"] label[data-baseweb=radio]>div:first-child, [class*="st-key-mg_sec"] label[data-baseweb=radio]>div:first-child,
[class*="st-key-co_sec"] label[data-baseweb=radio]>div:first-child {display:none}
[class*="st-key-mg_grp"] label:has(input:checked), [class*="st-key-mg_sec"] label:has(input:checked),
[class*="st-key-co_sec"] label:has(input:checked) {background:rgba(46,125,50,.28); border-color:#2e7d32}
</style>"""


def site_name(mode: str, district: str) -> str:
    return f"{SITE.get(mode, 'Farm near')} {district}"


def go(slug: str | None) -> None:
    """Open a page (None = Home). The address follows, so a reload or a shared link opens the same page."""
    s = st.session_state
    old, s.f_mode = s.f_mode, PAGE.get(slug, HOME)
    if s.get("f_site") in {site_name(m, s.f_district) for m in (old, *SITE, "")}:        # a name made by the app, not typed
        s.f_site = site_name(s.f_mode, s.f_district)
    s.fm_country = False
    if s.get("ms_shapes"):                                  # the measuring map starts again on every visit: it shows these as finished shapes
        s.ms_loaded, s.ms_shapes = [*(s.get("ms_loaded") or []), *s.ms_shapes], []
    if s.get("loads_now"):                                  # appliances changed in the tables of the electricity page
        s.loads_src, s.loads_now, s.ed_ver = s.loads_now, None, s.get("ed_ver", 0) + 1
    if slug:
        st.query_params["for"] = slug
    else:
        st.query_params.pop("for", None)


def groups(country: str) -> dict:
    """The groups with the pages of this country."""
    return {g: {k: v for k, v in p.items() if ONLY.get(k, country) == country} for g, p in GROUPS.items()}


def _choices(country_changed) -> None:
    st.radio("🌍 Country", list(places.COUNTRIES), key="ui_country", horizontal=True, on_change=country_changed)
    i18n.switch()


def show(country_changed) -> None:
    """The side menu and, on every page except Home, the line at the top."""
    s = st.session_state
    st.html(STYLE)
    with st.sidebar:
        st.button(HOME, key="go_home", on_click=go, args=(None,), use_container_width=True,
                  type="primary" if s.f_mode == HOME else "secondary")
        for slug, (name, _) in TOP.items():
            st.button(name, key=f"go_{slug}", on_click=go, args=(slug,), use_container_width=True, type="primary" if s.f_mode == name else "secondary")
        workspace.sidebar()
        for g, pages in groups(s.ui_country).items():
            with st.expander(g, expanded=s.f_mode in [n for n, _ in pages.values()]):
                for slug, (name, _) in pages.items():
                    st.button(name, key=f"go_{slug}", on_click=go, args=(slug,), use_container_width=True,
                              type="primary" if s.f_mode == name else "tertiary")
        if s.f_mode != HOME:
            _choices(country_changed)
    if s.f_mode != HOME:
        g = next((g for g, p in GROUPS.items() if s.f_mode in [n for n, _ in p.values()]), None)
        a, b = st.columns([1, 5], vertical_alignment="center")
        a.button(HOME, key="top_home", on_click=go, args=(None,), use_container_width=True)
        b.caption("  ›  ".join(i18n.tr(x) for x in (g, s.f_mode) if x))
        if s.f_mode != PAGE["projects"]:                     # that page has its own, longer form
            workspace.bar()
        workspace.message()


def home(country_changed) -> None:
    st.title("☀️ Solar & Farm Planner")
    st.caption("Water, crops, maps, money and solar energy for farms, cooperatives and villages. Free. Choose what you want to do.")
    with st.container(border=True):
        workspace.bar()
    workspace.message()
    a, b = st.columns(2)
    with a:
        st.radio("🌍 Country", list(places.COUNTRIES), key="ui_country", horizontal=True, on_change=country_changed)
    with b:
        i18n.switch()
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
