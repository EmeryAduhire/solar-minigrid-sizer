"""📍 Site & people: the phone's position, directions to the site, and check-ins by the people on site.

Privacy rules: a position is read only when the person presses the button, never in the background. A check-in is a
record of the person who made it (kind "site_checkin"), readable by that person and the farm's owner only. Check-ins
older than KEEP_DAYS are removed at the next check-in, and everybody can delete their own.
"""
from __future__ import annotations

import datetime as dt
import math
import uuid

import pandas as pd
import streamlit as st

import areas as rg
import places
import auth

KIND = "site_checkin"
KEEP_DAYS, SHIFT_H, NEAR_M = 30, 12, 300          # after 12 hours without check-out nobody counts as "on site"

_JS = """
export default function (component) {
  const { parentElement, setTriggerValue, data } = component;
  const b = parentElement.querySelector("button"), msg = parentElement.querySelector("span");
  b.textContent = data.label;
  b.onclick = () => {
    if (!navigator.geolocation) { msg.textContent = data.no; return; }
    msg.textContent = "…";
    navigator.geolocation.getCurrentPosition(
      (p) => { msg.textContent = "✓ ±" + Math.round(p.coords.accuracy) + " m";
               setTriggerValue("position", { lat: p.coords.latitude, lon: p.coords.longitude, acc: p.coords.accuracy }); },
      () => { msg.textContent = data.no; },
      { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 });
  };
}
"""
_CSS = """button{font:inherit;color:var(--st-text-color);background:var(--st-secondary-background-color);cursor:pointer;
border:1px solid var(--st-border-color,#8886);border-radius:.5rem;padding:.45rem .9rem;margin-right:.6rem}span{font-size:.85rem}"""
_box = None


def _clean(p) -> dict | None:
    """Position sent by the browser -> {lat, lon, acc}, or None when it is not a real position."""
    try:
        lat, lon, acc = (float(p[k]) for k in ("lat", "lon", "acc"))
    except (TypeError, KeyError, ValueError):
        return None
    ok = all(map(math.isfinite, (lat, lon, acc))) and -90 <= lat <= 90 and -180 <= lon <= 180 and acc >= 0
    return {"lat": round(lat, 6), "lon": round(lon, 6), "acc": round(acc)} if ok else None


def my_position(label: str, key: str) -> dict | None:
    """Button that asks the phone or computer for its position. Gives it once, right after it was read."""
    global _box
    import i18n
    try:
        if _box is None:
            _box = st.components.v2.component("site_position", html="<button type='button'></button><span></span>", css=_CSS, js=_JS)
        got = _box(key=key, on_position_change=lambda: None, data={
            "label": i18n.tr(label), "no": i18n.tr("No position. Allow location for this site in your browser and try again.")})
        return _clean(getattr(got, "position", None))
    except Exception as e:
        print("position button:", repr(e))
        return None


def distance_m(a_lat, a_lon, b_lat, b_lon) -> float:
    p, q = math.radians(a_lat), math.radians(b_lat)
    h = math.sin((q - p) / 2) ** 2 + math.cos(p) * math.cos(q) * math.sin(math.radians(b_lon - a_lon) / 2) ** 2
    return 6371000 * 2 * math.asin(min(1, math.sqrt(h)))


def to_site_m(book: dict, lat: float, lon: float) -> float:
    """Distance to the farm: 0 inside a drawn plot, else to the nearest plot corner or the farm's position."""
    rings = [p["ring"] for p in book.get("plots") or [] if p.get("ring")]
    if any(rg._inside(lon, lat, r if r[0] == r[-1] else [*r, r[0]]) for r in rings):
        return 0.0
    f = book["farm"]
    spots = [(y, x) for r in rings for x, y in r] + ([(float(f["lat"]), float(f["lon"]))] if f.get("lat") is not None and f.get("lon") is not None else [])
    return min((distance_m(lat, lon, *s) for s in spots), default=math.inf)


