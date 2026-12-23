"""PDF report (A4) of a canal or road: plan and long section, cross-sections, crossings, quantities, every step and sources."""
from __future__ import annotations

import datetime as dt
import io

import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

import i18n
import works as wk
import works_draw as dr
from minigrid_pdf import A4, BLUE, GREEN, _clean, _foot, _head, _rows, _table, _wrap

i18n.figures()
RED = "#b3261e"
WARNING = "Preliminary design. Not for construction before levels and soil are measured and a licensed engineer has checked it."


def build(w: dict, boq, site: str, owner: str, source: str, sources) -> bytes:
    pages = [_first(w, site, owner, source), _long(w, site), *_cross(w, site), *_lists(w, boq, site), _steps(w, sources, site)]
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        for i, p in enumerate(pages, 1):
            p.text(.08, .062, WARNING, fontsize=8, color=RED)
            _foot(p, i)
            pdf.savefig(p)
    return buf.getvalue()


def _title(fig, y, words) -> None:
    fig.text(.08, y, words, fontsize=12.5, fontweight="bold", color=GREEN)


def _name(w) -> str:
    return "Canal" if w["canal"] else "Road"


def _first(w, site, owner, source):
    fig = Figure(figsize=A4)
    _head(fig, "Canal design" if w["canal"] else "Road design", f"{site}  ·  {dt.date.today():%d %b %Y}" + (f"  ·  {w['route'].lat[0]:.5f}, {w['route'].lon[0]:.5f}" if w["route"] is not None else ""))
    y = .895
    if owner.strip():
        fig.text(.08, y, _clean(f"Prepared for: {owner}"), fontsize=10.5)
        y -= .02
    if w["route"] is not None:
        dr.plan(w, fig.add_axes((.08, y - .25, .84, .255)))
        y -= .262
    v, k = w["vol"], w["k"]
    d = w["mid"] - w["level"]
    rows = [("Length", f"{w['s'][-1]:,.0f} m"), ("Ground at the start and at the end", f"{w['mid'][0]:,.2f} / {w['mid'][-1]:,.2f} m")]
    if w["canal"]:
        c = w["water"]
        rows += [("Water to carry", f"{1000 * k.q:,.0f} l/s"), ("Wall of the canal", k.wall), ("Bed width, water depth, freeboard", f"{c['b']:.2f} / {c['y']:.2f} / {c['free']:.2f} m"), ("Sides (across for 1 up)", f"{c['z']:g}"), ("Slope of the bed", f"{100 * k.slope:.2f} %"),
                 ("Speed of the water (this wall holds)", f"{c['v']:.2f} m/s ({c['v_max']:.1f})"), ("Drop structures", f"{sum(round(x['m'] / k.drop) for x in w['drops'])} × {k.drop:g} m")]
    else:
        rows += [("Width of the road", f"{k.width:g} m"), ("Steepest climb", f"{100 * np.abs(np.diff(w['level']) / np.diff(w['s'])).max():.1f} %"), ("Cut and fill slopes (across for 1 up)", f"{k.nc:g} / {k.nf:g}"), ("Gravel", f"{100 * k.gravel:.0f} cm")]
    rows += [("Deepest cut, highest fill", f"{max(d.max(), 0):.2f} / {max(-d.min(), 0):.2f} m"), ("Earth to dig", f"{v['cut_m3']:,.0f} m³"), ("Earth to fill", f"{v['fill_m3']:,.0f} m³"), ("Streams that cross", f"{len(w['cross'])}")]
    y = _rows(fig, y, rows, step=.0222, size=9.3)
    y -= .03
    for state, what, why, nxt in wk.checks(w)[:8]:
        if y < .115:
            break
        fig.text(.08, y, "●", color={"good": "#2c9a49", "look": "#d98a00", "bad": RED}[state], fontsize=9)
        fig.text(.1, y, _clean(i18n.tr(what)), fontsize=8.6, fontweight="bold")
        y = _wrap(fig, .1, y - .0135, nxt, 118, size=7.8, color="#555", step=.0125) - .004
    fig.text(.08, .082, _clean(i18n.tr(f"Heights: {source}")), fontsize=7.8, color="#555")
    return fig


def _long(w, site):
    fig = Figure(figsize=A4)
    _head(fig, "Long section", site)
    dr.long_section(w, fig, (.18, .53, .74, .34))
    _title(fig, .47, "Where the earth goes")
    dr.haul(w, fig.add_axes((.14, .27, .78, .18)))
    _wrap(fig, .08, .215, "Heights are drawn larger than lengths. Where the mass curve climbs, earth is left over; where it falls, earth is used for fill.", 115, size=8.6)
    return fig


