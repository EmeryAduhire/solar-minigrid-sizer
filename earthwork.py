"""Earthwork engine for a line (canal, drain, road): ground along and across the line, design level, cross-sections, cut and fill, mass balance.

No screen code. Lengths in m, volumes in m³ in the ground (bank) or in place (fill).
Volumes: average end area, V = (A1 + A2) / 2 x L, the usual method for roads and canals.
"""
from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass

import numpy as np

import gis_files as gf
import terrain as te

STEP = .05                                                  # m between the points of a cross-section when areas are counted
MOST = 400                                                  # stations in one calculation
SYSTEMS = {"Longitude and latitude (WGS 84)": None, "Rwanda national grid (ITRF 2005 / TM Rwanda)": gf.TM(30, 0, .9999, 500000, 5000000),
           **{f"UTM zone {z}{h}": gf.utm((32600 if h == "N" else 32700) + z) for z in (35, 36, 37, 38) for h in "SN"}}


class NoWork(Exception):
    """The message says why there is no answer and what to do."""


# ---------------- the line ----------------
@dataclass
class Route:
    """Stations along a line. x, y = metres on a flat map around the first point; across = direction to the right of the way."""
    s: np.ndarray
    lon: np.ndarray
    lat: np.ndarray
    across: np.ndarray                                      # (n, 2) east and north parts of the unit vector to the right

    @property
    def length(self) -> float:
        return float(self.s[-1])


def flat(pts: list[tuple[float, float]]) -> tuple[gf.TM, np.ndarray]:
    """A map in metres without scale error around the first point, and the points on it."""
    tm = gf.TM(pts[0][0], pts[0][1], 1.0, 0.0, 0.0)
    return tm, np.array([tm.xy(x, y) for x, y in pts])


