"""Page "Buy and sell" (offers, my offers, buyers and suppliers) and the part "Sell" of Farm management."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

import areas as rg
import crop_inputs as ci
import farm_mgmt as fm
import farm_tables as ft
import market as mk
import market_prices as mp
import places
import prices_tab
from store import FarmChanged

SAFE = ("The app does not check the goods and never takes money. See the crop, weigh it together and agree on the price before you pay. "
        "Never send a password or a mobile money code.")


def _try(work, done: str) -> bool:
    """Run one change and say what happened."""
    try:
        work()
    except mk.Refused as e:
        st.error(str(e))
    except ft.NotAllowed:
        st.error("You may not change this.")
    except FarmChanged:
        st.error("This was changed meanwhile. Open the page again.")
    except Exception as e:
        print("market:", repr(e))
        st.error("Saving is not available right now. Try again in a minute.")
    else:
        st.session_state.mk_msg = done
        return True
    return False


def _said() -> None:
    if st.session_state.get("mk_msg"):
        st.success(st.session_state.pop("mk_msg"))


def _districts(country: str) -> list[str]:
    return [x.split(" (")[0] for x in places.COUNTRIES[country] if x != places.CUSTOM]


def _here(country: str) -> int:
    name = str(st.session_state.get("f_district", "")).split(" (")[0]
    return _districts(country).index(name) if name in _districts(country) else 0


def _contact(user: str, store, key: str) -> tuple:
    """Name and phone number, starting from the person's profile."""
    s = st.session_state
    if s.get("mk_who", {}).get("user") != user:
        try:
            p = store.get_profiles([user]).get(user) or {}
        except Exception as e:
            print("market profile:", repr(e))
            p = {}
        s.mk_who = {"user": user, "name": p.get("full_name") or "", "phone": p.get("phone") or ""}
    a, b = st.columns(2)
    return (a.text_input("Name that people will see", value=s.mk_who["name"], max_chars=60, key=f"mk_name_{key}"),
            b.text_input("Phone", value=s.mk_who["phone"], max_chars=25, key=f"mk_phone_{key}", placeholder="+250 788 123 456"))


def _price(x: dict) -> str:
    return f"{x['currency']} {x['price_kg']:,.0f} per kg" if x["price_kg"] else "Price to agree"


# ---------------- page ----------------
def render(store, user: str | None, role: str | None, country: str) -> None:
    today = dt.date.today()
    st.title("🛒 Buy and sell")
    st.caption("Farmers offer what they have harvested, buyers write what they need. You agree with each other; the app brings you together.")
    if not (user and role):
        st.info("Sign in to see the offers and to make one (👤 Sign in, left panel). Names and phone numbers are only for people with an approved account.")
        st.markdown("- **Farmer:** write your harvest in Farm management → 🌱 Fields → 🧺 Harvest, then offer it in 💵 Finance → 🛒 Sell.\n"
                    "- **Buyer:** write what you want to buy, or answer an offer.\n- **Supplier or transporter:** put your business in the list.")
        return
    _said()
    st.warning(SAFE)
    try:
        offers, mine, asked = mk.offers(store, user, country, today), mk.my_offers(store, user), mk.interested(store, user)
        traders = mk.traders(store, user, country)
    except Exception as e:
        print("market read:", repr(e))
        st.error("The offers cannot be read right now. Try again in a minute.")
        return
    t1, t2, t3 = st.tabs(["🛒 Offers", "📣 My offers", "🏪 Buyers and suppliers"])
    with t1:
        _offers(store, user, role, country, offers, today)
    with t2:
        _mine(store, user, role, country, mine, asked, today)
    with t3:
        _traders(store, user, role, country, traders, today)


