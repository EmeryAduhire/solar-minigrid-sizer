"""Drawings of an irrigation design (irrigation.py): the plan as a picture, the plan as a DXF file for AutoCAD, and the pump curve."""
from __future__ import annotations

import io

from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle

import i18n
import irrigation as ir

i18n.figures()

MAIN, SUB, LINE, VALVE, FIELD = "#1f5fa8", "#d9822b", "#5aa469", "#b3261e", "#333333"
TINT = ("#eef5ea", "#dfeedd")
MOST_LINES = 24                                              # lines drawn in one block; more would be a grey surface


def geometry(r: dict) -> dict:
    """Everything as lines in metres; the water corner is (0, 0)."""
    d, lb, wb = r["d"], r["lb"], r["wb"]
    out = {"blocks": [], "main": [], "sub": [], "lines": [], "valves": [], "skipped": 1}
    xs = sorted({x for x, _ in r["at"]})
    last = wb * (r["down"] - 1)
    if max(xs) > 0:
        out["main"].append(((0, 0), (max(xs), 0)))
    if last > 0:
        out["main"] += [((x, 0), (x, last)) for x in xs]
    each = max(1, -(-r["rows_block"] // MOST_LINES))
    out["skipped"] = each
    gap = wb / r["rows_block"]
    for k in range(r["blocks"]):
        i, j = divmod(k, r["down"])
        x0, y0, xs_ = i * lb, j * wb, r["at"][k][0]
        out["blocks"].append({"name": ir.block_name(k), "turn": k // r["together"] + 1, "x": x0, "y": y0})
        out["sub"].append(((xs_, y0), (xs_, y0 + wb)))
        out["valves"].append((xs_, y0))
        for n in range(0, r["rows_block"], each):
            y = y0 + gap * (n + .5)
            out["lines"].append(((x0, y), (x0 + lb, y)))
    return out


def plan(r: dict, fig: Figure | None = None, box=(.08, .1, .88, .82)) -> Figure:
    """The field from above, to scale."""
    d, g = r["d"], geometry(r)
    fig = fig or Figure(figsize=(9, 6.2), dpi=130)
    ax = fig.add_axes(box)
    big = max(d.length, d.width)
    for b in g["blocks"]:
        ax.add_patch(Rectangle((b["x"], b["y"]), r["lb"], r["wb"], facecolor=TINT[(b["turn"] + 1) % 2], edgecolor="#9aa79a", lw=.7))
    for a, b in g["lines"]:
        ax.plot(*zip(a, b), color=LINE, lw=.6)
    for a, b in g["sub"]:
        ax.plot(*zip(a, b), color=SUB, lw=2.2, solid_capstyle="butt")
    for a, b in g["main"]:
        shift = -.006 * big if a[0] == b[0] else 0               # beside the submain, so that both can be seen
        ax.plot((a[0] + shift, b[0] + shift), (a[1], b[1]), color=MAIN, lw=3.2, solid_capstyle="round")
    ax.plot((-.1 * big, 0), (0, 0), color=MAIN, lw=3.2, ls=(0, (3, 1.2)))
    ax.plot(-.1 * big, 0, marker="s", ms=11, color=MAIN)
    ax.text(-.02 * big, .035 * big, "Water and pump", fontsize=8, color=MAIN, ha="right", fontweight="bold")
    ax.text(-.055 * big, -.03 * big, f"{d.supply:g} m", fontsize=8, color=MAIN, ha="center", va="top")
    for x, y in g["valves"]:
        ax.plot(x, y, marker="o", ms=5.5, color=VALVE, mec="white", mew=.8, zorder=5)
    small = 7 if r["blocks"] > 12 else 9
    for b in g["blocks"]:
        ax.text(b["x"] + r["lb"] * (.25 if r["side"] == "both sides" else .5), b["y"] + r["wb"] / 2, f"{b['name']} · {b['turn']}", ha="center", va="center", fontsize=small, fontweight="bold",
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": .85, "pad": 1.5})
    ax.add_patch(Rectangle((0, 0), d.length, d.width, fill=False, edgecolor=FIELD, lw=1.4))
    ax.annotate("", (0, d.width + .045 * big), (d.length, d.width + .045 * big), arrowprops={"arrowstyle": "<->", "color": "#555", "lw": .9})
    ax.text(d.length / 2, d.width + .055 * big, f"{d.length:g} m" + (f"   ({d.slope_l:+g} %)" if d.slope_l else ""), ha="center", va="bottom", fontsize=9)
    ax.annotate("", (d.length + .035 * big, 0), (d.length + .035 * big, d.width), arrowprops={"arrowstyle": "<->", "color": "#555", "lw": .9})
    ax.text(d.length + .045 * big, d.width / 2, f"{d.width:g} m" + (f"   ({d.slope_w:+g} %)" if d.slope_w else ""), ha="left", va="center", rotation=90, fontsize=9)
    ax.set_xlim(-.24 * big, d.length + .1 * big)
    ax.set_ylim(-.09 * big, d.width + .11 * big)
    ax.set_aspect("equal")
    ax.axis("off")
    names = [(MAIN, 3.2, f"Main pipe {r['main']} mm"), (SUB, 2.2, f"Block pipe {r['sub']['od']} mm")]
    if d.method == ir.DRIP:
        names.append((LINE, 1, "Drip line"))
    elif d.method == ir.SPRINKLER:
        names.append((LINE, 1, f"Sprinkler line {r['line_od']} mm"))
    else:
        names.append((LINE, 1, "Furrow"))
    marks = [Line2D([], [], color=c, lw=w, label=n) for c, w, n in names] + [Line2D([], [], color=VALVE, marker="o", ls="", ms=5.5, label="Valve")]
    ax.legend(handles=marks, frameon=False, fontsize=8, ncols=4, loc="upper center", bbox_to_anchor=(.5, .015))
    return fig


def picture(r: dict) -> bytes:
    fig, buf = plan(r), io.BytesIO()
    fig.savefig(buf, format="png", facecolor="white")
    return buf.getvalue()


def curve(r: dict, ax) -> None:
    """What the pipes ask from the pump, and the working point the pump must reach."""
    pts = ir.system_curve(r)
    ax.plot(*zip(*pts), color=MAIN, lw=2)
    q = r["q_set"] * 3600
    ax.plot(q, r["head"], marker="o", ms=8, color=VALVE)
    ax.annotate(f"{q:.1f} m³/h, {r['head']:.0f} m", (q, r["head"]), xytext=(-8, 9), textcoords="offset points", ha="right", fontsize=9, fontweight="bold")
    ax.set_xlabel("Flow (m³ per hour)", fontsize=9)
    ax.set_ylabel("Total head (m)", fontsize=9)
    ax.set_ylim(0, max(h for _, h in pts) * 1.12)
    ax.set_xlim(0, max(x for x, _ in pts))
    ax.grid(color="#e3e3e3", lw=.7)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)


def curve_picture(r: dict) -> bytes:
    fig, buf = Figure(figsize=(6.5, 3.6), dpi=130), io.BytesIO()
    curve(r, fig.add_axes((.11, .16, .85, .78)))
    fig.savefig(buf, format="png", facecolor="white")
    return buf.getvalue()


# ---------------- DXF ----------------
LAYERS = {"FIELD": 7, "BLOCKS": 8, "MAIN_PIPE": 5, "BLOCK_PIPE": 30, "LINES": 3, "VALVES": 1, "TEXT": 7}


def dxf(r: dict) -> bytes:
    """Plan in metres for AutoCAD, QGIS or Civil 3D (DXF release 12, plain ASCII). All lines are drawn, none is left out."""
    d, g, out = r["d"], geometry(r), []

    def put(*pairs) -> None:
        for code, value in pairs:
            out.append(f"{code}\n{value:.3f}" if isinstance(value, float) else f"{code}\n{value}")

    def seg(layer, a, b) -> None:
        put((0, "LINE"), (8, layer), (10, float(a[0])), (20, float(a[1])), (30, 0.0), (11, float(b[0])), (21, float(b[1])), (31, 0.0))

    def text(at, size, words) -> None:
        put((0, "TEXT"), (8, "TEXT"), (10, float(at[0])), (20, float(at[1])), (30, 0.0), (40, float(size)), (1, words))

    def rect(layer, x, y, w, h) -> None:
        p = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        for i in range(4):
            seg(layer, p[i], p[(i + 1) % 4])
    put((0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1009"), (9, "$INSUNITS"), (70, 6), (0, "ENDSEC"))
    put((0, "SECTION"), (2, "TABLES"), (0, "TABLE"), (2, "LAYER"), (70, len(LAYERS)))
    for name, colour in LAYERS.items():
        put((0, "LAYER"), (2, name), (70, 0), (62, colour), (6, "CONTINUOUS"))
    put((0, "ENDTAB"), (0, "ENDSEC"), (0, "SECTION"), (2, "ENTITIES"))
    rect("FIELD", 0, 0, d.length, d.width)
    big = max(d.length, d.width)
    for b in g["blocks"]:
        rect("BLOCKS", b["x"], b["y"], r["lb"], r["wb"])
        text((b["x"] + r["lb"] * .4, b["y"] + r["wb"] * .5), big / 50, f"Block {b['name']}, turn {b['turn']}")
        for n in range(r["rows_block"]):
            y = b["y"] + r["wb"] / r["rows_block"] * (n + .5)
            seg("LINES", (b["x"], y), (b["x"] + r["lb"], y))
    seg("MAIN_PIPE", (-d.supply, 0), (0, 0))
    for a, b in g["main"]:
        seg("MAIN_PIPE", a, b)
    for a, b in g["sub"]:
        seg("BLOCK_PIPE", a, b)
    for x, y in g["valves"]:
        put((0, "CIRCLE"), (8, "VALVES"), (10, float(x)), (20, float(y)), (30, 0.0), (40, big / 150))
    text((0, d.width + big / 25), big / 50, f"Main pipe PE100 {r['main']} mm PN{r['pn']:g}; block pipe PE100 {r['sub']['od']} mm PN6; {r['q_set'] * 3600:.1f} m3/h at {r['head']:.0f} m")
    text((0, -big / 15), big / 50, "PRELIMINARY DESIGN - not for construction before a licensed engineer has checked it")
    put((0, "ENDSEC"), (0, "EOF"))
    return ("\n".join(out) + "\n").encode("ascii", "replace")
