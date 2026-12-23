"""The look of the app: navy and green cards, logo, rings and small charts. Colours of the widgets: .streamlit/config.toml.

Everything given to these functions is shown as text: typed names are made safe here, in one place."""
from __future__ import annotations

import base64
import html
import math
import pathlib
from functools import lru_cache

import streamlit as st

import i18n

NAME = ("Solar", "Mini-Grid Sizer")                         # the title of the app, in white and green
TAGLINE = "Agricultural Intelligence. Powered by Geospatial Science."
GREEN, BLUE, AMBER, RED, VIOLET, GREY = "#3ecf5b", "#2f9be8", "#f0a92e", "#ef4444", "#9b6bea", "#7f97a8"
LEVEL = ["#35c759", "#b4dc3c", "#f79a2b", "#ef4444", "#a81c2a"]           # low, medium, high, very high, extreme


@lru_cache(maxsize=20)
def pic(name: str) -> str:
    """A decorative picture of the app (pic_<name>.webp) as an address for HTML and CSS."""
    return "data:image/webp;base64," + base64.b64encode(pathlib.Path(__file__).with_name(f"pic_{name}.webp").read_bytes()).decode()


CSS = """
.ac-news {display:grid; grid-template-columns:1.25fr 1fr 1.25fr 1.25fr; gap:14px; padding:10px 0; border-bottom:1px solid rgba(255,255,255,.09); color:#fff; font-size:.86rem}
.ac-news>div {padding-left:10px} .ac-news small {display:block; color:#7fd3a0; font-weight:700; font-size:.72rem; text-transform:uppercase; letter-spacing:.04em}
.ac-news p {margin:2px 0 0; color:#c9d6de; line-height:1.4} .ac-news b {font-size:.95rem}
@media (max-width:760px) {.ac-news {grid-template-columns:1fr; gap:8px}}
[data-testid=stApp] {background:linear-gradient(180deg,#04111f 0%,#041420 60%,#04191a 100%)}
[data-testid=stHeader] {background:transparent}
[data-testid=stMetric] {background:rgba(56,163,232,.06); border:1px solid #1d3d50; border-radius:12px; padding:.6rem .8rem}
[data-testid=stSidebar] {border-right:1px solid #12303f; background:linear-gradient(180deg,#051627 0%,#06182a 65%,#062019 100%)}
[data-testid=stSidebar][aria-expanded=true] {width:248px !important; min-width:248px !important}
[data-testid=stSidebarHeader] {height:1.6rem; padding-bottom:0; margin-bottom:0}
[data-testid=stSidebarContent] {padding:0 !important} [data-testid=stSidebarUserContent] {padding:0 .9rem 1.5rem !important}
[data-testid=stSidebar] [data-testid=stVerticalBlock] {gap:.3rem}
[data-testid=stSidebar] .stButton button {justify-content:flex-start; text-align:left; border-radius:10px; min-height:2.3rem; padding:.3rem .8rem}
[data-testid=stSidebar] .stButton button p {font-size:.93rem; white-space:nowrap} [data-testid=stSidebar] [data-testid=stExpander] .stButton button p {white-space:normal; line-height:1.2} [data-testid=stSidebar] summary p {font-size:.9rem}
[data-testid=stSidebar] .stButton button>div {justify-content:flex-start; gap:.75rem}
[data-testid=stSidebar] .stButton button[kind=primary] {background:linear-gradient(90deg,#1c7a35,#0f4a2a); border:1px solid #2c9a49}
[data-testid=stSidebar] .stButton button[kind=tertiary] {color:#e2ecec}
[data-testid=stSidebar] .stButton button[kind=tertiary]:hover {background:rgba(62,207,91,.12)}
.ac-i {font-family:"Material Symbols Rounded"; font-weight:400; font-style:normal; line-height:1; letter-spacing:normal; text-transform:none; white-space:nowrap; direction:ltr; display:inline-block}
.ac-brand {display:flex; align-items:center; gap:10px; color:#fff; font-weight:750; font-size:1.22rem; line-height:1.12}
.ac-brand img {width:66px; mix-blend-mode:lighten} .ac-brand em {font-style:normal; color:#7ee04f; display:block}
.ac-tagline {color:#dbe7e6; font-style:italic; font-size:.72rem; margin:.25rem 0 .5rem}
.ac-promo {border:1px solid #1f6a3b; background:linear-gradient(150deg,#0f5a2e,#073021); border-radius:12px; padding:12px 14px; color:#f0f8f2; font-weight:600; font-size:.9rem; display:flex; gap:10px; align-items:center; margin-top:.6rem}
.ac-kpis {display:grid; grid-template-columns:repeat(auto-fit,minmax(178px,1fr)); gap:14px}
.ac-kpi {display:flex; align-items:center; gap:13px; border-radius:12px; padding:11px 14px; min-height:76px; color:#fff; border:1px solid color-mix(in srgb,var(--c) 75%,transparent);
  background:linear-gradient(120deg,color-mix(in srgb,var(--c) 38%,#06182a),color-mix(in srgb,var(--c) 62%,#06182a) 60%,color-mix(in srgb,var(--c) 30%,#06182a))}
.ac-kpi .ac-i {font-size:2.5rem; color:color-mix(in srgb,var(--c) 35%,#fff)} .ac-kpi div {min-width:0; line-height:1.25}
.ac-kpi b {display:block; font-size:1.4rem; font-weight:700} .ac-kpi span {font-size:.84rem; font-weight:600; display:block} .ac-kpi small {color:#dfeaec; font-size:.72rem; display:block}
.ac-kpi.plain {background:#071b2d; border-color:#1b3a50} .ac-kpi.plain .ac-i {color:#ffc531}
.ac-h {display:flex; align-items:center; gap:9px; font-weight:650; font-size:1.06rem; color:#fff} .ac-h .ac-i {font-size:1.6rem; color:var(--c)}
.ac-h small {margin-left:auto; text-align:right; font-weight:500; font-size:.76rem; color:#cfe0e3} .ac-dot {color:#35c759}
.ac-row {display:flex; align-items:center; gap:11px; padding:7px 0; border-bottom:1px solid #14344a; color:#eef5f5; font-size:.88rem; line-height:1.3}
.ac-row:last-child {border-bottom:0} .ac-row>.tx {flex:1; min-width:0} .ac-row small {display:block; color:#b3c8d0; font-size:.78rem}
.ac-row>.ac-i {font-size:1.25rem; width:32px; height:32px; border-radius:50%; background:var(--c); color:#fff; display:flex; align-items:center; justify-content:center; flex:none}
.ac-tag {border-radius:8px; padding:2px 10px; font-size:.76rem; font-weight:650; color:#fff; background:color-mix(in srgb,var(--c) 78%,#000); white-space:nowrap}
.ac-when {color:#a9bfc8; font-size:.76rem; white-space:nowrap}
.ac-bar {height:9px; border-radius:9px; background:#14344a; overflow:hidden; margin:6px 0} .ac-bar i {display:block; height:100%; background:var(--c); border-radius:9px}
.ac-big {font-size:2.1rem; font-weight:750; color:#fff; line-height:1.1} .ac-note {color:#b3c8d0; font-size:.78rem; line-height:1.35}
.ac-up {color:#5fe07a; font-weight:650} .ac-down {color:#ff9d5c; font-weight:650}
.ac-flex {display:flex; align-items:center; gap:14px} .ac-flex>div {flex:1; min-width:0}
.ac-legend div {display:flex; align-items:center; gap:8px; font-size:.8rem; color:#e6f0f0; padding:2.5px 0} .ac-legend i {width:12px; height:12px; border-radius:50%; flex:none}
.ac-bubble {background:#1b3657; border:1px solid #2a4c73; border-radius:12px; padding:11px 13px; color:#f1f6f8; font-size:.86rem; line-height:1.45}
.ac-pics {display:grid; grid-template-columns:repeat(3,1fr); gap:9px} .ac-pics figure {margin:0; min-width:0} .ac-pics img {width:100%; aspect-ratio:1.25; object-fit:cover; border-radius:8px; display:block}
.ac-pics figcaption {font-size:.74rem; color:#cfe0e3; padding-top:3px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap}
[class*="st-key-db_card"] {background:linear-gradient(160deg,#08213a 0%,#051a2c 60%,#062227 100%); border-color:#1a4358 !important; border-radius:12px !important; padding:.75rem .9rem !important; gap:.55rem !important}
[class*="st-key-db_card"] .stButton button, .st-key-db_strip .stButton button {border-radius:999px; min-height:2.1rem; padding:.15rem 1rem}
[class*="st-key-db_card"] .stButton button[kind=secondary] {background:#0a3a34; border-color:#1f6258}
[class*="st-key-db_card"] .stButton button[kind=primary] {background:#57d657; border-color:#57d657; color:#04210d; font-weight:650}
[class*="st-key-db_card"] [data-baseweb=select]>div {min-height:2.1rem}
[class*="st-key-db_card"] iframe {border-radius:10px}
.st-key-db_card_advice, .st-key-db_card_map {border-color:#1f7a45 !important}
.st-key-db_strip {background:#071b2d; border-color:#1b3a50 !important; border-radius:12px !important; padding:.6rem .9rem !important}
.st-key-db_lands, .st-key-db_who {gap:.45rem !important} .st-key-db_lands .stButton button, .st-key-db_who .stButton button {border-radius:999px; min-height:2rem; padding:.1rem .85rem}
.st-key-db_top [data-testid=stPopover] button {background:rgba(5,22,38,.88); border-color:#25475c; min-height:2.6rem}
.st-key-db_top [data-baseweb=select]>div {background:rgba(5,22,38,.88); border-radius:999px}
.ac-phone {display:none}
@media (max-width:767px) {.ac-phone {display:block}
 .st-key-db_top [data-testid=stHorizontalBlock] {gap:.5rem} .st-key-db_top [data-testid=stColumn] {min-width:0 !important; flex:1 1 28% !important}
 .st-key-db_top [data-testid=stPopover] button {padding:.2rem .35rem} .st-key-db_top [data-testid=stPopover] button p {font-size:.85rem; white-space:nowrap; overflow:hidden; text-overflow:ellipsis}
 .st-key-db_top [data-testid=stColumn]:first-child {flex:1 1 100% !important} .st-key-db_top [data-testid=stColumn]:nth-child(2) {flex:1 1 52% !important} .st-key-db_top [data-testid=stColumn]:nth-child(3) {flex:1 1 38% !important}
 .st-key-db_top [data-testid=stColumn]:nth-child(4) {flex:1 1 20% !important} .st-key-db_top [data-testid=stColumn]:nth-child(5) {flex:1 1 68% !important} .ac-kpis {grid-template-columns:1fr 1fr; gap:9px} .ac-kpi {padding:9px; gap:8px} .ac-kpi .ac-i {font-size:1.8rem} .ac-kpi b {font-size:1.12rem}}
"""


