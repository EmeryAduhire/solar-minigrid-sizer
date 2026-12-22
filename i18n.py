"""Screen texts in English and French. All translations are in translations.csv (open it in Excel to correct them).

install() makes Streamlit's own functions look up every label, help text and message just before it is shown.
The code keeps its English texts, and the values behind lists stay English, so saved farms work in every language.
A text without a translation is shown in English. "{}" in the file stands for a number or name put in by the app.
"""
from __future__ import annotations

import csv
import functools
import inspect
import pathlib
import re
from functools import lru_cache

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

FILE = pathlib.Path(__file__).with_name("translations.csv")
LANGS = {"en": "English", "fr": "Français"}          # the column "rw" is a Kinyarwanda draft, not shown: a speaker must check it first
KEY = "ui_lang"
BODY = ("title", "header", "subheader", "caption", "markdown", "info", "warning", "error", "success")
INPUTS = ("button", "download_button", "form_submit_button", "link_button", "checkbox", "toggle", "number_input", "date_input",
          "text_input", "text_area", "slider", "file_uploader", "expander", "popover")
CHOICES = ("radio", "selectbox", "multiselect")
CHARTS = ("line_chart", "area_chart", "bar_chart")
TABLES = ("dataframe", "data_editor")


@lru_cache(maxsize=1)
def _table() -> dict[str, dict[str, str]]:
    out: dict = {k: {} for k in LANGS if k != "en"}
    with FILE.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            for lang in out:
                if (r.get(lang) or "").strip():
                    out[lang][r["en"].strip()] = r[lang].strip()
    return out


@lru_cache(maxsize=4)
def _patterns(lang: str) -> list[tuple[re.Pattern, str]]:
    """Texts with "{}", the ones with most fixed letters first, so the most exact one wins."""
    keys = sorted((k for k in _table()[lang] if "{}" in k), key=lambda k: -len(k.replace("{}", "")))
    return [(re.compile("(.*?)".join(map(re.escape, k.split("{}"))), re.S), _table()[lang][k]) for k in keys]


@lru_cache(maxsize=8192)
def translate(text: str, lang: str) -> str:
    t = text.strip()
    if lang not in _table() or not re.search(r"[A-Za-z]{2}", t):
        return text
    exact = _table()[lang]
    if t in exact:
        return text.replace(t, exact[t])
    for rx, new in _patterns(lang):
        m = rx.fullmatch(t)
        if m:
            parts = iter(exact.get(g.strip(), g) for g in m.groups())
            return re.sub(r"\{\}", lambda _: next(parts), new)
    return text


def lang() -> str:
    try:
        got = st.session_state.get(KEY, "en")
    except Exception:
        return "en"
    return got if got in LANGS else "en"


def tr(x):
    return translate(x, lang()) if isinstance(x, str) and lang() != "en" else x


def _args(fn, change):
    """Wrap fn so that change(arguments) can edit its arguments when the language is not English."""
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def inner(*a, **k):
        if lang() == "en":
            return fn(*a, **k)
        b = sig.bind(*a, **k)
        change(b.arguments, sig)
        return fn(*b.args, **b.kwargs)
    inner._i18n = True
    return inner


def _texts(names):
    def change(d, sig):
        for n in names:
            if isinstance(d.get(n), str):
                d[n] = tr(d[n])
    return change


def _choice(d, sig):
    _texts(("label", "help", "placeholder"))(d, sig)
    old, now = d.get("format_func", str), lang()              # the language is fixed when the list is drawn
    d["format_func"] = lambda x: translate(str(old(x)), now)            # only what is shown; the value stays the same


def _tabs(d, sig):
    d["tabs"] = [tr(t) for t in d["tabs"]]


def _headers(d, sig):
    """Translate the column titles shown, not the data."""
    data, given = d.get("data"), d.get("column_config")
    if given is not None and not isinstance(given, dict):
        return
    new = {c: tr(c) for c in getattr(data, "columns", []) if isinstance(c, str) and tr(c) != c}
    d["column_config"] = {**new, **{k: tr(v) if isinstance(v, str) else v for k, v in (given or {}).items()}} or None


def _write(fn):
    @functools.wraps(fn)
    def inner(*a, **k):
        # only the text pieces; numbers and tables pass as they are
        return fn(*[a[0] if i == 0 and isinstance(a[0], DeltaGenerator) else tr(x) for i, x in enumerate(a)], **k)
    inner._i18n = True
    return inner


def install() -> None:
    """Safe to call on every run; does its work once."""
    if getattr(DeltaGenerator.button, "_i18n", False):
        return
    jobs = {**{n: _texts(("body", "help")) for n in BODY},
            **{n: _texts(("label", "help", "placeholder")) for n in INPUTS},
            **{n: _choice for n in CHOICES}, **{n: _headers for n in TABLES}, "tabs": _tabs,
            **{n: _texts(("x_label", "y_label")) for n in CHARTS}, "metric": _texts(("label", "value", "delta", "help"))}
    for name, change in jobs.items():
        setattr(DeltaGenerator, name, _args(getattr(DeltaGenerator, name), change))
        setattr(st, name, _args(getattr(st, name), change))
    DeltaGenerator.write, st.write = _write(DeltaGenerator.write), _write(st.write)
    st.spinner = _args(st.spinner, _texts(("text",)))
    for name in ("Column", "TextColumn", "NumberColumn", "SelectboxColumn", "DateColumn", "CheckboxColumn", "ProgressColumn"):
        setattr(st.column_config, name, _args(getattr(st.column_config, name), _texts(("label", "help"))))


def _keep() -> None:
    """A widget with new texts is a new widget for Streamlit: hand its value over (buttons and tables cannot be set)."""
    for k, v in list(st.session_state.items()):
        if v is not None and not isinstance(v, bool) and isinstance(v, (str, int, float)) and not str(k).startswith("FormSubmitter"):
            st.session_state[k] = v


def start() -> None:
    """Before the first text of the page. ?lang=fr in the address opens the app in French."""
    install()
    if KEY not in st.session_state:
        asked = st.query_params.get("lang", "en")
        st.session_state[KEY] = asked if asked in LANGS else "en"
    st.session_state[KEY] = st.session_state[KEY]            # keep it when a page is stopped early


def switch() -> None:
    """The language box."""
    st.radio("🌐 Language · Langue", list(LANGS), key=KEY, format_func=LANGS.get, horizontal=True, on_change=_keep)
    if lang() == "fr":
        st.caption("Traduction en cours : les textes non traduits s'affichent en anglais.")
