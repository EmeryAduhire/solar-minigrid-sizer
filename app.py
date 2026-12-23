"""Solar Mini-Grid Sizer - Streamlit app.

Run:  streamlit run app.py
Accounts + projects: local files in ./data, or Supabase when secrets contain [supabase].
"""
from __future__ import annotations

import io
import time

import pandas as pd
import streamlit as st

import ai_centre
import ai_chat
import auth
import coop_tab
import customers_tab
import farm_map
import farm_tab
import gov_tab
import crops_tab
import dashboard
import downloads
import greenhouse_tab
import first_tab
import grow_tab
import i18n
import irrigation_tab
import manage_tab
import malawi_tab
import measure_map
import observatory_tab
import market_tab
import menu
import prices_tab
import programme_tab
import places
import plan_tab
import risk_tab
import safety_tab
import security
import site_people
import speed
import terrain_tab
import water_places
import water_tab
import works_tab
import workspace
import rights
from simulation import diesel_comparison, monthly_balance, simulate_day
import management as mgmt
import minigrid_pdf
from sizing import AGRI_TYPES, DEFAULT_CUSTOMER_TYPES, DesignInputs, size_system
from solar_data import MONTHS, design_psh, monthly_psh
from store import get_store

st.set_page_config(page_title="Solar Mini-Grid Sizer", page_icon="🌍", layout="wide")
speed.settle()


def _secret(key: str, default=None):
    try:
        return st.secrets[key]
    except Exception:
        return default


STORE = get_store(st.secrets if _secret("supabase") else {})
OWNER = auth.normalise(_secret("owner_email", auth.DEFAULT_OWNER))
OWNER_CODE = _secret("owner_setup_code")
CONTACT_EMAIL = OWNER

CUST_DEFAULTS = {"Household (basic)": 80, "Household (medium)": 20, "Shop / kiosk": 5,
                 "School": 1, "Health centre": 1, "Grain mill": 0, "Milk cooling centre": 0,
                 "Cold room (fruit/vegetables)": 0, "Irrigation pump": 0, "Agro-processing workshop": 0,
                 "Crop dryer (electric fan)": 0}
USERS = ("🏘️ A village", "🚜 A farm business or cooperative", "Both")
FIELD_DEFAULTS = {
    "f_district": "Huye", "f_lat": -2.60, "f_lon": 29.74, "f_site": "Sample village, Huye", "f_place_ok": False,
    "f_psh": 4.5, "f_autonomy": 1.5, "f_dod": 0.8, "f_pr": 0.75, "f_cf": 0.6, "f_growth": 1.2,
    "f_panel": 550, "f_cpv": 450, "f_cbat": 250, "f_cinv": 200, "f_diesel": 1.4,
    "f_users": USERS[0], "f_owner": "", "f_tariff": 0.45, "f_conn_fee": 10.0, "f_collect": 0.9,
    "f_staff": 150.0, "f_n_staff": 1, "f_grant": 0.5, "f_loan_rate": 0.12, "f_loan_years": 7,
    "f_om": 0.02,
    **{f"f_cnt_{ct}": n for ct, n in CUST_DEFAULTS.items()},
}
HOME = menu.HOME
MANAGE, COOP, FARM, CALC, BOQ, GREEN, MEASURE, RISK, POWER, GOV, PLAN, PROJECTS, CHAT, PRICES, MARKET, DESIGN, TERRAIN, WORKS, PROGRAMME, COUNTRIES, ORGANISATION, SAFETY, GROW, FIRST = (menu.PAGE[k_] for k_ in (
    "manage", "coop", "farm", "water", "boq", "greenhouse", "measure", "risk", "power", "gov", "plan", "projects", "ai", "prices", "market", "design", "terrain", "works", "programme", "countries", "org", "safety", "grow", "first"))
FARM_DEFAULTS = {"fm_crop": "Vegetables (tomato, cabbage, onion)", "fm_unit": "hectares", "fm_area": 1.0,
                 "fm_head": 15.0, "fm_method": "Drip", "fm_cpv": 500.0, "fm_cpump": 900.0, "fm_ctank": 50.0,
                 "fm_storage": 0.5, "fm_eff": 0.45, "fm_diesel": 1.4, "fm_extra": 0.0, "fm_flow": 0.0,
                 "fm_kg": 0.0, "fm_price": 0.0, "fm_grow": 0.0, "fm_q": "", "fm_ai_ok": False,
                 "fm_slope": 3.0, "fm_soil": "I don't know", "fm_cover": "Maize, tobacco, cotton or vegetables in rows",
                 "fm_protect": [], "wt_text": "", "fm_country": False, "fm_water": "", "wp_source": "",
                 "gv_crop": "Maize", "gv_method": "Drip", "gv_head": 15.0, "gv_months": [], "gv_pv": 500.0,
                 "gv_pump": 900.0, "gv_tank": 50.0, "gv_fuel": 1.4, "gv_other": 0.0, "gv_pick": ["Mangochi"],
                 "gv_metric": list(gov_tab.METRICS)[0], "gv_farmers": 100, "gv_plot": 0.5,
                 **plan_tab.DEFAULTS, **ai_chat.DEFAULTS}
# values of these pages belong to a project too; the pages themselves fill them the first time
PROJECT_VALUES = {**FIELD_DEFAULTS, **FARM_DEFAULTS, **crops_tab.DEFAULTS, **grow_tab.DEFAULTS, **greenhouse_tab.DEFAULTS, **irrigation_tab.DEFAULTS, **terrain_tab.DEFAULTS, **works_tab.DEFAULTS, "gh_yield": 1.0, "gh_price": 1.0, "gh_seed": 1.0}
LOAD_COLS = ["appliance", "power_W", "hours_per_day", "qty"]


