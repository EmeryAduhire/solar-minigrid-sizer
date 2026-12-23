"""Terrain engine: open height data, flow of water over the land, the catchment above a point, contours, storage behind a dam. No screen code.

Heights: Terrain Tiles on AWS (Mapzen/Tilezen; in Africa mostly SRTM, about 30 m on the ground). Needs only numpy and Pillow.
Water flow: hollows are filled with a priority flood (Barnes, Lehman, Mulla 2014), then every cell gives its water to the steepest of its 8 neighbours (D8).
Good for planning. Not for construction: that needs levels measured in the field.
"""
from __future__ import annotations

import heapq
import io
import math
from dataclasses import dataclass

import numpy as np
import requests
from PIL import Image

TILES = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{}/{}/{}.png"
SOURCE = "Terrain Tiles on AWS (SRTM and other public sources)"
R = 6378137.0
BEST = 13                                                   # zoom: 13 is about 19 m per cell at the equator, finer than the data itself
CELLS = 420_000                                             # most cells in one calculation, so that it stays quick


class NoTerrain(Exception):
    """The message says why there is no answer and what to do."""


# ---------------- grid of heights ----------------
@dataclass
class Grid:
    """Square cells of the web map. z[row, column], row 0 is the northern edge."""
    z: np.ndarray
    zoom: int
    x0: int                                                 # number of the first column and row on the world map at this zoom
    y0: int

    @property
    def shape(self):
        return self.z.shape

    def lonlat(self, row, col):
        """Place of the corner (row, col); + .5 gives the middle of a cell."""
        n = 256 * 2 ** self.zoom
        lon = (self.x0 + np.asarray(col, float)) / n * 360 - 180
        lat = np.degrees(np.arctan(np.sinh(math.pi * (1 - 2 * (self.y0 + np.asarray(row, float)) / n))))
        return lon, lat

    def at(self, lat: float, lon: float) -> tuple[float, float]:
        """(row, column) with decimals; whole numbers are the corners of cells."""
        x, y = world(lat, lon, self.zoom)
        return y - self.y0, x - self.x0

    def cell(self, lat: float, lon: float) -> tuple[int, int]:
        r, c = self.at(lat, lon)
        return int(math.floor(r)), int(math.floor(c))

    def tif(self) -> tuple[float, float, float, int]:
        """Upper left corner, side of a cell and EPSG number for a GeoTIFF."""
        s = 2 * math.pi * R / (256 * 2 ** self.zoom)
        return self.x0 * s - math.pi * R, math.pi * R - self.y0 * s, s, 3857

    @property
    def size(self) -> float:
        """Side of a cell on the ground in m, in the middle of the grid."""
        _, lat = self.lonlat(self.shape[0] / 2, 0)
        return 2 * math.pi * R / (256 * 2 ** self.zoom) * math.cos(math.radians(float(lat)))

    @property
    def areas(self) -> np.ndarray:
        """Area of one cell in each row, m²."""
        _, lat = self.lonlat(np.arange(self.shape[0]) + .5, 0)
        return (2 * math.pi * R / (256 * 2 ** self.zoom) * np.cos(np.radians(lat))) ** 2


