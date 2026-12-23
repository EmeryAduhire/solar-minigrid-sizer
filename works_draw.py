"""Drawings of a canal or a road (works.py): long section with its table, cross-sections, mass curve, plan, and a DXF file in metres."""
from __future__ import annotations

import io

import numpy as np
from matplotlib.figure import Figure

import i18n
import terrain as te

i18n.figures()
GROUND, WORK, CUT, FILL, WATER, GREY = "#6b4a2f", "#b3261e", "#e6b98a", "#9cc59a", "#5aa7e0", "#555555"


def _png(fig, dpi: int = 130) -> bytes:
    b = io.BytesIO()
    fig.savefig(b, format="png", dpi=dpi, facecolor="white")
    return b.getvalue()


def _plain(ax) -> None:
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(color="#e6e6e6", lw=.6)
    ax.set_axisbelow(True)
    ax.tick_params(labelsize=7.5, colors="#444")
    ax.ticklabel_format(useOffset=False, style="plain")


def long_section(w: dict, fig, rect, table: bool = True) -> None:
    """Ground and design level along the line; below, the usual table with distance, levels and depth. Heights are drawn larger than lengths."""
    s, g, l = w["s"], w["mid"], w["level"]
    x0, y0, ww, h = rect
    band = .34 * h if table else 0
    ax = fig.add_axes((x0, y0 + band + .02, ww, h - band - .02))
    ax.fill_between(s, g, l, where=g >= l, color=CUT, interpolate=True, label=i18n.tr("Cut"), lw=0)
    ax.fill_between(s, g, l, where=g <= l, color=FILL, interpolate=True, label=i18n.tr("Fill"), lw=0)
    ax.plot(s, g, color=GROUND, lw=1.4, label=i18n.tr("Ground"))
    ax.plot(*_stairs(w), color=WORK, lw=1.7, label=i18n.tr("Canal bed") if w["canal"] else i18n.tr("Road level"))
    if w["canal"]:
        x, y = _stairs(w)
        ax.plot(x, np.array(y) + w["water"]["y"], color=WATER, lw=1.1, label=i18n.tr("Water"))
    for c in w["cross"]:
        ax.annotate("", xy=(c["s"], np.interp(c["s"], s, g)), xytext=(c["s"], np.interp(c["s"], s, g) + .1 * np.ptp(np.r_[g, l]) + .3), arrowprops={"arrowstyle": "-|>", "color": WATER, "lw": 1.4})
    ax.set_xlim(s[0], s[-1])
    ax.set_ylabel("Height (m)", fontsize=8)
    ax.legend(fontsize=7, frameon=False, ncol=5, loc="lower left", bbox_to_anchor=(0, 1.0))
    _plain(ax)
    if not table:
        ax.set_xlabel("Distance (m)", fontsize=8)
        return
    ax.tick_params(labelbottom=False)
    t = fig.add_axes((x0, y0, ww, band))
    t.set_xlim(s[0], s[-1])
    rows = [("Distance (m)", lambda i: f"{s[i]:,.0f}"), ("Ground (m)", lambda i: f"{g[i]:.2f}"), ("Canal bed (m)" if w["canal"] else "Road level (m)", lambda i: f"{l[i]:.2f}"), ("Cut + / fill − (m)", lambda i: f"{g[i] - l[i]:+.2f}".replace("-", "−"))]
    t.set_ylim(len(rows), 0)
    at = _pick(s, 12)
    for k, (name, f) in enumerate(rows):
        t.axhline(k, color="#bbb", lw=.6)
        t.text(-.005, k + .5, i18n.tr(name), transform=t.get_yaxis_transform(), ha="right", va="center", fontsize=6.8, color="#333")
        for i in at:
            t.text(s[i], k + .5, f(i), ha="left" if i == at[0] else "right" if i == at[-1] else "center", va="center", fontsize=6)
    t.axis("off")


def _stairs(w: dict) -> tuple[list, list]:
    """The design line; a drop structure is a vertical line at its station."""
    fall = {d["i"]: d["m"] for d in w["drops"]}
    x, y = [], []
    for i, (a, b) in enumerate(zip(w["s"], w["level"])):
        if i in fall:
            x.append(a)
            y.append(b + fall[i])
        x.append(a)
        y.append(b)
    return x, y


def _pick(s, n: int) -> list[int]:
    return sorted({int(np.argmin(np.abs(s - v))) for v in np.linspace(s[0], s[-1], min(n, len(s)))})


