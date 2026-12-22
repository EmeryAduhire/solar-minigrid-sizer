"""Cooperative page: members, their crops and harvest estimate, inputs, deliveries, accounts, report.
Also the "My profile" box of the account panel. Engine: coop.py."""
from __future__ import annotations

import datetime as dt
import io
import json

import pandas as pd
import streamlit as st

import areas as rg
import auth
import coop
import coop_pdf
import crop_inputs as ci
import farm_mgmt as fm
import farm_tables as ft
import places
import projects as prj
from store import FarmChanged, TablesMissing

SECTIONS = ["📊 Overview", "👥 Members", "🌱 Crops & harvest estimate", "📦 Inputs", "🧺 Produce & accounts", "📈 Report"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# ---------------- my profile (account panel) ----------------
def profile_box(store, user: str) -> None:
    s = st.session_state
    with st.expander("🪪 My profile"):
        if s.get("pf_user") != user:
            if not st.button("Show my profile"):
                return
            try:
                s.pf_data = store.get_profiles([user]).get(user) or {}
                s.pf_user = user
            except TablesMissing:
                st.info("Profiles are not set up in the database yet.")
                return
            except Exception as e:
                print("profile:", repr(e))
                st.error("Your profile is not available right now.")
                return
        p = s.pf_data
        with st.form("pf_form"):
            name = st.text_input("Full name", value=p.get("full_name") or "", max_chars=80)
            phone = st.text_input("Phone", value=p.get("phone") or "", max_chars=25)
            langs = [None, *coop.LANGUAGES]
            lang = st.selectbox("Language", langs, index=langs.index(p.get("language")) if p.get("language") in langs else 0,
                                format_func=lambda x: coop.LANGUAGES.get(x, "—"))
            ds = list(dict.fromkeys(["", *(coop.DISTRICTS if s.get("ui_country", "Rwanda") == "Rwanda" else [d for d in rg.districts() if rg.country(d) != "Rwanda"]),
                                     p.get("district") or ""]))
            district = st.selectbox("District", ds, index=ds.index(p.get("district") or ""), accept_new_options=True,
                                    help="Not in the list? Type your district.")
            sector = st.text_input("Sector", value=p.get("sector") or "", max_chars=40)
            if st.form_submit_button("Save profile", use_container_width=True):
                new = coop.clean_profile({"full_name": name, "phone": phone, "language": lang, "district": district, "sector": sector})
                try:
                    store.save_profile(user, new)
                    s.pf_data = new
                    st.success("Profile saved.")
                except TablesMissing:
                    st.info("Profiles are not set up in the database yet.")
                except Exception as e:
                    print("save profile:", repr(e))
                    st.error("Your profile could not be saved right now.")
        st.caption("Optional. Only a cooperative manager you share a farm with, and who wrote you down as a member, can see it.")


# ---------------- helpers ----------------
def _bump() -> None:
    """The book was changed by code: tables start again from the book."""
    s = st.session_state
    s.co_ver = s.get("co_ver", 0) + 1
    for k in [k for k in s if str(k).startswith("co_base_")]:
        del s[k]


def _table(book: dict, name: str, cols: dict, dates=(), config: dict | None = None) -> None:
    """Editable table bound to book[name] (same method as manage_tab._table: a fixed copy plus the user's edits)."""
    tag = f"{name}_{st.session_state.get('co_ver', 0)}"
    src = st.session_state.setdefault(f"co_base_{tag}", json.loads(json.dumps(book[name], default=str)))
    names = coop.member_names(book)
    back = {v: k for k, v in names.items()}
    df = pd.DataFrame([{f: r.get(f) for f in ("id", *cols)} for r in src], columns=["id", *cols])
    for f in dates:
        df[f] = pd.to_datetime(df[f], errors="coerce").dt.date
    cfg = {"id": None, **{f: st.column_config.DateColumn(cols[f], format="DD MMM YYYY") for f in dates}, **(config or {})}
    if "member_id" in cols:
        df["member_id"] = df["member_id"].map(names)
        cfg["member_id"] = st.column_config.SelectboxColumn(cols["member_id"], options=list(back), required=True)
    for f, lab in cols.items():
        cfg.setdefault(f, st.column_config.TextColumn(lab))
    for f, c in cfg.items():
        if c is not None and f in df and c.get("type_config", {}).get("type") == "number":
            df[f] = pd.to_numeric(df[f], errors="coerce").astype(float)
        elif c is not None and f in df and f not in dates:
            df[f] = df[f].map(lambda v: None if v is None or v != v else str(v)).astype(object)
    out = st.data_editor(df, key=f"co_ed_{tag}", hide_index=True, use_container_width=True, num_rows="dynamic",
                         column_config=cfg, height="auto")
    empty = lambda v: v is None or v == "" or (not isinstance(v, (list, dict)) and pd.isna(v))      # noqa: E731
    old, recs = {r.get("id"): r for r in book[name]}, []
    for r in out.to_dict("records"):
        if all(empty(v) for k, v in r.items() if k not in ("id", "status")):
            continue
        r = {k: None if empty(v) else v for k, v in r.items()}
        for f in dates:
            r[f] = r[f].isoformat() if isinstance(r[f], (dt.date, pd.Timestamp)) else None
        if "member_id" in cols:
            r["member_id"] = back.get(r["member_id"])
        r["id"] = r.get("id") or fm._id()
        recs.append({**old.get(r["id"], {}), **r})
    book[name] = recs


def _num(label: str, **kw):
    return st.column_config.NumberColumn(label, min_value=0, **kw)


def _money(book: dict, v: float) -> str:
    return f"{book['coop'].get('currency') or ''} {v:,.0f}"


def _links(book: dict, store, user) -> dict:
    """Farms shared by members, read once per opening of the page and again with the button."""
    s = st.session_state
    key = (user, tuple(sorted(str(m.get("email") or "") for m in coop.active(book))))
    if not (store and user):
        return {}
    if s.get("co_links_for") != key:
        try:
            s.co_links, s.co_links_for, s.co_links_bad = coop.links(store, user, book), key, None
        except TablesMissing:
            s.co_links, s.co_links_for, s.co_links_bad = {}, key, "The farm tables are not set up in the database yet."
        except Exception as e:
            print("member farms:", repr(e))
            s.co_links, s.co_links_for, s.co_links_bad = {}, key, ("Members' farms cannot be read right now, so they are missing "
                                                                 "from the numbers here.")
    if s.get("co_links_bad"):
        st.warning(s.co_links_bad)
    return s.co_links


# ---------------- page ----------------
def render(store, user: str | None, role: str | None, district: str) -> None:
    s = st.session_state
    st.title("🤝 Cooperative")
    st.caption("Keep the member list, see the harvest to expect from all members, follow the inputs given out and the produce "
               "delivered, and print a report for the general assembly, a bank or a buyer.")
    if "co_book" not in s:
        _start(store, user, role, district)
        return
    book = s.co_book
    if book["coop"]["name"].startswith("DEMO"):
        st.info("🧪 **DEMO cooperative with example data.** These are not real people or real numbers.")
    linked = _links(book, store, user)
    sec = st.radio("Section", SECTIONS, key="co_sec", horizontal=True, label_visibility="collapsed")
    {SECTIONS[0]: lambda: _overview(book, linked), SECTIONS[1]: lambda: _members(book, linked, store, user),
     SECTIONS[2]: lambda: _crops(book, linked), SECTIONS[3]: lambda: _inputs(book), SECTIONS[4]: lambda: _produce(book),
     SECTIONS[5]: lambda: _report(book, linked)}[sec]()
    st.divider()
    _save_bar(book, store, user, role)


def _start(store, user, role, district) -> None:
    s = st.session_state
    a, b, c = st.columns(3)
    with a:
        st.markdown("**🆕 New cooperative**")
        name = st.text_input("Name", key="co_new_name", max_chars=80)
        cur = st.text_input("Currency", value=places.MONEY[s.get("ui_country", "Rwanda")][0], key=f"co_new_cur_{s.get('ui_country')}", max_chars=6)
        if st.button("Create", type="primary", use_container_width=True):
            if not name.strip():
                st.error("Give the cooperative a name.")
            else:
                s.co_book = coop.new_book(name.strip(), "" if district == places.CUSTOM else district, cur.strip() or "RWF")
                s.pop("co_project", None)
                _bump()
                st.rerun()
    with b:
        st.markdown("**🧪 See an example**")
        st.caption("A DEMO cooperative with 6 example members. Clearly marked as example data.")
        if st.button("Open the DEMO cooperative", use_container_width=True):
            s.co_book = coop.demo_book("" if district == places.CUSTOM else district, dt.date.today())
            s.pop("co_project", None)
            _bump()
            st.rerun()
    with c:
        st.markdown("**📂 Open my cooperative**")
        up = st.file_uploader("Cooperative file (.json)", type=["json"], key="co_upload")
        if up is not None:
            try:
                s.co_book = coop.load(json.loads(up.getvalue().decode("utf-8")))
                s.pop("co_project", None)
                _bump()
                st.rerun()
            except (ValueError, UnicodeDecodeError):
                st.error("This is not a cooperative file from this app.")
        if store and user and role in coop.MANAGERS:
            try:
                mine = {f"{prj.label(p, user)}  ·  {str(p.get('updated_at') or '')[:16].replace('T', ' ')}  ·  {p['id'][:4]}": p["id"]
                        for p in store.list_kind(user, coop.KIND)}
            except Exception as e:
                print("list cooperatives:", repr(e))
                st.warning("Your saved cooperatives cannot be read right now. Try again in a minute.")
                mine = {}
            if mine:
                pick = st.selectbox("Or open from my account", list(mine), key="co_pick")
                if st.button("Open", use_container_width=True):
                    try:
                        p = coop.open_saved(store, user, role, mine[pick])
                        s.co_book, s.co_project = coop.load(p["data"]["book"]), _meta(p)
                        s.pop("co_links_for", None)
                        _bump()
                        st.rerun()
                    except ft.NotAllowed:
                        st.error("This cooperative cannot be opened. It may have been deleted, or is no longer shared with you.")
        elif user:
            st.caption("To save a cooperative in the account, ask the app's owner for the **Cooperative manager** role.")


def _meta(p: dict) -> dict:
    return {k: p.get(k) for k in ("id", "name", "owner", "shared_with", "updated_at")}


def _save(book, store, user, role, share=None) -> None:
    s = st.session_state
    try:
        s.co_project = _meta(coop.save(store, user, role, s.get("co_project") or {}, book, share))
        st.success("Saved to your account." if share is None else "Sharing saved.")
    except ft.NotAllowed:
        st.error("You may not change this cooperative. Download the file to keep your version.")
    except FarmChanged:
        st.error("Somebody else saved this cooperative after you opened it, so nothing was overwritten. Download your file, then "
                 "close the cooperative and open it again.")
    except Exception as e:
        print("save cooperative:", repr(e))
        st.error("Saving is not available right now. Download the file instead.")


def _save_bar(book, store, user, role) -> None:
    s = st.session_state
    can = bool(store and user) and role in coop.MANAGERS
    a, b, c = st.columns(3)
    a.download_button("💾 Save cooperative file (.json)", data=json.dumps(book, indent=1, default=str),
                      file_name=f"{_fname(book)}_cooperative.json", mime="application/json", use_container_width=True,
                      help="Keep this file private: it holds members' names and phone numbers.")
    if can and b.button("☁️ Save to my account", use_container_width=True):
        _save(book, store, user, role)
    if not can:
        b.caption("Sign in as a **Cooperative manager** (👤 Account, left panel) to also save to an account.")
    if c.button("Close this cooperative", use_container_width=True):
        for k in ("co_book", "co_project", "co_links", "co_links_for"):
            s.pop(k, None)
        st.rerun()
    cp = s.get("co_project") or {}
    if can and cp.get("id") and cp.get("owner") == user:
        with st.expander(f"🤝 Share with another cooperative manager ({len(cp.get('shared_with') or [])})"):
            st.caption("They can read and change everything here. Only people with the Cooperative manager role can open it.")
            txt = st.text_area("Emails, one per line", value="\n".join(cp.get("shared_with") or []),
                               key=f"co_share_{cp['id']}_{cp.get('updated_at')}")
            if st.button("Save sharing"):
                emails = list(dict.fromkeys(auth.normalise(x) for x in txt.replace(",", "\n").split("\n") if x.strip()))
                bad = [x for x in emails if not auth.valid_email(x)]
                if bad:
                    st.error(f"Not an email address: {', '.join(bad)}")
                else:
                    _save(book, store, user, role, [x for x in emails if x != user])


def _fname(book) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in book["coop"]["name"])[:40]