@lru_cache(maxsize=1)
def style() -> str:
    top = f"""[data-testid=stMainBlockContainer]:has(.st-key-db_top) {{max-width:1560px; padding:3rem 1.3rem 3rem; background:linear-gradient(90deg,#04111f 0%,rgba(4,17,31,.55) 45%,rgba(4,17,31,.15) 70%,rgba(4,17,31,.25) 100%) 0 0/100% 142px no-repeat,
 linear-gradient(180deg,transparent 60%,#04111f 100%) 0 0/100% 143px no-repeat, url({pic('head')}) 0 0/auto 142px repeat-x}}
.st-key-db_card_trees {{background:linear-gradient(90deg,#062236 0%,#062236 48%,rgba(6,34,46,.80) 70%,rgba(6,34,46,.45) 100%), url({pic('trees')}) right center/52% 100% no-repeat #062236 !important}}"""
    return f"<style>{CSS}{top}</style>"


def t(x) -> str:
    """Translated and safe text."""
    return html.escape(str(i18n.tr(str(x))))


def icon(name: str, more: str = "") -> str:
    return f"<span class='ac-i' aria-hidden='true' translate='no'{more}>{name}</span>"


def _picture(svg: str, size: str, words: str = "") -> str:
    """Streamlit removes drawings from HTML; as a picture they stay."""
    return f"<img alt='{html.escape(words)}' style='{size}' src='data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()}'>"