class FileGrid(Grid):
    """Heights of a file of the user (drone, survey, another model): gis_files.read_geotiff. Large files are averaged to at most `most` cells."""

    def __init__(self, got: dict, most: int = CELLS):
        z, self.tm = got["z"], got["tm"]
        k = max(int(math.ceil(math.sqrt(z.size / most))), 1)
        if k > 1:
            h, w = z.shape[0] // k * k, z.shape[1] // k * k
            part = z[:h, :w].reshape(h // k, k, w // k, k)
            with np.errstate(invalid="ignore"):
                n = np.isfinite(part).sum((1, 3))
                z = np.where(n * 2 >= k * k, np.nansum(part, (1, 3)) / np.maximum(n, 1), np.nan)
        super().__init__(z, 0, 0, 0)
        self.left, self.top, self.dx, self.dy, self.averaged = got["x0"], got["y0"], got["dx"] * k, got["dy"] * k, k
        if min(z.shape) < 10:
            raise NoTerrain("This height file is too small.")
        if not np.isfinite(z).any():
            raise NoTerrain("This height file has no heights.")

    def lonlat(self, row, col):
        x, y = self.left + np.asarray(col, float) * self.dx, self.top - np.asarray(row, float) * self.dy
        if self.tm is None:
            return x, y
        if self.tm == "web":
            return np.degrees(x / R), np.degrees(np.arctan(np.sinh(y / R)))
        x, y = np.broadcast_arrays(x, y)
        got = [self.tm.lonlat(float(a), float(b)) for a, b in zip(x.ravel(), y.ravel())]
        return np.array([g[0] for g in got]).reshape(x.shape), np.array([g[1] for g in got]).reshape(x.shape)

    def at(self, lat, lon):
        x, y = (lon, lat) if self.tm is None else (math.radians(lon) * R, math.asinh(math.tan(math.radians(lat))) * R) if self.tm == "web" else self.tm.xy(lon, lat)
        return (self.top - y) / self.dy, (x - self.left) / self.dx

    def _sides(self) -> tuple[float, float]:
        if self.tm is None:
            lat = self.top - self.shape[0] / 2 * self.dy
            return self.dx * 111320 * math.cos(math.radians(lat)), self.dy * 110574
        if self.tm == "web":
            k = math.cos(math.radians(float(self.lonlat(self.shape[0] / 2, 0)[1])))
            return self.dx * k, self.dy * k
        return self.dx, self.dy

    @property
    def size(self) -> float:
        a, b = self._sides()
        return math.sqrt(a * b)

    @property
    def areas(self) -> np.ndarray:
        a, b = self._sides()
        return np.full(self.shape[0], a * b)

    def tif(self):
        if self.tm not in (None, "web") or abs(self.dx / self.dy - 1) > 1e-6:
            raise NoTerrain("You have this height file already.")
        return self.left, self.top, self.dx, 4326 if self.tm is None else 3857


def world(lat: float, lon: float, zoom: int) -> tuple[float, float]:
    n = 256 * 2 ** zoom
    return (lon + 180) / 360 * n, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n


def fetch_raw(zoom: int, x: int, y: int) -> bytes:
    r = requests.get(TILES.format(zoom, x, y), timeout=20)
    r.raise_for_status()
    return r.content


def decode(png: bytes) -> np.ndarray:
    a = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"), dtype=np.float64)
    return a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768


def fetch_tile(zoom: int, x: int, y: int) -> np.ndarray:
    return decode(fetch_raw(zoom, x, y))


def grid(zoom: int, x0: int, y0: int, width: int, height: int, tile=fetch_tile) -> Grid:
    """Heights of a window of the world map (cells at this zoom)."""
    from concurrent.futures import ThreadPoolExecutor
    tx, ty = range(x0 // 256, (x0 + width - 1) // 256 + 1), range(y0 // 256, (y0 + height - 1) // 256 + 1)
    jobs = [(zoom, x, y) for y in ty for x in tx]
    with ThreadPoolExecutor(16) as ex:
        got = list(ex.map(lambda j: tile(*j), jobs))
    big = np.vstack([np.hstack(got[i * len(tx):(i + 1) * len(tx)]) for i in range(len(ty))])
    r, c = y0 - ty[0] * 256, x0 - tx[0] * 256
    return Grid(big[r:r + height, c:c + width].copy(), zoom, x0, y0)


def around(lat: float, lon: float, zoom: int, side: int, tile=fetch_tile) -> Grid:
    x, y = world(lat, lon, zoom)
    return grid(zoom, int(x) - side // 2, int(y) - side // 2, side, side, tile)


# ---------------- flow of water ----------------
NEXT = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]


@dataclass
class Flow:
    """down[i] = cell that gets the water of cell i (-1 = leaves the map); order = lowest first, so down[i] always comes before i."""
    down: np.ndarray
    order: np.ndarray
    filled: np.ndarray
    cells: np.ndarray                                       # number of cells that drain through each cell, itself included


def flow(z: np.ndarray) -> Flow:
    h, w = z.shape
    H, W = h + 2, w + 2                                     # a frame of closed cells makes the border checks unnecessary
    pad = np.full((H, W), np.inf)
    hole = ~np.isfinite(z)
    pad[1:-1, 1:-1] = np.where(hole, np.inf, z)
    lev = pad.ravel().tolist()
    closed = bytearray(H * W)
    for i in np.flatnonzero(np.pad(hole, 1)).tolist():
        closed[i] = 1
    for i in range(W):
        closed[i] = closed[(H - 1) * W + i] = 1
    for i in range(H):
        closed[i * W] = closed[i * W + W - 1] = 1
    par = [-1] * (H * W)
    order, heap, steps = [], [], [dy * W + dx for dy, dx in NEXT]
    rim = edge(z)
    for c in np.flatnonzero(np.pad(rim, 1)).tolist():
        closed[c] = 1
        heap.append((lev[c], c))
    heapq.heapify(heap)
    push, pop, add = heapq.heappush, heapq.heappop, order.append
    while heap:
        e, c = pop(heap)
        add(c)
        for s in steps:
            n = c + s
            if not closed[n]:
                closed[n] = 1
                par[n] = c
                if lev[n] <= e:
                    lev[n] = e                              # a hollow or a flat place: filled to the level where it runs over
                push(heap, (lev[n], n))
    fill = np.array(lev).reshape(H, W)
    # steepest neighbour on the filled land; on flat places the way found by the flood
    best, down = np.full((h, w), 0.0), np.array(par).reshape(H, W)[1:-1, 1:-1].copy()
    me, idx = fill[1:-1, 1:-1], np.arange(H * W).reshape(H, W)
    for dy, dx in NEXT:
        other = fill[1 + dy:H - 1 + dy, 1 + dx:W - 1 + dx]
        with np.errstate(invalid="ignore"):
            s = (me - other) / math.hypot(dy, dx)
        better = np.isfinite(other) & ~hole & (s > best + 1e-12)
        best[better] = s[better]
        down[better] = idx[1 + dy:H - 1 + dy, 1 + dx:W - 1 + dx][better]
    small = lambda a: np.where(a < 0, -1, (a // W - 1) * w + a % W - 1)          # noqa: E731  back to the grid without frame
    down, order = small(down).ravel(), small(np.array(order))
    down[(rim | hole).ravel()] = -1
    n = [1] * (h * w)
    dl = down.tolist()
    for c in reversed(order.tolist()):
        d = dl[c]
        if d >= 0:
            n[d] += n[c]
    return Flow(down, order, fill[1:-1, 1:-1], np.array(n).reshape(h, w))


def edge(z: np.ndarray) -> np.ndarray:
    """Cells at the border of the map or beside a place without height."""
    hole = ~np.isfinite(z)
    p = np.pad(hole, 1, constant_values=True)
    near = np.zeros(z.shape, bool)
    for dy, dx in NEXT:
        near |= p[1 + dy:p.shape[0] - 1 + dy, 1 + dx:p.shape[1] - 1 + dx]
    return near & ~hole


def snap(f: Flow, row: int, col: int, cells: float) -> tuple[int, int]:
    """The cell with most water within this distance: people do not touch the river exactly."""
    h, w = f.cells.shape
    k = max(int(math.ceil(cells)), 0)
    r0, c0 = max(row - k, 0), max(col - k, 0)
    part = f.cells[r0:row + k + 1, c0:col + k + 1]
    yy, xx = np.mgrid[r0:r0 + part.shape[0], c0:c0 + part.shape[1]]
    part = np.where((yy - row) ** 2 + (xx - col) ** 2 <= max(cells, .5) ** 2, part, 0)
    i = int(part.argmax())
    return r0 + i // part.shape[1], c0 + i % part.shape[1]


def upstream(f: Flow, row: int, col: int) -> tuple[np.ndarray, np.ndarray]:
    """(cells whose water passes this cell, distance along the water to it in cells)."""
    h, w = f.cells.shape
    start, dl = row * w + col, f.down.tolist()
    dist = [-1.0] * (h * w)
    dist[start] = 0.0
    started = False
    for c in f.order.tolist():
        if c == start:
            started = True
        elif started:
            d = dl[c]
            if d >= 0 and dist[d] >= 0:
                dist[c] = dist[d] + (1.0 if abs(c - d) in (1, w) else 1.4142135623730951)
    a = np.array(dist).reshape(h, w)
    return a >= 0, a


def touches(mask: np.ndarray, rim: int = 2) -> bool:
    """The catchment reaches the border of the window, so a part of it may be missing."""
    return bool(mask[:rim].any() or mask[-rim:].any() or mask[:, :rim].any() or mask[:, -rim:].any())


# ---------------- the catchment of a point ----------------
def slope_pct(g: Grid) -> np.ndarray:
    """Slope of each cell in % (Horn)."""
    p = np.pad(g.z, 1, mode="edge")
    dx = (p[:-2, 2:] + 2 * p[1:-1, 2:] + p[2:, 2:] - p[:-2, :-2] - 2 * p[1:-1, :-2] - p[2:, :-2]) / (8 * g.size)
    dy = (p[2:, :-2] + 2 * p[2:, 1:-1] + p[2:, 2:] - p[:-2, :-2] - 2 * p[:-2, 1:-1] - p[:-2, 2:]) / (8 * g.size)
    return 100 * np.hypot(dx, dy)


FIRST = ((13, 320), (11, 512), (10, 512))                    # (zoom, side of the window in cells): where is the river?
THEN = ((11, 768), (10, 896), (9, 1000), (8, 900))          # larger windows, until the whole catchment is inside


def catchment(lat: float, lon: float, reach_m: float = 200, tile=fetch_tile, cells: int = CELLS) -> dict:
    """The land whose water passes the point: the largest river within reach_m of it. A window grows until the whole catchment is inside, then the best detail that fits is used.

    The answer also has 'rough_m2', the area in the other view (another measure of the same thing: the two should agree; None if there was no other view), and
    'larger', a much larger river a little further away, which the person may have meant."""
    seen = {}

    def look(zoom, side, reach):
        if (zoom, side) not in seen:
            g = around(lat, lon, zoom, side, tile)
            seen[zoom, side] = (g, flow(g.z))
        g, f = seen[zoom, side]
        r, c = snap(f, *g.cell(lat, lon), max(reach / g.size, 1.0))
        return float(f.cells[r, c]) * g.size ** 2, g, f, r, c

    first = [look(z, side, reach_m) for z, side in FIRST]       # in a flat marsh the river is seen better from far, a brook better from near
    best = max(x[0] for x in first)
    start = next(i for i, x in enumerate(first) if x[0] > best / 3)
    todo = [FIRST[start]] + [x for x in THEN if x[0] <= FIRST[start][0] - (0 if FIRST[start][0] < 13 else 2)]
    for zoom, side in todo:
        m2, g, f, r, c = look(zoom, side, reach_m)
        mask, dist = upstream(f, r, c)
        if not touches(mask, side // 9):                    # near the border of a window a flat valley can run backwards: stay away from it
            break
    else:
        raise NoTerrain("This river comes from very far: its catchment is larger than this tool can hold. Choose a point higher up.")
    rough = float((mask * g.areas[:, None]).sum())
    rows, cols = np.where(mask.any(1))[0], np.where(mask.any(0))[0]
    rim = max(6, int(.08 * max(rows[-1] - rows[0], cols[-1] - cols[0])))
    top, left, high, wide = int(rows[0]) - rim, int(cols[0]) - rim, int(rows[-1] - rows[0]) + 1 + 2 * rim, int(cols[-1] - cols[0]) + 1 + 2 * rim
    base, other = g, None
    for zoom in range(BEST, base.zoom, -1):
        k = 2 ** (zoom - base.zoom)
        if high * wide * k * k > cells:
            continue
        g2 = grid(zoom, (base.x0 + left) * k, (base.y0 + top) * k, wide * k, high * k, tile)
        f2 = flow(g2.z)
        r2, c2 = _matching(g2, f2, lat, lon, max(reach_m, 1.5 * base.size), rough)
        m2, d2 = upstream(f2, r2, c2)
        fine = float((m2 * g2.areas[:, None]).sum())
        if not touches(m2) and .8 < fine / rough < 1.25:
            g, f, r, c, mask, dist, other = g2, f2, r2, c2, m2, d2, rough
        else:                                               # the two views disagree: keep the rough one and let the page say so
            other = fine
        break
    out = describe(g, f, r, c, mask, dist)
    out["rough_m2"], out["larger"] = other, None
    for zoom, side in FIRST:                                    # only what was already read, so this costs nothing
        g3, f3 = seen[zoom, side]
        row, col = g3.cell(lat, lon)
        k = int(1200 / g3.size) + 1
        part = f3.cells[max(row - k, 0):row + k + 1, max(col - k, 0):col + k + 1] * g3.size ** 2
        yy, xx = np.mgrid[max(row - k, 0):max(row - k, 0) + part.shape[0], max(col - k, 0):max(col - k, 0) + part.shape[1]]
        far = np.where((part > 4 * max(rough, out["area_m2"])) & (part > 5e6), np.hypot(yy - row, xx - col), np.inf)
        i = int(far.argmin())
        if far.flat[i] * g3.size <= 1200:
            lo, la = g3.lonlat(yy.flat[i] + .5, xx.flat[i] + .5)
            if out["larger"] is None or part.flat[i] > 4 * out["larger"]["m2"]:
                out["larger"] = {"m2": float(part.flat[i]), "lat": float(la), "lon": float(lo), "away_m": float(far.flat[i] * g3.size)}
    return out


def catchment_in(g: Grid, lat: float, lon: float, reach_m: float = 200) -> dict:
    """The same for a height file of the user."""
    r, c = g.cell(lat, lon)
    if not (0 <= r < g.shape[0] and 0 <= c < g.shape[1]) or not np.isfinite(g.z[r, c]):
        raise NoTerrain("The point is outside your height file. Touch a point inside its border.")
    f = flow(g.z)
    r, c = snap(f, r, c, max(reach_m / g.size, 1.0))
    mask, dist = upstream(f, r, c)
    out = describe(g, f, r, c, mask, dist)
    return out | {"rough_m2": None, "larger": None}


def _matching(g: Grid, f: Flow, lat: float, lon: float, reach: float, m2: float) -> tuple[int, int]:
    """The cell near the point whose catchment has about this size; of equal ones the nearest."""
    row, col = g.cell(lat, lon)
    k = int(math.ceil(max(reach / g.size, 1.5)))
    r0, c0 = max(row - k, 0), max(col - k, 0)
    part = f.cells[r0:row + k + 1, c0:col + k + 1] * g.size ** 2
    yy, xx = np.mgrid[r0:r0 + part.shape[0], c0:c0 + part.shape[1]]
    far = np.hypot(yy - row, xx - col)
    bad = np.abs(np.log(part / m2)) + .02 * far / k
    bad[far > k] = np.inf
    i = int(bad.argmin())
    return r0 + i // part.shape[1], c0 + i % part.shape[1]


def describe(g: Grid, f: Flow, r: int, c: int, mask: np.ndarray, dist: np.ndarray) -> dict:
    """Area, border, slope, longest way of the water and height curve."""
    area = float((mask * g.areas[:, None]).sum())
    z = np.where(mask, g.z, np.nan)
    far = int(np.argmax(dist))
    w = mask.shape[1]
    way, i = [], far
    dl, stop = f.down, r * w + c
    while True:
        way.append((i // w, i % w))
        if i == stop:
            break
        i = int(dl[i])
    z0, z1 = float(f.filled[r, c]), float(g.z.flat[far])
    length = float(dist.flat[far]) * g.size
    # slope between 10 % and 85 % of the main stream: less disturbed by the steep first metres
    n = len(way)
    a, b = way[int(.85 * (n - 1))], way[int(.10 * (n - 1))]
    s1085 = (float(f.filled[b]) - float(f.filled[a])) / max(.75 * length, 1) * 100
    lo, la = g.lonlat(np.array([p[0] for p in way]) + .5, np.array([p[1] for p in way]) + .5)
    sl = slope_pct(g)[mask]
    ring = outline(mask)
    q = np.nanpercentile(z, [0, 5, 10, 25, 50, 75, 90, 95, 100])
    olon, olat = g.lonlat(r + .5, c + .5)
    border = _ring_m(g, ring)
    return {"grid": g, "flow": f, "row": r, "col": c, "mask": mask, "dist": dist, "lat": float(olat), "lon": float(olon), "area_m2": area, "cells": int(mask.sum()), "cell_m": g.size, "zoom": g.zoom,
            "low": float(np.nanmin(z)), "high": float(np.nanmax(z)), "mean": float(np.nanmean(z)), "outlet": z0, "length_m": max(length, g.size), "drop_m": max(z1 - z0, 0.0),
            "stream_pct": max(s1085, .01), "slope_pct": float(np.nanmean(sl)), "steep": {k: float((sl > k).mean() * 100) for k in (5, 16, 30)}, "heights": [float(v) for v in q], "border_m": border,
            "round": 4 * math.pi * area / border ** 2 if border else 0.0, "ring": [(float(x), float(y)) for x, y in zip(*g.lonlat([p[0] for p in ring], [p[1] for p in ring]))],
            "way": [(float(x), float(y)) for x, y in zip(lo, la)], "edge": bool((mask & edge(g.z)).any())}


def outline(mask: np.ndarray) -> list[tuple[int, int]]:
    """Outer border of the cells as corner points (row, column), first point repeated at the end. D8 joins cells at corners, so the walk keeps them together."""
    h, w = mask.shape
    m = np.zeros((h + 2, w + 2), bool)
    m[1:-1, 1:-1] = mask
    r, c = np.argwhere(m)[0]                                # the first cell of the first row: its upper left corner is on the border
    start = p = (int(r), int(c))
    way, out = 0, []                                        # 0 right, 1 down, 2 left, 3 up; the catchment is on the right hand
    step = [(0, 1), (1, 0), (0, -1), (-1, 0)]
    look = [((-1, 0), (0, 0)), ((0, 0), (0, -1)), ((0, -1), (-1, -1)), ((-1, -1), (-1, 0))]          # cell to the left and to the right of each way, from a corner
    while True:
        out.append(p)
        for turn in (-1, 0, 1, 2):                          # left first: this keeps cells together that touch only at a corner
            k = (way + turn) % 4
            le, ri = look[k]
            if m[p[0] + ri[0], p[1] + ri[1]] and not m[p[0] + le[0], p[1] + le[1]]:
                way = k
                break
        p = (p[0] + step[way][0], p[1] + step[way][1])
        if p == start:
            break
    out.append(start)
    keep = [out[0]] + [b for a, b, d in zip(out, out[1:], out[2:]) if (b[0] - a[0]) * (d[1] - b[1]) != (b[1] - a[1]) * (d[0] - b[0])] + [out[-1]]
    return [(a - 1, b - 1) for a, b in keep]


def _ring_m(g: Grid, ring: list) -> float:
    """Length of the border without its steps: the line through the middle of each step."""
    p = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(ring, ring[1:])]
    return sum(math.dist(a, b) for a, b in zip(p, p[1:] + p[:1])) * g.size


# ---------------- drainage lines, contours, shade ----------------
def streams(c: dict, km2: float) -> list[dict]:
    """Lines of the water where more than km2 flows together: [{'line': [(lon, lat)], 'order': Strahler, 'km2', 'm'}]."""
    g, f, mask = c["grid"], c["flow"], c["mask"]
    w = mask.shape[1]
    need = km2 * 1e6 / g.size ** 2
    on = (f.cells >= need) & mask
    on.flat[c["row"] * w + c["col"]] = True
    idx = [i for i in f.order.tolist() if on.flat[i]]
    dl, stop = f.down.tolist(), c["row"] * w + c["col"]
    into: dict[int, list[int]] = {}
    for i in idx:
        if i != stop and dl[i] >= 0:
            into.setdefault(dl[i], []).append(i)
    order: dict[int, int] = {}
    for i in reversed(idx):
        o = sorted((order[k] for k in into.get(i, [])), reverse=True)
        order[i] = 1 if not o else o[0] + 1 if len(o) > 1 and o[0] == o[1] else o[0]
    out = []
    for i in idx:
        ups = into.get(i, [])
        if len(ups) == 1 and i != stop:
            continue                                        # in the middle of a line
        for u in (ups if ups else []):
            line = [i, u]
            while len(into.get(line[-1], [])) == 1:
                line.append(into[line[-1]][0])
            line.reverse()
            lo, la = g.lonlat(np.array(line) // w + .5, np.array(line) % w + .5)
            m = sum(1.0 if abs(a - b) in (1, w) else math.sqrt(2) for a, b in zip(line, line[1:])) * g.size
            out.append({"line": [(float(x), float(y)) for x, y in zip(lo, la)], "order": order[line[-2]], "km2": float(f.cells.flat[line[-2]] * g.size ** 2 / 1e6), "m": m})
    return out


def nice_step(span: float, lines: int = 12) -> float:
    raw = max(span / lines, .5)
    k = 10 ** math.floor(math.log10(raw))
    return next(v * k for v in (1, 2, 5, 10) if v * k >= raw - 1e-9)


def contours(g: Grid, step: float, mask: np.ndarray | None = None) -> list[dict]:
    """[{'h': height, 'line': [(lon, lat)]}] through the middle of the cells; the land is smoothed a little, or old radar noise makes the lines shake."""
    import contourpy
    z = smooth(g.z)
    if mask is not None:
        z = np.ma.masked_where(~mask, z)
    lo, hi = float(np.min(z)), float(np.max(z))
    gen, out = contourpy.contour_generator(z=z), []
    for h in np.arange(math.ceil(lo / step) * step, hi, step):
        for ln in gen.lines(float(h)):
            if len(ln) > 3:
                x, y = g.lonlat(ln[:, 1] + .5, ln[:, 0] + .5)
                out.append({"h": float(h), "line": [(float(a), float(b)) for a, b in zip(x, y)]})
    return out


def smooth(z: np.ndarray) -> np.ndarray:
    p = np.pad(z, 1, mode="edge")
    return (4 * p[1:-1, 1:-1] + 2 * (p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:]) + p[:-2, :-2] + p[:-2, 2:] + p[2:, :-2] + p[2:, 2:]) / 16


def shade(g: Grid, sun: float = 315, high: float = 45, lift: float = 1.5) -> np.ndarray:
    """Light and shadow of the land, 0 to 1 (sun from the north-west)."""
    z = smooth(g.z) * lift
    dy, dx = np.gradient(z, g.size)
    s, a = np.arctan(np.hypot(dx, dy)), np.arctan2(-dx, dy)
    zen, az = math.radians(90 - high), math.radians(sun)
    return np.clip(math.cos(zen) * np.cos(s) + math.sin(zen) * np.sin(s) * np.cos(az - a), 0, 1)


def aspect(c: dict) -> dict[str, float]:
    """Share of the catchment (%) that looks to each side; almost flat land (under 2 %) is counted apart."""
    g, m = c["grid"], c["mask"]
    dy, dx = np.gradient(smooth(g.z), g.size)
    look = (np.degrees(np.arctan2(-dx, dy)) + 360) % 360                        # 0 = north: the land goes down to the north
    flat = np.hypot(dx, dy) < .02
    out = {n: float(((np.floor((look + 45) % 360 / 90) == i) & m & ~flat).sum() / m.sum() * 100) for i, n in enumerate(("North", "East", "South", "West"))}
    return out | {"Flat": float((flat & m).sum() / m.sum() * 100)}


# ---------------- storage behind a dam ----------------
def reservoir(c: dict, height: float, steps: int = 10) -> dict:
    """A wall of this height at the point: water surface and volume. Counted cell by cell on the land upstream, connected to the wall."""
    g, mask = c["grid"], c["mask"]
    base = float(c["flow"].filled[c["row"], c["col"]])
    top = base + height
    z = np.maximum(g.z, base)
    wet = _joined(mask & (z < top), c["row"], c["col"])
    if (wet & edge(g.z)).any():
        raise NoTerrain("The lake would reach the border of the map. Choose a lower wall.")
    a = np.broadcast_to(g.areas[:, None], z.shape)
    curve = []
    for k in range(steps + 1):
        h = height * k / steps
        d = np.clip(base + h - z, 0, None) * wet
        curve.append({"h": h, "m2": float(((d > 0) * a).sum()), "m3": float((d * a).sum())})
    return {"base": base, "top": top, "m3": curve[-1]["m3"], "m2": curve[-1]["m2"], "curve": curve, "wet": wet, "cells": int(wet.sum())}


def middle(c: dict) -> tuple[float, float]:
    """(lat, lon) of the middle of the catchment."""
    rows, cols = np.where(c["mask"])
    lo, la = c["grid"].lonlat(rows.mean() + .5, cols.mean() + .5)
    return float(la), float(lo)


def _joined(m: np.ndarray, r: int, c: int) -> np.ndarray:
    """The part of m that hangs together with the cell (r, c)."""
    out = np.zeros_like(m)
    if not m[r, c]:
        return out
    h, w = m.shape
    todo, out[r, c] = [(r, c)], True
    while todo:
        y, x = todo.pop()
        for dy, dx in NEXT:
            a, b = y + dy, x + dx
            if 0 <= a < h and 0 <= b < w and m[a, b] and not out[a, b]:
                out[a, b] = True
                todo.append((a, b))
    return out


def dam(c: dict, height: float) -> dict:
    """The wall across the valley, square to the river: length at its top, the shape of the valley under it, and the earth for a simple wall
    (top 4 m wide and 1 m above the water, sides 1:3 and 1:2.5). 'open' = no valley: beside the river the land is lower than the river."""
    g, way = c["grid"], c["way"]
    k = math.cos(math.radians(c["lat"]))
    far = way[max(len(way) - 1 - max(int(250 / g.size), 3), 0)]                 # the river just above the wall gives its direction
    ex, ey = (c["lon"] - far[0]) * 111320 * k, (c["lat"] - far[1]) * 110574
    n = math.hypot(ex, ey) or 1.0
    ux, uy = -ey / n, ex / n
    base, top = c["outlet"], c["outlet"] + height
    pts, ends = [], []
    for side in (-1, 1):
        line, step = [], g.size / 2
        for i in range(1, 400):
            d = i * step
            la, lo = c["lat"] + side * uy * d / 110574, c["lon"] + side * ux * d / (111320 * k)
            r, q = g.cell(la, lo)
            if not (0 <= r < g.shape[0] and 0 <= q < g.shape[1]) or not np.isfinite(g.z[r, q]):
                break
            z = height_at(g, la, lo)
            line.append((side * d, z, lo, la))
            if z >= top and d > g.size:
                break
        ends.append(line[-1] if line and line[-1][1] >= top else None)
        pts += line
    pts = sorted([*pts, (0.0, base, c["lon"], c["lat"])])
    open_ = not all(ends) or min(p[1] for p in pts) < base - max(1.0, .3 * height)
    x, high = np.array([p[0] for p in pts]), np.clip(top + 1 - np.array([p[1] for p in pts]), 0, None)
    sec = 4 * high + 2.75 * high ** 2
    return {"points": [(a, z) for a, z, _, _ in pts], "open": open_, "earth": None if open_ else float(((sec[1:] + sec[:-1]) / 2 * np.diff(x)).sum()), "m": None if open_ else ends[1][0] - ends[0][0], "line": [(p[2], p[3]) for p in (pts[0], pts[-1])], "top": top, "base": base}


def profile(g: Grid, pts: list[tuple[float, float]], n: int = 200) -> list[tuple[float, float]]:
    """(distance m, height m) along a line of (lon, lat) points."""
    k = math.cos(math.radians(pts[0][1]))
    xy = [((x - pts[0][0]) * 111320 * k, (y - pts[0][1]) * 110574) for x, y in pts]
    cum = [0.0]
    for a, b in zip(xy, xy[1:]):
        cum.append(cum[-1] + math.dist(a, b))
    d = np.linspace(0, cum[-1], n)
    lon, lat = np.interp(d, cum, [p[0] for p in pts]), np.interp(d, cum, [p[1] for p in pts])
    return [(float(s), height_at(g, float(la), float(lo))) for s, la, lo in zip(d, lat, lon)]


def height_at(g: Grid, lat: float, lon: float) -> float:
    """Height between the four nearest cells."""
    y, x = g.at(lat, lon)
    x, y = x - .5, y - .5
    c, r = int(min(max(math.floor(x), 0), g.shape[1] - 2)), int(min(max(math.floor(y), 0), g.shape[0] - 2))
    u, v = min(max(x - c, 0), 1), min(max(y - r, 0), 1)
    z = g.z
    return float((z[r, c] * (1 - u) + z[r, c + 1] * u) * (1 - v) + (z[r + 1, c] * (1 - u) + z[r + 1, c + 1] * u) * v)