# ---------------- sections ----------------
def _overview(book, linked) -> None:
    est = coop.estimate(book, linked)
    t = coop.totals(book, est, linked)
    k = st.columns(4)
    k[0].metric("Active members", t["members"], f"{t['linked']} with a farm in the app", delta_color="off")
    k[1].metric("Land planted", f"{t['ha']:,.2f} ha", f"{t['growing']} members", delta_color="off")
    k[2].metric("Harvest expected", f"{t['expected_kg']:,.0f} kg", f"{t['delivered_kg']:,.0f} kg delivered", delta_color="off")
    k[3].metric("To pay to members", _money(book, t["coop_owes"]), f"members owe {_money(book, t['members_owe'])}", delta_color="off")
    for p in coop.problems(book):
        st.warning(p)
    rows = coop.by_crop(book, est)
    if rows:
        st.subheader("Harvest by crop")
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    elif not book["members"]:
        st.info("Start with 👥 Members.")
    else:
        st.info("Add what members planted in 🌱 Crops & harvest estimate.")
    st.subheader("Cooperative details")
    c, v = book["coop"], st.session_state.get("co_ver", 0)
    a, b = st.columns(2)
    for col, f, lab in ((a, "name", "Name"), (b, "chair", "Chairperson"), (a, "district", "District"), (b, "sector", "Sector"),
                        (a, "phone", "Phone of the cooperative")):
        new = col.text_input(lab, value=c.get(f) or "", key=f"co_f_{f}_{v}", max_chars=80)
        c[f] = new.strip() or ("Cooperative" if f == "name" else "")