def _offers(store, user, role, country, offers, today) -> None:
    a, b, c = st.columns(3)
    side = a.selectbox("Show", ["All", mk.SELL, mk.BUY], key="mk_side")
    crop = b.selectbox("Crop", ["All", *sorted({x["crop"] for x in offers})], key="mk_f_crop")
    where = c.selectbox("District", ["All", *sorted({x["district"] for x in offers if x["district"]})], key="mk_f_dist")
    show = [x for x in offers if side in ("All", x["side"]) and crop in ("All", x["crop"]) and where in ("All", x["district"])]
    if not show:
        st.info("No open offers here now.")
    for x in show[:60]:
        with st.container(border=True):
            a, b, c = st.columns([3, 2, 2], vertical_alignment="center")
            a.markdown(f"**{x['side']}** · **{x['crop']}**")
            place = ", ".join(v for v in (x["sector"], x["district"]) if v)
            a.caption(f"📍 {place}")
            b.metric("Quantity", f"{x['qty_kg']:,.0f} kg", _price(x), delta_color="off")
            c.write(x["name"])
            c.caption(f"From {fm.d(x['ready']):%d %b %Y} until {fm.d(x['until']):%d %b %Y}")
            if x["phone"]:
                c.write(f"📞 {x['phone']}")
            now = mp.latest(country, x["crop"])
            if now and x["price_kg"] and x["currency"] == mp.currency(country):
                a.caption(f"{mp.kind(country)} price in the markets: {x['currency']} {now['price']:,.0f} per kg ({prices_tab.when(now['month'])}).")
            if x["note"]:
                st.text(x["note"])
            if x["mine"]:
                st.caption("This is your own offer.")
            else:
                with st.expander("✋ I am interested"), st.form(f"mk_int_{x['id']}", border=False):
                    name, phone = _contact(user, store, x["id"])
                    text = st.text_area("Message", max_chars=300, key=f"mk_txt_{x['id']}")
                    st.caption("The person who made this offer will see your name, phone number and message.")
                    if st.form_submit_button("Send", type="primary") and _try(lambda: mk.show_interest(store, user, role, x["id"], name, phone, text, today), "Sent. The person can now call you."):
                        st.rerun()
            if role in ("admin", "owner") and not x["mine"] and st.button("Remove this offer (admin)", key=f"mk_rm_{x['id']}"):
                if _try(lambda: mk.close(store, user, role, x["id"]), "The offer is closed."):
                    st.rerun()


def _interested(people: list[dict]) -> None:
    for p in people:
        st.markdown(f"✋ **{str(p['name']).replace('*', '')}** · 📞 {p['phone']} · {fm.d(p['date']):%d %b %Y}")
        if p["text"]:
            st.text(p["text"])


def _mine(store, user, role, country, mine, asked, today) -> None:
    st.caption("To sell, go to Farm management → 💵 Finance → 🛒 Sell: a sale starts from a harvest you wrote down.")
    with st.expander("➕ I want to buy", expanded=not mine), st.form("mk_buy", border=False):
        a, b, c = st.columns(3)
        crop = a.selectbox("Crop", [*ci.BOOK, *(x for x in mp.crops(country) if x not in ci.BOOK)], key="mk_b_crop")
        qty = b.number_input("Quantity (kg)", min_value=0.0, step=50.0, key="mk_b_qty")
        price = c.number_input(f"Price per kg ({places.MONEY[country][0]}), 0 = to agree", min_value=0.0, key=f"mk_b_price_{country}")
        a, b = st.columns(2)
        dist = a.selectbox("District", _districts(country), index=_here(country), key=f"mk_b_dist_{country}")
        until = b.date_input("Last day of this offer", value=today + dt.timedelta(days=30), key="mk_b_until")
        note = st.text_area("Details (quality, sacks, transport)", max_chars=300, key="mk_b_note")
        name, phone = _contact(user, store, "buy")
        show = st.checkbox("Show my phone number to people with an account", key="mk_b_show")
        if st.form_submit_button("Publish", type="primary") and _try(lambda: mk.publish(store, user, role, {
                "side": mk.BUY, "crop": crop, "qty_kg": qty, "price_kg": price, "currency": places.MONEY[country][0], "country": country, "district": dist,
                "until": until, "note": note, "name": name, "phone": phone, "show_phone": show}, today), "Your offer is published."):
            st.rerun()
    for x in mine[:60]:
        with st.container(border=True):
            late = x["status"] == mk.OPEN and fm.d(x["until"]) < today
            st.markdown(f"**{x['side']}** · **{x['crop']}** · {x['qty_kg']:,.0f} kg")
            st.caption(f"{_price(x)} · {'Ended' if late else x['status']} · until {fm.d(x['until']):%d %b %Y}")
            _interested(asked.get(x["id"], []))
            if x["status"] == mk.OPEN and st.button("Close this offer", key=f"mk_close_{x['id']}"):
                if _try(lambda: mk.close(store, user, role, x["id"]), "The offer is closed."):
                    st.rerun()


