"""Page 🔐 Account and safety: password, two-step sign-in; for the owner and admins: help a person, events, backup, launch list.

The rules are in security.py and backup.py. Also here: the boxes for the second step and for a forgotten password in the side menu.
"""
from __future__ import annotations

import datetime as dt
import time

import pandas as pd
import streamlit as st

import auth
import backup
import customers as cu
import design as ds
import i18n
import security as sec

WAIT = 300                                                  # seconds between the password and the two-step code
LEVEL = {"good": ("Good", ds.GREEN, "check_circle"), "look": ("Look at it", ds.AMBER, "visibility"), "bad": ("Check first", ds.RED, "error")}
LAUNCH_ID, LAUNCH = "launch-checklist", "launch"
# What only the owner can confirm. key: what, why
ITEMS = {
    "key": ("The master key of the database was replaced", "Who has this key can read and delete everything. Replace it before the launch, and again whenever somebody else may have seen it."),
    "restore": ("A backup was put back once, as a test", "A backup that was never tried is only a hope: python backup.py restore FILE NEW_FOLDER"),
    "host": ("The hosting is paid and allows business use", "The free place can stop, sleep, and has no promise of service."),
    "weather": ("Open-Meteo: a business plan is bought", "The free forecast is only for non-commercial use."),
    "esri": ("Esri: the use of the satellite picture is confirmed in writing", "The terms for a paid product must be clear."),
    "ai": ("Google Gemini: paid billing is on", "Before texts of customers go to the AI."),
    "privacy": ("Privacy text and contract were read by a lawyer", "Rwanda has a law on personal data (No 058/2021). Ask also about registration at the data protection office."),
    "expert": ("An agronomist read the advice, and an engineer checked one design by hand", "Wrong advice costs a harvest."),
    "mail": ("An email service is connected, or it was decided to work without one", "Today codes are given by phone, and nobody checks an email address by itself."),
    "help": ("Customers know whom to call when something does not work", "Name, phone and hours, also in the contract.")}


def _do(work, done: str) -> bool:
    s = st.session_state
    try:
        s.sf_got = work()
        s.sf_msg = ("success", done)
        return True
    except (sec.Refused, backup.Bad) as e:
        s.sf_msg = ("error", str(e))
    except Exception as e:
        print("safety:", repr(e))
        s.sf_msg = ("error", "This could not be saved right now. Try again in a minute.")
    s.sf_got = None
    return False


# ---------------- in the side menu ----------------
def second_step(store, enter) -> None:
    """After the right password: the code from the phone. enter(email) opens the visit."""
    s = st.session_state
    email, since = s.two_wait
    if time.time() - since > WAIT:
        del s["two_wait"]
        st.info("It took too long. Please sign in again.")
        return
    with st.form("two_step", border=False, clear_on_submit=True):
        st.markdown(f"**{i18n.tr('Two-step sign-in')}** · {email}")
        code = st.text_input("Code from the authenticator app, or a spare code", key="two_code", max_chars=12)
        go = st.form_submit_button("Continue", type="primary", use_container_width=True)
    if go:
        try:
            if sec.check(store, email, code):
                del s["two_wait"]
                enter(email)
                st.rerun()
            st.error("This code is not right. Wait for a new one and try again.")
        except sec.Refused as e:
            st.error(str(e))
        except Exception as e:
            print("two-step:", repr(e))
            st.error("Accounts are not available right now.")
    if st.button("Cancel", key="two_cancel", use_container_width=True):
        del s["two_wait"]
        st.rerun()


def forgot(store) -> None:
    with st.expander("🔑 Forgot your password?"):
        st.caption("Ask the owner of the app by phone for a code. It works 24 hours, once.")
        with st.form("sf_reset", border=False, clear_on_submit=True):
            email = st.text_input("Email", key="sf_r_mail")
            code = st.text_input("Code", key="sf_r_code", max_chars=20)
            new = st.text_input("New password", type="password", key="sf_r_new")
            if st.form_submit_button("Set the new password", use_container_width=True):
                if _do(lambda: sec.use_reset(store, email, code, new), ""):
                    st.success("The new password is set. You can sign in now.")
                else:
                    st.error(st.session_state.sf_msg[1])
                st.session_state.pop("sf_msg", None)


# ---------------- the page ----------------
def render(store, me: str | None, role: str | None, reseal) -> None:
    """reseal(): this visit stays open after the person changed the own password; all other visits end."""
    s = st.session_state
    st.title("🔐 Account and safety")
    st.caption("Protect your account. The projects of your team are only as safe as the weakest password.")
    if got := s.pop("sf_msg", None):
        getattr(st, got[0])(got[1])
    if not me:
        st.info("Sign in on the left to change your password or to switch on two-step sign-in.")
        return
    host, owner = role in ("owner", "admin"), role == "owner"
    tabs = st.tabs(["🔑 My account", *(["🙋 Help a person", "📜 Events"] if host else []), *(["💾 Backup", "🚀 Before the launch"] if owner else [])])
    with tabs[0]:
        _mine(store, me, host, reseal)
    if host:
        with tabs[1]:
            _help(store, me, role)
        with tabs[2]:
            _events(store, me)
    if owner:
        with tabs[3]:
            _backup(store, me)
        with tabs[4]:
            _launch(store, me)