def show(*parts: str) -> None:
    st.html("".join(parts))


def brand(phone: bool = False) -> None:
    show(f"<div class='{'ac-phone' if phone else ''}'><div class='ac-brand'><img alt='' src='{pic('logo')}'><span>{NAME[0]} <em>{NAME[1]}</em></span></div>"
         f"<div class='ac-tagline'>{t(TAGLINE)}</div></div>")


def kpis(items: list[tuple]) -> None:
    """[(icon, label, value, note, colour or None)]"""
    show("<div class='ac-kpis'>", *(f"<div class='ac-kpi{'' if c else ' plain'}' style='--c:{c or BLUE}'>{icon(i)}<div><b>{t(value)}</b><span>{t(label)}</span><small>{t(note)}</small></div></div>"
                                    for i, label, value, note, c in items), "</div>")


def head(symbol: str, text: str, right: str = "", colour: str = GREEN) -> None:
    show(f"<div class='ac-h' style='--c:{colour}'>{icon(symbol)}<span>{t(text)}</span>{f'<small>{right}</small>' if right else ''}</div>")


def row(text: str, small: str = "", tag: str = "", colour: str = GREEN, symbol: str = "", when: str = "") -> str:
    return (f"<div class='ac-row' style='--c:{colour}'>{icon(symbol) if symbol else ''}<span class='tx'>{t(text)}{f'<small>{t(small)}</small>' if small else ''}</span>"
            f"{f'<span class=ac-tag>{t(tag)}</span>' if tag else ''}{f'<span class=ac-when>{t(when)}</span>' if when else ''}</div>")