def cross(w: dict, i: int, ax, title: bool = True) -> None:
    """Cross-section number i, seen in the direction of the line."""
    q = w["sec"]
    x = np.r_[-q["o"][::-1], q["o"][1:]]
    g = np.r_[q["sides"]["left"]["ground"][i][::-1], q["sides"]["right"]["ground"][i][1:]]
    d = np.r_[q["sides"]["left"]["done"][i][::-1], q["sides"]["right"]["done"][i][1:]]
    ax.fill_between(x, g, d, where=g > d, color=CUT, lw=0)
    ax.fill_between(x, g, d, where=g < d, color=FILL, lw=0)
    if w["canal"]:
        top = w["level"][i] + w["water"]["y"]
        inner = np.abs(x) <= w["water"]["top"] / 2 + 1e-6
        ax.fill_between(x, np.minimum(d, top), top, where=inner & (d < top), color=WATER, lw=0, alpha=.8)
    ax.plot(x, g, color=GROUND, lw=1.2)
    ax.plot(x, d, color=WORK, lw=1.4)
    r = np.nanmax([np.nan_to_num(v["reach"][i], nan=q["o"][-1]) for v in q["sides"].values()])
    m = max(r * 1.25, r + 1)
    ax.set_xlim(-min(m, q["o"][-1]), min(m, q["o"][-1]))
    see = np.abs(x) <= m
    lo, hi = min(g[see].min(), d[see].min()), max(g[see].max(), d[see].max())
    ax.set_ylim(lo - .12 * (hi - lo) - .1, hi + .12 * (hi - lo) + .1)
    if title:
        ax.set_title(i18n.tr(f"Distance {w['s'][i]:,.0f} m: cut {q['cut'][i]:.1f} m², fill {q['fill'][i]:.1f} m²"), fontsize=7.6, loc="left")
    _plain(ax)


def haul(w: dict, ax) -> None:
    """Mass curve: earth left over (+) or missing (−) from the start to each place."""
    s, m = w["s"], w["vol"]["haul"]
    ax.fill_between(s, m, 0, where=m >= 0, color=CUT, interpolate=True, lw=0)
    ax.fill_between(s, m, 0, where=m <= 0, color=FILL, interpolate=True, lw=0)
    ax.plot(s, m, color="#333", lw=1.3)
    ax.axhline(0, color="#777", lw=.8)
    ax.set_xlim(s[0], s[-1])
    ax.set_xlabel("Distance (m)", fontsize=8)
    ax.set_ylabel("Earth left over (m³)", fontsize=8)
    _plain(ax)


