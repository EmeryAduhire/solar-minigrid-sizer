"""A quotation or an invoice as PDF (A4)."""
from __future__ import annotations

import io
import textwrap

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

import customers as cu
import i18n
from minigrid_pdf import A4, GREEN, GREY, _clean, _foot, _wrap

i18n.figures()
ROWS = 24                                                   # text lines of the table on one page


def _amount(x: float, currency: str) -> str:
    return f"{x:,.0f}" if currency in cu.WHOLE else f"{x:,.2f}"


def _qty(x: float) -> str:
    return f"{x:,.2f}".rstrip("0").rstrip(".")


def _cut(text: str, width: int, most: int) -> list[str]:
    return [y for part in str(text).splitlines() for y in textwrap.wrap(_clean(part), width)][:most]


def _exact(f: Figure, x: float, y: float, text: str, **more) -> None:
    """Words typed by the seller: never translated, because they are part of the offer."""
    getattr(Figure.text, "__wrapped__", Figure.text)(f, x, y, text, **more)


def build(d: dict) -> bytes:
    t, c = cu.total(d), d["currency"]
    parts, page, used = [], [], 0
    for x, amount in zip(d["lines"], t["lines"]):
        words = _cut(x["what"], 46, 5) or ["–"]
        if page and used + len(words) > ROWS:
            parts.append(page)
            page, used = [], 0
        page.append((words, x, amount))
        used += len(words)
    parts.append(page)
    b = io.BytesIO()
    with PdfPages(b) as pdf:
        for n, rows in enumerate(parts, 1):
            pdf.savefig(_page(d, t, c, rows, n, n == len(parts)))
    return b.getvalue()


def _page(d: dict, t: dict, c: str, rows: list, n: int, last: bool) -> Figure:
    f = Figure(figsize=A4)
    f.text(.08, .945, i18n.tr(d["type"]), fontsize=22, fontweight="bold", color=GREEN)
    f.text(.92, .95, d["number"] or i18n.tr("Draft"), fontsize=14, fontweight="bold", ha="right")
    f.text(.92, .93, f"{i18n.tr('Date')}: {d['date']}", fontsize=9.5, ha="right", color="#444")
    f.text(.92, .914, f"{i18n.tr('Good until' if d['type'] == cu.QUOTE else 'Pay before')}: {d['due']}", fontsize=9.5, ha="right", color="#444")
    if d["state"] in ("Draft", "Cancelled", "Refused"):
        f.text(.5, .5, i18n.tr(d["state"]).upper(), fontsize=80, color="#d8d8d8", rotation=40, ha="center", va="center", zorder=0)
    for x, title, text in ((.08, "Seller", d["seller"]), (.52, "Customer", d["buyer"])):
        f.text(x, .88, i18n.tr(title), fontsize=9, color=GREY)
        for i, line in enumerate(_cut(text, 46, 5)):
            _exact(f, x, .862 - .0165 * i, line, fontsize=10, fontweight="bold" if i == 0 else "normal")
    y, xs = .755, ((.08, "left"), (.55, "right"), (.64, "right"), (.78, "right"), (.92, "right"))
    for (x, ha), name in zip(xs, ("What", "Quantity", "Unit", "Price for one", f"{i18n.tr('Amount')} ({c})")):
        f.text(x, y, i18n.title(name), fontsize=9, fontweight="bold", ha=ha, color="#333")
    f.add_artist(Line2D([.08, .92], [y - .008] * 2, color=GREEN, lw=1.4))
    y -= .027
    for words, x, amount in rows:
        for (px, ha), v in zip((xs[1], *xs[3:]), (_qty(x["qty"]), _amount(x["price"], c), _amount(amount, c))):
            f.text(px, y, i18n.tr(v), fontsize=9.4, ha=ha)
        _exact(f, *(xs[2][0], y), _clean(x["unit"])[:12], fontsize=9.4, ha="right")
        for w in words:
            _exact(f, .08, y, w, fontsize=9.4)
            y -= .0165
        f.add_artist(Line2D([.08, .92], [y + .0075] * 2, color="#ddd", lw=.6))
        y -= .005
    if last:
        y -= .012
        for name, v, bold in (("Without tax", t["net"], False), (f"{i18n.tr('Tax')} ({_qty(d['tax'])} %)", t["tax"], False), ("Total", t["all"], True)):
            f.text(.72, y, i18n.tr(name), fontsize=10.5 if bold else 9.6, ha="right", fontweight="bold" if bold else "normal")
            f.text(.92, y, f"{_amount(v, c)} {c}", fontsize=10.5 if bold else 9.6, ha="right", fontweight="bold" if bold else "normal")
            y -= .02
        y -= .012
        if d["note"]:
            f.text(.08, y, i18n.tr("Notes and conditions"), fontsize=9, color=GREY)
            y -= .018
            for line in _cut(d["note"], 100, 12):
                _exact(f, .08, y, line, fontsize=9.2, color="#333")
                y -= .0165
            y -= .01
        if d["type"] == cu.INVOICE:
            _wrap(f, .08, max(y, .075), "This document is not an official tax receipt (in Rwanda: EBM). The app takes no payment.", 110, size=8.2, color="#666")
    _foot(f, n)
    return f
