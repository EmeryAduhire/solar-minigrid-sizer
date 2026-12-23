"""Pictures of the terrain page and its report: map with legend, north arrow and scale; river profile, height curve, hydrograph, reservoir."""
from __future__ import annotations

import io
import math

import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

import i18n
import terrain as te

i18n.figures()
BLUE, RED, GREY, GREEN, AMBER = "#1f6fb2", "#b3261e", "#666666", "#1d4d3a", "#d9822b"
LAND = LinearSegmentedColormap.from_list("land", ["#5d9b6b", "#a9c77d", "#ecdf9f", "#c99a62", "#8f6a4d", "#f3efe9"])
STEEP = [(0, 2, "#d9ead3"), (2, 5, "#b6d7a8"), (5, 16, "#ffe599"), (16, 30, "#f6b26b"), (30, 60, "#e06666"), (60, 1e9, "#990000")]


def _png(fig, dpi=150) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi)
    return buf.getvalue()


def box(c: dict, rim: int = 4, lake=None):
    """Rows and columns of the map: the whole catchment, or the lake with the land around it."""
    m = c["mask"]
    if lake is not None:
        rows, cols = np.where(lake)
        k = max(int(.35 * max(rows[-1] - rows[0], cols.max() - cols.min())), 12)
        return max(rows.min() - k, 0), min(rows.max() + 1 + k, m.shape[0]), max(cols.min() - k, 0), min(cols.max() + 1 + k, m.shape[1])
    rows, cols = np.where(m.any(1))[0], np.where(m.any(0))[0]
    rim = max(rim, int(.05 * max(rows[-1] - rows[0], cols[-1] - cols[0])))
    return max(rows[0] - rim, 0), min(rows[-1] + 1 + rim, m.shape[0]), max(cols[0] - rim, 0), min(cols[-1] + 1 + rim, m.shape[1])


def _to_cells(c, pts):
    """(column, row) of (lon, lat) points."""
    at = [c["grid"].at(la, lo) for lo, la in pts]
    return [a[1] for a in at], [a[0] for a in at]