# ---------------- check-ins ----------------
def record_id(farm_id: str, email: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{KIND}|{farm_id}|{email}"))


def _read(store, farm_id: str, email: str) -> dict | None:
    r = store.get_project(record_id(farm_id, email))
    d = (r or {}).get("data") or {}
    return r if r and r.get("owner") == email and d.get("kind") == KIND and d.get("farm_id") == farm_id else None


def check(store, user: str, farm: dict, book: dict, pos: dict, what: str, now: dt.datetime) -> dict:
    """Write "in" or "out" for this person. farm = {id, name, owner, shared_with} as stored, not as shown on the page."""
    if what not in ("in", "out") or user not in (farm["owner"], *(farm.get("shared_with") or [])):
        raise PermissionError
    old = _read(store, farm["id"], user)
    since = (now - dt.timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds")
    d = to_site_m(book, pos["lat"], pos["lon"])
    row = {"at": now.isoformat(timespec="seconds"), "what": what, **pos, "dist_m": round(d) if math.isfinite(d) else None}
    log = [r for r in ((old or {}).get("data") or {}).get("log", []) if r["at"] >= since] + [row]
    return store.save_project({"id": record_id(farm["id"], user), "name": f"Check-in · {farm['name']}"[:80], "owner": user,
                               "shared_with": [farm["owner"]] if farm["owner"] != user else [],
                               "data": {"kind": KIND, "farm_id": farm["id"], "log": log[-100:]}})


def people(store, user: str, farm: dict, now: dt.datetime) -> list[dict]:
    """Newest check-in of everybody on the farm for its owner; for others only their own."""
    who = [farm["owner"], *(farm.get("shared_with") or [])] if user == farm["owner"] else [user]
    names = {}
    try:
        names = store.get_profiles(who)
    except Exception as e:                                       # names are optional
        print("check-in names:", repr(e))
    since, out = (now - dt.timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds"), []
    for e in dict.fromkeys(who):
        log = [r for r in ((_read(store, farm["id"], e) or {}).get("data") or {}).get("log", []) if r["at"] >= since]
        if log:
            r = log[-1]
            fresh = now - dt.datetime.fromisoformat(r["at"]) < dt.timedelta(hours=SHIFT_H)
            near = r["dist_m"] is not None and r["dist_m"] <= NEAR_M + r["acc"]
            out.append({**r, "email": e, "name": (names.get(e) or {}).get("full_name") or e, "on_site": r["what"] == "in" and fresh and near})
    return sorted(out, key=lambda r: r["at"], reverse=True)


# ---------------- page ----------------
def render(book: dict, store, user: str | None, project: dict, can_edit: bool, lat: float, lon: float) -> None:
    s, f = st.session_state, book["farm"]
    st.subheader("📍 Where the site is")
    at = rg.locate(lat, lon)
    st.markdown(f"**{f.get('name')}** · {lat:.5f}, {lon:.5f}" + (f" · {at['sector']}, {at['district']}" if at else ""))
    st.link_button("🧭 Directions to the site (Google Maps)", f"https://www.google.com/maps/dir/?api=1&destination={lat:.6f},{lon:.6f}")
    if can_edit:
        pos = my_position("📍 I am at the site: use my location for this farm", "sp_site")
        if pos:
            s.sp_new = pos
        new = s.get("sp_new")
        if new:
            there = rg.locate(new["lat"], new["lon"])
            st.info(f"Your position: {new['lat']:.5f}, {new['lon']:.5f} (about ±{new['acc']} m)"
                    + (f", {there['sector']}, {there['district']}" if there else ""))
            a, b = st.columns(2)
            if a.button("Make this the farm's position", type="primary"):
                f.update(lat=new["lat"], lon=new["lon"], **({"district": there["district"]} if there else {}))
                s.pop("sp_new")
                st.rerun()
            if b.button("Cancel", key="sp_cancel"):
                s.pop("sp_new")
                st.rerun()

    st.subheader("👷 People on site")
    st.caption("Your position is read only when you press a button here, never in the background. Only you and the farm's owner can "
               f"see your check-ins. They are kept for {KEEP_DAYS} days, and you can delete yours at any time. Phone positions can be "
               "wrong by many metres, so this is not proof of work.")
    if not (store and user):
        st.info("Sign in (👤 Account) to check in.")
        return
    if not project.get("id"):
        st.info("Save this farm to your account first. Then share it by email with the people who work there, so they can check in.")
        return
    now = dt.datetime.now(dt.timezone.utc)
    try:
        farm = store.get_project(project["id"])                  # the rights as they are now
        if not farm or user not in (farm["owner"], *(farm.get("shared_with") or [])):
            st.error("This farm is no longer shared with you.")
            return
        pos = my_position("📍 Read my position to check in or out", "sp_check")
        if pos:
            s.sp_pos = {**pos, "farm": farm["id"], "t": now.timestamp()}
        have = s.get("sp_pos") or {}
        if have.get("farm") == farm["id"] and now.timestamp() - have["t"] < 600:
            p = {k: have[k] for k in ("lat", "lon", "acc")}
            d = to_site_m(book, p["lat"], p["lon"])
            st.write(f"You are about {d:,.0f} m from the site (±{p['acc']} m)." if math.isfinite(d) else "The site has no position yet.")
            a, b = st.columns(2)
            for col, lab, what in ((a, "✅ Check in", "in"), (b, "👋 Check out", "out")):
                if col.button(lab, use_container_width=True, key=f"sp_{what}"):
                    check(store, user, farm, book, p, what, now)
                    s.pop("sp_pos")
                    st.rerun()
        rows = people(store, user, farm, now)
        if user == farm["owner"]:
            st.metric("On site now", sum(r["on_site"] for r in rows))
        if rows:
            tz = dt.timezone(dt.timedelta(hours=rg.hours(places.country(None, farm.get("lat"), farm.get("lon")))))
            st.dataframe(pd.DataFrame([{
                "Name": r["name"], "Now": "🟢 on site" if r["on_site"] else "⚪ not on site",
                "Last check": "in" if r["what"] == "in" else "out",
                "Time": dt.datetime.fromisoformat(r["at"]).astimezone(tz).strftime("%d %b %H:%M"),
                "From the site (m)": r["dist_m"], "Accuracy (± m)": r["acc"]} for r in rows]), hide_index=True, use_container_width=True)
        else:
            st.caption("No check-ins yet.")
        if any(r["email"] == user for r in rows) and st.button("🗑️ Delete my check-ins on this farm"):
            store.delete_project(record_id(farm["id"], auth.normalise(user)))
            st.rerun()
    except Exception as e:
        print("check-in:", repr(e))
        st.error("Check-ins are not available right now.")
