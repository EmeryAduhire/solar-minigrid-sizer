"""PDF (A4) of the weekly farm report."""
import io
import textwrap

from matplotlib.backends.backend_pdf import PdfPages

import copilot as cp
import farm_mgmt as fm
import i18n
from manage_pdf import _cut, _Doc
from minigrid_pdf import ORANGE, _clean, _foot

T = "Weekly farm report"


def _date(x) -> str:
    return i18n.tr(f"{fm.d(x):%d %b %Y}")


def build(w: dict, name: str, period: str) -> bytes:
    i18n.figures()
    tr, cur = i18n.tr, w["currency"]
    doc = _Doc(f"{name}  ·  {period}")
    doc.page(T)
    if name.startswith("DEMO"):
        doc.text("EXAMPLE DATA: this is not a real farm.", T)
    doc.heading("First things this week", T)
    top = cp.first_jobs(w)
    if not top:
        doc.text("No warning found in your data. Do the planned tasks and look at the plants once.", T)
    for i, x in enumerate(top, 1):
        doc.need(.08, T)
        doc.y -= .012
        for k, line in enumerate(textwrap.wrap(_clean(f"{i}. {tr(x['part'])}: {tr(x['what'])}"), 82)):
            doc.y -= .016 * bool(k)
            doc.fig.text(.08, doc.y, line, fontsize=9.6, fontweight="bold", color=ORANGE)
        doc.y -= .008
        for a, b in (("About", cp.words(x["where"], tr)), ("Why it matters", x["why"]), ("What to do next", x["next"])):
            if b:
                doc.text(f"{tr(a)}: {tr(b)}", T)
    doc.heading("Risk radar", T)
    doc.table(["Part", "State", "First sign"], [(_cut(x["name"], 19), _cut("No data" if x["level"] is None else cp.LEVELS[x["level"]], 26),
                                                 _cut(x["signs"][0]["what"] if x["signs"] else "–", 62)) for x in w["radar"]], [(.08, "left"), (.24, "left"), (.42, "left")], T, size=7.8)
    doc.heading("Tasks", T)
    jobs = [(_date(t["due"]), _cut(t["task"], 41), _cut(t.get("how_much") or "", 33), tr("Late" if t in w["late"] else "This week")) for t in [*w["late"], *w["jobs"]]]
    if jobs:
        doc.table(["Date", "Task", "How much", "State"], jobs, [(.08, "left"), (.21, "left"), (.54, "left"), (.92, "right")], T, size=7.8)
    else:
        doc.text("No task is written for this week.", T)
    if w["water"]:
        doc.heading("Water to give this week", T)
        doc.table(["Plot", "Crop", "Water (m³)"], [(_cut(p, 30), _cut(c, 40), f"{v:,.1f}") for p, c, v in w["water"]], [(.08, "left"), (.4, "left"), (.92, "right")], T)
    if w["buy"]:
        doc.heading("To buy for the next 30 days", T)
        doc.table(["Item", "Quantity", "Unit", "When"], [(_cut(r["Item"], 56), f"{r['To buy now']:,g}", _cut(r["Unit"], 12), tr("This week" if r["Item"] in w["buy_now"] else "Later")) for r in w["buy"]],
                  [(.08, "left"), (.66, "right"), (.69, "left"), (.92, "right")], T, size=7.8)
    doc.heading("Weather and money", T)
    if w["rain"] is None:
        doc.text(cp.EMPTY["weather"], T)
    else:
        doc.text(f"{tr('Rain, next 7 days (forecast)')}: {w['rain']:.0f} mm. {tr('Hottest day, next 7 days (forecast)')}: {w['hottest']['tmax']:.0f} °C, {_date(w['hottest']['date'])}.", T)
    for x in w["clash"][:5]:
        doc.text(f"• {_date(x['Due'])}, {tr(x['Task'])}: {tr(x['Weather risk'])}", T)
    for a, b in (("Earned in the last 7 days", f"{cur} {w['earned']:,.0f}"), ("Spent in the last 7 days", f"{cur} {w['spent']:,.0f}"), ("Tasks done in the last 7 days", len(w["done"]))):
        doc.text(f"• {tr(a)}: {b}", T)
    doc.text("Made by fixed rules from the farm book, the forecast (Open-Meteo), satellites and market prices. “No warning” means that nothing was found in the data. "
             "Go and look before you decide.", T, 7.8)
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        for i, fg in enumerate(doc.pages, 1):
            _foot(fg, i)
            pdf.savefig(fg)
    return buf.getvalue()