def draw_map(c: dict, fig, rect, kind: str = "height", streams=(), lines=(), lake=None, dam=None) -> None:
    """kind = 'height' (colours and contour lines) or 'slope'. rect = place on the page: the map, its legend below."""
    g = c["grid"]
    r0, r1, c0, c1 = box(c, lake=lake)
    x0, y0, w, h = rect
    ax = fig.add_axes((x0, y0 + .11 * h, w, .89 * h))
    z, inside = g.z[r0:r1, c0:c1], c["mask"][r0:r1, c0:c1]
    light = te.shade(g)[r0:r1, c0:c1]
    if kind == "slope":
        s, rgb = te.slope_pct(g)[r0:r1, c0:c1], np.ones((*z.shape, 3))
        for a, b, col in STEEP:
            rgb[(s >= a) & (s < b)] = [int(col[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    else:
        lo, hi = c["low"], max(c["high"], c["low"] + 1)
        rgb = LAND(np.clip((np.nan_to_num(z, nan=lo) - lo) / (hi - lo), 0, 1))[..., :3]
    rgb = rgb * (.55 + .55 * np.nan_to_num(light, nan=1.0))[..., None]
    rgb = np.where(inside[..., None], rgb, .72 + .28 * (.6 * rgb + .4 * rgb.mean(-1, keepdims=True)))
    ax.imshow(np.clip(rgb, 0, 1), extent=(c0, c1, r1, r0), interpolation="nearest")
    if lines:
        ax.add_collection(LineCollection([np.column_stack(_to_cells(c, ln["line"])) for ln in lines], colors="#6b4a2f", linewidths=.35, alpha=.8), autolim=False)
    for s in streams:
        x, y = _to_cells(c, s["line"])
        ax.plot(x, y, color=BLUE, lw=.5 + .45 * s["order"], solid_capstyle="round")
    if lake is not None:
        rows, cols = np.where(lake)
        over = np.zeros((*lake.shape, 4))
        over[rows, cols] = (.1, .45, .8, .75)
        ax.imshow(over, extent=(0, lake.shape[1], lake.shape[0], 0), interpolation="nearest")
    x, y = _to_cells(c, c["ring"])
    ax.plot(x, y, color=RED, lw=1.4)
    if dam:
        x, y = _to_cells(c, dam["line"])
        ax.plot(x, y, color="black", lw=2)
    ax.plot([c["col"] + .5], [c["row"] + .5], "o", ms=6, mfc="white", mec=RED, mew=1.6)
    ax.set_xlim(c0, c1)
    ax.set_ylim(r1, r0)
    ax.set_aspect("equal")
    _degrees(ax, g, r0, r1, c0, c1)
    # north arrow
    ax.annotate("", xy=(.955, .97), xytext=(.955, .87), xycoords="axes fraction", arrowprops={"arrowstyle": "-|>", "lw": 1.6, "color": "black"})
    ax.text(.955, .845, "N", transform=ax.transAxes, ha="center", va="top", fontsize=9, fontweight="bold")
    # scale bar
    km = (c1 - c0) * g.size / 1000
    bar = te.nice_step(km / 4, 1) if km >= 2 else te.nice_step(km * 250, 1) / 1000
    n = bar * 1000 / g.size
    a, b = c0 + .04 * (c1 - c0), r1 - .045 * (r1 - r0)
    ax.plot([a, a + n], [b, b], color="black", lw=3, solid_capstyle="butt")
    ax.plot([a, a + n / 2], [b, b], color="white", lw=1.4, solid_capstyle="butt")
    ax.text(a + n / 2, b - .015 * (r1 - r0), f"{bar:g} km" if bar >= 1 else f"{bar * 1000:g} m", ha="center", va="bottom", fontsize=7.5, fontweight="bold")
    _legend(c, fig, (x0, y0, w, .075 * h), kind, streams, lines, lake, dam)


def _degrees(ax, g, r0, r1, c0, c1) -> None:
    lo, la = g.lonlat(np.array([(r0 + r1) / 2] * 2), np.array([c0, c1])), g.lonlat(np.array([r0, r1]), np.array([(c0 + c1) / 2] * 2))
    for lo_, axis, a, b, sign in ((lo[0], ax.xaxis, c0, c1, 1), (la[1], ax.yaxis, r0, r1, -1)):
        d0, d1 = sorted((float(lo_[0]), float(lo_[1])))
        step = next(s for s in (.0005, .001, .002, .005, .01, .02, .05, .1, .2, .5, 1, 2, 5) if (d1 - d0) / s <= 5)
        ticks = [v for v in np.arange(math.ceil(d0 / step) * step, d1, step)]
        axis.set_ticks([a + (v - d0) / (d1 - d0) * (b - a) if sign > 0 else b - (v - d0) / (d1 - d0) * (b - a) for v in ticks])
        axis.set_ticklabels([f"{v:.{max(-int(math.floor(math.log10(step))), 0)}f}°" for v in ticks])
    ax.tick_params(labelsize=6.8, colors=GREY, length=2)


def _legend(c, fig, rect, kind, streams, lines, lake, dam) -> None:
    ax = fig.add_axes(rect)
    ax.set_axis_off()
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    if kind == "slope":
        ax.text(0, .8, "Slope", fontsize=7.6, fontweight="bold", va="center")
        for i, (a, b, col) in enumerate(STEEP):
            ax.add_patch(_rect(i * .085, .25, .07, .32, col))
            ax.text(i * .085 + .035, .1, f"{a}–{b} %" if b < 1e9 else f"> {a} %", fontsize=6.4, ha="center", va="center")
    else:
        ax.text(0, .8, "Height above the sea", fontsize=7.6, fontweight="bold", va="center")
        for i in range(40):
            ax.add_patch(_rect(i * .0125, .25, .0127, .32, LAND(i / 39)))
        for f_, ha in ((0, "left"), (.5, "center"), (1, "right")):
            ax.text(f_ * .5, .1, f"{c['low'] + f_ * (c['high'] - c['low']):,.0f} m", fontsize=6.4, ha=ha, va="center")
    items = [(Line2D([], [], color=RED, lw=1.6), "Border of the catchment")]
    if streams:
        items.append((Line2D([], [], color=BLUE, lw=1.6), "Rivers and valleys with water"))
    if lines:
        items.append((Line2D([], [], color="#6b4a2f", lw=.8), f"Contour lines every {lines[1] if isinstance(lines, tuple) else _gap(lines):g} m"))
    items.append((Line2D([], [], marker="o", ls="", mfc="white", mec=RED), "Your point"))
    if lake is not None:
        items.append((Line2D([], [], color="#1973cc", lw=5), "Lake behind the wall"))
    if dam:
        items.append((Line2D([], [], color="black", lw=2.4), "Wall"))
    ax.legend([a for a, _ in items], [i18n.tr(b) for _, b in items], loc="center right", ncol=2, fontsize=6.8, frameon=False, handlelength=1.6, columnspacing=1, borderpad=0)


def _gap(lines) -> float:
    h = sorted({x["h"] for x in lines})
    return min((b - a for a, b in zip(h, h[1:])), default=0)


def _rect(x, y, w, h, col):
    from matplotlib.patches import Rectangle
    return Rectangle((x, y), w, h, facecolor=col, edgecolor="none")


def map_png(c, kind="height", **k) -> bytes:
    r0, r1, c0, c1 = box(c, lake=k.get("lake"))
    shape = min(max((r1 - r0) / (c1 - c0), .55), 1.5)
    fig = Figure(figsize=(8.4, 8.4 * shape * .96 + .7))
    draw_map(c, fig, (.06, .015, .92, .97), kind, **k)
    return _png(fig)


# ---------------- graphs ----------------
def _clean_axes(ax) -> None:
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(color="#e3e3e3", lw=.7)
    ax.set_axisbelow(True)
    ax.tick_params(labelsize=8, colors="#444")


def river(c, ax) -> None:
    """Height of the river from its far end to the point."""
    way, g, f = c["way"], c["grid"], c["flow"]
    d = [0.0]
    k = math.cos(math.radians(c["lat"]))
    for a, b in zip(way, way[1:]):
        d.append(d[-1] + math.hypot((b[0] - a[0]) * 111320 * k, (b[1] - a[1]) * 110574))
    z = []
    for lo, la in way:
        r, q = g.cell(la, lo)
        z.append(float(f.filled[r, q]))
    km = [x / 1000 for x in d]
    ax.fill_between(km, z, min(z) - .05 * (max(z) - min(z) + 1), color=BLUE, alpha=.12)
    ax.plot(km, z, color=BLUE, lw=2)
    ax.set_xlabel("Distance along the water (km)", fontsize=8.5)
    ax.set_ylabel("Height (m)", fontsize=8.5)
    ax.margins(x=0)
    _clean_axes(ax)


def high_curve(c, ax) -> None:
    """Which share of the land lies above each height."""
    z = np.sort(c["grid"].z[c["mask"]])[::-1]
    s = np.linspace(0, 100, len(z))
    pick = np.unique(np.linspace(0, len(z) - 1, 200).astype(int))
    ax.plot(s[pick], z[pick], color=GREEN, lw=2)
    ax.set_xlabel("Share of the land above this height (%)", fontsize=8.5)
    ax.set_ylabel("Height (m)", fontsize=8.5)
    ax.set_xlim(0, 100)
    _clean_axes(ax)


def hydro(f, ax) -> None:
    """River flow of the design storm; time starts one hour before the water rises."""
    q, step = f["q"], f["step"]
    big = [i for i, v in enumerate(q) if v > .01 * f["peak"]]
    a, b = max(big[0] - int(1 / step), 0), min(big[-1] + int(1 / step), len(q) - 1)
    t = [(i - a) * step for i in range(a, b + 1)]
    ax.fill_between(t, q[a:b + 1], color=BLUE, alpha=.15)
    ax.plot(t, q[a:b + 1], color=BLUE, lw=2)
    top = max(range(len(q)), key=q.__getitem__)
    ax.plot([(top - a) * step], [f["peak"]], "o", color=RED, ms=6)
    ax.annotate(f"{f['peak']:,.1f} m³/s", ((top - a) * step, f["peak"]), xytext=(9, -3), textcoords="offset points", fontsize=9.5, fontweight="bold", color=RED)
    ax.set_xlabel("Hours", fontsize=8.5)
    ax.set_ylabel("River flow (m³/s)", fontsize=8.5)
    ax.set_ylim(0, f["peak"] * 1.12)
    ax.margins(x=0)
    _clean_axes(ax)


def store(r, ax) -> None:
    """Volume of the lake for each water height."""
    k = 1e6 if r["m3"] >= 1e6 else 1000
    ax.plot([x["m3"] / k for x in r["curve"]], [x["h"] for x in r["curve"]], color=BLUE, lw=2, marker="o", ms=4)
    ax.set_xlabel("Water kept (million m³)" if k > 1000 else "Water kept (thousand m³)", fontsize=8.5)
    ax.set_ylabel("Water height at the wall (m)", fontsize=8.5)
    ax.set_xlim(0)
    ax.set_ylim(0)
    _clean_axes(ax)


def valley(d, ax) -> None:
    """The valley under the wall, seen from downstream."""
    x, z = [p[0] for p in d["points"]], [p[1] for p in d["points"]]
    ax.fill_between(x, z, min(z) - 2, color="#c9ad8d")
    ax.fill_between(x, np.minimum(z, d["top"]), d["top"], color=BLUE, alpha=.35)
    ax.plot(x, z, color="#6b4a2f", lw=2)
    ax.axhline(d["top"], color="black", lw=1.4)
    ax.set_xlabel("Metres from the river", fontsize=8.5)
    ax.set_ylabel("Height (m)", fontsize=8.5)
    ax.margins(x=0)
    _clean_axes(ax)


def graph(draw, *a, size=(7, 3.1)) -> bytes:
    fig = Figure(figsize=size)
    draw(*a, fig.add_axes((.11, .17, .86, .78)))
    return _png(fig)