def init_state() -> None:
    first = "f_mode" not in st.session_state
    for k_, v in {**FIELD_DEFAULTS, **FARM_DEFAULTS, "f_mode": POWER}.items():
        # writing the value back keeps it when its box is hidden on the other screen
        st.session_state[k_] = st.session_state.get(k_, v)
    if first:       # links such as  ...streamlit.app/?for=malawi  or  ?for=farm&place=Mangochi
        asked = st.query_params.get("for")
        st.session_state.f_mode = menu.PAGE.get({"malawi": "farm"}.get(asked, asked), HOME)
        st.session_state.f_site = menu.site_name(st.session_state.f_mode, st.session_state.f_district)
        st.session_state.fm_country = st.query_params.get("for") == "malawi"
        place = places.find(st.query_params.get("place", ""))
        if st.query_params.get("for") in ("gov", "malawi") and place not in places.MALAWI:
            place = places.FIRST["Malawi"]                      # these pages are about Malawi
        if place:
            st.session_state.f_district = place
            _place_chosen()
    st.session_state.setdefault("loads_src", {ct: [list(r) for r in rows]
                                               for ct, rows in DEFAULT_CUSTOMER_TYPES.items()})
    st.session_state.setdefault("ed_ver", 0)
    st.session_state.setdefault("user", None)
    st.session_state.setdefault("psh", None)


def _district_changed() -> None:
    preset = places.PLACES.get(st.session_state.f_district)
    if preset:
        st.session_state.f_lat, st.session_state.f_lon = preset
        st.session_state.f_site = menu.site_name(st.session_state.f_mode, st.session_state.f_district)
    st.session_state.psh = None
    farm_map.new_place()


def _place_chosen() -> None:
    """A district chosen by the person, not the first one of the list."""
    st.session_state.f_place_ok = True
    _district_changed()


def _moved() -> None:
    """Latitude/longitude typed by hand: it is no longer the listed district."""
    st.session_state.f_district, st.session_state.f_place_ok = places.CUSTOM, True
    st.session_state.psh = None


def _pin_pasted() -> None:
    pin = places.parse_pin(st.session_state.fm_pin)
    st.session_state.fm_pin_bad = bool(st.session_state.fm_pin.strip()) and not pin
    if pin:
        st.session_state.f_lat, st.session_state.f_lon = pin
        st.session_state.f_site = "My farm"
        _moved()
        farm_map.new_place()


def _country_changed() -> None:
    """Another country: its own districts, pages and totals."""
    s = st.session_state
    s.f_district, s.fm_country = places.FIRST[s.ui_country], False
    _district_changed()


def _country_here() -> None:
    st.session_state.ui_country = st.session_state.place_country
    _country_changed()


def place_boxes(country, district, label: str = "District", **more) -> None:
    """First the country, then a district of that country. The country is the same one as in the side menu."""
    s = st.session_state
    s.place_country = s.ui_country
    country.selectbox("Country", list(places.COUNTRIES), key="place_country", on_change=_country_here)
    district.selectbox(label, list(places.COUNTRIES[s.ui_country]), key="f_district", on_change=_place_chosen, **more)


def _sync_country() -> None:
    """The country always follows the place (also after opening a project, a link or a pasted position)."""
    s = st.session_state
    s.ui_country = places.country(s.f_district, s.f_lat, s.f_lon) or s.get("ui_country", "Rwanda")
    if s.f_district not in places.COUNTRIES[s.ui_country]:
        s.f_district = places.CUSTOM
    if s.f_mode == GOV and s.ui_country != "Malawi":
        s.f_mode = FARM


def _country(show: bool) -> None:
    st.session_state.fm_country = show


# ---------------- account and users ----------------
def _leave() -> None:
    """End the visit: the next person at this screen must not see this farm, cooperative or project."""
    s = st.session_state
    s.user = None
    s.pj_signed_out = True                                  # and not the projects
    for k_ in [k for k in s if str(k).startswith(("mg_", "co_", "pf_", "sp_", "mk_", "or_", "sf_", "two_", "seal", "i18n_tables"))]:
        del s[k_]


def _seal() -> None:
    st.session_state.seal, st.session_state.seal_at = security.seal(STORE, st.session_state.user), time.time()


def _enter(email: str) -> None:
    st.session_state.user = email
    _seal()
    security.event(STORE, email, "in")


def _visit() -> None:
    """A new password ends every visit that was opened with the old one, within a minute."""
    s = st.session_state
    if not s.user or time.time() - s.get("seal_at", 0) < 60:
        return
    try:
        old = s.get("seal")
        _seal()
    except Exception as e:                                  # no answer from the database: role_of() then gives no rights
        print("visit:", repr(e))
        return
    if old and old != s.seal:
        _leave()
        st.toast("Please sign in again.")


def account_sidebar(box=None) -> str | None:
    """Sign-in box, in the side menu or in the given box. Returns the role of the approved, signed-in person, or None."""
    with box or st.sidebar:
        user = st.session_state.user
        role = auth.role_of(STORE, user)
        if user and role:
            st.success(f"{user} · {auth.ROLES[role][0]}")
            if st.button("Sign out", use_container_width=True, help="Save your farm first: signing out closes it."):
                _leave()
                st.rerun()
            coop_tab.profile_box(STORE, user)
        else:
            if user and not role:
                st.warning("Your account is waiting for the owner's approval.")
                if st.button("Sign out"):
                    _leave()
                    st.rerun()
            elif st.session_state.get("two_wait"):
                safety_tab.second_step(STORE, _enter)
            else:
                with st.expander("👤 Sign in", expanded=bool(st.session_state.get("need_code")) or st.session_state.f_mode in (HOME, COOP, PROJECTS, MARKET, ORGANISATION, SAFETY)):
                    with st.form("signin", border=False):
                        email = st.text_input("Email")
                        password = st.text_input("Password", type="password")
                        code = ""
                        if st.session_state.get("need_code"):
                            code = st.text_input("Owner setup code", type="password")
                        submitted = st.form_submit_button("Sign in / create account",
                                                          use_container_width=True)
                    st.caption("First time? Enter your email and choose a password. "
                               "The owner approves new accounts.")
                safety_tab.forgot(STORE)
                if submitted:
                    who, wait, fresh = auth.normalise(email), False, False
                    try:
                        fresh = auth.valid_email(who) and STORE.get_user(who) is None
                        if fresh:
                            security.good_password(who, password)
                        was_locked = auth.locked_for(who)
                        status, msg = auth.sign_in_or_up(STORE, email, password, OWNER, OWNER_CODE, code)
                        if status in ("ok", "pending"):
                            wait = security.two_step(STORE, who)        # when this cannot be read, nobody gets in
                        elif not was_locked and auth.locked_for(who):
                            security.event(STORE, None, "locked", who)
                    except security.Refused as e:
                        status, msg = "error", str(e)
                    except Exception:
                        status, msg = "error", ("Accounts are not available right now. You can still "
                                                "use the tool and download the Excel report without signing in.")
                    if status == "need_code":
                        st.session_state.need_code = True
                        st.info(msg)
                        st.rerun()
                    elif status == "error":
                        st.error(msg)
                    else:
                        st.session_state.need_code = False
                        if fresh:
                            security.event(STORE, who, "new")
                        if wait:
                            st.session_state.two_wait = (who, time.time())
                        else:
                            _enter(who)
                        st.rerun()
        st.caption(f"Data storage: {STORE.kind}")
    return role


