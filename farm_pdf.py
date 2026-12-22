"""PDF reports (A4): farm report and district programme report."""
import io
import math
import textwrap
import datetime as dt

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

import hazards as hz
import i18n

i18n.figures()

GREEN, BLUE, ORANGE = "#1d4d3a", "#2a6f97", "#d9822b"


def build(site: str, lat: float, lon: float, years: str, risk: list[dict], inp, pump: dict,
          extra_cost: float, money: dict | None, calendar: list | None = None,
          parcels: list | None = None, land: dict | None = None, haz: dict | None = None) -> bytes:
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
        if calendar:
            pdf.savefig(_farm_page2(site, inp, pump, calendar, parcels, land))
        if haz and haz.get("text"):
            pdf.savefig(_farm_page3(site, haz))
    return buf.getvalue()


def _table(fig, y, cols, rows, xs, step=.0265, size=9.6):
    """Simple table. xs = [(position, 'left' or 'right')]. Returns the next free height."""
    for (x, ha), c in zip(xs, cols):
        fig.text(x, y, i18n.title(c), fontsize=size - .6, fontweight="bold", ha=ha, color="#333", va="bottom")
    for r in rows:
        y -= step
        for (x, ha), v in zip(xs, r):
            fig.text(x, y, str(v), fontsize=size, ha=ha)
        fig.add_artist(Line2D([.08, .92], [y - step * .3] * 2, color="#ddd", lw=.6))
    return y


def _foot(fig):
    fig.text(.08, .045, "Made with the Solar & Farm Planner by Emery ADUHIRE, civil engineer · "
                        "aduhireemery@gmail.com", fontsize=9, color=GREEN)


def _farm_page2(site, inp, pump, cal, parcels, land):
    fig = Figure(figsize=(8.27, 11.69))
    fig.text(.08, .945, "Water calendar", fontsize=17, fontweight="bold", color=GREEN)
    total = sum(r["month_m3"] for r in cal)
    fig.text(.08, .922, f"{site}  ·  whole season: {total:,.0f} m³", fontsize=10.5, color="#444")
    xs = [(.08, "left"), (.30, "right"), (.45, "right"), (.61, "right"), (.78, "right"), (.92, "right")]
    y = _table(fig, .888, ["Month", "Each day", "Each week", "Whole month", "Litres per m²", "Pump hours"],
               [(r["month"], f"{r['day_m3']:.0f} m³", f"{r['week_m3']:,.0f} m³", f"{r['month_m3']:,.0f} m³",
                 f"{r['litres_m2']:.1f}", f"{r['hours']:.1f}") for r in cal], xs, step=.0235)
    fig.text(.08, y - .027, "Litres and pump hours: each day, full-grown crop, normal year. Young plants need less. Water less after rain.",
             fontsize=8.8, color="#555")
    y -= .07
    if parcels:
        fig.text(.08, y, "The field", fontsize=13, fontweight="bold", color=GREEN)
        lon0, lat0 = parcels[0][0]
        kx = 111320 * math.cos(math.radians(lat0))
        pts = [[((x - lon0) * kx, (v - lat0) * 110574) for x, v in r] for r in parcels]
        h = min(.27, y - .33)
        ax = fig.add_axes([.10, y - h - .02, .80, h])
        for p in pts:
            ax.fill(*zip(*p), facecolor="#dfeee6", edgecolor=GREEN, lw=1.6)
        ax.set_aspect("equal", adjustable="datalim")
        ax.margins(.15)
        ax.set_xlabel("metres (north is up)", fontsize=9)
        ax.tick_params(labelsize=8)
        ax.grid(color="#eee")
        ax.set_axisbelow(True)
        y -= h + .085
        if land:
            t = f"Land height about {land['low']:.0f} to {land['high']:.0f} m above sea level"
            if "source" in land:
                t += f"; water source about {land['source']:.0f} m"
            fig.text(.08, y, t + " (map data, not exact).", fontsize=9.2, color="#444")
            y -= .035
    fig.text(.08, y, "Before you buy", fontsize=13, fontweight="bold", color=GREEN)
    for t in ("Measure how much water the source gives in the driest month.", "Measure the real height from the water to the field.",
              "Ask the water office if you need a permit.", "Test the soil and the water quality.",
              "Get three written quotes, with warranty, installation and spare parts."):
        y -= .026
        fig.text(.08, y, "☐", fontsize=11)
        fig.text(.105, y, t, fontsize=10)
    _foot(fig)
    return fig