def plan(w: dict, ax) -> None:
    """The line on contour lines, with distances, crossings, north arrow and scale."""
    import contourpy
    r, g = w["route"], w["grid"]
    kx, ky = 111320 * np.cos(np.radians(r.lat[0])), 110574
    X, Y = (r.lon - r.lon[0]) * kx, (r.lat - r.lat[0]) * ky
    rim = max(150, .12 * max(np.ptp(X), np.ptp(Y)))
    x0, x1, y0, y1 = X.min() - rim, X.max() + rim, Y.min() - rim, Y.max() + rim
    if g is not None:
        rr, cc = np.arange(g.shape[0]) + .5, np.arange(g.shape[1]) + .5
        lo, _ = g.lonlat(np.full(len(cc), g.shape[0] / 2), cc)
        _, la = g.lonlat(rr, np.full(len(rr), g.shape[1] / 2))
        gx, gy = (lo - r.lon[0]) * kx, (la - r.lat[0]) * ky
        a, b = (gx >= x0 - 40) & (gx <= x1 + 40), (gy >= y0 - 40) & (gy <= y1 + 40)
        z = te.smooth(g.z[np.ix_(b, a)])
        gap = te.nice_step(float(np.nanmax(z) - np.nanmin(z)), 16)
        make = contourpy.contour_generator(gx[a], gy[b], np.ma.masked_invalid(z))
        for h in np.arange(np.floor(np.nanmin(z) / gap) * gap, np.nanmax(z), gap):
            thick = abs(h / (5 * gap) - round(h / (5 * gap))) < 1e-6
            for ln in make.lines(h):
                ax.plot(ln[:, 0], ln[:, 1], color="#a58260", lw=.9 if thick else .4)
                if thick and len(ln) > 12:
                    ax.text(*ln[len(ln) // 2], f"{h:g}", fontsize=5.5, color="#7a5c3e", ha="center", va="center", bbox={"facecolor": "white", "edgecolor": "none", "pad": .4}, clip_on=True)
        ax.text(.01, .01, i18n.tr(f"Contour lines every {gap:g} m"), transform=ax.transAxes, fontsize=6.5, color="#7a5c3e")
    ax.plot(X, Y, color=WORK, lw=2.2)
    big = te.nice_step(r.length, 10)
    for d in np.arange(0, r.length, big):
        i = int(np.argmin(np.abs(r.s - d)))
        ax.plot(X[i], Y[i], "o", ms=3.5, mfc="white", mec=WORK)
        ax.annotate(f"{d:,.0f}", (X[i], Y[i]), xytext=(4, 4), textcoords="offset points", fontsize=6.5)
    for c in w["cross"]:
        ax.plot(np.interp(c["s"], r.s, X), np.interp(c["s"], r.s, Y), "v", ms=7, color=WATER, mec="white", mew=.8)
    ax.set_aspect("equal")
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    bar = te.nice_step((x1 - x0) / 4, 1)
    ax.plot([x1 - bar - .03 * (x1 - x0), x1 - .03 * (x1 - x0)], [y0 + .03 * (y1 - y0)] * 2, color="black", lw=2.5)
    ax.text(x1 - bar / 2 - .03 * (x1 - x0), y0 + .045 * (y1 - y0), f"{bar:,.0f} m", ha="center", va="bottom", fontsize=7)
    ax.annotate("", xy=(.965, .97), xytext=(.965, .87), xycoords="axes fraction", arrowprops={"arrowstyle": "-|>", "lw": 1.4})
    ax.text(.965, .86, "N", transform=ax.transAxes, ha="center", va="top", fontsize=8.5, fontweight="bold")
    ax.set_xticks([])
    ax.set_yticks([])


def picture(draw, *a, size=(9.5, 3.6), rect=(.085, .16, .9, .74)) -> bytes:
    fig = Figure(figsize=size)
    if draw is long_section:
        draw(*a, fig, (.12, .03, .865, .9))
    else:
        draw(*a, fig.add_axes(rect))
    return _png(fig)


def dxf(w: dict) -> bytes:
    """Plan in UTM metres with real heights (3D lines): middle, edges of the work, stations, crossings. DXF release 12."""
    out = []

    def put(*pairs) -> None:
        for code, value in pairs:
            out.append(f"{code}\n{value:.3f}" if isinstance(value, float) else f"{code}\n{value}")
    layers = {"MIDDLE_DESIGN": 1, "MIDDLE_GROUND": 32, "EDGE_OF_WORK": 3, "STATIONS": 7, "CROSSINGS": 5}

    def poly(layer, pts) -> None:
        for a, b in zip(pts, pts[1:]):
            put((0, "LINE"), (8, layer), (10, float(a[0])), (20, float(a[1])), (30, float(a[2])), (11, float(b[0])), (21, float(b[1])), (31, float(b[2])))

    def text(p, words, size=3.0, layer="STATIONS") -> None:
        put((0, "TEXT"), (8, layer), (10, float(p[0])), (20, float(p[1])), (30, float(p[2])), (40, size), (1, words))
    put((0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1009"), (9, "$INSUNITS"), (70, 6), (0, "ENDSEC"), (0, "SECTION"), (2, "TABLES"), (0, "TABLE"), (2, "LAYER"), (70, len(layers)))
    for name, colour in layers.items():
        put((0, "LAYER"), (2, name), (70, 0), (62, colour), (6, "CONTINUOUS"))
    put((0, "ENDTAB"), (0, "ENDSEC"), (0, "SECTION"), (2, "ENTITIES"))
    en = w["utm"]
    poly("MIDDLE_DESIGN", np.c_[en, w["level"]])
    poly("MIDDLE_GROUND", np.c_[en, w["mid"]])
    for name, sign in (("left", -1), ("right", 1)):
        r = np.nan_to_num(w["sec"]["sides"][name]["reach"], nan=float(w["sec"]["o"][-1]))
        z = np.array([np.interp(a, w["sec"]["o"], row) for a, row in zip(r, w["sec"]["sides"][name]["ground"])])
        poly("EDGE_OF_WORK", np.c_[en + sign * r[:, None] * w["route"].across, z])
    for i in _pick(w["s"], 40):
        text((*en[i], w["level"][i]), f"{w['s'][i]:.0f}")
    for c in w["cross"]:
        text((np.interp(c["s"], w["s"], en[:, 0]), np.interp(c["s"], w["s"], en[:, 1]), np.interp(c["s"], w["s"], w["mid"])), f"CROSSING {c['q']:.1f} m3/s", 4.0, "CROSSINGS")
    put((0, "ENDSEC"), (0, "EOF"))
    return ("\n".join(out) + "\n").encode("ascii", "replace")
