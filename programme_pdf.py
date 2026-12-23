"""PDF donor report (A4) of a programme: summary, map, people, results, activities, money, satellite, photos, how it is counted."""
from __future__ import annotations

import base64
import datetime as dt
import io
import math

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.collections import PolyCollection
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle

import areas
import i18n
import programme as pg
from minigrid_pdf import A4, BLUE, GREEN, _clean, _foot, _head, _rows, _table, _wrap

i18n.figures()
RED, AMBER, GREY = "#b3261e", "#d98a00", "#777"
COLOUR = {"Done": GREEN, "Running": BLUE, "Planned": "#888", "Late": RED, "Should have started": AMBER, **dict(zip(pg.STATES, (GREEN, BLUE, AMBER, "#888")))}


def _num(x) -> str:
    return "–" if x is None else f"{x:,.0f}" if abs(x) >= 100 or x == int(x) else f"{x:,.2f}"


def _short(x, n: int) -> str:
    x = _clean(i18n.tr(str(x or "–")))
    return x if len(x) <= n else x[:n - 1] + "…"


def _title(fig, y, words) -> None:
    fig.text(.08, y, words, fontsize=12.5, fontweight="bold", color=GREEN)


def _bar(fig, y, share, colour, left=.08, width=.84) -> None:
    fig.add_artist(Rectangle((left, y), width, .0065, color="#e6e6e6", lw=0))
    fig.add_artist(Rectangle((left, y), width * min(max(share or 0, 0), 1), .0065, color=colour, lw=0))


class _Pages:
    """Pages with the same head; a new one begins when there is no room."""
    def __init__(self, sub: str):
        self.sub, self.all, self.y = sub, [], 0.0

    def new(self, title: str):
        self.title, self.fig, self.y = title, Figure(figsize=A4), .885
        _head(self.fig, title, self.sub)
        self.all.append(self.fig)
        return self.fig

    def room(self, need: float):
        if self.y - need < .085:
            self.new(self.title)
        return self.fig


def build(book: dict, today: dt.date, counted) -> bytes:
    a = book["about"]
    p = _Pages(_short(" · ".join(x for x in (a["name"], a["owner"]) if x), 95))
    _summary(p, book, today)
    _where(p, book)
    if book["targets"]:
        _results(p, book, today)
    if book["work"] or book["budget"]:
        _work(p, book, today)
    x = pg.satellite(book)
    if x:
        _satellite(p, x)
    if book["photos"]:
        _photos(p, book)
    p.new("How the numbers are counted")
    for t in counted:
        p.y = _wrap(p.fig, .08, p.y, "• " + str(i18n.tr(t)), 100, size=9.4) - .008
    p.y = _wrap(p.fig, .08, p.y, "• " + str(i18n.tr("Borders of districts and sectors: open data, see the page Insight maps. They are not a legal border.")), 100, size=9.4)
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        for i, f in enumerate(p.all, 1):
            if a["example"]:
                f.text(.92, .972, "EXAMPLE: all numbers are invented", fontsize=9, color=RED, ha="right", fontweight="bold")
            _foot(f, i)
            pdf.savefig(f)
    return buf.getvalue()


def _summary(p: _Pages, book: dict, today: dt.date) -> None:
    a, n, m, res = book["about"], pg.people(book), pg.money(book, today), pg.results(book, today)
    f, time, share = p.new("Donor report"), pg.time_share(book, today), pg.work_share(book)
    if a["goal"]:
        p.y = _wrap(f, .08, p.y, a["goal"], 88, size=10.6, color="#222") - .004
    rows = [("Donor", a["donor"] or "–"), ("First and last day", f"{a['start'] or '–'} / {a['end'] or '–'}"), ("Report until", today.isoformat()), ("Places", str(len(book["places"]))), ("People at the meetings", f"{n['seats']:,.0f}"), ("Different people, at least", f"{n['least']:,.0f}"),
            ("Women", f"{n['women']:,.0f} ({100 * n['share']:.0f} %)" if n["share"] is not None else "–"), ("Of them under 30", f"{n['young']:,.0f}"), ("Of them with a disability", f"{n['disabled']:,.0f}"),
            ("Time passed", f"{100 * time:.0f} %" if time is not None else "–"), ("Work done", f"{100 * share:.0f} %" if share is not None else "–"), ("Money spent", f"{m['spent']:,.0f} / {m['plan']:,.0f} {a['money']}" + (f" ({100 * m['share']:.0f} %)" if m["share"] is not None else "")),
            ("Results reached", f"{sum(r['state'] == pg.STATES[0] for r in res)} / {len(res)}")]
    p.y = _rows(f, p.y, [(k, _short(v, 60)) for k, v in rows], step=.0225, size=9.8) - .035
    if a["story"].strip():
        _title(p.room(.08), p.y, "In the words of the organisation")
        p.y -= .022
        for part in a["story"].splitlines():
            while part:
                p.room(.03)
                cut = part if len(part) <= 700 else part[:part.rfind(" ", 0, 700) + 1 or 700]
                p.y = _wrap(p.fig, .08, p.y, cut, 100, size=9.4) - .004
                part = part[len(cut):]
        p.y -= .015
    _title(p.room(.09), p.y, "What needs attention")
    p.y -= .022
    for state, what, why, nxt in pg.checks(book, today):
        f = p.room(.055)
        f.text(.08, p.y, "●", color={"good": GREEN, "look": AMBER, "bad": RED}[state], fontsize=9)
        y = _wrap(f, .1, p.y, what, 96, size=9, color="#111", step=.0145)
        p.y = _wrap(f, .1, y, f"{i18n.tr('Next')}: {i18n.tr(nxt)}", 104, size=8.4, color="#555", step=.0135) - .006


