"""One map of all chosen countries (every sector or area in its colour), and the PDF report of the comparison."""
from __future__ import annotations

import datetime as dt
import io

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.collections import PolyCollection
from matplotlib.figure import Figure
from matplotlib.patches import Patch

import areas
import i18n
import map_view as mv
import observatory as ob
import risk_maps as rm
from minigrid_pdf import A4, GREEN, _clean, _foot, _head, _table, _wrap

i18n.figures()
LAYERS = (mv.FIRST, mv.RAIN3, mv.GREEN, mv.CROP_MAP, mv.FLOOD, *mv.RISK, mv.RAIN, mv.TEMP)
RED, AMBER = "#b3261e", "#d98a00"


def _rings(code: str) -> list:
    g = rm.light_shapes()[code]
    return [p[0] for p in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]])]


def draw(fig, rect, names, what: str, crop: str = "", here: tuple | None = None) -> dict[str, float]:
    """The map in this part of the figure; returns {class: share of the seen land in %}."""
    ax = fig.add_axes(rect)
    grey, total, seen = "#8b949c", {}, 0.0
    first, box = None, [180.0, 90.0, -180.0, -90.0]
    for n, name in enumerate(names):
        x, km = mv.layer(name, what, crop), ob.sizes(name)
        first = first or x
        colour = ["#%02x%02x%02x" % tuple(c) for c in x["colours"]]
        rings, fill = [], []
        for c, k in x["class"].items():
            got = _rings(c)
            rings += got
            fill += [grey if k is None else colour[k]] * len(got)
            if k is not None:
                total[k] = total.get(k, 0) + km[c]
                seen += km[c]
            b = areas.index()[c]["box"]
            box = [min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3])]
        ax.add_collection(PolyCollection(rings, facecolors="none", edgecolors="#10202b", linewidths=1.8, zorder=2 * n + 1))       # the inner half is covered by the fills: only the border of the country stays
        ax.add_collection(PolyCollection(rings, facecolors=fill, edgecolors=fill, linewidths=.25, zorder=2 * n + 2))
    for name in names:
        km = ob.sizes(name)
        land = sum(km.values())
        lat, lon = (sum(areas.index()[c]["at"][i] * w for c, w in km.items()) / land for i in (0, 1))
        ax.text(lon, lat, i18n.tr(name), fontsize=8, fontweight="bold", ha="center", va="center", color="#111", zorder=99, bbox={"boxstyle": "round,pad=.2", "fc": "#ffffffcc", "ec": "none"})
    if here:
        ax.plot([here[1]], [here[0]], marker="*", ms=13, mfc="#ffd400", mec="#111", zorder=100)
    pad = max(box[2] - box[0], box[3] - box[1]) * .02
    ax.set(xlim=(box[0] - pad, box[2] + pad), ylim=(box[1] - pad, box[3] + pad), aspect="equal")
    ax.axis("off")
    out = {i18n.tr(k): 100 * total.get(i, 0) / seen if seen else 0.0 for i, k in enumerate(first["names"])}
    ax.legend(handles=[Patch(fc="#%02x%02x%02x" % tuple(c), ec="#555", lw=.5, label=f"{k}: {v:.0f} %") for c, (k, v) in zip(first["colours"], out.items())] + [Patch(fc=grey, ec="#555", lw=.5, label=i18n.tr("No value"))],
              loc="lower right", fontsize=8, title=i18n.tr("Share of the land"), title_fontsize=8, framealpha=.95)
    return out


def picture(names, what: str, crop: str = "", here: tuple | None = None) -> tuple[bytes, dict[str, float]]:
    fig = Figure(figsize=(9, 9.6), facecolor="white")
    out = draw(fig, (.01, .01, .98, .98), names, what, crop, here)
    b = io.BytesIO()
    fig.savefig(b, format="png", dpi=110)
    return b.getvalue(), out


