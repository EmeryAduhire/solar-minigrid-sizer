"""PDF report (A4) for the greenhouse planner."""
import io
import datetime as dt

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

import greenhouse as gh
from minigrid_pdf import A4, BLUE, GREEN, ORANGE, _clean, _foot, _head, _rows, _table, _wrap


def build(site, lat, lon, owner, inp, p, pr, table) -> bytes:
    pages = [_page1(site, lat, lon, owner, inp, p), _page2(site, inp, p, pr), _page3(site, table)]
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        for i, f in enumerate(pages, 1):
            _foot(f, i)
            pdf.savefig(f)
    return buf.getvalue()


def _page1(site, lat, lon, owner, inp, p):
    crop, w, e, m, fit = p["crop"], p["water"], p["power"], p["money"], p["fit"]
    fig = Figure(figsize=A4)
    _head(fig, "Greenhouse plan", f"{site}  ·  {lat:.4f}, {lon:.4f}  ·  {dt.date.today():%d %b %Y}")
    y = .895
    if owner:
        fig.text(.08, y, _clean(f"Prepared for: {owner}"), fontsize=10.5)
        y -= .022
    fig.text(.08, y, _clean(f"{crop.name} · {inp.area_m2:,.0f} m² · {inp.house} · {inp.cooling.lower()}"),
             fontsize=10.5, color="#444")

    ax = fig.add_axes([.11, .655, .81, .19])
    x = range(12)
    ax.bar([i - .2 for i in x], [r["need_m3"] for r in w["months"]], .4, color=BLUE, label="Water the crop needs")
    ax.bar([i + .2 for i in x], [r["roof_rain_m3"] for r in w["months"]], .4, color=GREEN,
           label="Rain from the roof")
    ax.set_xticks(list(x), [r["month"] for r in w["months"]])
    ax.set_ylabel("m³ per month", fontsize=9)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.legend(frameon=False, fontsize=8, ncols=2, loc="lower right", bbox_to_anchor=(1, 1))

    fig.text(.08, .6, "Results", fontsize=13, fontweight="bold", color=GREEN)
    rows = [("Climate fit", fit["word"]),
            ("Water per year", f"{w['year_m3']:,} m³"),
            (f"Water per day in {w['peak_month']}", f"{w['peak_day_m3']} m³"),
            ("Rain from the roof covers", f"{w['rain_share']:.0%}" if inp.rain_harvest else "not used"),
            ("Water tank", f"{w['tank_m3']} m³"),
            ("Electricity per day", f"{e['kwh_day']} kWh"),
            ("Solar panels and battery", f"{e['pv_kwp']} kWp, {e['battery_kwh']} kWh"),
            ("Money to build", f"USD {m['build_total']:,}"),
            ("Harvest per year", f"{m['kg_year']:,} kg" if m["kg_year"] else f"{m['seedlings_year']:,} seedlings"),
            ("Income per year", f"USD {m['income_year']:,}"),
            ("Costs per year", f"USD {m['cost_year']:,}"),
            ("Profit per year", f"USD {m['profit_year']:,}"),
            ("Money back in", f"{m['payback_years']} years" if m["payback_years"] else "not paid back")]
    y = _rows(fig, .6, rows, step=.0235)
    notes = []
    if fit["hot_months"]:
        notes.append(f"Too hot inside in {', '.join(fit['hot_months'])}: shade net, open vents, or fans and misting.")
    if fit["cold_months"]:
        notes.append(f"Cold nights in {', '.join(fit['cold_months'])}: close the greenhouse in the evening.")
    for n in notes:
        y = _wrap(fig, .08, y - .02, n, 100, size=9.6, color=ORANGE)
    _wrap(fig, .08, y - .02, "First estimate, not a final design. Climate: NASA POWER averages. Yields and prices are "
          "typical values or the ones entered; check local markets and suppliers. Profit is only real if the whole "
          "harvest can be sold.", 112, size=8.4, color="#555", step=.015)
    return fig


def _page2(site, inp, p, pr):
    m, e, bn = p["money"], p["power"], p["benefits"]
    fig = Figure(figsize=A4)
    _head(fig, "Money, power and climate", _clean(site))
    fig.text(.08, .885, "To build (once)", fontsize=12.5, fontweight="bold", color=GREEN)
    y = _rows(fig, .885, [(k, f"USD {v:,}") for k, v in m["build"].items()], step=.022, size=9.8)
    fig.text(.08, y - .035, f"Every year ({m['cycles']:g} crops, {m['workers']} workers)", fontsize=12.5,
             fontweight="bold", color=GREEN)
    y = _rows(fig, y - .035, [(k, f"USD {v:,}") for k, v in m["yearly"].items()], step=.022, size=9.8)
    fig.text(.08, y - .035, "Electricity", fontsize=12.5, fontweight="bold", color=GREEN)
    y = _rows(fig, y - .035, [(k, f"{v} kWh/day") for k, v in e["loads"]], step=.022, size=9.8)
    fig.text(.08, y - .035, "Climate and food", fontsize=12.5, fontweight="bold", color=GREEN)
    y = _rows(fig, y - .035, [
        ("Water per kg (greenhouse / open field)",
         f"{bn['water_l_per_kg']} L / {bn['open_l_per_kg']} L" if bn["water_l_per_kg"] else "-"),
        ("Open-field land for the same food", f"{bn['open_field_ha_same_food']} ha"),
        ("Diesel avoided with solar", f"{bn['diesel_l_year']:,} L/year"),
        ("CO₂ avoided", f"{bn['co2_t_year']} t/year"),
        ("People fed with vegetables", f"{bn['people_fed_veg']:,}"),
        ("Jobs", f"{bn['jobs']}")], step=.022, size=9.8)
    fig.text(.08, y - .035, f"Programme of {pr['greenhouses']:,} greenhouses", fontsize=12.5, fontweight="bold",
             color=GREEN)
    _rows(fig, y - .035, [
        ("Total budget", f"USD {pr['budget']:,}"),
        ("Grant / farmers or company pay", f"USD {pr['grant']:,} / USD {pr['farmers_pay']:,}"),
        ("Food per year", f"{pr['food_t']:,} t" if pr["food_t"] else f"{pr['seedlings']:,} seedlings"),
        ("Jobs / people fed", f"{pr['jobs']:,} / {pr['people_fed']:,}"),
        ("Solar installed / CO₂ avoided", f"{pr['solar_kwp']} kWp / {pr['co2_t']} t per year")], step=.022, size=9.8)
    return fig


def _page3(site, table):
    fig = Figure(figsize=A4)
    _head(fig, "Crops for this place", _clean(site) + "  ·  1,000 m², typical yields and prices")
    xs = [(.08, "left"), (.50, "left"), (.74, "right"), (.92, "right")]
    y = _table(fig, .885, ["Crop", "Climate fit", "Profit / year", "Litres per kg"],
               [(r["Crop"], r["Climate fit"], f"USD {r['Profit per year (USD)']:,}", r["Litres per kg"] or "-") for r in table],
               xs, step=.024)
    fig.text(.08, y - .05, "Good practice", fontsize=12.5, fontweight="bold", color=GREEN)
    y -= .055
    for t in gh.TIPS:
        y = _wrap(fig, .08, y - .012, "• " + t, 105, size=9.4)
    return fig