def _outlines(code: str) -> list:
    g = areas.shape(code) or {}
    return [q[0] for q in (g.get("coordinates") or [])] if g.get("type") == "MultiPolygon" else [g["coordinates"][0]] if g.get("type") == "Polygon" else []


def _where(p: _Pages, book: dict) -> None:
    f, n = p.new("Where the programme works"), pg.people(book)
    by, mine = {r["place"]: r for r in n["by_place"]}, pg.codes(book)
    at = [x for x in book["places"] if x["lat"] is not None and x["lon"] is not None]
    if at:
        ax = f.add_axes((.08, .5, .84, .39))
        near = {areas.info(c)["district"] for c in mine}
        rest = [r for d in list(near)[:8] for c in areas.districts()[d].values() if c not in mine for r in _outlines(c)]
        ax.add_collection(PolyCollection(rest, facecolors="#f4f4f1", edgecolors="#c9c9c4", linewidths=.5))
        ax.add_collection(PolyCollection([r for c in mine for r in _outlines(c)], facecolors="#cfe8d2", edgecolors=GREEN, linewidths=1.1))
        for x in at:
            r = by.get(x["name"]) or {"women": 0, "men": 0}
            k = r["women"] + r["men"]
            ax.scatter([x["lon"]], [x["lat"]], s=26 + min(k, 400) * .7, color=BLUE if k else "#999", edgecolors="white", linewidths=1.2, zorder=3)
            if len(at) <= 25:
                ax.annotate(_short(x["name"], 24), (x["lon"], x["lat"]), xytext=(7, 6), textcoords="offset points", fontsize=8, zorder=4)
        pts = [q for c in mine for r in _outlines(c) for q in r] + [(x["lon"], x["lat"]) for x in at]
        lo, hi, bo, to = min(q[0] for q in pts), max(q[0] for q in pts), min(q[1] for q in pts), max(q[1] for q in pts)
        pad = max(hi - lo, to - bo, .02) * .12
        ax.set(xlim=(lo - pad, hi + pad), ylim=(bo - pad, to + pad))
        ax.set_aspect(1 / math.cos(math.radians((bo + to) / 2)), adjustable="datalim")
        ax.tick_params(labelsize=7, colors=GREY)
        ax.ticklabel_format(useOffset=False)
        for q in ax.spines.values():
            q.set_color("#ccc")
        p.y = _wrap(f, .08, .468, "Green: areas of the programme. Blue circles: places with meetings, larger = more people. Grey circles: no meeting yet. A place without an exact position is shown in the middle of its area.", 112, size=8.4, step=.014) - .02
    rows = [[_short(x["name"], 34), f"{r['meetings']}", f"{r['women']:,.0f}", f"{r['men']:,.0f}", f"{r['least']:,.0f}"] for x in book["places"] for r in [by.get(x["name"]) or {"meetings": 0, "women": 0, "men": 0, "least": 0}]]
    _long_table(p, "People by place", ["Place", "Meetings", "Women", "Men", "Different people, at least"], rows, [(.08, "left"), (.42, "right"), (.52, "right"), (.61, "right"), (.92, "right")])


def _long_table(p: _Pages, title: str, cols, rows, xs, size=9.0) -> None:
    while rows:
        p.room(.09)
        n = max(int((p.y - .035 - .085) / .021), 1)
        _title(p.fig, p.y, title)
        p.y = _table(p.fig, p.y - .032, cols, rows[:n], xs, step=.021, size=size) - .035
        rows = rows[n:]