def _makes(me: str | None, email: str, yes: bool) -> None:
    """The owner ticked or unticked "May create projects"."""
    try:
        rights.set_create(STORE, me, email, yes)
        security.event(STORE, me, "may" if yes else "maynot", email)
    except rights.Refused as e:
        st.toast(str(e))
    except Exception as e:
        print("right to create:", repr(e))
        st.toast("Accounts are not available right now.")


def users_panel(me: str | None, my_role: str | None) -> None:
    """Approve people and say who may create projects (only the owner); roles and blocking (owner and admins)."""
    if my_role not in ("owner", "admin"):
        return
    with st.expander("👥 People and roles – approve who can use the tool"):
        try:
            users = STORE.list_users()
            makers = rights.allowed(STORE, users)
        except Exception as e:
            print("list users:", repr(e))
            st.error("Accounts are not available right now.")
            return
        if my_role == "owner":
            st.caption("Only you approve people and decide who may create projects. Everybody else uses the project Test.")
        for em, u in users.items():
            now = auth.clean_role(u.get("role"))
            c1, c2, c3, c4 = st.columns([4, 3, 2, 2])
            c1.write(f"**{em}** · {auth.ROLES[now][0]} · {'✅ approved' if u.get('approved') else '⏳ waiting'}")
            if em == me or not auth.can_manage(my_role, now):
                continue
            if my_role == "owner" and u.get("approved") and now != "owner":
                c1.checkbox("May create projects", value=em in makers, key=f"mk_{em}_{em in makers}", on_change=_makes, args=(me, em, em not in makers))
            can_give = [r for r in auth.ROLES if auth.can_manage(my_role, now, r)]
            new = c2.selectbox("Role", can_give, index=can_give.index(now), key=f"ro_{em}", label_visibility="collapsed",
                               format_func=lambda r: auth.ROLES[r][0])
            if new != now and c2.button(f"Change to {auth.ROLES[new][0]}", key=f"rs_{em}", type="primary"):
                STORE.save_user(em, {**u, "role": new})
                security.event(STORE, me, "role", f"{em}: {auth.ROLES[new][0]}")
                st.rerun()
            if my_role != "owner" and not u.get("approved"):
                c3.caption("The owner approves")
            elif c3.button("Block" if u.get("approved") else "Approve", key=f"ap_{em}"):
                STORE.save_user(em, {**u, "approved": not u.get("approved")})
                security.event(STORE, me, "block" if u.get("approved") else "approve", em)
                st.rerun()
            if c4.button("Delete", key=f"de_{em}"):
                STORE.delete_user(em)
                customers_tab.forget(STORE, em)
                security.forget(STORE, em)
                security.event(STORE, me, "delete", em)
                st.rerun()
        st.caption("  \n".join(f"**{n}:** {what}" for n, what in auth.ROLES.values()))


def farm_page() -> None:
    if st.session_state.fm_country:
        malawi_tab.render(_district_changed)
        st.button("My farm is not in Malawi", on_click=_country, args=(False,))
        return
    st.title("🌾 Farm water planner")
    st.caption("Draw your field on the satellite map and see when it is too dry, how much water the crop needs, "
               "what solar pump is enough, what it costs and which weather risks to prepare for. Free.")
    steps = st.tabs(farm_tab.STEPS)
    with steps[0]:
        st.header("1. Where is the farm?")
        if st.session_state.ui_country == "Malawi":
            st.button("🗺️ Choose on the map of Malawi", on_click=_country, args=(True,))
        a, b, c = st.columns(3)
        place_boxes(a, b)
        c.text_input("Or paste the farm's position from Google Maps", key="fm_pin", on_change=_pin_pasted,
                     placeholder="-14.478, 35.264",
                     help="In Google Maps, press and hold on the farm, then copy the two numbers.")
        if st.session_state.get("fm_pin_bad"):
            st.error("I could not read that position. Use two numbers such as -14.478, 35.264 (short share links do not work).")
        site = st.text_input("Farm name", key="f_site", max_chars=60)
    with steps[0]:
        try:
            farm_map.render()
        except Exception as e:
            print("map error:", repr(e))
            st.info("The map is not available right now. You can still type the field size below.")
        st.caption(f"Position used: {st.session_state.f_lat:.4f}, {st.session_state.f_lon:.4f}")
        st.session_state.fm_water = ""
        if places.region(st.session_state.f_lat, st.session_state.f_lon) == "malawi":
            try:
                st.session_state.fm_water = water_places.render(st.session_state.f_lat, st.session_state.f_lon,
                                                                farm_map.heights, farm_map.TANK_M)
            except Exception as e:
                print("water section:", repr(e))
                st.info("The water section is not available right now.")
    try:
        farm_tab.render(st.session_state.f_lat, st.session_state.f_lon, site, steps)
    except Exception as e:
        print("farm page error:", repr(e))
        st.error("Something went wrong on this page. Reload it, or choose a district from the list.")