def _members(book, linked, store, user) -> None:
    st.subheader("👥 Members")
    st.caption("Write a person down only when they agree. Name and phone are enough: **do not write ID numbers here**. "
               "Mark a member who goes as *Left* instead of deleting the line, so the old accounts stay.")
    _table(book, "members", {"name": "Name", "phone": "Phone", "sector": "Sector / village", "language": "Language",
                             "email": "Email in the app", "joined": "Joined", "status": "Status"}, dates=("joined",),
           config={"language": st.column_config.SelectboxColumn("Language", options=list(coop.LANGUAGES.values())),
                   "status": st.column_config.SelectboxColumn("Status", options=list(coop.STATUSES), default="Active")})
    for p in coop.problems(book):
        st.warning(p)
    st.subheader("🔗 Members' farms in the app")
    st.caption("A member who uses 🧑‍🌾 Farm management can share a farm with your email (🤝 Share this farm). Write the member's email "
               "in the table above: the farm's crops then come into the harvest estimate by themselves.")
    names = coop.member_names(book)
    rows = [{"Member": names[mid], "Farm": f["name"], "Land (ha)": round(fm.num(f.get("land_m2")) / 1e4, 2), "Crop plans": len(f["plans"])}
            for mid, fs in linked.items() for f in fs if mid in names]
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    a, b = st.columns(2)
    if a.button("🔄 Read the farms again", use_container_width=True, disabled=not user):
        st.session_state.pop("co_links_for", None)
        st.rerun()
    if linked and b.button("Fill empty contacts from their profiles", use_container_width=True):
        try:
            mails = [str(m.get("email")).strip().lower() for m in book["members"] if m["id"] in linked]
            n = coop.fill_from_profiles(book, linked, store.get_profiles(mails))
        except Exception as e:
            print("member profiles:", repr(e))
            st.error("Profiles are not available right now.")
            return
        if n:
            _bump()
            st.rerun()
        st.info("Nothing to fill: no empty contact has a profile entry.")


