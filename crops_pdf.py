"""PDF (A4): crop BOQ, schedule and water plan."""
import io
import datetime as dt

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

import crop_inputs as ci
from minigrid_pdf import A4, GREEN, ORANGE, _clean, _foot, _head, _rows, _table, _wrap


def _money(cur, v):
    return f"{cur} {v:,.0f}"


def build(site, lat, lon, owner, r, cur="USD", fx=1.0) -> bytes:
    b = r["crop"]
    pages = []
    # ---- page 1: summary + BOQ ----
    fig = Figure(figsize=A4)
    _head(fig, f"BOQ: {b.name}", f"{site}  ·  {r['area_m2']:,.0f} m²  ·  planting {r['plant']:%d %b %Y}  ·  "
                                  f"harvest from {r['harvest']:%d %b %Y}")
    y = .9
    if owner:
        fig.text(.08, y, _clean(f"Prepared for: {owner}"), fontsize=10)
        y -= .02
    y = _rows(fig, y, [("Total cost", _money(cur, r["total"] * fx)),
                       ("Expected harvest / income if all sold",
                        f"{r['harvest_kg']:,} kg / {_money(cur, r['income'] * fx)}"),
                       ("Profit", _money(cur, r["profit"] * fx)),
                       ("Water / labour",
                        (f"{r['water']['total_m3']:,} m³ ({r['water']['method'].lower()})" if r["water"] else "rain only")
                        + f" / {r['labour_days']:g} person-days")], step=.022, size=9.8)
    rows = r["rows"]
    xs = [(.08, "left"), (.11, "left"), (.62, "right"), (.64, "left"), (.80, "right"), (.92, "right")]
    data = [(i, (x["Item"][:58] + ("…" if len(x["Item"]) > 58 else "")), f"{x['Quantity']:,g}", x["Unit"][:11],
             f"{x['Rate (USD)'] * fx:,.2f}", f"{x['Amount (USD)'] * fx:,.0f}") for i, x in enumerate(rows, 1)]
    y = _table(fig, y - .045, ["No", "Item", "Qty", "Unit", f"Rate ({cur})", f"Amount ({cur})"], data, xs,
               step=.0185, size=7.9)
    y -= .025
    fig.text(.08, y, "TOTAL", fontsize=10, fontweight="bold")
    fig.text(.92, y, _money(cur, r["total"] * fx), fontsize=10, fontweight="bold", ha="right")
    y -= .03
    nu = r["nutrients_kg"]
    _wrap(fig, .08, y, f"Nutrients given: N {nu['N']} kg, P₂O₅ {nu['P₂O₅']} kg, K₂O {nu['K₂O']} kg. Spacing: {b.spacing}. "
          "Typical quantities for good practice; prices are typical or entered by the user. Follow product labels and "
          "the local agronomist.", 115, size=8, color="#555", step=.014)
    pages.append(fig)

    # ---- page 2: schedule ----
    fig = Figure(figsize=A4)
    _head(fig, "What to do and when", f"{b.name}  ·  {r['area_m2']:,.0f} m²")
    y = .9
    for s in r["schedule"]:
        if y < .1:
            pages.append(fig)
            fig = Figure(figsize=A4)
            _head(fig, "What to do and when (continued)", b.name)
            y = .9
        y -= .006
        fig.text(.08, y, f"{s['date']:%d %b}", fontsize=8.8, fontweight="bold",
                 color=ORANGE if s["category"] == "Crop protection" else GREEN)
        fig.text(.17, y, f"day {s['day']}", fontsize=8.3, color="#777")
        y = _wrap(fig, .26, y, f"{s['task']}" + (f" – {s['amount']}" if s["amount"] else ""), 92, size=8.8, step=.0152)
    pages.append(fig)

    # ---- page 3: water + safety ----
    fig = Figure(figsize=A4)
    _head(fig, "Water and safe use", b.name)
    y = .9
    if r["water"]:
        xs = [(.08, "left"), (.30, "right"), (.50, "right"), (.70, "right"), (.92, "right")]
        y = _table(fig, y - .01, ["Month", "Days", "Crop uses (mm)", "Useful rain (mm)", "Irrigation (m³)"],
                   [(m["month"], m["days"], m["crop_water_mm"], m["useful_rain_mm"], m["irrigation_m3"])
                    for m in r["water"]["months"]], xs, step=.022, size=9.2)
        y = _wrap(fig, .08, y - .03, f"Total irrigation {r['water']['total_m3']:,} m³; busiest: about "
                  f"{r['water']['peak_day_m3']} m³ a day in {r['water']['peak_month']}. NASA POWER average year: "
                  "water more in dry weeks and less after rain.", 105, size=9.2)
    else:
        y = _wrap(fig, .08, y, "Rain only: no irrigation planned.", 100, size=9.6)
    fig.text(.08, y - .03, "Safe use of fertiliser and sprays", fontsize=12.5, fontweight="bold", color=GREEN)
    y -= .04
    for t in ci.SAFETY:
        y = _wrap(fig, .08, y - .008, "• " + t, 105, size=9.2)
    pages.append(fig)

    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        for i, f in enumerate(pages, 1):
            _foot(f, i)
            pdf.savefig(f)
    return buf.getvalue()
