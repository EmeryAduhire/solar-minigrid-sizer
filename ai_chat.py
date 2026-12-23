"""Part "Ask" of the AI centre: a chat like on the phone. No limit on questions for a person, several chats, photos, and options for the answer."""
from __future__ import annotations

import uuid

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

import areas
import copilot as cp
import farm_ai
import farm_assistant as fa
import farm_tab
import i18n
import insight
import manage_tab
import plan_tab
import plant_doctor
import risk_maps

DEFAULTS = {"ai_len": "⚡ Short", "ai_topic": "🌍 Anything", "ai_data": True}
IDEAS = ["My maize leaves are yellow. What can I do?", "Which crop can earn the most on 1000 m²?", "How do I write a letter to ask for a loan?",
         "How do I keep chickens healthy?"]
MAX_CHATS = 30
STYLE = """<style>
[class*="st-key-ai_me_"] [data-testid=stChatMessage] {flex-direction:row-reverse; width:fit-content; max-width:85%; margin-left:auto;
  background:rgba(46,125,50,.28); border-radius:16px 16px 4px 16px; padding:.7rem 1rem}
[class*="st-key-ai_it_"] [data-testid=stChatMessage] {max-width:92%; background:rgba(128,128,128,.12); border-radius:16px 16px 16px 4px; padding:.7rem 1rem}
</style>"""


def _bubble(role: str, n: int):
    """One message: the person on the right, the AI on the left."""
    mine = role == "user"
    return st.container(key=f"ai_{'me' if mine else 'it'}_{n}").chat_message(role, avatar="🧑" if mine else "🌾")


def _md(box, text: str) -> None:
    """Show the text as it is: the words of a person or of the AI must not go through the app's own translation."""
    fn = DeltaGenerator.markdown
    getattr(fn, "__wrapped__", fn)(box, text)


def _chat() -> dict:
    s = st.session_state
    chats = s.setdefault("ai_chats", [])
    now = next((c for c in chats if c["id"] == s.get("ai_open")), None)
    if now is None:
        now = {"id": uuid.uuid4().hex, "title": "", "messages": []}
        chats.insert(0, now)
        del chats[MAX_CHATS:]
        s.ai_open = now["id"]
    return now


def _new() -> None:
    s = st.session_state
    s.ai_chats = [c for c in s.get("ai_chats", []) if c["messages"]]
    s.ai_open = None


def _delete() -> None:
    s = st.session_state
    s.ai_chats = [c for c in s.get("ai_chats", []) if c["id"] != s.get("ai_open")]
    s.ai_open = s.ai_chats[0]["id"] if s.ai_chats else None


def _pick(cid: str) -> None:
    st.session_state.ai_open = cid


def _say(text: str) -> None:
    st.session_state.ai_next = text


def _args(farm: dict, hide: bool = False) -> tuple:
    """What copilot.py needs; hide = without the names of plots and people. farm = {'book', 'full': function that gives everything}."""
    f = farm["full"]()
    book = cp.masked(f["book"]) if hide else f["book"]
    return book, manage_tab._boqs(book, f["clim"], f["lat"]) if hide else f["boqs"], f["days"], f["today"], f["code"], f["country"]


def _exact(kind: str, farm: dict) -> None:
    """A question that the farm book answers without AI."""
    chat, ask = _chat(), i18n.tr(next(q for q, k in cp.QUICK.items() if k == kind))
    chat["messages"] += [{"role": "user", "text": ask}, {"role": "assistant", "text": cp.answer(kind, *_args(farm), i18n.tr), "exact": True}]
    chat["title"] = chat["title"] or ask[:42]


def _quick(farm: dict) -> None:
    for c, (q, kind) in zip([*st.columns(2), *st.columns(2)], cp.QUICK.items()):
        c.button(q, key=f"ai_q_{kind}", on_click=_exact, args=(kind, farm), use_container_width=True, icon=":material/calculate:")


def _proof(m: dict) -> None:
    """Under an answer: where its numbers come from."""
    if m.get("exact"):
        st.caption("📐 Calculated from your farm book by fixed rules, without AI.")
    elif m.get("new"):
        st.caption(f"⚠️ {i18n.tr('Not in your farm data')}: {', '.join(m['new'][:8])}. {i18n.tr('This is general knowledge or a calculation of the AI: check it before you use it.')}")
    elif m.get("new") == []:
        st.caption("✅ The numbers of this answer are in your farm data or in your question.")


def facts(lat: float, lon: float, country: str, farm: dict | None = None) -> str:
    """Numbers of the open project and farm for the AI. No names and no exact position."""
    out = [f"Country: {country}"]
    if farm:
        out.append(cp.facts(*_args(farm, hide=True)))
    ctx = farm_tab.quick_ctx(lat, lon)
    if ctx:
        out.append(farm_ai.farm_data(ctx))
    at = areas.locate(lat, lon)
    if at:
        try:
            out += [risk_maps.text(at["code"]), insight.text(at["code"])]
        except KeyError:
            pass
    return "\n".join(x for x in (*out, plan_tab.facts()) if x)


