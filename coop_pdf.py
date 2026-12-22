"""PDF (A4): cooperative report. Members' names and accounts are printed only when asked for."""
import datetime as dt
import io

from matplotlib.backends.backend_pdf import PdfPages

import coop
from manage_pdf import _Doc, _cut
from minigrid_pdf import BLUE, GREEN, ORANGE, _clean, _foot, _rows


def build(book: dict, est: list[dict], linked: dict | None, today: dt.date, names: bool = False) -> bytes:
    c = book["coop"]
    cur = c.get("currency") or ""
    m = lambda v: f"{cur} {v:,.0f}"                                            # noqa: E731
    place = ", ".join(x for x in (c.get("sector"), c.get("district")) if x)
    doc = _Doc("  ·  ".join(x for x in (_cut(c.get("name"), 60), place, f"{today:%d %b %Y}") if x))
    t = coop.totals(book, est, linked)

    T = "Cooperative report"
    fig = doc.page(T)
    if c.get("name", "").startswith("DEMO"):
        fig.text(.08, doc.y, "DEMO cooperative: example data, not real people or records.", fontsize=10, color=ORANGE, fontweight="bold")
        doc.y -= .022
    if c.get("chair"):
        fig.text(.08, doc.y, _clean(f"Chairperson: {c['chair']}"), fontsize=10)
        doc.y -= .01
    doc.y = _rows(fig, doc.y, [
        ("Active members", f"{t['members']}"), ("Members with crops in this report", f"{t['growing']}"),
        ("Land planted", f"{t['ha']:,.2f} ha"), ("Harvest expected (estimate)", f"{t['expected_kg']:,.0f} kg"),
        ("Produce delivered so far", f"{t['delivered_kg']:,.0f} kg"), ("Paid for inputs", m(t["inputs_cost"])),
        ("Cooperative still owes members", m(t["coop_owes"])), ("Members still owe cooperative", m(t["members_owe"]))],
        step=.023, size=9.8)

    crops = coop.by_crop(book, est)
    if crops:
        top = crops[:10]
        doc.y -= .23
        ax = doc.fig.add_axes([.12, doc.y, .8, .18])
        x = range(len(top))
        ax.bar([i - .2 for i in x], [r["Expected (kg)"] for r in top], .4, color=BLUE, label="Expected")
        ax.bar([i + .2 for i in x], [r["Delivered (kg)"] for r in top], .4, color=GREEN, label="Delivered")
        ax.set_xticks(list(x), [_clean(_cut(r["Crop"], 14) + "\n" + _cut(r["Season"], 14)) for r in top], fontsize=7)
        ax.tick_params(axis="y", labelsize=7.5)
        ax.set_ylabel("kg", fontsize=8)
        ax.legend(fontsize=8, frameon=False)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        doc.y -= .045
        doc.heading("Harvest by crop", T)
        doc.table(["Season", "Crop", "Members", "ha", "Expected kg", "Delivered kg"],
                  [(_cut(r["Season"], 18), _cut(r["Crop"], 30), r["Members"], f"{r['Area (ha)']:.2f}", f"{r['Expected (kg)']:,}",
                    f"{r['Delivered (kg)']:,}") for r in crops],
                  [(.08, "left"), (.25, "left"), (.6, "right"), (.68, "right"), (.8, "right"), (.92, "right")], T)
        app = sum(r["Expected (kg)"] for r in est if r["From"] == coop.APP)
        share = f"{100 * app / t['expected_kg']:.0f}%" if t["expected_kg"] else "0%"
        doc.text(f"Expected harvest = planted area x yield, an estimate and not a promise. {share} of it comes from members' own farm "
                 "records in the app; the rest was written by the cooperative, with typical yields where no yield was given.", T, 8)

    inp = coop.inputs(book)
    if inp:
        doc.heading("Inputs", T)
        doc.table(["Item", "Received", "Given out", "Left", "Members served"],
                  [(_cut(r["Item"], 40), f"{r['Received']:,g} {_cut(r['Unit'], 8)}", f"{r['Given out']:,g}", f"{r['Left']:,g}",
                    r["Members served"]) for r in inp],
                  [(.08, "left"), (.54, "right"), (.66, "right"), (.77, "right"), (.92, "right")], T)
    if names:
        T = "Members and accounts"
        doc.page(T)
        doc.table(["Member", "Inputs taken", "Repaid", "Delivered kg", "Value", "Paid", "Balance"],
                  [(_cut(r["Member"], 30), f"{r['Inputs taken']:,}", f"{r['Inputs repaid']:,}", f"{r['Delivered (kg)']:,}",
                    f"{r['Produce value']:,}", f"{r['Paid to member']:,}", f"{r['Balance']:,}") for r in coop.accounts(book)],
                  [(.08, "left"), (.43, "right"), (.52, "right"), (.63, "right"), (.73, "right"), (.82, "right"), (.92, "right")], T)
        doc.text(f"Money in {cur}. Balance: plus = the cooperative owes the member; minus = the member owes the cooperative.", T, 8)

    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        for i, fg in enumerate(doc.pages, 1):
            _foot(fg, i)
            pdf.savefig(fg)
    return buf.getvalue()