def _farm_page3(site, h):
    fig = Figure(figsize=(8.27, 11.69))
    fig.text(.08, .945, "Weather risks and what to do", fontsize=17, fontweight="bold", color=GREEN)
    fig.text(.08, .922, f"{site}  ·  {dt.date.today():%d %B %Y}", fontsize=10.5, color="#444")
    y = .885
    for line in i18n.tr(h["text"]).split("\n"):
        head, _, body = line.partition(": ")
        fig.text(.08, y, head, fontsize=10.5, fontweight="bold")
        w = textwrap.wrap(body[:1].upper() + body[1:], 105)
        fig.text(.08, y - .0085, "\n".join(w), fontsize=9.4, va="top", linespacing=1.4, color="#333")
        y -= .034 + .0155 * len(w)
    y -= .008
    fig.text(.08, y, "What to do, most urgent first", fontsize=13, fontweight="bold", color=GREEN)
    y -= .028
    for k in h["order"]:
        title, steps = hz.ACTIONS[k]
        w = [textwrap.wrap(i18n.tr(x), 104) for x in steps]
        need = .02 + .0152 * sum(len(x) for x in w)
        if y - need < .115:
            break
        fig.text(.08, y, title, fontsize=10.5, fontweight="bold")
        y -= .0075
        for x in w:
            fig.text(.08, y, "•", fontsize=9.4, va="top")
            fig.text(.10, y, "\n".join(x), fontsize=9.4, va="top", linespacing=1.4, color="#333")
            y -= .0152 * len(x)
        y -= .0155
    note = ("Forecast, wind history and climate models: Open-Meteo.com (CC BY 4.0). The forecast changes every day. Erosion is a simple "
            "score, not a measurement. Follow the official warnings of the national weather service.")
    fig.text(.08, .092, "\n".join(textwrap.wrap(note, 118)), fontsize=8.4, color="#555", va="top", linespacing=1.35)
    _foot(fig)
    return fig