def _crops(book, linked) -> None:
    if not book["members"]:
        st.info("First add members (👥 Members).")
        return
    today = dt.date.today()
    st.subheader("🌱 What members planted")
    st.caption("One line for each member and crop. Leave the yield empty to use the app's typical yield; your own yield from "
               "past seasons is better.")
    seasons = list(dict.fromkeys([fm.season_name(today + dt.timedelta(days=x)) for x in (-240, -120, 0, 120, 240)]
                                 + [r["season"] for k in ("plantings", "deliveries") for r in book[k] if r.get("season")]))
    _table(book, "plantings", {"member_id": "Member", "season": "Season", "crop": "Crop", "area_ha": "Area (ha)", "yield_t_ha": "Yield (t/ha)"},
           config={"season": st.column_config.SelectboxColumn("Season", options=seasons, default=fm.season_name(today)),
                   "crop": st.column_config.SelectboxColumn("Crop", options=list(ci.BOOK)),
                   "area_ha": _num("Area (ha)", step=.01), "yield_t_ha": _num("Yield (t/ha)", step=.1)})
    est = coop.estimate(book, linked)
    n = coop.replaced(book, linked)
    if n:
        st.info(f"{n} lines above are not counted: those members keep their own farm in the app and share it, so their own record is used.")
    if est:
        st.subheader("🧺 Harvest to expect")
        st.dataframe(pd.DataFrame(coop.by_crop(book, est)), hide_index=True, use_container_width=True)
        with st.expander("By member"):
            st.dataframe(_est_frame(est), hide_index=True, use_container_width=True)
        st.caption("An estimate: planted area × yield. Weather, pests and care change the real harvest, so do not promise a buyer all of it.")


