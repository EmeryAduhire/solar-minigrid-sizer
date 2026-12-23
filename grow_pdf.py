"""The paper for the farmer (A4): the answer, the money, the work with dates and what to buy. A long list goes on a second page."""
import io

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

import grow
import i18n
import measure_map
from minigrid_pdf import A4, GREEN, ORANGE, _foot, _head, _rows, _wrap

WORD = {"yes": ("Yes, you can plant it", GREEN), "careful": ("Be careful", ORANGE), "no": ("No, not like this", "#b3261e")}


def build(x: dict, cur: str, fx: float, here: str, why: list[str], change: list[str], selling: list[str]) -> bytes:
    fig, t = Figure(figsize=A4), i18n.tr
    _head(fig, t(x["crop"]), f"{measure_map.size_text(x['area_m2'])}  ·  {here}")
    word, colour = WORD[x["answer"]]
    fig.text(.08, .875, t(word), fontsize=22, fontweight="bold", color=colour)
    y = .85
    for line in [*why, *change]:
        y = _wrap(fig, .08, y, line, 88, size=11, step=.019)
    y = _rows(fig, y, [("Money you need", f"{cur} {x['cost']:,.0f}"), (grow.result(x, "usual")[0], f"{cur} {abs(x['usual']):,.0f}  ({x['kg'] * grow.USUAL:,.0f} kg)"),
                       (grow.result(x, "good")[0], f"{cur} {abs(x['good']):,.0f}  ({x['kg']:,.0f} kg)"), ("Plant from", f"{x['plant']:%d %b %Y}"), ("Harvest from", f"{x['harvest']:%d %b %Y}")], step=.026, size=11.5)

    def title(words: str, y: float) -> float:
        fig.text(.08, y - .035, t(words), fontsize=14, fontweight="bold", color=GREEN)
        return y - .06
    y = title("What to do and when", y)
    for j in grow.steps(x):
        fig.text(.08, y, f"{j['date']:%d %b %Y}", fontsize=9.6, fontweight="bold")
        y = _wrap(fig, .24, y, (f"{t(j['do'])}: " if j["do"] else "") + t(j["what"]) + (f" – {t(j['amount'])}" if j["amount"] else ""), 82, size=9.6, step=.0165)
    pages, buy = [fig], grow.shopping(x, fx)
    if y - .06 - .0165 * len(buy) < .14:                    # it would run into the foot of the page
        fig, y = Figure(figsize=A4), .95
        pages.append(fig)
    y = title("What to buy", y)
    for r in buy:
        fig.text(.92, y, f"{cur} {r['cost']:,.0f}", fontsize=9.6, ha="right")
        y = _wrap(fig, .08, y, f"{t(r['what'])}: {r['qty']:,g} {t(r['unit'])}", 84, size=9.6, step=.0165)
    y -= .012
    for line in [*selling, "Spray only when you see the pest or disease, and follow the label of the product.", "This is a plan, not a promise. Ask the agronomist of your sector before you spend much money."]:
        y = _wrap(fig, .08, y, line, 105, size=9, step=.0155, color="#555")
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        for i, f in enumerate(pages, 1):
            _foot(f, i)
            pdf.savefig(f)
    return buf.getvalue()