def _traders(store, user, role, country, traders, today) -> None:
    st.caption("People write their own entry. ✅ means that an administrator of this app contacted them; it is not a guarantee.")
    kind = st.selectbox("Show", ["All", *mk.TYPES], key="mk_t_kind")
    for t in traders:
        if kind in ("All", t["type"]):
            with st.container(border=True):
                a, b = st.columns([3, 2])
                a.markdown(f"**{t['name'].replace('*', '')}**")
                a.caption(f"{t['type']} · {t['district']}")
                a.write(t["products"])
                b.write(f"📞 {t['phone']}")
                b.caption(f"✅ Contacted by an administrator on {fm.d(t['checked']):%d %b %Y}" if t["checked"] else "Not checked")
                if t["about"]:
                    st.text(t["about"])
                a, b = st.columns(2)
                if role in ("admin", "owner") and a.button("Take the check back" if t["checked"] else "I contacted this business", key=f"mk_chk_{t['id']}"):
                    if _try(lambda: mk.check_trader(store, role, t["id"], today, not t["checked"]), "Saved."):
                        st.rerun()
                if (t["mine"] or role in ("admin", "owner")) and b.button("Remove from the list", key=f"mk_del_{t['id']}"):
                    if _try(lambda: mk.remove_trader(store, user, role, t["id"]), "Removed."):
                        st.rerun()
    if not traders:
        st.info("Nobody is in the list yet.")
    old = next((t for t in traders if t["mine"]), {})
    with st.expander("✏️ Change my entry" if old else "➕ Add my business"), st.form("mk_trader", border=False):
        a, b = st.columns(2)
        kind = a.selectbox("What you do", mk.TYPES, index=mk.TYPES.index(old.get("type", "Buyer")), key="mk_t_type")
        ds = _districts(country)
        dist = b.selectbox("District", ds, index=ds.index(old["district"]) if old.get("district") in ds else _here(country), key=f"mk_t_dist_{country}")
        name = a.text_input("Name of the business or person", value=old.get("name", ""), max_chars=80, key="mk_t_name")
        phone = b.text_input("Phone", value=old.get("phone", ""), max_chars=25, key="mk_t_phone", placeholder="+250 788 123 456")
        products = st.text_input("What you buy, sell or carry", value=old.get("products", ""), max_chars=200, key="mk_t_prod")
        about = st.text_area("More about you", value=old.get("about", ""), max_chars=400, key="mk_t_about")
        yes = st.checkbox("Everybody with an account may see this entry and my phone number", key="mk_t_yes")
        if st.form_submit_button("Save", type="primary"):
            if not yes:
                st.error("Tick the box first: this entry is seen by others.")
            elif _try(lambda: mk.save_trader(store, user, role, {"type": kind, "district": dist, "name": name, "phone": phone, "products": products,
                                                                 "about": about, "country": country}), "Your entry is saved."):
                st.rerun()