def _cross(w, site):
    n = len(w["s"])
    most = int(np.argmax(w["sec"]["cut"] + w["sec"]["fill"]))
    at = sorted({int(x) for x in np.linspace(0, n - 1, min(n, 11))} | {most})
    out = []
    for part in range(0, len(at), 6):
        fig = Figure(figsize=A4)
        _head(fig, "Cross-sections", site)
        for j, i in enumerate(at[part:part + 6]):
            dr.cross(w, i, fig.add_axes((.09 + .45 * (j % 2), .66 - .27 * (j // 2), .38, .19)))
        out.append(fig)
    return out


def _lists(w, boq, site):
    fig, out = Figure(figsize=A4), []
    _head(fig, "Quantities and cost", site)
    out.append(fig)
    y = _table(fig, .88, list(boq.columns), [[f"{v:,.1f}" if c == "Quantity" else f"{v:,.0f}" if c in ("Price", "Cost") else v for c, v in r.items()] for r in boq.to_dict("records")],
               [(.08, "left"), (.12, "left"), (.58, "left"), (.72, "right"), (.81, "right"), (.92, "right")], step=.024, size=8.4)
    y -= .03
    if boq["Cost"].sum():
        fig.text(.92, y, f"Total {boq['Cost'].sum():,.0f}", fontsize=11, fontweight="bold", ha="right", color=BLUE)
        y -= .02
    if (boq["Price"] == 0).any():
        fig.text(.08, y, "Items with price 0 have no price yet, so the cost is not complete.", fontsize=8.6, color=RED)
        y -= .02
    rows = [[f"{c['s']:,.0f}", f"{c['m2'] / 1e4:,.1f}", f"{c['q']:,.2f}", f"{c['n']} × {c['d']:g} m" if c["n"] else i18n.tr("bridge or box"), f"{c['long']}" if c["n"] else "–"] for c in w["cross"] if "q" in c]
    if rows:
        _title(fig, y - .03, "Streams that cross the line")
        _table(fig, y - .065, ["Distance (m)", "Land above (ha)", "Highest flow (m³/s)", "Pipes", "Length (m)"], rows, [(.15, "center"), (.34, "center"), (.54, "center"), (.72, "center"), (.88, "center")], step=.0205, size=8.4)
    t = wk.setting_out(w)
    keys = ["Distance (m)", *(["East UTM (m)", "North UTM (m)"] if w["route"] is not None else []), "Ground (m)", "Design level (m)", "Dig (m)", "Fill (m)", "Edge to the left (m)", "Edge to the right (m)"]
    short = {"Distance (m)": "Distance", "East UTM (m)": "East", "North UTM (m)": "North", "Ground (m)": "Ground", "Design level (m)": "Level", "Dig (m)": "Dig", "Fill (m)": "Fill", "Edge to the left (m)": "Left edge", "Edge to the right (m)": "Right edge"}
    xs = [(x, "right") for x in np.linspace(.15, .92, len(keys))]
    for part in range(0, min(len(t), 160), 40):
        fig = Figure(figsize=A4)
        _head(fig, "Table for the field", f"{site}  ·  {i18n.tr('all values in metres')}" + (f"  ·  EPSG:{w['epsg']}" if w["route"] is not None else ""))
        _table(fig, .885, [short[k] for k in keys], [["–" if r[k] is None else f"{r[k]:.1f}" if k == "Distance (m)" else f"{r[k]:.2f}" for k in keys] for r in t[part:part + 40]], xs, step=.0192, size=7.6)
        out.append(fig)
    if len(t) > 160:
        out[-1].text(.08, .085, "Only the first 160 places are printed. All places are in the CSV and Excel files.", fontsize=8, color=RED)
    return out


def _steps(w, sources, site):
    fig = Figure(figsize=A4)
    _head(fig, "Every step and sources", site)
    y = .895
    for i, (what, formula, numbers, answer) in enumerate(wk.steps(w), 1):
        fig.text(.08, y, f"{i}. {i18n.tr(what)}", fontsize=8.8, fontweight="bold")
        fig.text(.92, y, i18n.tr(answer), fontsize=9.4, fontweight="bold", ha="right", color=BLUE)
        fig.text(.095, y - .0133, _clean(i18n.tr(formula)), fontsize=8, color="#333")
        if numbers:
            fig.text(.095, y - .0252, _clean(i18n.tr(numbers)), fontsize=8, color="#666")
        fig.add_artist(Line2D([.08, .92], [y - .0305] * 2, color="#ddd", lw=.6))
        y -= .0405
    y -= .012
    _title(fig, y, "Methods, sources and limits")
    y -= .022
    for t in sources:
        y = _wrap(fig, .08, y, "• " + str(i18n.tr(t)), 116, size=8.2, step=.0138) - .003
    return fig