workspace.setup(PROJECT_VALUES, STORE)
workspace.todo()
init_state()
if workspace.open_link(st.query_params.get("project")):         # ?project=... : anyone with the link opens it
    init_state()                                                # the values this project does not have
    if "for" not in st.query_params:
        st.session_state.f_mode = PROJECTS
if st.session_state.get("pending_pos"):                         # "use my location", read in the run before
    st.session_state.f_lat, st.session_state.f_lon = st.session_state.pop("pending_pos")
    st.session_state.f_site = "My farm"
    _moved()
    farm_map.new_place()
_sync_country()
i18n.start()
_visit()
menu.show(_country_changed)
if st.session_state.f_mode == HOME:
    def board(who, bell) -> None:
        try:
            dashboard.render(STORE, st.session_state.user if who else None, who, bell)
        except Exception as e:
            print("dashboard error:", repr(e))
            import traceback
            traceback.print_exc()
            st.error("Something went wrong on this page. Please reload it.")
    menu.home(_country_changed, _place_chosen, account_sidebar, board)
    st.caption(f"Built by Emery ADUHIRE · questions: {CONTACT_EMAIL}")
    st.stop()
if st.session_state.f_mode in (PROJECTS, PLAN, CHAT):
    try:
        if st.session_state.f_mode == PROJECTS:
            role = account_sidebar()
            users_panel(st.session_state.user if role else None, role)
            workspace.render()
        elif st.session_state.f_mode == PLAN:
            plan_tab.render(st.session_state.ui_country)
        else:
            role = auth.role_of(STORE, st.session_state.user)
            ai_centre.render(st.session_state.f_lat, st.session_state.f_lon, st.session_state.ui_country, STORE, st.session_state.user if role else None)
    except Exception as e:
        print("page error:", repr(e))
        import traceback
        traceback.print_exc()
        st.error("Something went wrong on this page. Please reload it.")
    st.caption(f"Built by Emery ADUHIRE · questions: {CONTACT_EMAIL}")
    st.stop()
if st.session_state.f_mode == MARKET:
    try:
        role = account_sidebar()
        u = st.session_state.user if role else None
        users_panel(u, role)
        market_tab.render(STORE, u, role, st.session_state.ui_country)
    except Exception as e:
        print("market page error:", repr(e))
        import traceback
        traceback.print_exc()
        st.error("Something went wrong on this page. Please reload it.")
    st.caption(f"Built by Emery ADUHIRE · questions: {CONTACT_EMAIL}")
    st.stop()
if st.session_state.f_mode == ORGANISATION:
    try:
        role = account_sidebar()
        u = st.session_state.user if role else None
        users_panel(u, role)
        customers_tab.render(STORE, u, role, st.session_state.ui_country)
    except Exception as e:
        print("organisation page error:", repr(e))
        import traceback
        traceback.print_exc()
        st.error("Something went wrong on this page. Please reload it.")
    st.caption(f"Built by Emery ADUHIRE · questions: {CONTACT_EMAIL}")
    st.stop()
if st.session_state.f_mode == SAFETY:
    try:
        role = account_sidebar()
        u = st.session_state.user if role else None
        users_panel(u, role)
        safety_tab.render(STORE, u, role, _seal)
    except Exception as e:
        print("safety page error:", repr(e))
        import traceback
        traceback.print_exc()
        st.error("Something went wrong on this page. Please reload it.")
    st.caption(f"Built by Emery ADUHIRE · questions: {CONTACT_EMAIL}")
    st.stop()
if st.session_state.f_mode == COOP:
    try:
        role = account_sidebar()
        u = st.session_state.user if role else None
        users_panel(u, role)
        coop_tab.render(STORE, u, role, st.session_state.f_district)
    except Exception as e:
        print("cooperative page error:", repr(e))
        import traceback
        traceback.print_exc()
        st.error("Something went wrong on this page. Please reload it.")
    st.caption(f"Built by Emery ADUHIRE · questions: {CONTACT_EMAIL}")
    st.stop()
if st.session_state.f_mode in (GREEN, BOQ, MANAGE, MEASURE, PRICES, DESIGN, TERRAIN, WORKS, GROW):
    busy = st.session_state.f_mode == MANAGE and "mg_book" in st.session_state          # an open farm has its own place
    with st.expander(f"📍 Place: {i18n.tr(st.session_state.ui_country)}, {i18n.tr(st.session_state.f_district)}",
                     expanded=bool(st.session_state.get("fm_pin_bad")) or not (st.session_state.f_place_ok or busy)):
        a, b, c = st.columns(3)
        place_boxes(a, b)
        c.text_input("Or paste the position from Google Maps", key="fm_pin", on_change=_pin_pasted,
                     placeholder="-1.944, 30.061")
        if st.session_state.get("fm_pin_bad"):
            st.error("I could not read that position. Use two numbers such as -1.944, 30.061.")
        here = site_people.my_position("📍 Use my location", "sp_top")
        if here:
            st.session_state.pending_pos = (here["lat"], here["lon"])
            st.rerun()
        gh_site = "" if st.session_state.f_mode in (MEASURE, PRICES, GROW) else st.text_input("Place or farm name", key="f_site", max_chars=60)
    try:
        if st.session_state.f_mode == MEASURE:
            measure_map.page(st.session_state.f_lat, st.session_state.f_lon)
        elif st.session_state.f_mode == GROW:
            grow_tab.render(st.session_state.ui_country, st.session_state.f_lat, st.session_state.f_lon)
        elif st.session_state.f_mode == PRICES:
            prices_tab.render(st.session_state.ui_country, st.session_state.f_lat, st.session_state.f_lon)
        elif st.session_state.f_mode == MANAGE:
            role = account_sidebar()
            u = st.session_state.user if role else None
            users_panel(u, role)
            manage_tab.render(st.session_state.f_lat, st.session_state.f_lon, gh_site, STORE, u, role)
        else:
            page = {GREEN: greenhouse_tab, DESIGN: irrigation_tab, TERRAIN: terrain_tab, WORKS: works_tab}.get(st.session_state.f_mode, crops_tab)
            page.render(st.session_state.f_lat, st.session_state.f_lon, gh_site)
    except Exception as e:
        print("greenhouse / BOQ / management page error:", repr(e))
        import traceback
        traceback.print_exc()
        st.error("Something went wrong on this page. Reload it, or choose a district from the list.")
    st.caption(f"Built by Emery ADUHIRE · questions: {CONTACT_EMAIL}")
    st.stop()
