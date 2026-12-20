"""One-page PDF summary of the farm page (A4)."""
import io
import textwrap

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

GREEN, BLUE, ORANGE = "#1d4d3a", "#2a6f97", "#d9822b"


def build(site: str, lat: float, lon: float, years: str, risk: list[dict], inp, pump: dict,
          extra_cost: float, money: dict | None) -> bytes:
    fig = Figure(figsize=(8.27, 11.69))
    crop = inp.crop.split(" (")[0]
    # "$" would switch matplotlib to formula mode
    site = site.replace("$", "")[:60]
    fig.text(.08, .945, "Solar irrigation plan", fontsize=21, fontweight="bold", color=GREEN)
    fig.text(.08, .922, f"{site}  ·  {lat:.4f}, {lon:.4f}", fontsize=10.5, color="#444")
    ax = fig.add_axes([.11, .675, .81, .21])
    x = range(12)
    ax.bar([i - .2 for i in x], [r["rain_mm"] for r in risk], .4, color=BLUE, label="Rain")
    ax.bar([i + .2 for i in x], [r["crop_water_ET0_mm"] for r in risk], .4, color=ORANGE,
           label="Water a green field uses")
    ax.set_xticks(list(x), [r["month"] for r in risk])
    ax.set_ylabel("mm per month")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.legend(frameon=False, fontsize=9, ncols=2, loc="lower right", bbox_to_anchor=(1, 1))

    rows = [("Crop and field", f"{crop}, {inp.area_ha:.4g} ha"),
            ("Irrigation", f"{inp.method}, water lifted {inp.head_m:g} m"),
            ("Months irrigated", ", ".join(inp.months))]
    if pump["needed"]:
        rows += [(f"Water per day, hardest month ({pump['design_month']})", f"{pump['water_m3_day']:.0f} m³"),
                 ("Solar panels", f"{pump['pv_kwp']:.1f} kWp"), ("Pump", f"{pump['pump_kw']:.1f} kW"),
                 ("Water storage", f"{pump['tank_m3']:.0f} m³"),
                 ("Panels, pump and storage (estimate)", f"USD {pump['capex']['Total']:,}"),
                 ("Drip pipes, borehole, transport, installation",
                  f"USD {extra_cost:,.0f}" if extra_cost else "not included yet"),
                 (f"Solar pump over {pump['years']} years", f"USD {pump['solar_total_usd']:,}"),
                 (f"Fuel pump over {pump['years']} years", f"USD {pump['diesel_total_usd']:,}")]
        if money:
            rows += [("Extra income per year (farmer's own figures)", f"USD {money['net']:,.0f}"),
                     ("Time to earn the investment back", money["payback"])]
    else:
        rows.append(("Result", "Normal rain covers the crop in these months"))
    y = .625
    fig.text(.08, y, "Results", fontsize=13, fontweight="bold", color=GREEN)
    for a, b in rows:
        y -= .0265
        fig.text(.08, y, a, fontsize=10.5)
        fig.text(.92, y, b, fontsize=10.5, ha="right", fontweight="bold")
        fig.add_artist(Line2D(
            [.08, .92], [y - .008] * 2, color="#ccc", lw=.7))
    note = (f"First estimate, not a final design. Climate: NASA POWER averages {years} on a grid of about 55 km; "
            "local rain can differ, so check local records. Prices are the values entered in the app, not supplier quotes. "
            "Check water rights and how much water the source gives before buying equipment.")
    fig.text(.08, y - .035, "\n".join(textwrap.wrap(note, 112)), fontsize=8.8, color="#555", va="top", linespacing=1.4)
    fig.text(.08, .045, "Made with the Solar & Farm Planner by Emery ADUHIRE, civil engineer · "
                        "aduhireemery@gmail.com", fontsize=9, color=GREEN)
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        pdf.savefig(fig)
    return buf.getvalue()