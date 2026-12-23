"""Page 🏢 My organisation: people, shared projects, plan and usage, quotations and invoices. For the owner of the app also: all customers.

The rules (who may do what) are in customers.py; this file only draws. Hiding a button here is never the protection.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

import auth
import customers as cu
import customers_pdf
import design as ds
import downloads
import i18n
import places
import safety_tab
import workspace
from store import FarmChanged

LEVEL = {"good": ("Good", ds.GREEN, "check_circle"), "look": ("Look at it", ds.AMBER, "visibility"), "bad": ("Check first", ds.RED, "error")}
STATE = {"Draft": ds.BLUE, "Sent": ds.AMBER, "Accepted": ds.GREEN, "Paid": ds.GREEN, "Refused": ds.RED, "Cancelled": ds.RED}
DO = {"Sent": "Send", "Accepted": "Accept", "Refused": "Refuse", "Paid": "Mark as paid", "Cancelled": "Cancel"}
NO_PAYMENT = "The app takes no money. Payment is agreed and made outside the app, and the seller then marks the invoice as paid."


def _try(work, done: str = "") -> bool:
    """Do it, keep a message for the next run, and never show a technical error."""
    s = st.session_state
    try:
        got = work()
        s.or_msg = ("success", done)
        s.or_code = got if done.startswith("Invitation") else None
        s.pop("pj_list", None)
        return True
    except cu.Refused as e:
        s.or_msg = ("error", str(e))
    except cu.NotAllowed:
        s.or_msg = ("error", "You may not do this, or it does not exist any more.")
    except FarmChanged:
        s.or_msg = ("error", "Somebody else changed this at the same moment. Look at the new version and try again.")
    except Exception as e:
        print("organisation:", repr(e))
        s.or_msg = ("error", "This could not be saved right now. Try again in a minute.")
    return False


def _act(work, done: str = "") -> None:
    _try(work, done)
    st.rerun()


def money(x: float, currency: str) -> str:
    return f"{x:,.0f} {currency}" if currency in cu.WHOLE else f"{x:,.2f} {currency}"


def render(store, me: str | None, role: str | None, country: str) -> None:
    s = st.session_state
    st.title("🏢 My organisation")
    st.caption("Work as a team: the projects belong to the organisation, every person has a role, and nobody outside can open them.")
    if got := s.pop("or_msg", None):
        if got[1]:
            getattr(st, got[0])(got[1])
    if code := s.pop("or_code", None):
        st.code(code, language=None)
        st.warning("Copy this code now: it is shown only once. Give it to the person yourself, for example by phone. It works 14 days, only for this email address.")
    if not me:
        st.info("Sign in on the left to make an organisation or to use an invitation.")
        return
    orgs = cu.mine(store, me)
    host = role in ("owner", "admin")
    part = "My organisation"
    if host:
        part = st.radio("Part", ["My organisation", "All customers"], horizontal=True, key="or_part", label_visibility="collapsed")
    if part == "All customers":
        _host(store, me)
        return
    if orgs:
        oid = st.selectbox("Organisation", [o["id"] for o in orgs], format_func=lambda k: next((o["name"] for o in orgs if o["id"] == k), "–"), key="or_id") if len(orgs) > 1 else orgs[0]["id"]
        _one(store, me, cu.view(store, me, oid))
    with st.expander("🔑 I have an invitation code", expanded=not orgs):
        with st.form("or_join", border=False, clear_on_submit=True):
            code = st.text_input("Invitation code", key="or_join_code")
            if st.form_submit_button("Join the organisation", type="primary"):
                _act(lambda: cu.join(store, me, code), "Welcome! You are now a member of the organisation.")
    with st.expander("➕ Make a new organisation", expanded=not orgs):
        with st.form("or_new", border=False):
            name = st.text_input("Name of the organisation", max_chars=80, key="or_new_name")
            a, b = st.columns(2)
            kind = a.selectbox("Kind", cu.TYPES, key="or_new_kind")
            land = b.selectbox("Country", list(places.COUNTRIES), index=list(places.COUNTRIES).index(country) if country in places.COUNTRIES else 0, key="or_new_country")
            t = cu.PLANS["Trial"]
            st.caption(f"It starts with a trial: {t['people']} people, {t['projects']} projects, {t['days']} days. After that the projects stay readable.")
            if st.form_submit_button("Make the organisation", type="primary"):
                _act(lambda: cu.create(store, me, name, kind, land), "The organisation is made. You are its manager.")


# ---------------- one organisation ----------------
def _one(store, me: str, org: dict) -> None:
    st.subheader(f"🏢 {org['name']}")
    st.caption(f"{i18n.tr(org['type'])} · {i18n.tr(org['country'])} · {i18n.tr('Your role')}: {i18n.tr(cu.ROLES[org['role']][0])}")
    boss = org["role"] == "manager"
    tabs = st.tabs(["📊 Overview", "👥 People", *(["🧾 Quotations and invoices"] if boss else [])])
    with tabs[0]:
        _overview(store, me, org)
    with tabs[1]:
        _people(store, me, org, boss)
        safety_tab.org_events(store, me, org["id"])
    if boss:
        with tabs[2]:
            _papers(store, me, org)


def _overview(store, me: str, org: dict) -> None:
    u = cu.usage(store, me, org["id"])
    ds.kpis([("group", "People", f"{u['people']} / {u['people_max']}", "used places", ds.BLUE), ("folder_open", "Projects", f"{u['projects']} / {u['projects_max']}", "used places", ds.GREEN),
             ("edit_note", "Changed in 30 days", str(u["changed"]), f"last change {u['last']}" if u["last"] else "no change yet", ds.VIOLET),
             ("event", "Plan", org["plan"]["name"], f"until {org['plan']['until']}", ds.AMBER if org["open"] else ds.RED)])
    ds.show(*(ds.row(what, f"{i18n.tr('Next')}: {i18n.tr(nxt)}", *LEVEL[state]) for state, what, nxt in cu.advice(u)))
    st.markdown(f"**{i18n.tr('Projects of the organisation')}**")
    rows = cu.projects(store, me, org["id"])
    if not rows:
        st.info("No project yet. A person who may create projects makes one in 📁 My projects and gives it to this organisation under “Rename, share or delete”.")
    for r in rows:
        a, b = st.columns([5, 1], vertical_alignment="center")
        a.markdown(f"📁 **{r['name'].replace('*', '')}** · {str(r.get('updated_at') or '')[:10]}")
        b.button("Open", key=f"or_open_{r['id']}", on_click=workspace.open_, args=(r["id"],), use_container_width=True)
    workspace.message()


def _people(store, me: str, org: dict, boss: bool) -> None:
    oid = org["id"]
    for email, m in sorted(org["members"].items(), key=lambda x: (list(cu.ROLES).index(x[1]["role"]), x[0])):
        a, b, c = st.columns([5, 3, 2], vertical_alignment="center")
        a.markdown(f"**{email}** · {i18n.tr('since')} {m['since']}")
        if boss:
            new = b.selectbox("Role", list(cu.ROLES), index=list(cu.ROLES).index(m["role"]), format_func=lambda r: cu.ROLES[r][0], key=f"or_role_{email}_{m['role']}", label_visibility="collapsed")
            if new != m["role"] and b.button(f"Change to {cu.ROLES[new][0]}", key=f"or_set_{email}", type="primary"):
                _act(lambda e=email, r=new: cu.change_role(store, me, oid, e, r), "Saved.")
        else:
            b.write(cu.ROLES[m["role"]][0])
        if boss or email == me:
            if c.button("Leave" if email == me else "Remove", key=f"or_del_{email}", use_container_width=True):
                _act(lambda e=email: cu.remove(store, me, oid, e), "Done. This person cannot open the projects any more.")
    for email, i in org["invites"].items():
        a, b, c = st.columns([5, 3, 2], vertical_alignment="center")
        a.markdown(f"✉️ {email} · {i18n.tr('invited until')} {i['until']}")
        b.write(cu.ROLES[i["role"]][0])
        if c.button("Take back", key=f"or_back_{email}", use_container_width=True):
            _act(lambda e=email: cu.remove(store, me, oid, e), "The invitation does not work any more.")
    st.caption("  \n".join(f"**{i18n.tr(n)}:** {i18n.tr(what)}" for n, what in cu.ROLES.values()))
    if boss:
        with st.form("or_invite", clear_on_submit=True):
            st.markdown(f"**{i18n.tr('Invite a person')}**")
            a, b = st.columns([3, 2])
            email = a.text_input("Email", key="or_inv_mail")
            r = b.selectbox("Role", list(cu.ROLES), index=1, format_func=lambda k: cu.ROLES[k][0], key="or_inv_role")
            st.caption("The app sends no email. You get a code for this person. The person makes an account with this email, and the owner of the app approves it.")
            if st.form_submit_button("Make an invitation code", type="primary"):
                _act(lambda: cu.invite(store, me, oid, email, r), "Invitation made.")
        with st.expander("✏️ Name and kind of the organisation"), st.form("or_edit", border=False):
            name = st.text_input("Name of the organisation", value=org["name"], max_chars=80, key="or_ed_name")
            a, b = st.columns(2)
            kind = a.selectbox("Kind", cu.TYPES, index=cu.TYPES.index(org["type"]), key="or_ed_kind")
            lands = list(places.COUNTRIES)
            land = b.selectbox("Country", lands, index=lands.index(org["country"]) if org["country"] in lands else 0, key="or_ed_country")
            if st.form_submit_button("Save changes"):
                _act(lambda: cu.rename(store, me, oid, name, kind, land), "Saved.")


def _paper(d: dict, buyer: str) -> None:
    """One document: its state and the PDF."""
    t = cu.total(d)
    late = f" · {i18n.tr('late since')} {d['due']}" if d["late"] else ""
    if d["state"] not in ("Draft", "Sent"):                 # who gave the last answer: the owner of the app can also answer for a customer
        late = f" · {d['log'][-1][0]} {d['log'][-1][2]}"
    ds.show(ds.row(f"{i18n.tr(d['type'])} {d['number'] or '–'} · {money(t['all'], d['currency'])}", f"{buyer} · {d['date']} · {i18n.tr('last day')} {d['due']}{late}", d["state"], ds.RED if d["late"] else STATE[d["state"]], "receipt_long"))


def _pdf(d: dict, where, key: str) -> None:
    try:
        where.download_button("📄 PDF", downloads.later(customers_pdf.build, d), f"{d['number'] or 'draft'}.pdf", "application/pdf", key=key, use_container_width=True)
    except Exception as e:
        print("document pdf:", repr(e))
        where.caption("The PDF is not available right now.")


def _papers(store, me: str, org: dict) -> None:
    docs = cu.documents(store, me, org["id"])
    if not docs:
        st.info("No quotation or invoice yet. Ask the owner of the app for a quotation.")
    for d in docs:
        _paper(d, org["name"])
        cols = st.columns(4)
        _pdf(d, cols[0], f"or_pdf_{d['id']}")
        if d["type"] == cu.QUOTE and d["state"] == "Sent":
            for col, state in zip(cols[1:], ("Accepted", "Refused")):
                if col.button(DO[state], key=f"or_{state}_{d['id']}", use_container_width=True, type="primary" if state == "Accepted" else "secondary"):
                    _act(lambda i=d["id"], x=state: cu.set_state(store, me, i, x), "Saved. The seller sees your answer.")
    st.caption(NO_PAYMENT)


# ---------------- all customers ----------------
def _host(store, me: str) -> None:
    rows, docs = cu.customers(store, me), cu.all_documents(store, me)
    names = {r["id"]: r["name"] for r in rows}
    st.caption("You see names, plans and numbers. The app does not show you the projects of a customer.")
    late, ending = [d for d in docs if d["type"] == cu.INVOICE and d["late"]], [r for r in rows if 0 <= r["days_left"] <= 14]
    ds.kpis([("apartment", "Customers", str(len(rows)), f"{sum(r['open'] for r in rows)} with an open plan", ds.BLUE), ("event", "Plans that end in 14 days", str(len(ending)), "talk to them now", ds.AMBER),
             ("receipt_long", "Invoices past their last day", str(len(late)), "call the customer", ds.RED if late else ds.GREEN), ("group", "People", str(sum(r["people"] for r in rows)), "in all organisations", ds.VIOLET)])
    tabs = st.tabs(["🏢 Customers", "🧾 Quotations and invoices", "➕ New document"])
    with tabs[0]:
        _customers(store, me, rows)
    with tabs[1]:
        for c, x in cu.owed(docs).items():
            st.markdown(f"**{c}** · {i18n.tr('waiting')}: {money(x['sent'], c)} · {i18n.tr('of this late')}: {money(x['late'], c)} · {i18n.tr('paid')}: {money(x['paid'], c)}")
        if not docs:
            st.info("There is no document yet.")
        for d in docs:
            _paper(d, names.get(d["org"], "–"))
            cols = st.columns(4)
            _pdf(d, cols[0], f"or_hpdf_{d['id']}")
            for col, state in zip(cols[1:], cu.NEXT[d["type"]].get(d["state"], ())):
                if col.button(DO[state], key=f"or_h{state}_{d['id']}", use_container_width=True):
                    _act(lambda i=d["id"], x=state: cu.set_state(store, me, i, x), "Saved.")
        if docs:
            st.caption("“Send” gives the document its number and shows it to the managers of the customer in the app. No email is sent. After that it cannot be changed, only cancelled.")
            st.download_button("📊 Excel", downloads.excel({"Documents": table(docs, names)}), "documents.xlsx", key="or_xls")
    with tabs[2]:
        _new_doc(store, me, names, docs)
    st.caption(NO_PAYMENT)


def table(docs: list[dict], names: dict) -> pd.DataFrame:
    return pd.DataFrame([{"Number": d["number"], "Kind": d["type"], "Customer": names.get(d["org"], ""), "Date": d["date"], "Last day": d["due"], "State": d["state"], "Without tax": cu.total(d)["net"], "Tax": cu.total(d)["tax"], "Total": d["total"], "Currency": d["currency"]} for d in docs])


def _customers(store, me: str, rows: list[dict]) -> None:
    if not rows:
        st.info("There is no customer yet. A person makes an organisation on this page after you approved the account.")
        return
    for r in rows:
        state, what, nxt = cu.advice(r)[0]
        ds.show(ds.row(r["name"], f"{i18n.tr(r['type'])} · {i18n.tr(r['country'])} · {', '.join(r['managers']) or i18n.tr('no manager')} · {r['people']}/{r['people_max']} {i18n.tr('people')} · {r['projects']}/{r['projects_max']} {i18n.tr('projects')} · {i18n.tr(what)}", r["plan"]["name"] + (f" · {r['days_left']} d" if r["open"] else ""), LEVEL[state][1], "apartment"))
    pick = st.selectbox("Change the plan of", [r["id"] for r in rows], format_func=lambda k: next(r["name"] for r in rows if r["id"] == k), key="or_plan_of")
    r = next(r for r in rows if r["id"] == pick)
    with st.form(f"or_plan_{pick}"):
        a, b, c, d = st.columns(4)
        name = a.selectbox("Plan", list(cu.PLANS), index=list(cu.PLANS).index(r["plan"]["name"]))
        people = b.number_input("People", 1, 10_000, r["plan"]["people"])
        projects = c.number_input("Projects", 1, 100_000, r["plan"]["projects"])
        until = d.date_input("Until", dt.date.fromisoformat(r["plan"]["until"]))
        st.caption(" · ".join(f"{i18n.tr(k)}: {v['people']} {i18n.tr('people')}, {v['projects']} {i18n.tr('projects')}, {v['days']} {i18n.tr('days')}" for k, v in cu.PLANS.items()) + ". " + i18n.tr("These are starting values; you decide the numbers for each customer."))
        if st.form_submit_button("Save the plan", type="primary"):
            _act(lambda: cu.set_plan(store, me, pick, name, people, projects, until.isoformat()), "Saved.")
    if not r["managers"]:
        members = list(store.get_project(pick)["data"]["org"]["members"])
        st.warning("This organisation has no manager any more.")
        if members:
            who = st.selectbox("New manager", members, key="or_boss")
            if st.button("Make this person the manager", key="or_boss_go"):
                _act(lambda: cu.appoint(store, me, pick, who), "Saved.")


def _new_doc(store, me: str, names: dict, docs: list[dict]) -> None:
    if not names:
        st.info("There is no customer yet.")
        return
    s = st.session_state
    a, b, c = st.columns(3)
    oid = a.selectbox("Customer", list(names), format_func=lambda k: names.get(k, "–"), key="or_d_org")
    kind = b.selectbox("Document", list(cu.SHORT), key="or_d_type")
    accepted = [d for d in docs if d["org"] == oid and d["type"] == cu.QUOTE and d["state"] == "Accepted"]
    base = c.selectbox("Copy the lines from", ["", *(d["number"] for d in accepted)], format_func=lambda x: x or i18n.tr("Empty lines"), key="or_d_from") if kind == cu.INVOICE and accepted else ""
    old = next((d for d in accepted if d["number"] == base), None)
    last = docs[0] if docs else {}
    sign = (oid, kind, base, s.get("or_d_ver", 0))
    lines = pd.DataFrame(old["lines"] if old else [{"what": "", "unit": "", "qty": 1.0, "price": 0.0}])[["what", "unit", "qty", "price"]]
    got = st.data_editor(lines, num_rows="dynamic", hide_index=True, use_container_width=True, key=f"or_d_lines_{abs(hash(sign))}",
                         column_config={"what": st.column_config.TextColumn("What", width="large"), "unit": st.column_config.TextColumn("Unit"), "qty": st.column_config.NumberColumn("Quantity", min_value=0.0), "price": st.column_config.NumberColumn("Price for one", min_value=0.0)})
    a, b, c, d = st.columns(4)
    cur = a.selectbox("Currency", cu.CURRENCIES, index=cu.CURRENCIES.index(old["currency"]) if old else 0, key=f"or_d_cur_{base}")
    tax = b.number_input("Tax (%)", 0.0, 50.0, float(old["tax"]) if old else 0.0, .5, key=f"or_d_tax_{base}", help="VAT only when the seller is registered for it (18 % in Rwanda). Else 0.")
    day = c.date_input("Date", dt.date.today(), key="or_d_date")
    due = d.date_input("Offer is good until" if kind == cu.QUOTE else "Pay before", dt.date.today() + dt.timedelta(30), key="or_d_due")
    a, b = st.columns(2)
    seller = a.text_area("Seller (name, tax number, contact)", value=last.get("seller", ""), max_chars=200, height=90, key="or_d_seller")
    buyer = b.text_area("Customer (name, address, tax number)", value=old["buyer"] if old else names[oid], max_chars=200, height=90, key=f"or_d_buyer_{oid}_{base}")
    note = st.text_area("Notes and conditions", value=last.get("note", ""), max_chars=500, height=80, key="or_d_note", help="Do not write bank account numbers here. Give them to the customer directly.")
    doc = {"type": kind, "lines": [{k: (None if pd.isna(v) else v) for k, v in x.items()} for x in got.to_dict("records")], "currency": cur, "tax": tax, "date": day.isoformat(), "due": due.isoformat(), "seller": seller, "buyer": buyer, "note": note, "from": base}
    try:
        t = cu.total(cu.check_doc(doc))
        st.markdown(f"{i18n.tr('Without tax')}: {money(t['net'], cur)} · {i18n.tr('Tax')}: {money(t['tax'], cur)} · **{i18n.tr('Total')}: {money(t['all'], cur)}**")
    except cu.Refused as e:
        st.caption(str(e))
    if st.button("Save as a draft", type="primary", key="or_d_save"):
        if _try(lambda: cu.make_doc(store, me, oid, doc), "The draft is saved. Read it once more under “Quotations and invoices”, then send it."):
            s.or_d_ver = s.get("or_d_ver", 0) + 1
        st.rerun()


def give_box(store, me: str, project: dict) -> None:
    """On the page My projects: give an own project to an organisation."""
    orgs = [o for o in cu.mine(store, me) if o["role"] in ("manager", "staff") and o["open"]]
    if not orgs:
        return
    st.divider()
    oid = st.selectbox("Give this project to an organisation", [o["id"] for o in orgs], format_func=lambda k: next((o["name"] for o in orgs if o["id"] == k), "–"), key="pj_give_to")
    sure = st.checkbox("Yes, it then belongs to the organisation; I cannot take it back, only copy it", key=f"pj_give_sure_{project['id']}")

    def go() -> None:
        s = st.session_state
        if workspace.save() and _try(lambda: s.update(pj=workspace._head(cu.give(store, me, s.pj["id"], oid)))):
            s.pj_msg = ("success", "The project now belongs to the organisation.")
        elif "or_msg" in s:
            s.pj_msg = s.or_msg
        s.pop("or_msg", None)
    st.button("🏢 Give the project", key="pj_give", on_click=go, disabled=not sure)


def forget(store, email: str) -> None:
    """After an account was deleted."""
    if alone := cu.forget(store, auth.normalise(email)):
        st.session_state.or_msg = ("warning", "Without a manager now: " + ", ".join(alone))
