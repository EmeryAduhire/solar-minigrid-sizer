"""PDF report (A4) of a catchment: map of heights, map of slopes with facts, flood, reservoir, every step and sources."""
from __future__ import annotations

import datetime as dt
import io

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

import flood as fl
import i18n
import terrain as te
import terrain_draw as dr
from minigrid_pdf import A4, BLUE, GREEN, _clean, _foot, _head, _rows, _table, _wrap

i18n.figures()
RED = "#b3261e"
WARNING = "Preliminary calculation for planning. Not for construction before levels are measured and a licensed engineer has checked it."


def build(c, lines, gap, f, lake, wall, facts, sources, site, owner) -> bytes:
    pages = [_map(c, lines, gap, site, owner), _land(c, lines, facts, site)]
    if f:
        pages.append(_flood(f, site))
    if lake and lake["cells"] > 1:
        pages.append(_lake(c, lines, lake, wall, site))
    pages.append(_steps(f, sources, site))
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        for i, p in enumerate(pages, 1):
            p.text(.08, .062, WARNING, fontsize=8, color=RED)
            _foot(p, i)
            pdf.savefig(p, dpi=200)
    return buf.getvalue()


def _title(fig, y, words) -> None:
    fig.text(.08, y, words, fontsize=12.5, fontweight="bold", color=GREEN)


def _place(c, rect, lake=None) -> tuple:
    """The map keeps its shape inside this place of the page: a wide catchment gets a lower box, so that the legend stays near it."""
    r0, r1, c0, c1 = dr.box(c, lake=lake)
    x, y, w, h = rect
    want = w * A4[0] * (r1 - r0) / (c1 - c0) / A4[1] / .89
    return (x, y + max(h - want, 0), w, min(want, h))


def _map(c, lines, gap, site, owner):
    fig = Figure(figsize=A4)
    _head(fig, "Catchment map", f"{site}  ·  {c['lat']:.5f}, {c['lon']:.5f}  ·  {dt.date.today():%d %b %Y}")
    y = .9
    if owner.strip():
        fig.text(.08, y, _clean(f"Prepared for: {owner}"), fontsize=10.5)
    dr.draw_map(c, fig, _place(c, (.09, .2, .85, .685)), streams=lines, lines=te.contours(c["grid"], gap, c["mask"]))
    for i, (a, b) in enumerate((("Land that feeds this point", f"{c['area_m2'] / 1e6:,.2f} km²"), ("Longest way of the water", f"{c['length_m'] / 1000:,.2f} km"), ("Fall on this way", f"{c['drop_m']:,.0f} m"), ("Average slope", f"{c['slope_pct']:.0f} %"))):
        fig.text(.08 + .215 * i, .148, b, fontsize=14, fontweight="bold", color=BLUE)
        fig.text(.08 + .215 * i, .13, a, fontsize=8.2, color="#444")
    fig.text(.08, .098, f"Heights: {te.SOURCE}, cells of {c['cell_m']:.0f} m. WGS 84. Border and rivers calculated, not surveyed." if not isinstance(c["grid"], te.FileGrid)
             else f"Heights: file of the user, cells of {c['cell_m']:.1f} m. WGS 84. Border and rivers calculated, not surveyed.", fontsize=7.8, color="#555")
    return fig


def _land(c, lines, facts, site):
    fig = Figure(figsize=A4)
    _head(fig, "The land", site)
    dr.draw_map(c, fig, _place(c, (.09, .5, .85, .4)), "slope", streams=lines)
    _rows(fig, .487, facts, step=.0208, size=8.8)
    return fig


def _axes(fig, draw, rect, *a) -> None:
    draw(*a, fig.add_axes(rect))


def _flood(f, site):
    fig = Figure(figsize=A4)
    _head(fig, "Heavy rain and flood", site)
    _title(fig, .885, f"Storm that comes once in {f['years']} years on average")
    _rows(fig, .88, [("Rain in 24 hours", f"{f['case'].p24:.0f} mm"), ("Highest flow", f"{f['peak']:,.1f} m³/s"), ("Probably between", f"{f['lo']:,.0f} – {f['hi']:,.0f} m³/s"), ("Water of the storm", f"{f['volume']:,.0f} m³"),
                     ("Time of concentration", f"{f['tc']:.2f} h"), ("Curve number", f"{f['case'].cn:.0f}"), ("Rain that runs off", f"{100 * f['share']:.0f} %")], step=.0255)
    _axes(fig, dr.hydro, (.11, .41, .81, .25), f)
    if f["table"]:
        _title(fig, .345, "Small and large floods")
        _table(fig, .313, [i18n.title(k) for k in ("Once in (years)", "Rain (mm)", "Highest flow (m³/s)", "Water (m³)", "Chance (%)")], [[f"{v:,}" for v in r.values()] for r in f["table"]], [(.13, "center"), (.34, "center"), (.53, "center"), (.71, "center"), (.88, "center")], step=.0215, size=8.6)
    _wrap(fig, .08, .135, "The range shows rain 15 % lower or higher and a curve number 5 points lower or higher. The chance is for the life of the structure written in the app. Compare with flood marks that people remember.", 115, size=8.6)
    return fig


def _lake(c, lines, lake, wall, site):
    fig = Figure(figsize=A4)
    _head(fig, "Water behind a wall", site)
    dr.draw_map(c, fig, _place(c, (.09, .5, .85, .4), lake["wet"]), streams=lines, lake=lake["wet"], dam=wall)
    _rows(fig, .487, [("Water height at the wall", f"{lake['top'] - lake['base']:g} m"), ("Water level", f"{lake['top']:,.0f} m"), ("Water kept", f"{lake['m3']:,.0f} m³"), ("Lake", f"{lake['m2'] / 1e4:,.2f} ha"),
                      ("Length of the wall at its top", f"{wall['m']:,.0f} m" if wall and wall["m"] else "No valley here"), ("Earth for a simple wall", f"{wall['earth']:,.0f} m³" if wall and wall["earth"] else "–"), ("Cells of the height data under the lake", f"{lake['cells']:,}")], step=.0215, size=9.2)
    _axes(fig, dr.store, (.12, .13, .35, .165), lake)
    if wall:
        _axes(fig, dr.valley, (.58, .13, .34, .165), wall)
    if lake["cells"] < 30:
        fig.text(.08, .085, "The lake covers very few cells of the height data: measure the valley before you use this volume.", fontsize=8.6, color=RED)
    return fig


def _steps(f, sources, site):
    fig = Figure(figsize=A4)
    _head(fig, "Every step and sources", site)
    y = .895
    for i, (what, formula, numbers, answer) in enumerate(fl.steps(f, f["years"]) if f else [], 1):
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