def _options(chat: dict) -> None:
    s = st.session_state
    others = [c for c in s.ai_chats if c["messages"]]
    a, b, c = st.columns(3)
    a.button("➕ New chat", key="ai_new", on_click=_new, use_container_width=True, disabled=not chat["messages"])
    with b.popover(f"💬 My chats ({len(others)})", use_container_width=True):
        if not others:
            st.caption("Your chats show here.")
        for x in others:
            st.button(("● " if x["id"] == chat["id"] else "") + (x["title"] or "…"), key=f"ai_c_{x['id']}", on_click=_pick, args=(x["id"],), use_container_width=True)
        if chat["messages"]:
            st.divider()
            st.button("🗑️ Delete this chat", key="ai_del", on_click=_delete, use_container_width=True)
    with c.popover("⚙️ AI options", use_container_width=True):
        st.radio("Answer", list(farm_ai.LENGTH), key="ai_len")
        st.radio("Helper for", list(farm_ai.TOPIC), key="ai_topic")
        st.toggle("Use the numbers of my project", key="ai_data", help="Place, climate, field and business plan. No names and no exact position.")
        if chat["messages"]:
            text = "\n\n".join(("ME: " if m["role"] == "user" else "AI: ") + m["text"] for m in chat["messages"])
            st.download_button("⬇️ Download this chat", "\ufeff" + text, "chat.txt", "text/plain", use_container_width=True)


def render(lat: float, lon: float, country: str, farm: dict | None = None) -> None:
    s = st.session_state
    book = farm["book"] if farm else None
    st.html(STYLE)
    cfg = farm_ai.config()
    use_ai = False
    if cfg:
        if not s.get("fm_ai_ok"):
            st.info("The AI is Google Gemini. Your questions, photos and project numbers go to Google, and people there may read them, so do not write names, "
                    "phone numbers or other private things.")
        use_ai = st.checkbox("Use the AI. I am 18 or older and I am not in the EU, EEA, UK or Switzerland.", key="fm_ai_ok")
    if not use_ai:
        st.caption("Built-in helper: it answers from this page's numbers and a small farm guide, and says so when it does not know.")
    chat = _chat()
    _options(chat)
    photos = s.setdefault("ai_img", {})
    for i, m in enumerate(chat["messages"]):
        with _bubble(m["role"], i):
            if photos.get(m.get("photo")):
                st.image(photos[m["photo"]], width=220)
            _md(st.container(), m["text"])
            _proof(m)
    if farm:
        with st.container() if not chat["messages"] else st.expander("📐 Exact answers from your farm book"):
            if not chat["messages"]:
                st.write("**From your farm book**, calculated at once:")
            _quick(farm)
    if not chat["messages"]:
        st.write("Ask anything, as many questions as you like. For example:")
        for c, text in zip([*st.columns(2), *st.columns(2)], IDEAS):
            c.button(text, key=f"ai_idea_{IDEAS.index(text)}", on_click=lambda t=text: _say(i18n.tr(t)), use_container_width=True)
    waiting = bool(chat["messages"]) and chat["messages"][-1]["role"] == "user"
    again = waiting and st.button("🔄 Try again", key="ai_again")
    typed = st.chat_input(i18n.tr("Write your question"), key="ai_box", max_chars=4000, accept_file=use_ai, file_type=["jpg", "jpeg", "png", "webp"] if use_ai else None)
    text, files = (typed or "", []) if typed is None or isinstance(typed, str) else (typed.text or "", list(typed.files or []))
    text = (s.pop("ai_next", None) or text).strip()
    if text or files:
        m = {"role": "user", "text": text or i18n.tr("What do you see in this photo?")}
        if files:
            try:
                m["photo"] = uuid.uuid4().hex
                photos[m["photo"]] = plant_doctor.prepare_photo(files[0].getvalue())      # smaller, and without place or date of the photo
                for old in list(photos)[:-6]:
                    del photos[old]
            except ValueError as e:
                st.error(str(e))
                return
        chat["messages"].append(m)
        chat["title"] = chat["title"] or m["text"][:42]
        with _bubble("user", len(chat["messages"]) - 1):
            if "photo" in m:
                st.image(photos[m["photo"]], width=220)
            _md(st.container(), m["text"])
    elif not again:
        return
    with _bubble("assistant", len(chat["messages"])):
        box, got, more = st.empty(), "", {}
        if use_ai:
            try:
                with st.spinner("Thinking..."):
                    known, mine = facts(lat, lon, country, farm) if s.ai_data else "", book if s.ai_data else None
                    sent = [{**m, "text": cp.hide(m["text"], mine)} for m in chat["messages"]]
                    for piece in farm_ai.chat_stream(sent, photos, known, cfg, s.ai_len, s.ai_topic):
                        got += piece
                        _md(box, cp.names(got, mine) + " ▌")
                if mine:
                    new = cp.new_numbers(got, known, *(m["text"] for m in sent if m["role"] == "user"))
                    more = {} if new is None else {"new": new}
                got = cp.names(got, mine)
            except RuntimeError as e:
                box.warning(f"{e} Wait a minute and press “Try again”.")
                return
        else:
            ctx, kind = farm_tab.quick_ctx(lat, lon), cp.about(chat["messages"][-1]["text"]) if farm else None
            if kind:
                got, more = cp.answer(kind, *_args(farm), i18n.tr), {"exact": True}
            else:
                got = fa.answer(chat["messages"][-1]["text"], ctx) if ctx else i18n.tr("Choose a district on the page 🌾 Water for a farm first, then I can answer from its numbers.")
            got = i18n.tr(got)
        _md(box, got)
    chat["messages"].append({"role": "assistant", "text": got, **more})
    st.rerun()                                              # so that the buttons above know the new chat