def route(pts: list[tuple[float, float]], step: float = 20) -> Route:
    """Stations every `step` metres and at the end; corners keep their place because the way is measured along the line."""
    tm, xy = flat(pts)
    gaps = np.hypot(*np.diff(xy, axis=0).T)
    keep = np.r_[True, gaps > .01]
    xy = xy[keep]
    if len(xy) < 2:
        raise NoWork("Draw a line with at least two different points.")
    cum = np.r_[0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
    total = cum[-1]
    if total < 10:
        raise NoWork("The line is shorter than 10 m. Draw a longer one.")
    step = max(step, total / MOST)
    s = np.r_[np.arange(0, total - step * .25, step), total]
    x, y = np.interp(s, cum, xy[:, 0]), np.interp(s, cum, xy[:, 1])
    k = np.clip(np.searchsorted(cum, s, side="right") - 1, 0, len(cum) - 2)
    d = np.diff(xy, axis=0)[k] / np.hypot(*np.diff(xy, axis=0)[k].T)[:, None]
    ll = np.array([tm.lonlat(a, b) for a, b in zip(x, y)])
    return Route(s, ll[:, 0], ll[:, 1], np.c_[d[:, 1], -d[:, 0]])


def spread(r: Route, offs: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(lon, lat) of the points at each offset from each station: (n, m) arrays."""
    ky = 110574 + 1120 * np.sin(np.radians(r.lat)) ** 2     # metres in one degree, good to 1 mm over the width of a road
    kx = 111320 * np.cos(np.radians(r.lat)) * (1 + .00336 * np.sin(np.radians(r.lat)) ** 2)
    return r.lon[:, None] + offs * (r.across[:, 0] / kx)[:, None], r.lat[:, None] + offs * (r.across[:, 1] / ky)[:, None]


# ---------------- the ground ----------------
def from_grid(g: te.Grid, r: Route, offs: np.ndarray, calm: float = 0) -> np.ndarray:
    """Ground heights (n, m) from a height grid. calm = m of the way over which the heights are averaged: open radar heights jump by some metres."""
    lon, lat = spread(r, offs)
    h, w = g.shape
    out = np.empty(lon.shape)
    for i in range(lon.shape[0]):
        for j in range(lon.shape[1]):
            y, x = g.at(float(lat[i, j]), float(lon[i, j]))
            if not (0 <= y <= h and 0 <= x <= w):
                raise NoWork("The line leaves the height data. Draw it inside, or use another height file.")
            out[i, j] = te.height_at(g, float(lat[i, j]), float(lon[i, j]))
    if not np.isfinite(out).all():
        raise NoWork("A part of the line has no heights. Draw it inside your height file.")
    return calmed(out, r.s, calm) if calm else out


def calmed(z: np.ndarray, s: np.ndarray, width: float) -> np.ndarray:
    """Average with a triangle of this width along the way. At the ends the window gets smaller on both sides, so a slope stays a slope."""
    out = np.empty_like(z, dtype=float)
    for i, a in enumerate(s):
        half = min(width / 2, a - s[0], s[-1] - a)
        k = np.clip(1 - np.abs(s - a) / max(half, 1e-9), 0, None) if half > 0 else (s == a).astype(float)
        out[i] = (z.T * k).T.sum(0) / k.sum()
    return out


def read_points(data: bytes, tm: gf.TM | None = None) -> dict:
    """Survey points of a CSV file. Two kinds:
    {'kind': 'along', 's', 'z', 'off'}  distance and height (and distance to the right) - a levelled line
    {'kind': 'points', 'lon', 'lat', 'z'}  places and heights"""
    text = data.decode("utf-8-sig", "ignore")
    first = next((x for x in text.splitlines() if x.strip()), "")
    sep = max(";\t,", key=first.count)
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=sep) if any(c.strip() for c in r)]
    if len(rows) < 3:
        raise NoWork("The file needs a first line with names and at least two points.")
    names = [c.strip().lower() for c in rows[0]]

    def find(*words):
        return next((i for w in words for i, n in enumerate(names) if n == w or n.startswith(w + " ") or n.startswith(w + "(") or n.startswith(w + "_")), None)
    iz = find("height", "elevation", "level", "rl", "z", "altitude", "elev", "h")
    isx = find("distance", "chainage", "station", "ch")
    ioff = find("offset", "right")
    ix, iy = find("easting", "east", "lon", "longitude", "x", "e"), find("northing", "north", "lat", "latitude", "y", "n")
    if iz is None or (isx is None and (ix is None or iy is None)):
        raise NoWork("The first line must name the columns: distance, height (and offset), or easting, northing, height, or longitude, latitude, height.")

    def number(row, i):
        t = row[i].strip().replace("\u00a0", "").replace(" ", "")
        if sep != "," and "," in t and "." not in t:
            t = t.replace(",", ".")
        return float(t.replace("+", "") if isx is not None and i == isx else t)              # 0+120 is written for 120 m
    got, bad = [], 0
    for r in rows[1:]:
        try:
            got.append([number(r, i) for i in ((isx, iz) if isx is not None else (ix, iy, iz))] + [number(r, ioff) if isx is not None and ioff is not None else 0.0])
        except (ValueError, IndexError):
            bad += 1
    if len(got) < 2 or bad > len(got):
        raise NoWork("I could not read the numbers of this file. Use a point for decimals, one point in each line.")
    a = np.array(got)
    if not np.isfinite(a).all():
        raise NoWork("I could not read the numbers of this file. Use a point for decimals, one point in each line.")
    if isx is not None:
        a = a[np.argsort(a[:, 0], kind="stable")]
        if a[-1, 0] - a[0, 0] < 10:
            raise NoWork("The line is shorter than 10 m. Draw a longer one.")
        return {"kind": "along", "s": a[:, 0] - a[0, 0], "z": a[:, 1], "off": a[:, 2], "bad": bad, "start": float(a[0, 0])}
    x, y = a[:, 0], a[:, 1]
    if tm is not None:
        ll = np.array([tm.lonlat(p, q) for p, q in zip(x, y)])
        x, y = ll[:, 0], ll[:, 1]
    if (np.abs(x) > 180).any() or (np.abs(y) > 85).any():
        raise NoWork("These places are not longitude and latitude. Choose the map system of your points above.")
    return {"kind": "points", "lon": x, "lat": y, "z": a[:, 2], "bad": bad}


def along(p: dict, step: float, offs: np.ndarray, fall: float) -> tuple[np.ndarray, np.ndarray]:
    """(s, ground) of a levelled line. Without points beside the line the ground across falls by `fall` % to the right."""
    total = float(p["s"][-1])
    step = max(step, total / MOST)
    own = np.unique(np.round(p["s"], 3))
    s = np.unique(np.round(np.r_[np.arange(0, total, step), own if len(own) <= MOST else [], total], 3))        # every measured place is a station too
    s = s[np.r_[True, np.diff(s) > .05]]
    mid = np.abs(p["off"]) < .01
    if mid.sum() < 2:
        raise NoWork("The file needs at least two points on the line itself (offset 0).")
    cs, first = np.unique(p["s"][mid], return_index=True)
    z = np.interp(s, cs, p["z"][mid][first])[:, None] - offs * fall / 100
    side = [q for q in np.unique(p["s"]) if (np.abs(p["s"] - q) < .01).sum() > 1]                                # places where a cross-section was measured
    if side:
        shape = []
        for q in side:
            m = np.abs(p["s"] - q) < .01
            o = np.argsort(p["off"][m])
            shape.append(np.interp(offs, p["off"][m][o], p["z"][m][o]) - np.interp(q, cs, p["z"][mid][first]))
        shape = np.array(shape)
        z = np.interp(s, cs, p["z"][mid][first])[:, None] + np.array([np.interp(s, side, shape[:, j]) for j in range(len(offs))]).T
    return s, z


def from_points(p: dict, r: Route, offs: np.ndarray) -> np.ndarray:
    """Ground from scattered survey points: triangles between the points (as in Civil 3D). Outside the points there is no ground."""
    from matplotlib.tri import LinearTriInterpolator, Triangulation
    tm = gf.TM(float(r.lon[0]), float(r.lat[0]), 1.0, 0.0, 0.0)
    xy = np.array([tm.xy(a, b) for a, b in zip(p["lon"], p["lat"])])
    _, keep = np.unique(np.round(xy, 2), axis=0, return_index=True)
    xy, h = xy[keep], p["z"][keep]
    if len(xy) < 4:
        raise NoWork("At least 4 survey points in different places are needed.")
    try:
        f = LinearTriInterpolator(Triangulation(xy[:, 0], xy[:, 1]), h)
    except (RuntimeError, ValueError):
        raise NoWork("All points lie on one straight line, so the ground beside it is unknown. Choose 'My points are the line'.") from None
    lon, lat = spread(r, offs)
    q = np.array([tm.xy(a, b) for a, b in zip(lon.ravel(), lat.ravel())])
    z = f(q[:, 0], q[:, 1]).filled(np.nan).reshape(lon.shape)
    mid = int(np.argmin(np.abs(offs)))
    if np.isnan(z[:, mid]).mean() > .05:
        raise NoWork("The line leaves the area of your survey points. Draw it inside, or measure more points.")
    ok = ~np.isnan(z[:, mid])
    z[:, mid] = np.interp(r.s, r.s[ok], z[ok, mid])
    for row in z:                                           # beside the survey: as high as the last measured place
        ok = ~np.isnan(row)
        row[~ok] = np.interp(offs[~ok], offs[ok], row[ok])
    return z


# ---------------- the design level ----------------
def canal_levels(s: np.ndarray, ground: np.ndarray, slope: float, deep: float, drop: float = .5) -> tuple[np.ndarray, list[dict]]:
    """Bed of a canal: starts `deep` m under the ground and falls by `slope` (m/m). Where the ground falls faster, the bed gets a step (drop structure)
    so that it never lies more than one step above its normal depth. Returns the bed after each station and the steps."""
    bed, steps = np.empty(len(s)), []
    bed[0] = ground[0] - deep
    for i in range(1, len(s)):
        bed[i] = bed[i - 1] - slope * (s[i] - s[i - 1])
        over = bed[i] - (ground[i] - deep)
        if over >= drop:
            n = math.floor(over / drop + 1e-9)
            bed[i] -= n * drop
            steps.append({"i": i, "s": float(s[i]), "m": n * drop})
    return bed, steps


def road_levels(s: np.ndarray, ground: np.ndarray, steepest: float, calm: float = 0) -> np.ndarray:
    """The level that never climbs more than `steepest` (m/m) and stays as close to the ground as possible (smallest largest difference)."""
    d = np.abs(s[:, None] - s[None, :]) * steepest

    def limit(z):
        return ((z[None, :] + d).min(1) + (z[None, :] - d).max(1)) / 2
    return limit(calmed(limit(ground)[:, None], s, calm)[:, 0]) if calm else limit(ground)


def grades(s: np.ndarray, level: np.ndarray) -> np.ndarray:
    return np.diff(level) / np.diff(s)


# ---------------- cross-sections ----------------
def canal_shape(bed: float, z: float, high: float, bank: float) -> list[tuple[float, float]]:
    """Half of the canal: (distance from the middle, height over the bed)."""
    return [(0, 0), (bed / 2, 0), (bed / 2 + z * high, high), (bed / 2 + z * high + bank, high)]


def road_shape(width: float, ditch: float = 0, nc: float = 1) -> list[tuple[float, float]]:
    """Half of the road; with a ditch of this depth (inner side 1.5:1, bottom .4 m) where the road lies in a cut."""
    out = [(0, 0), (width / 2, 0)]
    return out if ditch <= 0 else [*out, (width / 2 + 1.5 * ditch, -ditch), (width / 2 + 1.5 * ditch + .4, -ditch)]


def half(o: np.ndarray, z: np.ndarray, level: np.ndarray, shape: list, nc: float, nf: float) -> tuple[np.ndarray, np.ndarray]:
    """One side: finished surface (n, k) for the offsets o >= 0 and the offset where it meets the ground. nc, nf = slope of cut and fill (across : 1)."""
    x, y = np.array([p[0] for p in shape], float), np.array([p[1] for p in shape], float)
    end = x[-1]
    top = level[:, None] + np.interp(o, x, y)
    edge = level + y[-1]
    ground = np.array([np.interp(end, o, row) for row in z])
    far = np.clip(o - end, 0, None)
    up = edge[:, None] + far / max(nc, 1e-6)
    down = edge[:, None] - far / max(nf, 1e-6)
    in_cut = (ground > edge)[:, None]
    line = np.where(in_cut, up, down)
    met = (o >= end) & np.where(in_cut, line >= z, line <= z)
    met = np.maximum.accumulate(met, axis=1)                # from the first meeting outwards nothing is changed
    out = np.where(o <= end, top, np.where(met, z, line))
    reach = np.where(met.any(1), o[np.argmax(met, 1)], np.nan)
    return out, reach


def sections(offs: np.ndarray, z: np.ndarray, level: np.ndarray, shape: list, nc: float, nf: float, shape_cut: list | None = None) -> dict:
    """Cut and fill area (m²) at every station. shape_cut = other shape for a side that lies in a cut (road with ditch)."""
    wide = min(-offs[0], offs[-1])
    o = np.arange(0, wide + STEP / 2, STEP)
    out = {"o": o, "sides": {}}
    cut, fill = np.zeros(len(z)), np.zeros(len(z))
    for name, sign in (("left", -1), ("right", 1)):
        g = np.array([np.interp(sign * o, offs, row) for row in z])
        done, reach = half(o, g, level, shape, nc, nf)
        if shape_cut:
            edge = np.array([np.interp(shape[-1][0], o, row) for row in g]) > level + shape[-1][1]
            d2, r2 = half(o, g, level, shape_cut, nc, nf)
            done, reach = np.where(edge[:, None], d2, done), np.where(edge, r2, reach)
        diff = g - done
        cut += _area(np.clip(diff, 0, None))
        fill += _area(np.clip(-diff, 0, None))
        out["sides"][name] = {"ground": g, "done": done, "reach": reach}
    out |= {"cut": cut, "fill": fill, "open": bool(any(np.isnan(v["reach"]).any() for v in out["sides"].values()))}
    out["width"] = sum(np.where(np.isnan(v["reach"]), wide, v["reach"]) for v in out["sides"].values())
    return out


def _area(d: np.ndarray) -> np.ndarray:
    return (d[:, 1:] + d[:, :-1]).sum(1) / 2 * STEP


# ---------------- volumes ----------------
def volumes(s: np.ndarray, cut: np.ndarray, fill: np.ndarray, need: float = 1.1, usable: float = 1.0) -> dict:
    """Average end area. need = m³ of ground dug for 1 m³ of compacted fill; usable = share of the cut that is good for fill."""
    d = np.diff(s)
    c, f = (cut[1:] + cut[:-1]) / 2 * d, (fill[1:] + fill[:-1]) / 2 * d
    run = np.r_[0, np.cumsum(c * usable - f * need)]
    total_c, total_f = float(c.sum()), float(f.sum())
    left = total_c * usable - total_f * need
    return {"cut": c, "fill": f, "cut_m3": total_c, "fill_m3": total_f, "haul": run, "borrow": max(-left, 0.0), "spoil": max(left, 0.0) + total_c * (1 - usable), "need": need, "usable": usable}


def balance(s: np.ndarray, offs: np.ndarray, z: np.ndarray, level: np.ndarray, make, need: float, usable: float) -> float:
    """How far (m) the whole line must be lifted (+) or lowered (-) so that the cut is just enough for the fill. make(level) = sections."""
    def rest(up):
        q = make(level + up)
        v = volumes(s, q["cut"], q["fill"], need, usable)
        return v["cut_m3"] * usable - v["fill_m3"] * need
    a, b = -3.0, 3.0
    if rest(a) < 0 or rest(b) > 0:
        return 0.0
    for _ in range(18):
        m = (a + b) / 2
        a, b = (m, b) if rest(m) > 0 else (a, m)
    return round((a + b) / 2, 3)


# ---------------- where water crosses the line ----------------
def crossings(g: te.Grid, f: te.Flow, r: Route, km2: float = .03, apart: float = 80, most: int = 15) -> list[dict]:
    """Places where a stream or a wet valley crosses the line: distance, land above, longest way, fall and slope. 'more' = the land goes on outside the map."""
    fine = np.arange(0, r.length, max(g.size / 2, 2))
    lon, lat = np.interp(fine, r.s, r.lon), np.interp(fine, r.s, r.lat)
    cells = [g.cell(float(a), float(b)) for a, b in zip(lat, lon)]
    size = g.size ** 2
    here = np.array([f.cells[y, x] * size if 0 <= y < g.shape[0] and 0 <= x < g.shape[1] else 0 for y, x in cells])
    out, left = [], here.copy()
    steep = te.slope_pct(g)
    while len(out) < most and left.max() >= km2 * 1e6:
        i = int(left.argmax())
        left[np.abs(fine - fine[i]) < apart] = 0
        mask, dist = te.upstream(f, *cells[i])
        if any(mask[cells[int(np.argmin(np.abs(fine - o["s"])))]] and o["m2"] > .8 * here[i] for o in out):
            continue                                        # the line runs along the same stream: one crossing is enough
        far = int(np.argmax(dist))
        out.append({"s": float(fine[i]), "lon": float(lon[i]), "lat": float(lat[i]), "m2": float((mask * g.areas[:, None]).sum()), "way": max(float(dist.flat[far]) * g.size, g.size),
                    "fall": max(float(g.z.flat[far]) - float(f.filled[cells[i]]), 0.0), "slope": float(np.nanmean(steep[mask])), "more": bool(te.touches(mask, 2))})
    return sorted(out, key=lambda c: c["s"])


def around_line(pts: list[tuple[float, float]], tile=te.fetch_tile, most: int = 700_000) -> te.Grid:
    """Open heights around a line, with as much land beside it as the calculation can hold (the streams come from there)."""
    xy = np.array([te.world(b, a, te.BEST) for a, b in pts])
    lo, hi = xy.min(0), xy.max(0)
    w, h = hi - lo
    if (w + 40) * (h + 40) > most:
        raise NoWork("The line is too long for one calculation. Draw a part of at most about 15 km.")
    rim = 20
    while rim < 250 and (w + 2 * rim + 20) * (h + 2 * rim + 20) < most:
        rim += 10
    return te.grid(te.BEST, int(lo[0]) - rim, int(lo[1]) - rim, int(w) + 2 * rim + 1, int(h) + 2 * rim + 1, tile)