if st.session_state.f_mode in (RISK, PROGRAMME, COUNTRIES, FIRST):
    try:
        if st.session_state.f_mode == PROGRAMME:
            programme_tab.render(st.session_state.ui_country, st.session_state.f_district)
        elif st.session_state.f_mode == FIRST:
            first_tab.render(st.session_state.ui_country)
        elif st.session_state.f_mode == COUNTRIES:
            observatory_tab.render(st.session_state.ui_country, st.session_state.f_lat, st.session_state.f_lon)
        else:
            risk_tab.render(st.session_state.ui_country, st.session_state.f_lat, st.session_state.f_lon)
    except Exception as e:
        print("risk / programme page error:", repr(e))
        import traceback
        traceback.print_exc()
        st.error("Something went wrong on this page. Please reload it.")
    st.caption(f"Built by Emery ADUHIRE · questions: {CONTACT_EMAIL}")
    st.stop()
if st.session_state.f_mode == GOV:
    try:
        gov_tab.render()
    except Exception as e:
        print("district page error:", repr(e))
        st.error("Something went wrong on this page. Please reload it.")
    st.caption(f"Built by Emery ADUHIRE · questions: {CONTACT_EMAIL}")
    st.stop()
if st.session_state.f_mode == CALC:
    try:
        water_tab.render()
    except Exception as e:
        print("calculator error:", repr(e))
        st.error("Something went wrong on this page. Please reload it.")
    st.caption(f"Built by Emery ADUHIRE · questions: {CONTACT_EMAIL}")
    st.stop()
if st.session_state.f_mode == FARM:
    farm_page()
    st.caption(f"Built by Emery ADUHIRE · questions: {CONTACT_EMAIL}")
    st.stop()

ROLE = account_sidebar()
USER = st.session_state.user if ROLE else None
EDIT = True  # everyone can change inputs and download the report; sign-in only for saving projects

st.title("☀️ Solar Mini-Grid Sizer")
st.caption("Size an off-grid solar system or a village mini-grid in minutes: load, solar panels, "
           "battery, inverter, cost, daily battery simulation and diesel comparison. "
           "Data: NASA POWER (free, worldwide).")
st.info(f"👋 **Free to use** – change the inputs for your own site and download the report. "
        f"To keep your work, open 📁 My projects. Questions: **{CONTACT_EMAIL}**")

users_panel(USER, ROLE)

steps = st.tabs(["👥 Site and customers", "☀️ System", "💵 Money and management", "⬇️ Report"])
# ---------------- Site ----------------
with steps[0], st.expander("📍 Place and sunshine", expanded=True):
    e, a = st.columns(2)
    place_boxes(e, a, "District (or custom location)", disabled=not EDIT,
                help="Pick a district to fill its approximate coordinates, "
                     "or choose 'Custom location' and type any latitude/longitude.")
    b, c, d = st.columns(3, vertical_alignment="bottom")
    lat = b.number_input("Latitude", key="f_lat", format="%.4f", disabled=not EDIT,
                          min_value=-60.0, max_value=75.0, on_change=_moved,
                          help="Negative = south of the equator. Rwanda is about -1 to -3, Malawi about -9 to -17, Ethiopia about 3 to 15.")
    lon = c.number_input("Longitude", key="f_lon", format="%.4f", disabled=not EDIT,
                          min_value=-180.0, max_value=180.0, on_change=_moved)
    site = d.text_input("Site name", key="f_site", disabled=not EDIT)

    a, b = st.columns(2, vertical_alignment="bottom")
    if b.button("☀️ Get solar data (NASA)", use_container_width=True):
        try:
            with st.spinner("Downloading NASA POWER data..."):
                st.session_state.psh = monthly_psh(lat, lon)
            st.session_state.f_psh = round(design_psh(st.session_state.psh)[1], 2)
        except Exception as e:
            st.error(f"Could not get solar data ({e}). Enter peak sun hours manually.")
    if st.session_state.psh:
        worst_month, worst = design_psh(st.session_state.psh)
        st.success(f"Worst month: {worst_month.title()} – {worst:.2f} h/day of full sun")
    psh = a.number_input("Design peak sun hours (h/day)", key="f_psh", min_value=1.0,
                          max_value=8.0, step=0.1, disabled=not EDIT,
                          help="Equivalent hours of full sunshine per day. Off-grid systems are "
                               "designed on the worst month so they work all year.")