def bar(share: float, colour: str = GREEN) -> str:
    return f"<div class='ac-bar' style='--c:{colour}'><i style='width:{100 * min(max(share, 0), 1):.0f}%'></i></div>"


def note(text: str) -> str:
    return f"<div class='ac-note'>{t(text)}</div>"


def donut(parts: list[tuple[float, str]], middle: str, size: int = 116) -> str:
    """Ring of shares [(share, colour)]; the rest stays dark."""
    c, at, arcs = 2 * math.pi * 40, 0.0, ""
    for share, colour in parts:
        on = c * min(max(share, 0), 1)
        arcs += (f"<circle cx='50' cy='50' r='40' fill='none' stroke='{colour}' stroke-width='12' stroke-dasharray='{max(on - .8, 0):.1f} {c:.1f}' "
                 f"stroke-dashoffset='{-at:.1f}' transform='rotate(-90 50 50)'/>")
        at += on
    return _picture(f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><circle cx='50' cy='50' r='40' fill='none' stroke='#17384f' stroke-width='12'/>{arcs}"
                    f"<text x='50' y='57' text-anchor='middle' font-size='20' font-weight='700' fill='#ffffff' font-family='sans-serif'>{html.escape(middle)}</text></svg>",
                    f"width:{size}px;height:{size}px;flex:none", middle)


def dial(parts: list[tuple[str, int | None, str]]) -> str:
    """The risk radar: one wedge for each part, longer and warmer when it is more urgent; a thin grey edge = no data. The list beside it says the same in words."""
    n, mid, out = len(parts), 150, "".join(f"<circle cx='150' cy='150' r='{r}' fill='none' stroke='#1d4258'/>" for r in (28, 52, 76, 100))
    at = lambda a, r: f"{mid + r * math.sin(a):.1f} {mid - r * math.cos(a):.1f}"  # noqa: E731
    for i, (name, level, colour) in enumerate(parts):
        a, b, r = 2 * math.pi * (i - .5) / n + .03, 2 * math.pi * (i + .5) / n - .03, 28 + 24 * (level or 0)
        look = f"fill='none' stroke='{colour}' stroke-dasharray='3 3'" if level is None else f"fill='{colour}' fill-opacity='.9'"
        out += f"<path d='M{at(a, 5)} L{at(a, r)} A{r} {r} 0 0 1 {at(b, r)} L{at(b, 5)} Z' {look}/>"
        m, words = 2 * math.pi * i / n, name.split(" ", 1) if len(name) > 11 else [name]
        x, y = mid + 112 * math.sin(m), mid - 112 * math.cos(m)
        side = "middle" if abs(math.sin(m)) < .2 else "start" if math.sin(m) > 0 else "end"
        for k, word in enumerate(words):
            out += (f"<text x='{x:.0f}' y='{y + 4 + 13 * (k - (len(words) - 1) / 2):.0f}' text-anchor='{side}' font-size='12' font-weight='600' fill='#e6f0f0' "
                    f"font-family='sans-serif'>{html.escape(word)}</text>")
    return _picture(f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='-62 14 424 272'>{out}</svg>", "width:100%;max-width:460px;height:auto",
                    ", ".join(f"{a} {'–' if b is None else b}" for a, b, _ in parts))


