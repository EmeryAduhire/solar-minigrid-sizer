"""PDF report (A4) of an irrigation design: summary with plan, checks and timetable, every step, quantities."""
from __future__ import annotations

import datetime as dt
import io
import textwrap

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

import i18n
import irrigation as ir
import irrigation_draw as dr
from minigrid_pdf import A4, BLUE, GREEN, GREY, ORANGE, _clean, _foot, _head, _rows, _table, _wrap

i18n.figures()
RED = "#b3261e"
WARNING = "Preliminary design for planning. It must be checked and signed by a licensed engineer before construction."


def build(r: dict, rows: list[dict], month: str, site: str, lat: float, lon: float, owner: str, et0: str) -> bytes:
    pages = [_summary(r, rows, month, site, lat, lon, owner), _checks(r, site), _when(r, site), _steps(r, site, et0), *_quantities(r, rows, site)]
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        for i, f in enumerate(pages, 1):
            f.text(.08, .062, WARNING, fontsize=8, color=RED)
            _foot(f, i)
            pdf.savefig(f)
    return buf.getvalue()


def _title(fig, y, words) -> None:
    fig.text(.08, y, words, fontsize=12.5, fontweight="bold", color=GREEN)


def _summary(r, rows, month, site, lat, lon, owner):
    d, fig = r["d"], Figure(figsize=A4)
    _head(fig, "Irrigation design", f"{site}  ·  {lat:.4f}, {lon:.4f}  ·  {dt.date.today():%d %b %Y}")
    y = .9
    if owner.strip():
        fig.text(.08, y, _clean(f"Prepared for: {owner}"), fontsize=10.5)
    dr.plan(r, fig, (.06, .5, .88, .385))
    _title(fig, .455, "The system")
    _rows(fig, .455, [("Crop and method", f"{i18n.tr(d.crop)}, {i18n.tr(d.method)}"), ("Field", f"{d.length:g} × {d.width:g} m = {r['ha']:.2f} ha"), ("Design month", month),
                      ("Water for the field", f"{r['day_m3']:.0f} m³ a day"), ("Watering", f"{r['turns']} turns of {r['hours']:.1f} hours" + (", every day" if r["every"] == 1 else f" in {r['every']} days")),
                      ("Pump", f"{r['q_set'] * 3600:.1f} m³/h at {r['head']:.0f} m"), ("Motor", f"{r['motor']:g} kW"), ("Solar panels", f"{r['pv']:.1f} kWp"),
                      ("Main pipe", f"PE100 {r['main']} mm PN{r['pn']:g}, {r['main_m']:.0f} m"), ("Block pipe", f"PE100 {r['sub']['od']} mm PN6, {r['sub_m']:.0f} m"),
                      ("Cost with the prices written in the app", f"USD {sum(x['Amount (USD)'] for x in rows):,.0f}")], step=.0265)
    return fig


def _checks(r, site):
    fig = Figure(figsize=A4)
    _head(fig, "What is good and what to change", site)
    y = .912
    for c in r["checks"]:
        y -= .024
        word, colour = (("Good", GREEN), ("Look at it", ORANGE), ("Change it", RED))[c["level"]]
        fig.text(.08, y, i18n.tr(c["title"]), fontsize=9.6, fontweight="bold")
        fig.text(.92, y, word, fontsize=9.2, ha="right", fontweight="bold", color=colour)
        y = _wrap(fig, .08, y - .0165, c["what"], 112, size=8.8, step=.0145) + .002
        if c["next"]:
            y = _wrap(fig, .08, y, "→ " + str(i18n.tr(c["next"])), 112, size=8.8, color=colour, step=.0145) + .002
    return fig