# ---------------- Customers ----------------
with steps[0]:
    st.header("1. Who will use the electricity?")
    who = st.radio("This system is for", USERS, key="f_users", horizontal=True, disabled=not EDIT,
                   help="A farm business or cooperative: milk collection, cold rooms, irrigation, "
                        "mills, processing. Choose 'Both' for a village with farm businesses.")
    shown = [ct for ct in DEFAULT_CUSTOMER_TYPES
             if (who == USERS[2]) or ((ct in AGRI_TYPES) == (who == USERS[1]))]
    cols = st.columns(3)
    helps = {
        "Household (basic)": "Lights, phone charging, radio (~0.18 kWh/day).",
        "Household (medium)": "Adds a TV and an efficient fridge (~1 kWh/day).",
        "Shop / kiosk": "Lights, fridge, phone-charging business (~1.2 kWh/day).",
        "School": "Classroom lights, laptops, projector (~4.3 kWh/day).",
        "Health centre": "24 h vaccine fridge, lights, equipment (~5.3 kWh/day).",
        "Grain mill": "3 kW motor, 4 h/day (~12 kWh/day) – productive use.",
        "Milk cooling centre": "1,000-litre chiller after milking, cleaning water (~22 kWh/day).",
        "Cold room (fruit/vegetables)": "10 m³ cold room to stop crops spoiling (~21 kWh/day).",
        "Irrigation pump": "2.2 kW pump in sunshine hours (~13 kWh/day).",
        "Agro-processing workshop": "Oil press or juice machine and packaging (~18 kWh/day).",
        "Crop dryer (electric fan)": "Fans for drying maize, coffee, beans (~12 kWh/day).",
    }
    counts = {ct: 0 for ct in DEFAULT_CUSTOMER_TYPES}
    for i, ct in enumerate(shown):
        counts[ct] = int(cols[i % 3].number_input(ct, key=f"f_cnt_{ct}", min_value=0, help=helps[ct],
                                                  disabled=not EDIT))

    loads = {}
    with st.expander("✏️ Edit appliances (power, hours per day, quantity per customer)"):
        for ctype in shown:
            st.markdown(f"**{ctype}**")
            src = st.session_state.loads_src.get(ctype, DEFAULT_CUSTOMER_TYPES[ctype])
            df = pd.DataFrame(src, columns=LOAD_COLS)
            edited = st.data_editor(df, key=f"ed_{ctype}_{st.session_state.ed_ver}",
                                    num_rows="dynamic", use_container_width=True, disabled=not EDIT)
            loads[ctype] = [(r.appliance, float(r.power_W), float(r.hours_per_day), int(r.qty))
                            for r in edited.itertuples()
                            if pd.notna(r.appliance) and pd.notna(r.power_W)
                            and pd.notna(r.hours_per_day) and pd.notna(r.qty)]

    # ---------------- Assumptions ----------------
    with st.expander("⚙️ Technical and cost assumptions (defaults are typical – change if you know better)"):
        a, b, c = st.columns(3)
        autonomy = a.number_input("Days of autonomy", key="f_autonomy", min_value=0.5, step=0.5,
                                  disabled=not EDIT,
                                  help="How many days the battery can supply the village with no sun.")
        dod = a.number_input("Battery depth of discharge", key="f_dod", min_value=0.3, max_value=0.95,
                             disabled=not EDIT, help="Lithium: 0.8–0.9. Lead-acid: 0.5.")
        pr = a.number_input("PV performance ratio", key="f_pr", min_value=0.5, max_value=0.9,
                            disabled=not EDIT,
                            help="Losses from heat, dust, wiring and controllers. 0.75 is typical.")
        cf = b.number_input("Coincidence factor", key="f_cf", min_value=0.1, max_value=1.0,
                            disabled=not EDIT,
                            help="Share of all appliances running at the same time at peak.")
        growth = b.number_input("Demand growth factor", key="f_growth", min_value=1.0, max_value=2.0,
                                disabled=not EDIT, help="1.2 = design for 20% more demand in the future.")
        panel_w = b.number_input("Panel size (W)", key="f_panel", step=10, disabled=not EDIT)
        c_pv = c.number_input("PV cost (USD/kWp)", key="f_cpv", disabled=not EDIT)
        c_bat = c.number_input("Battery cost (USD/kWh)", key="f_cbat", disabled=not EDIT)
        c_inv = c.number_input("Inverter cost (USD/kW)", key="f_cinv", disabled=not EDIT)
        diesel_price = c.number_input("Diesel price (USD/litre)", key="f_diesel", step=0.1,
                                      disabled=not EDIT)

inp = DesignInputs(
    customers=counts, loads=loads, peak_sun_hours=psh, performance_ratio=pr,
    autonomy_days=autonomy, depth_of_discharge=dod, coincidence_factor=cf,
    growth_factor=growth, panel_watt=panel_w, cost_pv_per_kwp=c_pv,
    cost_battery_per_kwh=c_bat, cost_inverter_per_kw=c_inv,
)
res = size_system(inp)

st.session_state.loads_now = {ct: [list(r) for r in rows] for ct, rows in loads.items()}          # saved with the project

if res.daily_energy_kwh == 0:
    with steps[1]:
        st.warning("Add at least one customer to see the design.")
    st.stop()