def build_programme(info: dict, rows: list[dict], prog: list[dict], tot: dict, shapes: dict) -> bytes:
    low, high = (226 / 255, 238 / 255, 246 / 255), (16 / 255, 78 / 255, 122 / 255)
    crop = info["crop"].split(" (")[0]
    note = ("Planning estimate, not official government data. Climate: NASA POWER 2016–2025 at each district town, squares of about "
            "55 km; neighbouring districts can share one square, so dry valleys may look wetter than they are. River and groundwater supply, soil and land ownership are not included and need a field study. "
            f"Prices used: panels USD {info['prices'][0]:g}/kWp, pump USD {info['prices'][1]:g}/kW, storage USD {info['prices'][2]:g}/m³, "
            + (f"other costs USD {info['other']:g}/ha." if info["other"] else
               "with no drip pipes, boreholes, transport, installation or training.")
            + " District boundaries © OpenStreetMap contributors.")
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        fig = Figure(figsize=(8.27, 11.69))
        fig.text(.08, .945, "Solar irrigation programme, Malawi", fontsize=19, fontweight="bold", color=GREEN)
        fig.text(.08, .922, f"{crop}, {info['method'].lower()} irrigation, {info['plot']:g} ha for each farmer, "
                            f"water lifted {info['head']:g} m", fontsize=10.5, color="#444")
        for i, (a, b) in enumerate([("Farmers", f"{tot['Farmers']:,}"), ("Irrigated land", f"{tot['Hectares']:,.0f} ha"),
                                    ("Water a season", f"{tot['Water a season (m³)']:,} m³"),
                                    ("Solar panels", f"{tot['Solar panels (kWp)']:,.0f} kWp"),
                                    ("Budget", f"USD {tot['Budget (USD)']:,}"),
                                    ("Budget for each farmer", f"USD {tot['Budget (USD)'] / tot['Farmers']:,.0f}")]):
            x, y = .08 + .29 * (i % 3), .875 - .052 * (i // 3)
            fig.text(x, y, a, fontsize=9, color="#555")
            fig.text(x, y - .021, b, fontsize=13.5, fontweight="bold")
        ax = fig.add_axes([.08, .15, .84, .60])
        key, by = info["key"], {r["district"]: r for r in rows}
        lo, hi = min(r[key] for r in rows), max(r[key] for r in rows)
        chosen = {p["District"] for p in prog}
        for f in shapes["features"]:
            n, g = f["properties"]["name"], f["geometry"]
            t = .5 if hi <= lo else (by[n][key] - lo) / (hi - lo)
            for poly in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]):
                ax.fill(*zip(*[(c[0], c[1]) for c in poly[0]]), facecolor=[a + (b - a) * t for a, b in zip(low, high)],
                        edgecolor="#d9480f" if n in chosen else "white", lw=2.2 if n in chosen else .7,
                        zorder=3 if n in chosen else 2)
        drawn = {f["properties"]["name"] for f in shapes["features"]}
        for n, r in by.items():                 # small islands (Likoma) have no shape: draw a dot
            if n not in drawn:
                t = .5 if hi <= lo else (r[key] - lo) / (hi - lo)
                ax.plot(r["lon"], r["lat"], "o", ms=7, color=[a + (b - a) * t for a, b in zip(low, high)],
                        mec="#d9480f" if n in chosen else "#888", mew=2 if n in chosen else .7, zorder=4)
        for n in chosen:
            ax.annotate(n, (by[n]["lon"], by[n]["lat"] - (0 if n in drawn else .2)), fontsize=8, ha="center", zorder=5,
                        bbox={"fc": "white", "ec": "none", "alpha": .8, "pad": 1})
        ax.set_aspect(1 / math.cos(math.radians(13.3)))
        ax.set_axis_off()
        fig.text(.08, .735, info["metric"], fontsize=9.5, fontweight="bold")
        fig.text(.08, .717, f"light = {lo:,}   dark = {hi:,}", fontsize=8.8, color="#555")
        fig.text(.08, .701, "orange line = in the programme", fontsize=8.8, color="#d9480f")
        fig.text(.08, .135, "\n".join(textwrap.wrap(note, 115)), fontsize=8.4, color="#555", va="top", linespacing=1.35)
        _foot(fig)
        pdf.savefig(fig)

        fig = Figure(figsize=(8.27, 11.69))
        fig.text(.08, .945, "Districts in the programme", fontsize=15, fontweight="bold", color=GREEN)
        xs = [(.08, "left"), (.32, "right"), (.46, "right"), (.64, "right"), (.77, "right"), (.92, "right")]
        _table(fig, .915, ["District", "Farmers", "Hectares", "Water a season", "Panels", "Budget"],
               [(p["District"], f"{p['Farmers']:,}", f"{p['Hectares']:,.0f}", f"{p['Water a season (m³)']:,} m³",
                 f"{p['Solar panels (kWp)']:,.0f} kWp", f"USD {p['Budget (USD)']:,}") for p in prog], xs, step=.0245)
        top = .945
        if len(prog) <= 4:                      # short list: both tables fit on one page
            top = .86 - .0245 * len(prog)
        else:
            _foot(fig)
            pdf.savefig(fig)
            fig = Figure(figsize=(8.27, 11.69))
        fig.text(.08, top, "All districts, for 1 hectare", fontsize=15, fontweight="bold", color=GREEN)
        xs = [(.08, "left"), (.30, "right"), (.44, "right"), (.58, "right"), (.77, "right"), (.92, "right")]
        _table(fig, top - .03, ["District", "Rain a year", "Driest year", "Dry months", "Water a season", "Panels"],
               [(r["district"], f"{r['rain']:,} mm", f"{r['worst_year']:,} mm", r["dry"], f"{r['water_ha']:,} m³",
                 f"{r['pv_ha']:.1f} kWp") for r in sorted(rows, key=lambda r: -r["water_ha"])], xs, step=.0245)
        _foot(fig)
        pdf.savefig(fig)
    return buf.getvalue()