def spark(values: list[float], colour: str = GREEN, height: int = 90, limits: tuple | None = None) -> str:
    """A small line without axis; the numbers stand next to it. limits = lowest and highest value of the picture."""
    if len(values) < 2:
        return ""
    lo, hi = limits or (min(values), max(values))
    pts = [(6 + 288 * i / (len(values) - 1), height - 8 - (height - 18) * ((v - lo) / (hi - lo) if hi > lo else .5)) for i, v in enumerate(values)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    return _picture(f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 300 {height}'><polygon points='6,{height} {line} 294,{height}' fill='{colour}' opacity='.2'/>"
                    f"<polyline points='{line}' fill='none' stroke='{colour}' stroke-width='3' stroke-linejoin='round'/><circle cx='{pts[-1][0]:.1f}' cy='{pts[-1][1]:.1f}' r='5' fill='{colour}'/></svg>",
                    "width:100%;height:auto;display:block")


def rain_bars(days: list[dict]) -> str:
    """Rain of each day of the forecast, mm; the wettest day carries its number."""
    top, n = max([10, *(d["rain"] for d in days)]), len(days)
    wet, w, out = max(range(n), key=lambda i: days[i]["rain"]), 300 / n, ""
    for i, d in enumerate(days):
        h = 58 * d["rain"] / top
        out += f"<rect x='{i * w + 2:.1f}' y='{76 - h:.1f}' width='{w - 4:.1f}' height='{max(h, 1):.1f}' rx='2' fill='{BLUE}'/>"
        if i % 3 == 0:
            out += f"<text x='{(i + .5) * w:.1f}' y='91' text-anchor='middle' font-size='11' fill='#b3c8d0' font-family='sans-serif'>{int(d['date'][8:])}</text>"
        if i == wet and d["rain"] >= 1:
            out += f"<text x='{(i + .5) * w:.1f}' y='{71 - h:.1f}' text-anchor='middle' font-size='12' font-weight='700' fill='#fff' font-family='sans-serif'>{d['rain']:.0f}</text>"
    return _picture(f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 300 95'><line x1='0' x2='300' y1='76.5' y2='76.5' stroke='#2a4c63'/>{out}</svg>", "width:100%;height:auto;display:block",
                    ", ".join(f"{d['date'][5:]}: {d['rain']:.0f} mm" for d in days))


def shape_map(shapes: list[tuple[dict, str]], width: int = 170, height: int = 130) -> str:
    """Small country map: [(GeoJSON geometry, colour)]."""
    rings = [([p[0] for p in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"])], c) for g, c in shapes]
    xs, ys = [x for rs, _ in rings for r in rs for x, *_ in r], [y for rs, _ in rings for r in rs for _, y, *_ in r]
    k = min((width - 4) / (max(xs) - min(xs)), (height - 4) / (max(ys) - min(ys)))
    w, h, x0, y1 = k * (max(xs) - min(xs)) + 4, k * (max(ys) - min(ys)) + 4, min(xs), max(ys)
    paths = ""
    for rs, c in rings:
        d = "".join("M" + "L".join(dict.fromkeys(f"{2 + k * (x - x0):.1f} {2 + k * (y1 - y):.1f}" for x, y, *_ in r)) + "Z" for r in rs)
        paths += f"<path d='{d}' fill='{c}' stroke='{c}' stroke-width='.5'/>"
    return _picture(f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {w:.0f} {h:.0f}'>{paths}</svg>", f"width:{w:.0f}px;max-width:56%;height:auto;flex:none")


def legend(pairs: list[tuple[str, str]]) -> str:
    return "<div class='ac-legend'>" + "".join(f"<div><i style='background:{c}'></i>{t(n)}</div>" for n, c in pairs) + "</div>"