# ---------------- Results ----------------
with steps[1]:
    st.header("2. Recommended system")
    k = st.columns(4)
    k[0].metric("Daily energy demand", f"{res.daily_energy_kwh} kWh")
    k[1].metric("Solar panels", f"{res.pv_kwp} kWp", f"{res.n_panels} × {panel_w} W")
    k[2].metric("Battery", f"{res.battery_kwh} kWh", f"{res.battery_ah:,.0f} Ah @ 48 V")
    k[3].metric("Inverter", f"{res.inverter_kw} kW", f"peak load {res.peak_load_kw} kW")
    k2 = st.columns(4)
    k2[0].metric("Total investment", f"USD {res.capex_usd['Total']:,}")
    k2[1].metric("Cost of energy (LCOE)", f"USD {res.lcoe_usd_per_kwh}/kWh")
    connected = sum(counts.values())
    k2[2].metric("Customers connected", f"{connected}")
    k2[3].metric("Investment per customer", f"USD {res.capex_usd['Total'] / max(connected, 1):,.0f}")
    files = st.container()                                   # the download buttons, filled at the end

    tab1, tab2, tab3, tab4, tab5 = st.tabs(["🔋 Daily simulation", "📅 Month by month",
                                                  "⛽ Solar vs diesel", "📊 Loads & costs",
                                                  "ℹ️ How it works"])

    with tab1:
        st.write("Hour-by-hour energy on a typical day: solar production, demand and battery charge.")
        sim_psh = st.slider("Sun on this day (peak sun hours)", 1.0, 7.0, float(psh), 0.1,
                            help="Move left to test a cloudy day.")
        sim = simulate_day(inp, res, psh=sim_psh)
        hrs = pd.DataFrame(sim["hours"]).set_index("hour")
        st.line_chart(hrs[["pv_kWh", "load_kWh"]], y_label="kWh per hour", x_label="Hour of day")
        st.area_chart(hrs[["battery_soc_pct"]], y_label="Battery charge (%)", x_label="Hour of day")
        s = st.columns(4)
        s[0].metric("Solar produced", f"{sim['pv_day_kwh']} kWh")
        s[1].metric("Lowest battery level", f"{sim['min_soc_pct']} %")
        s[2].metric("Energy not supplied", f"{sim['unmet_kwh']} kWh")
        s[3].metric("Surplus (battery full)", f"{sim['spilled_kwh']} kWh")
        if sim["unmet_kwh"] > 0:
            st.error("Some demand is not met on this day – add panels/battery or reduce load.")
        elif sim["min_soc_pct"] > 90 and sim["spilled_kwh"] > sim["pv_day_kwh"] * 0.4:
            st.info("Lots of surplus: the system may be oversized, or you can add productive uses "
                    "(mill, welding, irrigation) in the daytime.")
        else:
            st.success("The system covers the demand on this day.")

    with tab2:
        if st.session_state.psh:
            mb = pd.DataFrame(monthly_balance(inp, res, st.session_state.psh))
            mb.index = [f"{i + 1:02d} {m}" for i, m in enumerate(mb["month"])]
            st.bar_chart(mb[["pv_usable_kWh", "demand_kWh"]], stack=False, y_label="kWh per month")
            short = mb[mb["surplus_kWh"] < 0]
            if len(short):
                st.warning(f"Months with a shortfall: {', '.join(short['month'])}.")
            else:
                st.success("Solar covers the demand in every month of the year.")
            st.dataframe(mb, use_container_width=True, hide_index=True)
        else:
            st.info("Click **☀️ Get solar data (NASA)** in the first tab to see the monthly balance.")

    with tab3:
        dc = diesel_comparison(res, inp, diesel_price_usd_l=diesel_price)
        d = st.columns(3)
        d[0].metric(f"Diesel only – {dc['years']} years", f"USD {dc['diesel_total_usd']:,}")
        d[1].metric(f"Solar mini-grid – {dc['years']} years", f"USD {dc['solar_total_usd']:,}")
        d[2].metric("Savings with solar", f"USD {dc['savings_usd']:,}")
        st.write(f"A diesel generator of about **{dc['generator_kw']} kW** would burn "
                 f"**{dc['diesel_litres_per_year']:,} litres per year**. Solar avoids about "
                 f"**{dc['co2_avoided_tonnes']} tonnes of CO₂** over {dc['years']} years.")
        st.bar_chart(pd.Series({"Diesel": dc["diesel_total_usd"], "Solar": dc["solar_total_usd"]},
                               name="Lifetime cost (USD)"))
        st.caption("Undiscounted totals: equipment, fuel, maintenance and replacements.")

    with tab4:
        lt = pd.DataFrame(res.load_table)
        l, r = st.columns(2)
        l.subheader("Energy by customer type (kWh/day)")
        l.bar_chart(lt.groupby("customer_type")["energy_Wh_day"].sum().div(1000))
        r.subheader("Investment breakdown (USD)")
        r.bar_chart(pd.Series({k_: v for k_, v in res.capex_usd.items() if k_ != "Total"}))
        st.dataframe(lt, use_container_width=True, hide_index=True)

    with tab5:
        st.markdown("""
**Method (pre-feasibility sizing)**
1. **Demand** = Σ appliance power × hours × quantity × customers. A growth factor is added.
2. **Solar panels (kWp)** = design energy ÷ (battery × inverter efficiency) ÷ (peak sun hours × performance ratio).
   Peak sun hours come from NASA POWER, worst month.
3. **Battery (kWh)** = design energy × days of autonomy ÷ (depth of discharge × inverter efficiency).
4. **Inverter (kW)** = connected load × coincidence factor × growth × 1.25 margin.
5. **Cost of energy (LCOE)** = annualised investment (with battery replacement, 8% discount rate, 20 years) + O&M, divided by energy served.
6. **Daily simulation**: PV follows a sine curve from 6:00 to 18:00; each customer type has a typical hourly load shape.

*Results are indicative. A detailed design should use measured loads, local supplier quotes,
cable sizing and protection studies.*
""")