def _mine(store, me: str, host: bool, reseal) -> None:
    s = st.session_state
    on = sec.two_step(store, me)
    left = sec.spare_left(store, me) if on else 0
    ds.show(ds.row("Two-step sign-in is on", f"{i18n.tr('Spare codes left')}: {left}", *LEVEL["good" if left > 2 else "look"]) if on else
            ds.row("Two-step sign-in is off", "You manage other people, so switch it on today: with your password alone somebody could change everything." if host else "With it, a stolen password alone is not enough to open your account.", *LEVEL["bad" if host else "look"]))
    if spare := s.pop("sf_spare", None):
        st.warning("Write these spare codes on paper now. They are shown only once. Each one works once, when your phone is lost.")
        st.code("\n".join(spare), language=None)
    if not on:
        with st.expander("📱 Switch on two-step sign-in", expanded=bool(s.get("sf_secret"))):
            st.markdown("1. " + i18n.tr("Install an authenticator app on your phone, for example Google Authenticator, Microsoft Authenticator or Aegis.") + "\n2. " + i18n.tr("Add an account and choose “Enter a setup key”. Type the key below, or on the phone touch the link."))
            if not s.get("sf_secret"):
                if st.button("Show my key", key="sf_show", type="primary"):
                    s.sf_secret = sec.new_secret()
                    st.rerun()
            else:
                st.code(" ".join(s.sf_secret[i:i + 4] for i in range(0, len(s.sf_secret), 4)), language=None)
                st.markdown(f"[{i18n.tr('Open in the authenticator app (on this phone)')}]({sec.link(me, s.sf_secret)})")
                with st.form("sf_on", border=False):
                    code = st.text_input("3. The 6 numbers that the app shows now", key="sf_code", max_chars=7)
                    if st.form_submit_button("Switch on", type="primary"):
                        if _do(lambda: sec.turn_on(store, me, s.sf_secret, code), "Two-step sign-in is on. From now on you need your phone to sign in."):
                            s.sf_spare = s.pop("sf_got")
                            del s["sf_secret"]
                        st.rerun()
    else:
        with st.expander("Switch off two-step sign-in"), st.form("sf_off", border=False, clear_on_submit=True):
            pw = st.text_input("Your password", type="password", key="sf_off_pw")
            if st.form_submit_button("Switch off"):
                _do(lambda: (sec.right_password(store, me, pw), sec.turn_off(store, me, me)), "Two-step sign-in is off.")
                st.rerun()
    with st.expander("🔑 Change my password"), st.form("sf_pw", border=False, clear_on_submit=True):
        old = st.text_input("Old password", type="password", key="sf_old")
        new = st.text_input("New password", type="password", key="sf_new", help="At least 10 letters or numbers. A short sentence is easy to remember and hard to guess.")
        again = st.text_input("New password again", type="password", key="sf_again")
        if st.form_submit_button("Change my password", type="primary"):
            if new != again:
                s.sf_msg = ("error", "The two new passwords are not the same.")
            elif _do(lambda: sec.change_password(store, me, old, new), "Your password is changed. Everybody who was signed in with the old one is signed out within a minute."):
                reseal()
            st.rerun()


def _help(store, me: str, role: str) -> None:
    s = st.session_state
    st.write("A person lost the password or the phone. First make sure who is asking: call the number you know, do not trust an email or a message alone.")
    people = [e for e, u in store.list_users().items() if e != me and auth.can_manage(role, u.get("role"))]
    if not people:
        st.info("There is no other account that you may manage.")
        return
    who = st.selectbox("Account", people, key="sf_who")
    a, b = st.columns(2)
    if a.button("Make a code for a new password", key="sf_make", use_container_width=True):
        if _do(lambda: sec.make_reset(store, me, who), "The code is made. It works 24 hours, once."):
            s.sf_reset = (who, s.pop("sf_got"))
        st.rerun()
    if sec.two_step(store, who):
        sure = b.checkbox("I spoke to the person: the phone is lost", key=f"sf_sure_{who}")
        if b.button("Switch off two-step sign-in", key="sf_help_off", disabled=not sure, use_container_width=True):
            _do(lambda: sec.turn_off(store, me, who), "Two-step sign-in is off for this person.")
            st.rerun()
    if got := s.pop("sf_reset", None):
        st.warning(f"Tell this code to {got[0]} by phone. It is shown only once. The person uses it under “Forgot your password?”.")
        st.code(got[1], language=None)