# ---------------- part of Farm management ----------------
def sell(book: dict, store, user: str | None, role: str | None, may_edit: bool, lat: float, lon: float, today: dt.date, changed) -> None:
    """Offer a recorded harvest, see who is interested, and write the sale into the farm's income."""
    st.subheader("🛒 Sell a harvest")
    _said()
    mine: list[dict] = []
    asked: dict = {}
    if user and role and store:
        try:
            mine, asked = [x for x in mk.my_offers(store, user) if x.get("plan_id")], mk.interested(store, user)
        except Exception as e:
            print("sell read:", repr(e))
            st.error("The offers cannot be read right now. Try again in a minute.")
            return
    rows = mk.left_to_sell(book, mine)
    if not rows:
        st.info("Write a harvest first: 🌱 Fields → 🧺 Harvest. Then you can offer it here.")
        return
    st.dataframe(pd.DataFrame([{"Crop plan": r["plan"], "Harvested (kg)": r["harvested"], "Lost (kg)": r["lost"], "Sold (kg)": r["sold"],
                                "Offered now (kg)": r["offered"], "Left to offer (kg)": r["left"]} for r in rows]), hide_index=True, use_container_width=True)
    f = book["farm"]
    cur = f.get("currency") or "USD"
    at = rg.info(f.get("sector_code")) or {}
    country = ft.country_of(f, f.get("sector_code")) or st.session_state.get("ui_country", "Rwanda")
    free = {r["plan"]: r for r in rows if r["left"] > 0}
    if f["name"].startswith("DEMO"):
        st.info("This is an example farm: its harvest cannot be offered to real buyers.")
    elif not (user and role):
        st.info("Sign in (👤 Sign in, left panel) to publish an offer.")
    elif not may_edit:
        st.info("You can read this farm, not sell for it.")
    elif free:
        pick = st.selectbox("Harvest to offer", list(free), key="mk_s_plan")
        r = free[pick]
        if cur == mp.currency(country):
            prices_tab.hint(country, r["crop"], lat, lon, today)
        with st.form(f"mk_sell_{r['plan_id']}", border=True):
            a, b, c = st.columns(3)
            qty = a.number_input("Quantity (kg)", min_value=0.0, max_value=float(r["left"]), value=float(r["left"]), key=f"mk_s_qty_{r['plan_id']}_{r['left']:g}")
            price = b.number_input(f"Price per kg ({cur}), 0 = to agree", min_value=0.0, key="mk_s_price")
            until = c.date_input("Last day of this offer", value=today + dt.timedelta(days=30), key="mk_s_until")
            note = st.text_area("Details (quality, sacks, transport)", max_chars=300, key="mk_s_note")
            name, phone = _contact(user, store, "sell")
            show = st.checkbox("Show my phone number to people with an account", key="mk_s_show")
            st.caption("People see the crop, quantity, price, district and sector and this name. They never see your email, your map or the rest of the farm.")
            if st.form_submit_button("Publish", type="primary") and _try(lambda: mk.publish(store, user, role, {
                    "side": mk.SELL, "crop": r["crop"], "qty_kg": qty, "price_kg": price, "currency": cur, "country": country,
                    "district": str(at.get("district") or f.get("district") or "").split(" (")[0].replace(places.CUSTOM, ""), "sector": at.get("sector") or "", "ready": max(r["last"], today.isoformat()),
                    "until": until, "note": note, "name": name, "phone": phone, "show_phone": show, "plan_id": r["plan_id"]}, today, book), "Your offer is published."):
                st.rerun()
    here = [x for x in mine if x["plan_id"] in {r["plan_id"] for r in rows} and x["status"] == mk.OPEN]
    if here:
        st.subheader("My open offers from this farm")
    for x in here:
        with st.container(border=True):
            st.markdown(f"**{x['crop']}** · {x['qty_kg']:,.0f} kg · {_price(x)} · until {fm.d(x['until']):%d %b %Y}")
            _interested(asked.get(x["id"], []))
            with st.form(f"mk_sold_{x['id']}", border=False):
                a, b, c = st.columns(3)
                kg = a.number_input("Sold (kg)", min_value=0.0, max_value=float(x["qty_kg"]), value=float(x["qty_kg"]), key=f"mk_kg_{x['id']}_{x['qty_kg']:g}")
                got = b.number_input(f"Money received ({cur})", min_value=0.0, value=float(round(x["qty_kg"] * x["price_kg"])), key=f"mk_got_{x['id']}_{x['qty_kg']:g}")
                who = c.text_input("Buyer", max_chars=60, key=f"mk_who_{x['id']}")
                if st.form_submit_button("✅ Write this sale down") and kg > 0:
                    if _try(lambda: mk.close(store, user, role, x["id"], mk.SOLD, kg), "The sale is in 💰 Money → Income. Save the farm to keep it."):
                        book["income"].append({"id": fm._id(), "date": today.isoformat(), "plan_id": x["plan_id"], "buyer": who.strip(), "qty_kg": kg,
                                               "amount": got, "note": "Sold with an offer in this app"})
                        changed()
                        st.rerun()
            if st.button("Close this offer", key=f"mk_cl_{x['id']}"):
                if _try(lambda: mk.close(store, user, role, x["id"]), "The offer is closed."):
                    st.rerun()
    st.caption(SAFE)
