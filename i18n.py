"""Screen texts in English and French. All translations are in translations.csv (open it in Excel to correct them).

install() makes Streamlit's own functions look up every label, help text and message just before it is shown.
The code keeps its English texts, and the values behind lists stay English, so saved farms work in every language.
A text without a translation is shown in English. "{}" in the file stands for a number or name put in by the app.
"""
from __future__ import annotations

import contextlib
import contextvars
import csv
import functools
import inspect
import pathlib
import re
import textwrap
from functools import lru_cache

import pandas as pd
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
TABLES = ("dataframe",)


@lru_cache(maxsize=1)
def _table() -> dict[str, dict[str, str]]:
    out: dict = {k: {} for k in LANGS if k != "en"}
    with FILE.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            for lang in out:
                if (r.get(lang) or "").strip():
                    # Excel and Windows write "\r\n" inside a text of several lines; the app's own texts have "\n"
                    out[lang][r["en"].replace("\r\n", "\n").strip()] = r[lang].replace("\r\n", "\n").strip()
    return out


@lru_cache(maxsize=4)
def _patterns(lang: str) -> list[tuple]:
    """Texts with "{}", the ones with most fixed letters first, so the most exact one wins."""
    keys = sorted((k for k in _table()[lang] if "{}" in k), key=lambda k: -len(k.replace("{}", "")))
    return [([s for s in k.split("{}") if s], re.compile("(.*?)".join(map(re.escape, k.split("{}"))), re.S), _table()[lang][k],
             len(re.findall(r"[A-Za-z]", k)) < 12) for k in keys]


@lru_cache(maxsize=4)
def _small(lang: str) -> dict[str, str]:
    """The same words written with a small first letter, for use inside a sentence."""
    return {k.lower(): v[:1].lower() + v[1:] for k, v in _table()[lang].items() if len(k) > 3 and k[1:] == k[1:].lower()}


@lru_cache(maxsize=16384)
def _find(t: str, lang: str) -> str | None:
    """The translation of one whole text, or None."""
    exact = _table()[lang]
    if t in exact:
        return exact[t]
    if t in _small(lang):
        return _small(lang)[t]
    for fixed, rx, new, short in _patterns(lang):
        if all(s in t for s in fixed):
            m = rx.fullmatch(t)
            # a short pattern such as "year {}" must not catch a long sentence
            if m and not (short and any(len(g) > 40 or re.search(r"\n| – | · ", g) for g in m.groups())):
                parts = iter([_deep(g, lang) for g in m.groups()])
                return re.sub(r"\{\}", lambda _: next(parts), new)
    return None


def _deep(t: str, lang: str) -> str:
    """The whole text; if it is not in the file, its lines, its sentences and then the parts of a short line."""
    core = t.strip()
    if not re.search(r"[A-Za-z]{2}", core):
        return t
    hit = _find(core, lang)
    if hit is not None:
        return t.replace(core, hit, 1)
    if "\n" in t:
        return "\n".join(_deep(x, lang) for x in t.split("\n"))
    for end in (r"(\s*)", r"([\s:*.,;…]*)"):           # without the bullet or icon in front, then also without the dot behind
        bare = re.fullmatch(r"([^\w(]*)(.*?)" + end, t, re.S)
        if bare and bare[2] and bare[2] != core:
            hit = _find(bare[2], lang)
            if hit is not None:
                return bare[1] + hit + bare[3]
    parts = re.split(r"(?<=[.!?])(\s+)(?=[A-Z*])", t)
    if len(parts) > 1:
        return "".join(_deep(x, lang) for x in parts)
    if len(t) <= 250 and not t.lstrip().startswith("<"):
        for sep in (" · ", " – ", "**", ": ", "; ", " / ", ", "):
            if sep in t:
                return sep.join(_deep(x, lang) for x in t.split(sep))
        share = re.fullmatch(r"([^()]+?)( \([\d.,]+ ?%\))", t)          # Uganda (54 %)
        if share:
            return (_find(share[1], lang) or share[1]) + share[2]
        return re.sub(r"\(([^()]+)\)", lambda m: f"({_deep(m[1], lang)})", t)
    return t


_MONTHS = dict(zip("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(),
                   "janv. févr. mars avr. mai juin juil. août sept. oct. nov. déc.".split()))
_MONTHS |= dict(zip("January February March April June July August September October November December".split(),
                    "janvier février mars avril juin juillet août septembre octobre novembre décembre".split()))