def _results(p: _Pages, book: dict, today: dt.date) -> None:
    p.new("Results")
    for r in pg.results(book, today):
        f, c = p.room(.06), COLOUR[r["state"]]
        f.text(.08, p.y, _short(r["name"], 62), fontsize=10, fontweight="bold")
        f.text(.92, p.y, i18n.tr(r["state"]) + (f"  {100 * r['share']:.0f} %" if r["share"] is not None else ""), fontsize=9.4, fontweight="bold", ha="right", color=c)
        f.text(.08, p.y - .016, _short(i18n.tr(f"Start {_num(r['base'] or 0)}, now {_num(r['now'])}, goal {_num(r['goal'])}") + (f" ({r['unit']})" if r["unit"] else "") + (f" · {i18n.tr('Last report')}: {r['last']}" if r["last"] else ""), 110), fontsize=8.8, color="#444")
        _bar(f, p.y - .029, r["share"], c)
        p.y -= .057


def _work(p: _Pages, book: dict, today: dt.date) -> None:
    p.new("Activities and money")
    if book["work"]:
        _title(p.fig, p.y, "Activities")
        p.y -= .026
    for r in pg.work(book, today):
        f, c = p.room(.05), COLOUR[r["state"]]
        f.text(.08, p.y, _short(r["what"], 62) + (f"  ({_short(r['place'], 24)})" if r["place"] else ""), fontsize=9.4, fontweight="bold")
        f.text(.92, p.y, f"{i18n.tr(r['state'])}  {r['done']:.0f} %", fontsize=9, fontweight="bold", ha="right", color=c)
        f.text(.08, p.y - .0145, f"{r['start'] or '–'} / {r['end'] or '–'}", fontsize=8.4, color="#555")
        _bar(f, p.y - .026, r["done"] / 100, c)
        p.y -= .047
    m, cur = pg.money(book, today), book["about"]["money"]
    if m["rows"]:
        p.y -= .015
        rows = [[_short(r["line"], 40), f"{r['plan']:,.0f}", f"{r['spent']:,.0f}", f"{r['left']:,.0f}", f"{100 * r['share']:.0f} %" if r["share"] is not None else "–"] for r in m["rows"]]
        if m["other"]:
            rows.append(["Without a budget line", "–", f"{m['other']:,.0f}", "–", "–"])
        rows.append(["TOTAL", f"{m['plan']:,.0f}", f"{m['spent']:,.0f}", f"{m['left']:,.0f}", f"{100 * m['share']:.0f} %" if m["share"] is not None else "–"])
        _long_table(p, f"{i18n.tr('Money')} ({_short(cur, 6)})", ["Budget line", "Planned amount", "Spent", "Left", "Spent (%)"], rows, [(.08, "left"), (.49, "right"), (.63, "right"), (.77, "right"), (.92, "right")])


def _satellite(p: _Pages, x: dict) -> None:
    f = p.new("Seen from the satellite")
    p.y = _wrap(f, .08, p.y, "Greenness (NDVI) of the areas of the programme before and after its start, compared with similar areas in the same country.", 100, size=9.6) - .004
    p.y = _rows(f, p.y, [("Years before / after the start", f"{', '.join(map(str, x['years_before']))} / {', '.join(map(str, x['years_after']))}"), ("Change in the project places", f"{x['project']:+.3f}"), ("Change in similar places", f"{x['similar']:+.3f}"), ("Difference", f"{x['difference']:+.3f}"), ("Usual difference (±)", f"{x['usual']:.3f}"),
                         ("Places compared", f"{x['areas']} / {x['compared']}")]) - .035
    word = "No clear effect" if not x["clear"] else "The project places became greener than similar places" if x["difference"] > 0 else "The project places became less green than similar places"
    f.text(.08, p.y, word, fontsize=11.5, fontweight="bold", color=GREY if not x["clear"] else GREEN if x["difference"] > 0 else RED)
    p.y = _wrap(f, .08, p.y - .026, "A first signal, not a proof. Whole areas are compared: a project on a few small fields cannot be seen here. Forest and grass count too.", 100, size=9.4) - .006
    import insight as ins
    _wrap(f, .08, p.y, ins.SOURCE, 112, size=8.2, color="#666", step=.0145)


def _photos(p: _Pages, book: dict) -> None:
    from PIL import Image
    for i, x in enumerate(book["photos"]):
        k = i % 6
        if not k:
            f = p.new("Photos")
        left, top = .08 + .43 * (k % 2), .89 - .275 * (k // 2)
        ax = f.add_axes((left, top - .21, .41, .21))
        ax.imshow(Image.open(io.BytesIO(base64.b64decode(x["jpg"]))))
        ax.set_anchor("NW")
        ax.axis("off")
        f.text(left, top - .225, _short(" · ".join(t for t in (x["place"], x["date"]) if t), 50), fontsize=8.6, fontweight="bold")
        f.text(left, top - .239, _short(x["words"] or "–", 58), fontsize=8.4, color="#444")
        f.text(left, top - .252, f"{x['lat']:.5f}, {x['lon']:.5f}" if x["lat"] is not None else i18n.tr("no position in the photo"), fontsize=7.8, color=GREY)
    f.add_artist(Line2D([.08, .92], [.075] * 2, color="#ddd", lw=.6))