# ---------------- Management plan ----------------
with steps[2]:
    st.header("3. Management and money plan")
    st.caption("For the owner: a cooperative, a farm business, a company or a community. "
               "Change the price, grant and staff to see if the mini-grid can pay for itself.")
    st.text_input("Owner or company name (for the report)", key="f_owner", disabled=not EDIT,
                  placeholder="e.g. your cooperative or company")
    m = st.columns(4)
    m[0].number_input("Price per kWh (USD)", key="f_tariff", min_value=0.0, step=0.05, disabled=not EDIT,
                      help="What customers pay per kWh. Check the price allowed by the energy regulator "
                           "in your country; private mini-grids usually charge more than the national grid.")
    m[0].number_input("Connection fee per customer (USD)", key="f_conn_fee", min_value=0.0, step=5.0,
                      disabled=not EDIT)
    m[1].number_input("Share of bills paid", key="f_collect", min_value=0.3, max_value=1.0, step=0.05,
                      disabled=not EDIT, help="Prepaid meters: about 0.95. Monthly bills: often 0.7–0.85.")
    m[1].number_input("Grant share of investment", key="f_grant", min_value=0.0, max_value=1.0, step=0.05,
                      disabled=not EDIT, help="Many mini-grids get 40–70% as a grant or results-based subsidy.")
    m[2].number_input("Loan interest per year", key="f_loan_rate", min_value=0.0, max_value=0.4, step=0.01,
                      disabled=not EDIT, help="Used for the part not covered by the grant (loan or owner money).")
    m[2].number_input("Loan years", key="f_loan_years", min_value=1, max_value=20, disabled=not EDIT)
    m[3].number_input("Operators", key="f_n_staff", min_value=0, max_value=20, disabled=not EDIT)
    m[3].number_input("Salary per operator per month (USD)", key="f_staff", min_value=0.0, step=10.0,
                      disabled=not EDIT)
    plan_inp = mgmt.PlanInputs(
        tariff_usd_kwh=st.session_state.f_tariff, connection_fee_usd=st.session_state.f_conn_fee,
        collection_rate=st.session_state.f_collect, staff_month_usd=st.session_state.f_staff,
        n_staff=int(st.session_state.f_n_staff), grant_share=st.session_state.f_grant,
        loan_rate=st.session_state.f_loan_rate, loan_years=int(st.session_state.f_loan_years),
        om_share_per_year=st.session_state.f_om, years=inp.lifetime_years)
    plan = mgmt.plan(inp, res, plan_inp, counts)

    p = st.columns(4)
    p[0].metric("Income per year", f"USD {plan['revenue']:,}")
    p[1].metric("Price that pays all costs", f"USD {plan['breakeven_tariff']}/kWh",
                help="With the grant above. Without a grant: "
                     f"USD {plan['breakeven_tariff_no_grant']}/kWh.")
    p[2].metric("Lowest cash in hand", f"USD {plan['lowest_cash']:,}", f"year {plan['lowest_cash_year']}",
                delta_color="off")
    p[3].metric(f"Cash after {plan_inp.years} years", f"USD {plan['cash_end']:,}")
    if plan["ok"]:
        st.success("The plan works: income pays staff, repairs, the loan and the battery and inverter replacement.")
    else:
        st.error(f"Cash goes below zero in year {plan['lowest_cash_year']}. To stay above zero every year: "
                 f"a price of about USD {plan['safe_tariff']}/kWh, a bigger grant, a longer loan, "
                 "or more day-time farm customers (mills, cold rooms, pumps).")
    mt1, mt2, mt3 = st.tabs(["💵 Cash each year", "🧾 Bills per customer", "🛠️ Who does what"])
    with mt1:
        cf_df = pd.DataFrame(plan["rows"]).set_index("year")
        st.bar_chart(cf_df[["net_usd"]], y_label="Money left each year (USD)")
        st.line_chart(cf_df[["cash_in_hand_usd"]], y_label="Cash in hand (USD)")
        st.dataframe(cf_df, use_container_width=True)
    with mt2:
        st.dataframe(pd.DataFrame(plan["bills"]), use_container_width=True, hide_index=True)
        st.caption("Check customers can pay this. A farm business can compare it with its diesel bill today.")
    with mt3:
        st.markdown("**Who does what**")
        st.dataframe(pd.DataFrame(mgmt.ROLES, columns=["Role", "Tasks"]), use_container_width=True, hide_index=True)
        st.markdown("**Maintenance calendar**")
        st.dataframe(pd.DataFrame(mgmt.MAINTENANCE, columns=["When", "Who", "Task"]),
                     use_container_width=True, hide_index=True)
        st.markdown("**Risks and what to do**")
        st.dataframe(pd.DataFrame(mgmt.RISKS, columns=["Risk", "What to do"]), use_container_width=True, hide_index=True)

# ---------------- Report ----------------
with steps[3]:
    st.header("4. Download report")
    sim_report = simulate_day(inp, res)
    summary = pd.DataFrame({
        "Item": ["Site", "Latitude", "Longitude", "Design peak sun hours", "Customers",
                 "Daily energy (kWh)", "Design energy incl. growth (kWh)", "Peak load (kW)",
                 "Solar array (kWp)", "Number of panels", "Battery (kWh)", "Battery (Ah @ 48 V)",
                 "Inverter (kW)", "Total investment (USD)", "LCOE (USD/kWh)",
                 "Lowest battery level, design day (%)"],
        "Value": [site, lat, lon, psh, connected, res.daily_energy_kwh, res.design_energy_kwh,
                  res.peak_load_kw, res.pv_kwp, res.n_panels, res.battery_kwh, res.battery_ah,
                  res.inverter_kw, res.capex_usd["Total"], res.lcoe_usd_per_kwh,
                  sim_report["min_soc_pct"]],
    })
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        summary.to_excel(xw, sheet_name="Summary", index=False)
        pd.DataFrame(res.load_table).to_excel(xw, sheet_name="Loads", index=False)
        pd.DataFrame(list(res.capex_usd.items()), columns=["Item", "USD"]).to_excel(
            xw, sheet_name="Costs", index=False)
        pd.DataFrame(sim_report["hours"]).to_excel(xw, sheet_name="Daily simulation", index=False)
        dcr = diesel_comparison(res, inp, diesel_price_usd_l=diesel_price)
        pd.DataFrame(list(dcr.items()), columns=["Item", "Value"]).to_excel(
            xw, sheet_name="Solar vs diesel", index=False)
        if st.session_state.psh:
            pd.DataFrame(monthly_balance(inp, res, st.session_state.psh)).to_excel(
                xw, sheet_name="Monthly balance", index=False)
        pd.DataFrame(plan["rows"]).to_excel(xw, sheet_name="Cash each year", index=False)
        pd.DataFrame(plan["bills"]).to_excel(xw, sheet_name="Bills", index=False)
        pd.DataFrame(mgmt.MAINTENANCE, columns=["When", "Who", "Task"]).to_excel(
            xw, sheet_name="Maintenance", index=False)
        downloads.polish(xw)
    fname = site.replace(' ', '_').replace(',', '')
    pdf_bytes = downloads.later(
        minigrid_pdf.build, site, lat, lon, st.session_state.f_owner.strip(), who, psh, inp, res, sim_report,
        monthly_balance(inp, res, st.session_state.psh) if st.session_state.psh else None,
        diesel_comparison(res, inp, diesel_price_usd_l=diesel_price), plan, plan_inp)
    downloads.buttons("power", f"minigrid_plan_{fname}", buf.getvalue(), pdf_bytes, disabled=not EDIT)
with files:
    downloads.buttons("power_top", f"minigrid_plan_{fname}", buf.getvalue(), pdf_bytes, disabled=not EDIT)
st.caption("Solar Mini-Grid Sizer · built by Emery ADUHIRE · indicative pre-feasibility tool.")