def report(names, crop: str, place: str, twins: list[dict]) -> bytes:
    pages = []
    sub = f"{', '.join(i18n.tr(n) for n in names)}"
    sub = _clean(sub if len(sub) < 60 else f"{len(names)} {i18n.tr('countries')}") + f"  ·  {dt.date.today():%Y-%m-%d}"

    def new(title):
        f = Figure(figsize=A4)
        _head(f, title, sub)
        pages.append(f)
        return f
    f, y = new("Countries side by side"), .885
    for state, what, why, nxt in ob.findings(names):
        f.text(.08, y, "●", color={"good": GREEN, "look": AMBER, "bad": RED}[state], fontsize=9)
        y = _wrap(f, .1, y, what, 92, size=9.4, color="#111", step=.015)
        y = _wrap(f, .1, y, i18n.tr(why) + " " + i18n.tr("Next") + ": " + i18n.tr(nxt), 104, size=8.4, color="#555", step=.0135) - .008
    keys = [k for k in ob.METRICS if k != "km2"]
    for part in (keys[:7], keys[7:]):
        y -= .034
        for i, k in enumerate(part):                        # long names: turned into short lines over the columns
            for j, line in enumerate(_lines(i18n.tr(ob.METRICS[k][0]), 15)[::-1]):
                f.text(.31 + .1017 * i, y + .0105 * j, line, fontsize=6.6, ha="right", fontweight="bold", color="#333")
        y = _table(f, y - .001, [""] * 8, [[i18n.tr(n), *(ob.number(k, ob.country(n)["values"][k]) for k in part)] for n in names], [(.08, "left"), *((.31 + .1017 * i, "right") for i in range(7))], step=.0172, size=7.8) - .03
    f = new("Where to look first")
    draw(f, (.08, .2, .84, .69), names, mv.FIRST)
    _wrap(f, .08, .18, mv.INFO[mv.FIRST][2] + " " + mv.INFO[mv.FIRST][3], 110, size=8.6)
    f.text(.08, .15, _clean(f"{i18n.tr('Source')}: {i18n.tr(mv.INFO[mv.FIRST][1])}. {mv.dates(names[0], mv.FIRST)}"), fontsize=8, color="#666")
    f = new(f"{i18n.tr('One crop in all countries')}: {i18n.tr(crop)}")
    draw(f, (.08, .42, .84, .47), names, mv.CROP_MAP, crop)
    rows = [[i18n.tr(r["country"]), f"{r['good']:.0f} %", f"{r['km2']:,.0f}", months(r["months"]), i18n.tr(r["why"]) or "–"] for r in ob.crop(crop) if r["country"] in names]
    _table(f, .385, ["Country", "Good land", "km²", "Best planting months", "What limits it elsewhere"], rows, [(.08, "left"), (.34, "right"), (.47, "right"), (.52, "left"), (.72, "left")], step=.02, size=8.6)
    if twins:
        f = new("Places like mine")
        y = _wrap(f, .08, .885, i18n.tr(f"Places in other countries that are most like {place}, by climate, height, slope and soil."), 100, size=9.6) - .03
        rows = [[f"{areas.info(r['code'])['sector']}, {areas.info(r['code'])['district']}"[:44], ALIKE[ob.alike(r["distance"])], f"{r['rain']:,.0f}", f"{r['temp']:.1f}", f"{r['height']:,}", f"{r['slope']:.0f}", f"{r['ph']:.1f}" if r["ph"] else "–"] for r in twins]
        y = _table(f, y, ["Place", "How alike", "Rain (mm)", "°C", "Height (m)", "Slope (%)", "pH"], rows, [(.08, "left"), (.4, "left"), (.61, "right"), (.67, "right"), (.78, "right"), (.875, "right"), (.92, "right")], step=.022, size=8.6) - .03
    else:
        y = new("Sources and limits") and .885
    for t in (*ob.LIMITS, rm.SOURCE, " ".join(str(i18n.tr(areas.SOURCES[n])) for n in names)):
        y = _wrap(pages[-1], .08, y, "• " + str(i18n.tr(t)), 116, size=8.2, step=.0135) - .004
    b = io.BytesIO()
    with PdfPages(b) as pdf:
        for i, p in enumerate(pages, 1):
            _foot(p, i)
            pdf.savefig(p)
    return b.getvalue()


ALIKE = ("Very alike", "Alike", "Only partly")


def months(ms) -> str:
    return ", ".join(i18n.tr(rm.MON[m]) for m in ms) or "–"


def _lines(text: str, width: int) -> list[str]:
    import textwrap
    return textwrap.wrap(text, width)