_DAYS = dict(zip("Mon Tue Wed Thu Fri Sat Sun".split(), "lun. mar. mer. jeu. ven. sam. dim.".split()))
_MONTH = re.compile(rf"\b({'|'.join(_MONTHS)}) (\d{{4}})\b")
_DATE = re.compile(rf"\b(?:({'|'.join(_DAYS)}) )?(\d{{1,2}}) ({'|'.join(_MONTHS)})\b")


@lru_cache(maxsize=8192)
def translate(text: str, lang: str) -> str:
    if lang not in _table():
        return text
    out = _deep(text, lang)
    # 27 Dec -> 27 déc.   4,183 -> 4 183 (a comma is the decimal sign in French)
    out = _DATE.sub(lambda m: (_DAYS[m[1]] + " " if m[1] else "") + f"{m[2]} {_MONTHS[m[3]]}", out)
    out = _MONTH.sub(lambda m: f"{_MONTHS[m[1]]} {m[2]}", out)
    out = re.sub(r"\b(janv|févr|avr|juil|sept|oct|nov|déc)\.\.", r"\1.", out)
    return re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "\u00a0", out)


_FIXED: contextvars.ContextVar[str | None] = contextvars.ContextVar("i18n_fixed", default=None)


@contextlib.contextmanager
def fixed(code: str):
    """The language for work outside the page, such as a file that is made after a click."""
    old = _FIXED.set(code)
    try:
        yield
    finally:
        _FIXED.reset(old)


def lang() -> str:
    if _FIXED.get():
        return _FIXED.get()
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


def title(c):
    """A column title. "[col] Left" in the file is the title "Left", when the same word means something else in a text."""
    return _table()[lang()].get(f"[col] {c}") or tr(c) if lang() != "en" and isinstance(c, str) else c


def _cells(df: pd.DataFrame, skip=()) -> pd.DataFrame:
    """A copy with the texts in its cells translated."""
    out = df.copy()
    for i, c in enumerate(out.columns):
        if c not in skip and not pd.api.types.is_numeric_dtype(out.dtypes.iloc[i]) and out.iloc[:, i].map(lambda v: isinstance(v, str)).any():
            out.isetitem(i, out.iloc[:, i].astype(object).map(lambda v: tr(v) if isinstance(v, str) else v))
    return out


def _headers(d, sig):
    """Column titles, and the texts in the cells of a table that is only read."""
    data, given = d.get("data"), d.get("column_config")
    if isinstance(data, pd.DataFrame):
        d["data"] = _cells(data)
    if given is not None and not isinstance(given, dict):
        return
    new = {c: title(c) for c in getattr(data, "columns", []) if isinstance(c, str) and title(c) != c}
    def named(k, v):                                        # settings without a title of their own: the title of the column
        return title(v) if isinstance(v, str) else {**v, "label": new[k]} if k in new and isinstance(v, dict) and v.get("label") is None else v
    d["column_config"] = {**new, **{k: named(k, v) for k, v in (given or {}).items()}} or None


TABLES_KEY = "i18n_tables"


def _start_from(key: str, data: pd.DataFrame) -> dict:
    """What a table to fill in starts from. In another language it is a new table for Streamlit, which would forget what
    the person typed: so after a change of language it starts from the last result. New data from the code comes first."""
    mem = st.session_state.setdefault(TABLES_KEY, {})
    was = mem.pop(key, None)
    if was is None or not was["given"].equals(data):
        was = {"given": data.copy(), "base": data, "out": data, "lang": lang()}
    elif was["lang"] != lang():
        was["base"], was["lang"] = was["out"].reset_index(drop=True), lang()
    mem[key] = was
    while len(mem) > 40:
        del mem[next(iter(mem))]
    return was


def _editor(fn):
    """A table to fill in: French on the screen, but every text the person did not change is given back as it was saved."""
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def inner(*a, **k):
        d = sig.bind(*a, **k)
        old, key = d.arguments.get("data"), d.arguments.get("key")
        if not isinstance(old, pd.DataFrame):
            if lang() != "en":
                _headers(d.arguments, sig)
            return fn(*d.args, **d.kwargs)
        mem = _start_from(str(key), old) if key else {"base": old}
        old = d.arguments["data"] = mem["base"]
        mem["out"] = fn(*d.args, **d.kwargs) if lang() == "en" else _french_table(fn, d, sig, old)
        return mem["out"]
    inner._i18n = True
    return inner


