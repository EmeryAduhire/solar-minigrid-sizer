"""A canal, drain or road from start to end: puts earthwork.py, canal.py and flood.py together, judges the result, counts the quantities. No screen code."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

import canal as ca
import earthwork as ew
import flood as fl
import gis_files as gf

CANAL, ROAD = "Canal or drain", "Road"
STRIP = .20                                                 # m of topsoil


@dataclass
class Work:
    kind: str = CANAL
    # canal
    q: float = .1                                           # m³/s
    wall: str = "Clay loam"
    care: str = "Some grass and weeds"
    slope: float = .002                                     # m/m, of the bed
    bed: float = 0                                          # m, 0 = the program chooses
    side: float = 0                                         # across : 1, 0 = table of FAO
    bank: float = .5                                        # m, top of the bank
    deep: float = 0                                         # m bed under the ground, 0 = the water depth
    drop: float = .5                                        # m, one drop structure
    # road
    width: float = 6.0
    steepest: float = .10
    calm: float = 60                                        # m over which the road level is rounded
    ditch: float = .4
    gravel: float = .15
    level: bool = True                                      # lift or lower until cut and fill balance
    # both
    nc: float = 1.0
    nf: float = 1.5
    lift: float = 0.0                                       # m, own wish: whole line higher (+) or lower (−)
    need: float = 1.1                                       # m³ dug for 1 m³ of compacted fill
    usable: float = 1.0                                     # share of the cut that is good for fill
    rock: float = 0.0                                       # share of the cut that is rock
    own: list = field(default_factory=list)                 # own levels [(distance, level)], empty = the program chooses


def water(k: Work) -> dict:
    """Size of the canal."""
    v_max, side, n, rate = ca.WALLS[k.wall]
    z, lined = k.side or side, k.wall in ca.LINED
    n *= 1 if lined else ca.CARE[k.care]
    b = k.bed or ca.width(k.q, z, n, k.slope)
    c = ca.depth(k.q, b, z, n, k.slope)
    free = ca.freeboard(c["y"], lined)
    return c | {"v_max": v_max, "rate": rate, "lined": lined, "free": free, "high": c["y"] + free}


def build(k: Work, s: np.ndarray, offs: np.ndarray, z: np.ndarray, route: ew.Route | None = None, grid=None, cross: list[dict] | None = None) -> dict:
    """Everything about the line. s = stations, z = ground (station, offset), offs = offsets of the ground points."""
    mid = np.array([np.interp(0, offs, row) for row in z])
    w = {"k": k, "canal": k.kind == CANAL, "s": s, "offs": offs, "z": z, "mid": mid, "route": route, "grid": grid, "cross": cross or [], "drops": [], "lifted": 0.0}
    if w["canal"]:
        w["water"] = c = water(k)
        shape, shape_cut = ew.canal_shape(c["b"], c["z"], c["high"], k.bank), None
        nc = c["z"]
    else:
        shape, shape_cut, nc = ew.road_shape(k.width), ew.road_shape(k.width, k.ditch) if k.ditch > 0 else None, k.nc

    def make(level):
        return ew.sections(offs, z, level, shape, nc, k.nf, shape_cut)
    if len(k.own) >= 2:
        own = sorted((float(a), float(b)) for a, b in k.own)
        level = np.interp(s, [p[0] for p in own], [p[1] for p in own]) + k.lift
    elif w["canal"]:
        level, w["drops"] = ew.canal_levels(s, mid, k.slope, k.deep or round(c["y"], 2), k.drop)
        level = level + k.lift
    else:
        level = ew.road_levels(s, mid, k.steepest, k.calm)
        if k.level:
            w["lifted"] = ew.balance(s, offs, z, level, make, k.need, k.usable)
        level = level + w["lifted"] + k.lift
    sec = make(level)
    w |= {"level": level, "sec": sec, "shape": shape, "vol": ew.volumes(s, sec["cut"], sec["fill"], k.need, k.usable)}
    if route is not None:
        zone = int((route.lon[0] + 180) // 6) + 1
        w["epsg"] = (32600 if route.lat.mean() >= 0 else 32700) + zone
        tm = gf.utm(w["epsg"])
        w["utm"] = np.array([tm.xy(a, b) for a, b in zip(route.lon, route.lat)])
    if w["canal"]:
        c["loss"] = ca.loss(c["p"], float(s[-1]), c["rate"])
    return w


def doubt(w: dict, error: float) -> tuple[float, float, float, float]:
    """(cut from, cut to, fill from, fill to) when the real ground is `error` m lower or higher than the data everywhere."""
    k, got = w["k"], []
    for e in (-error, error):
        nc = w["water"]["z"] if w["canal"] else k.nc
        cut = None if w["canal"] or k.ditch <= 0 else ew.road_shape(k.width, k.ditch)
        q = ew.sections(w["offs"], w["z"] + e, w["level"], w["shape"], nc, k.nf, cut)
        v = ew.volumes(w["s"], q["cut"], q["fill"])
        got.append((v["cut_m3"], v["fill_m3"]))
    return got[0][0], got[1][0], got[1][1], got[0][1]


def checks(w: dict) -> list[tuple[str, str, str, str]]:
    """(state, what, why, what next)"""
    s, k, g = w["s"], w["k"], w["mid"] - w["level"]
    out = []
    hi, lo = int(np.argmax(g)), int(np.argmin(g))
    if w["canal"]:
        out += ca.checks(w["water"], w["water"]["v_max"], w["water"]["loss"])
        fall = w["mid"][0] - w["mid"][-1]
        if fall < 0 and not k.own:
            out.insert(0, ("bad", f"The ground at the end is {-fall:.1f} m higher than at the start", "Water does not climb: the canal would become a deep trench.", "Turn the line around in the first tab, or choose another way that follows the contour lines."))
        n = sum(round(d["m"] / k.drop) for d in w["drops"])
        if n:
            every = s[-1] / n
            out.append(("look" if every > 50 else "bad", f"The ground is steeper than the canal: {n} drop structures of {k.drop:g} m are needed", f"That is one every {every:,.0f} m. Without them the water would dig out the bed.",
                        "Draw the line closer to the contour lines: it gets longer but needs fewer structures. If that is not possible, compare with a pipe."))
        if g[lo] < -.3:
            out.append(("look", f"The bed lies {-g[lo]:.1f} m above the ground at {s[lo]:,.0f} m", "The canal stands on a filled bank there. Banks leak and break if the soil is not compacted.", "Move the line uphill there, or use compacted clay in layers of 15 to 20 cm."))
    else:
        gr = np.abs(ew.grades(s, w["level"]))
        i = int(np.argmax(gr))
        if k.own and gr[i] > k.steepest * 1.001:
            out.append(("bad", f"The road climbs {100 * gr[i]:.1f} % at {s[i]:,.0f} m, more than your limit of {100 * k.steepest:.0f} %", "Loaded trucks slip in the rain and the gravel washes away.", "Change your levels there or make the line longer with a bend."))
        else:
            out.append(("good", f"The steepest part climbs {100 * gr[i]:.1f} % (limit {100 * k.steepest:.0f} %)", f"It is at {s[i]:,.0f} m.", "On parts steeper than about 7 % water in the ditches digs: plan small stone walls in the ditch there."))
        for i, name in ((0, "start"), (-1, "end")):
            if abs(g[i]) > .5 and not k.own:
                out.append(("look", f"At the {name} the road lies {abs(g[i]):.1f} m {'under' if g[i] > 0 else 'over'} the ground", "It would not meet the road that is already there.", "Write your own levels so that the line begins and ends at the right height."))
        if g[lo] < -3:
            out.append(("look", f"The fill is {-g[lo]:.1f} m high at {s[lo]:,.0f} m", "High fills settle and slide if they are not built in layers.", "Move the line towards the hill, or allow a steeper climb. An engineer must check the slope."))
    if g[hi] > (1.5 if w["canal"] else 3):
        out.append(("bad" if g[hi] > (3 if w["canal"] else 6) else "look", f"The cut is {g[hi]:.1f} m deep at {s[hi]:,.0f} m", "Steep sides of deep trenches can fall and kill workers.", "Make the sides flatter, move the line downhill, or cut in steps. An engineer must check the slope."))
    if w["sec"]["open"]:
        out.append(("bad", "At some places the slope of the cut or fill does not reach the ground", "The hillside is as steep as the slope of the earthwork, so the work never ends there.", "Use steeper sides if the soil allows it, plan a retaining wall, or move the line."))
    v = w["vol"]
    move = v["cut_m3"] + v["fill_m3"]
    if v["borrow"] > .1 * move and v["borrow"] > 20:
        out.append(("look", f"{v['borrow']:,.0f} m³ of earth is missing", "There is more to fill than to dig. Earth must be bought or dug beside the line.", "Lower the line a little, or find a place for a borrow pit that belongs to the project."))
    elif v["spoil"] > .1 * move and v["spoil"] > 20:
        out.append(("look", f"{v['spoil']:,.0f} m³ of earth is left over", "It must be carried away. Earth left on a steep hill goes into the river with the next rain.", "Lift the line a little, use the earth for banks, or agree on a safe place for it."))
    else:
        out.append(("good", "The earth from the cut is about enough for the fill", "Little earth must be brought or carried away.", "Check in the field that the earth is good for fill: no black soil, no stones larger than a fist."))
    return sorted(out, key=lambda c: ("bad", "look", "good").index(c[0]))


def culverts(w: dict, p24: float, zone: tuple, cn: float, high: float = 1.2) -> list[dict]:
    """Flood and pipes at every crossing."""
    out = []
    for c in w["cross"]:
        f = fl.flood(fl.Case(c["m2"], max(c["way"], 20), max(c["fall"], .5), max(c["slope"], .5), p24, zone, cn, 0.0))
        got = ca.pipes(f["peak"])
        i = int(np.argmin(np.abs(w["s"] - c["s"])))
        room = float(w["level"][i] - np.interp(c["s"], w["s"], w["mid"]))
        out.append(c | {"q": f["peak"], "n": got[0] if got else 0, "d": got[1] if got else 0.0, "need": (got[1] + .5) if got else None, "room": room, "long": math.ceil(float(w["sec"]["width"][i]) + 1)})
    return out


# ---------------- quantities ----------------
def quantities(w: dict) -> list[dict]:
    """[{'key', 'item', 'unit', 'n'}]"""
    s, k, v = w["s"], w["k"], w["vol"]
    d = np.diff(s)
    area = float(((w["sec"]["width"][1:] + w["sec"]["width"][:-1]) / 2 * d).sum())
    total = float(s[-1])
    rows = [("clear", "Clear the strip of land (1 m more on each side)", "m²", area + 2 * total), ("strip", f"Take off the topsoil, {STRIP * 100:.0f} cm, and keep it", "m³", area * STRIP),
            ("soil", "Dig earth", "m³", v["cut_m3"] * (1 - k.rock)), ("rock", "Break and dig rock", "m³", v["cut_m3"] * k.rock), ("fill", "Fill in layers and compact", "m³", v["fill_m3"]),
            ("bring", "Bring earth from outside", "m³", v["borrow"]), ("away", "Carry earth away", "m³", v["spoil"])]
    if w["canal"]:
        c = w["water"]
        if c["lined"]:
            rows.append(("lining", f"Lining: {k.wall}", "m²", (c["b"] + 2 * c["high"] * math.sqrt(1 + c["z"] ** 2)) * total))
        rows.append(("drops", f"Drop structures of {k.drop:g} m", "pieces", sum(round(x["m"] / k.drop) for x in w["drops"])))
    else:
        rows.append(("gravel", f"Gravel, {k.gravel * 100:.0f} cm compacted", "m³", k.width * k.gravel * total))
    pipes = {}
    for c in w["cross"]:
        if c.get("n"):
            pipes[c["d"]] = pipes.get(c["d"], 0) + c["n"] * c["long"]
    for dia, m in sorted(pipes.items()):
        rows.append((f"pipe{dia:g}", f"Concrete pipes {dia:g} m with bedding", "m", m))
    heads = sum(2 for c in w["cross"] if c.get("n"))
    rows.append(("heads", "Head walls for pipes", "pieces", heads))
    rows.append(("bridges", "Bridge or box culvert (own design)", "pieces", sum(1 for c in w["cross"] if "n" in c and not c["n"])))
    return [{"key": a, "item": b, "unit": u, "n": float(n)} for a, b, u, n in rows if n > 0]


def setting_out(w: dict) -> list[dict]:
    """One line for each station, for the people in the field."""
    out, run = [], w["vol"]["haul"]
    side = w["sec"]["sides"]
    for i, a in enumerate(w["s"]):
        row = {"Distance (m)": round(float(a), 1)}
        if w["route"] is not None:
            row |= {"Latitude": round(float(w["route"].lat[i]), 7), "Longitude": round(float(w["route"].lon[i]), 7), "East UTM (m)": round(float(w["utm"][i][0]), 2), "North UTM (m)": round(float(w["utm"][i][1]), 2)}
        g = float(w["mid"][i] - w["level"][i])
        row |= {"Ground (m)": round(float(w["mid"][i]), 2), "Design level (m)": round(float(w["level"][i]), 2), "Dig (m)": round(max(g, 0), 2), "Fill (m)": round(max(-g, 0), 2),
                "Edge to the left (m)": _r(side["left"]["reach"][i]), "Edge to the right (m)": _r(side["right"]["reach"][i]), "Cut (m²)": round(float(w["sec"]["cut"][i]), 2),
                "Fill (m²)": round(float(w["sec"]["fill"][i]), 2), "Earth left over so far (m³)": round(float(run[i]))}
        out.append(row)
    return out


def _r(x) -> float | None:
    return None if np.isnan(x) else round(float(x), 2)


def steps(w: dict) -> list[tuple[str, str, str, str]]:
    """(step, formula, with your numbers, answer)"""
    k, v, sec, out = w["k"], w["vol"], w["sec"], []
    if w["canal"]:
        c = w["water"]
        out += [("Wet area", "A = (b + z × y) × y", f"b = {c['b']:.2f} m, z = {c['z']:g}, y = {c['y']:.3f} m", f"{c['a']:.3f} m²"), ("Wet wall", "P = b + 2 × y × √(1 + z²)", "", f"{c['p']:.3f} m"), ("Hydraulic radius", "R = A ÷ P", "", f"{c['r']:.3f} m"),
                ("Speed, Manning", "v = R^(2/3) × √S ÷ n", f"S = {c['slope']:.5f}, n = {c['n']:.3f}", f"{c['v']:.3f} m/s"), ("Flow", "Q = A × v", "", f"{1000 * c['q']:,.1f} l/s"), ("Froude number", "Fr = v ÷ √(g × A ÷ B)", f"B = {c['top']:.2f} m", f"{c['froude']:.2f}")]
        if c["loss"] is not None:
            out.append(("Water lost in the ground", "P × L × loss ÷ 86,400", f"L = {w['s'][-1]:,.0f} m, loss = {c['rate']:g} m³/m² and day", f"{1000 * c['loss']:,.1f} l/s"))
    else:
        out.append(("Road level", "never steeper than the limit, smallest largest difference to the ground", f"limit {100 * k.steepest:.0f} %, moved by {w['lifted'] + k.lift:+.2f} m", f"{w['level'].min():,.1f}–{w['level'].max():,.1f} m"))
    i = int(np.argmax(sec["cut"][1:] + sec["cut"][:-1] + sec["fill"][1:] + sec["fill"][:-1]))
    d = w["s"][i + 1] - w["s"][i]
    out += [("Cut between two stations", "V = (A1 + A2) ÷ 2 × L", f"{w['s'][i]:,.0f} to {w['s'][i + 1]:,.0f} m: ({sec['cut'][i]:.2f} + {sec['cut'][i + 1]:.2f}) ÷ 2 × {d:.1f}", f"{v['cut'][i]:,.1f} m³"),
            ("Fill between two stations", "V = (A1 + A2) ÷ 2 × L", f"({sec['fill'][i]:.2f} + {sec['fill'][i + 1]:.2f}) ÷ 2 × {d:.1f}", f"{v['fill'][i]:,.1f} m³"),
            ("Whole cut", "sum of all parts", f"{len(v['cut'])} parts", f"{v['cut_m3']:,.0f} m³"), ("Whole fill", "sum of all parts", "", f"{v['fill_m3']:,.0f} m³"),
            ("Earth balance", "cut × usable − fill × factor", f"{v['cut_m3']:,.0f} × {v['usable']:.2f} − {v['fill_m3']:,.0f} × {v['need']:.2f}", f"{v['cut_m3'] * v['usable'] - v['fill_m3'] * v['need']:+,.0f} m³")]
    return out