def _est_frame(est: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(est).drop(columns=["member_id"]).round({"Area (ha)": 2, "Expected (kg)": 0})


def _inputs(book) -> None:
    cur = book["coop"].get("currency")
    st.subheader("📥 Received by the cooperative")
    _table(book, "received", {"date": "Date", "item": "Item", "qty": "Quantity", "unit": "Unit", "cost": f"Cost paid ({cur})",
                              "supplier": "Supplier"}, dates=("date",),
           config={"qty": _num("Quantity"), "cost": _num(f"Cost paid ({cur})")})
    items = list(dict.fromkeys(r["item"] for k in ("received", "given") for r in book[k] if r.get("item")))
    st.subheader("📤 Given to members")
    if items and book["members"]:
        _table(book, "given", {"date": "Date", "member_id": "Member", "item": "Item", "qty": "Quantity",
                               "value": f"To repay ({cur})", "repaid": f"Repaid ({cur})"}, dates=("date",),
               config={"item": st.column_config.SelectboxColumn("Item", options=items), "qty": _num("Quantity"),
                       "value": _num(f"To repay ({cur})"), "repaid": _num(f"Repaid ({cur})")})
        st.caption("*To repay* is what the member must pay for this line; leave it empty when the input is free.")
    else:
        st.info("First write what was received, and add members.")
    rows = coop.inputs(book)
    if rows:
        st.subheader("📦 In the store")
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
        for r in rows:
            if r["Left"] < 0:
                st.warning(f"{r['Item']}: more was given out than received. Check the two tables.")


def _produce(book) -> None:
    if not book["members"]:
        st.info("First add members (👥 Members).")
        return
    cur, today = book["coop"].get("currency"), dt.date.today()
    seasons = list(dict.fromkeys([fm.season_name(today + dt.timedelta(days=x)) for x in (-240, -120, 0, 120)]
                                 + [r["season"] for k in ("plantings", "deliveries") for r in book[k] if r.get("season")]))
    st.subheader("🧺 Produce delivered by members")
    _table(book, "deliveries", {"date": "Date", "member_id": "Member", "season": "Season", "crop": "Crop", "qty_kg": "Weight (kg)",
                                "price_kg": f"Price per kg ({cur})", "paid": f"Paid to member ({cur})"}, dates=("date",),
           config={"season": st.column_config.SelectboxColumn("Season", options=seasons, default=fm.season_name(today)),
                   "crop": st.column_config.SelectboxColumn("Crop", options=list(ci.BOOK)), "qty_kg": _num("Weight (kg)"),
                   "price_kg": _num(f"Price per kg ({cur})"), "paid": _num(f"Paid to member ({cur})")})
    st.subheader("📒 Member accounts")
    acc = coop.accounts(book)
    if acc:
        st.dataframe(pd.DataFrame(acc), hide_index=True, use_container_width=True)
    st.caption("Balance = (produce value − paid to member) − (inputs taken − repaid). Plus: the cooperative owes the member. "
               "Minus: the member owes the cooperative.")


def _excel(book, est) -> bytes:
    names = coop.member_names(book)
    raw = lambda k: pd.DataFrame([{"Member": names.get(r.get("member_id"), ""), **{f: v for f, v in r.items() if f not in ("id", "member_id")}}    # noqa: E731
                                  for r in book[k]])
    sheets = {"Harvest by crop": pd.DataFrame(coop.by_crop(book, est)), "Harvest by member": _est_frame(est) if est else pd.DataFrame(),
              "Members": pd.DataFrame(book["members"]).drop(columns=["id"], errors="ignore"), "Input store": pd.DataFrame(coop.inputs(book)),
              "Inputs received": pd.DataFrame(book["received"]).drop(columns=["id"], errors="ignore"), "Inputs given": raw("given"),
              "Deliveries": raw("deliveries"), "Member accounts": pd.DataFrame(coop.accounts(book))}
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for nm, df in sheets.items():
            (df if not df.empty else pd.DataFrame({"": ["no records yet"]})).to_excel(xw, sheet_name=nm, index=False)
        for ws in xw.book.worksheets:                 # typed text such as "=1+1" stays text, never a formula
            for row in ws.iter_rows():
                for c in row:
                    if c.data_type == "f":
                        c.data_type = "s"
    return buf.getvalue()


def _report(book, linked) -> None:
    st.subheader("📈 Cooperative report")
    est = coop.estimate(book, linked)
    full = st.checkbox("Put each member's name and account in the PDF", value=False,
                       help="Leave it off for a report that goes to a buyer, a bank or the public.")
    a, b = st.columns(2)
    try:
        a.download_button("📄 Cooperative report (PDF)", data=coop_pdf.build(book, est, linked, dt.date.today(), full),
                          file_name=f"{_fname(book)}_report.pdf", mime="application/pdf", type="primary", use_container_width=True)
    except Exception as e:
        print("coop pdf:", repr(e))
        a.info("The PDF is not available right now.")
    b.download_button("⬇️ All records (Excel)", data=_excel(book, est), file_name=f"{_fname(book)}_records.xlsx", mime=XLSX,
                      use_container_width=True, help="With names and phone numbers: keep it private.")
    st.caption("The PDF has members, land, harvest by crop, inputs and money totals. The Excel file always has every name and phone number.")