def _french_table(fn, d, sig, old: pd.DataFrame) -> pd.DataFrame:
    config = d.arguments.get("column_config")
    lists = [c for c, v in (config or {}).items() if isinstance(v, dict) and (v.get("type_config") or {}).get("type") == "selectbox"] \
        if isinstance(config, dict) else []
    _headers(d.arguments, sig)
    shown = d.arguments["data"] = _cells(old, skip=lists)
    got = fn(*d.args, **d.kwargs).copy()
    for c in old.columns:
        if c in lists or c not in got.columns:
            continue
        back = {s: o for s, o in zip(shown[c], old[c]) if isinstance(s, str) and s != o}
        if back:
            same = {i: o for i, s, o in zip(old.index, shown[c], old[c]) if isinstance(s, str) and i in got.index and got.at[i, c] == s}
            got[c] = pd.Series([same.get(i, back.get(v, v) if isinstance(v, str) else v) for i, v in zip(got.index, got[c])],
                               index=got.index, dtype=object)
    return got


def _chart(d, sig):
    """Axis titles and the names in the legend."""
    _texts(("x_label", "y_label"))(d, sig)
    if isinstance(d.get("data"), pd.DataFrame):
        d["data"] = d["data"].rename(columns=title)
        for n in ("x", "y", "color"):
            v = d.get(n)
            if isinstance(v, str) and not v.startswith("#"):
                d[n] = title(v)
            elif isinstance(v, (list, tuple)) and n != "color":
                d[n] = [title(x) for x in v]


def _pick(d, sig):
    """A list inside a table: the choices are shown in French, the value stays the same."""
    _texts(("label", "help"))(d, sig)
    old, now = d.get("format_func") or str, lang()
    d["format_func"] = lambda x: translate(str(old(x)), now)


def _excel(fn):
    @functools.wraps(fn)
    def inner(self, *a, **k):
        if lang() == "en":
            return fn(self, *a, **k)
        if "sheet_name" in k:
            k["sheet_name"] = re.sub(r"[\[\]:*?/\\\\]", "-", tr(k["sheet_name"]))[:31]
        return fn(_cells(self).rename(columns=title), *a, **k)
    inner._i18n = True
    return inner


def figures() -> None:
    """The texts drawn in the PDF reports (matplotlib). Called by the report files; does its work once."""
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure
    if getattr(Figure.text, "_i18n", False):
        return

    def flow(s):
        """A paragraph that was already cut into lines is translated whole and cut again."""
        if not isinstance(s, str) or lang() == "en":
            return s
        if "\n" in s:
            whole = " ".join(s.split("\n"))
            if tr(whole) != whole:
                return "\n".join(textwrap.wrap(tr(whole), max(map(len, s.split("\n")))))
        return tr(s)

    def patch(cls, name, at):
        fn = getattr(cls, name)

        @functools.wraps(fn)
        def inner(self, *a, **k):
            a = list(a)
            if len(a) > at:
                a[at] = [flow(x) for x in a[at]] if isinstance(a[at], (list, tuple)) else flow(a[at])
            return fn(self, *a, **k)
        inner._i18n = True
        setattr(cls, name, inner)
    for cls, name, at in ((Figure, "text", 2), (Axes, "text", 2), (Axes, "set_xlabel", 0), (Axes, "set_ylabel", 0),
                          (Axes, "set_title", 0), (Axes, "set_xticks", 1), (Axes, "set_xticklabels", 0)):
        patch(cls, name, at)
    legend = Axes.legend

    @functools.wraps(legend)
    def named(self, *a, **k):
        out = legend(self, *a, **k)
        for x in out.get_texts():
            x.set_text(flow(x.get_text()))
        return out
    Axes.legend = named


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
            **{n: _chart for n in CHARTS}, "metric": _texts(("label", "value", "delta", "help"))}
    for name, change in jobs.items():
        setattr(DeltaGenerator, name, _args(getattr(DeltaGenerator, name), change))
        setattr(st, name, _args(getattr(st, name), change))
    DeltaGenerator.data_editor, st.data_editor = _editor(DeltaGenerator.data_editor), _editor(st.data_editor)
    pd.DataFrame.to_excel = _excel(pd.DataFrame.to_excel)
    DeltaGenerator.write, st.write = _write(DeltaGenerator.write), _write(st.write)
    st.spinner = _args(st.spinner, _texts(("text",)))
    for name in ("Column", "TextColumn", "NumberColumn", "DateColumn", "CheckboxColumn", "ProgressColumn"):
        setattr(st.column_config, name, _args(getattr(st.column_config, name), _texts(("label", "help"))))
    st.column_config.SelectboxColumn = _args(st.column_config.SelectboxColumn, _pick)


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
        st.caption("Le calculateur d'eau lit et explique les problèmes en anglais ; un texte non traduit s'affiche en anglais.")