def _when(r, site):
    fig = Figure(figsize=A4)
    _head(fig, "Timetable and pump", site)
    y, room, t = .895, 24, ir.timetable(r)
    _title(fig, y, "When each block gets water")
    y = _table(fig, y - .028, [i18n.title(x) for x in ("Day", "Block", "From", "To", "Water (m³)")], [(x["Day"], x["Block"], x["From"], x["To"], f"{x['Water (m³)']:g}") for x in t[:room]],
               [(.08, "left"), (.2, "left"), (.52, "left"), (.66, "left"), (.92, "right")], step=.0165, size=8.6)
    if len(t) > room:
        fig.text(.08, y - .02, f"… and {len(t) - room} more turns: see the Excel file.", fontsize=8.6, color=GREY)
    _title(fig, .39, "Which pump to buy")
    dr.curve(r, fig.add_axes((.12, .135, .78, .23)))
    return fig


def _steps(r, site, et0):
    fig = Figure(figsize=A4)
    _head(fig, "Every step of the calculation", site)
    y = .897
    for i, (what, formula, numbers, answer) in enumerate(ir.steps(r), 1):
        fig.text(.08, y, f"{i}. {i18n.tr(what)}", fontsize=8.8, fontweight="bold")
        fig.text(.92, y, i18n.tr(answer), fontsize=9.4, fontweight="bold", ha="right", color=BLUE)
        fig.text(.095, y - .0133, _clean(i18n.tr(formula)), fontsize=8, color="#333")
        fig.text(.095, y - .0252, _clean(i18n.tr(numbers)), fontsize=8, color="#666")
        fig.add_artist(Line2D([.08, .92], [y - .0305] * 2, color="#ddd", lw=.6))
        y -= .0405
    text = (f"ET₀: {i18n.tr(et0)}. " + str(i18n.tr("Soil and roots: FAO-56 tables 19 and 22. Pressure: Darcy-Weisbach with Swamee-Jain, outlet by outlet. Pipes: PE100, ISO 4427. "
                                                "Not included: water hammer, thrust blocks, water quality, permits and a soil survey.")))
    for ln in textwrap.wrap(text, 128):
        fig.text(.08, y - .002, ln, fontsize=7.6, color="#555")
        y -= .0125
    return fig


def _quantities(r, rows, site):
    figs, left = [], list(rows)
    while left or not figs:
        fig = Figure(figsize=A4)
        _head(fig, "Bill of quantities", site)
        y = .89
        for (x, ha), c in zip([(.08, "left"), (.6, "right"), (.62, "left"), (.785, "right"), (.92, "right")], ["Item", "Quantity", "Unit", "Price (USD)", "Amount (USD)"]):
            fig.text(x, y, i18n.title(c), fontsize=8.8, fontweight="bold", ha=ha, color="#333")
        while left and y > .15:
            x = left.pop(0)
            lines = textwrap.wrap(str(i18n.tr(x["Item"])), 58)
            y -= .025
            for k, ln in enumerate(lines):
                fig.text(.08, y - k * .0145, ln, fontsize=8.8)
            for (px, ha), v in zip([(.6, "right"), (.62, "left"), (.785, "right"), (.92, "right")], [f"{x['Quantity']:,}", i18n.tr(x["Unit"]), f"{x['Price (USD)']:,.2f}", f"{x['Amount (USD)']:,.0f}"]):
                fig.text(px, y, v, fontsize=8.8, ha=ha)
            y -= .0145 * (len(lines) - 1)
            fig.add_artist(Line2D([.08, .92], [y - .008] * 2, color="#ddd", lw=.6))
        if not left:
            y -= .03
            fig.text(.08, y, "TOTAL", fontsize=10.5, fontweight="bold", color=GREEN)
            fig.text(.92, y, f"USD {sum(x['Amount (USD)'] for x in rows):,.0f}", fontsize=10.5, fontweight="bold", ha="right", color=GREEN)
            _wrap(fig, .08, y - .035, "Prices are the values entered in the app, not offers of suppliers. Pipes have 5 % extra for cutting. Not included: borehole, tank, pump house, fence, tax and transport.", 112, size=8.8, color="#555")
        figs.append(fig)
    return figs