def table(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([{"Time (UTC)": r["at"][:16].replace("T", " "), "Person": r["who"] or "–", "What": sec.ACTIONS.get(r["action"], r["action"]), "About": r["about"] or "–"} for r in rows])


def _events(store, me: str) -> None:
    rows = sec.events(store, me)
    ds.show(*(ds.row(what, f"{i18n.tr('Next')}: {i18n.tr(nxt)}", *LEVEL[state]) for state, what, nxt in sec.reading(rows)))
    if not rows:
        st.info("There are no events yet.")
        return
    if st.toggle("Only what needs attention", key="sf_warn"):
        rows = [r for r in rows if r["action"] in sec.WARN]
    st.dataframe(table(rows[:200]), hide_index=True, use_container_width=True)
    st.caption("The newest 200 events. Passwords and codes are never written here. Tell the people in your privacy text that this list exists.")


def _backup(store, me: str) -> None:
    s = st.session_state
    st.write("One file with all accounts, projects, farms, organisations and documents. Make one every week and before every change of the database.")
    st.warning("The file contains private data of everybody. Keep it on an encrypted disk, never send it by email or chat, and delete old ones.")
    if s.get("sf_zip"):
        about = backup.load(s.sf_zip)[0]
        st.success(f"The backup is ready and was checked: {about['count']['users']} accounts, {about['count']['projects']} records, {about['count']['profiles']} profiles.")
        st.download_button("⬇️ Save the backup", s.sf_zip, f"backup_{dt.date.today():%Y-%m-%d}.zip", "application/zip", key="sf_zip_get", type="primary", on_click=lambda: s.pop("sf_zip", None))
    else:
        with st.form("sf_backup", clear_on_submit=True):
            pw = st.text_input("Your password", type="password", key="sf_b_pw")
            if st.form_submit_button("Make a backup", type="primary"):
                def work() -> bytes:
                    sec.right_password(store, me, pw)
                    raw = backup.make(store)
                    backup.load(raw)
                    return raw
                if _do(work, "Backup made. Save the file now."):
                    s.sf_zip = s.pop("sf_got")
                    sec.event(store, me, "backup")
                st.rerun()
    st.caption("To try a backup on your own computer: python backup.py restore FILE NEW_FOLDER. It puts everything into an empty folder, reads it again and compares.")


def launch_state(store) -> dict[str, list]:
    rec = store.get_project(LAUNCH_ID)
    return dict(rec["data"]["done"]) if rec and rec.get("owner") == "app:launch" and (rec.get("data") or {}).get("kind") == LAUNCH else {}


def _launch(store, me: str) -> None:
    done, rows = launch_state(store), sec.events(store, me)
    week = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(7)).isoformat()
    seen = [("The data is in the online database", store.kind.startswith("Supabase"), "Now it is in local files: right for a test on your computer, not for customers."),
            ("The owner uses two-step sign-in", sec.two_step(store, me), "Switch it on under “My account”."),
            ("A backup was made in the last 7 days", any(r["action"] == "backup" and r["at"] >= week for r in rows), "Make one under “Backup”.")]
    ready = sum(ok for _, ok, _ in seen) + sum(k in done for k in ITEMS)
    total = len(seen) + len(ITEMS)
    st.markdown(f"**{ready} / {total}** · " + i18n.tr("Everything is confirmed." if ready == total else "Do not take money or real data of customers before all lines are green."))
    ds.show(ds.bar(ready / total, ds.GREEN if ready == total else ds.AMBER))
    st.markdown(f"**{i18n.tr('Checked by the app')}**")
    ds.show(*(ds.row(what, "" if ok else why, *LEVEL["good" if ok else "bad"]) for what, ok, why in seen))
    st.markdown(f"**{i18n.tr('Only you can confirm this')}**")
    with st.form("sf_launch", border=False):
        ticks = {}
        for k, (what, why) in ITEMS.items():
            ticks[k] = st.checkbox(what, value=k in done, key=f"sf_l_{k}")
            st.caption(i18n.tr(why) + (f" ✅ {done[k][0]} · {done[k][1]}" if k in done else ""))
        if st.form_submit_button("Save", type="primary"):
            new = {k: done.get(k) or [dt.date.today().isoformat(), me] for k, on in ticks.items() if on}
            _do(lambda: store.save_project({"id": LAUNCH_ID, "name": "Launch", "owner": "app:launch", "shared_with": [], "data": {"kind": LAUNCH, "done": new}}), "Saved.")
            st.rerun()


def org_events(store, me: str, oid: str) -> None:
    """For a manager of an organisation: what happened in it."""
    if cu.role(store, me, oid) != "manager":
        return
    rows = sec.org_events(store, oid)
    with st.expander("📜 What happened in this organisation"):
        if rows:
            st.dataframe(table(rows), hide_index=True, use_container_width=True)
        else:
            st.info("There are no events yet.")
