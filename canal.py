"""Water in a canal, a drain and a pipe culvert. No screen code.

Canal: Manning, trapezoid. Tables of FAO, "Simple methods for aquaculture", chapter 8 Water transport structures (x6708e08): 34 side slopes, 35 highest speeds,
37 roughness, water losses by type of soil. Culvert: inlet control of FHWA HDS-5, chart 1 (round concrete pipe, square edge with headwall).
"""
from __future__ import annotations

import math

G = 9.81
SOURCE = "https://www.fao.org/fishery/static/FAO_Training/FAO_Training/General/x6708e/x6708e08.htm"
# walls of the canal: highest speed (m/s), side slope (across : 1), Manning n, water loss (m³ for each m² of wet wall and day; None = no value in the table)
WALLS = {"Very fine sand": (.3, 3.0, .025, .7), "Sandy soil": (.5, 2.0, .025, .7), "Sandy loam": (.8, 2.0, .025, .5), "Loam": (.9, 1.5, .025, .4), "Clay loam": (1.0, 1.5, .025, .18),
         "Firm clay": (1.1, 1.0, .025, .09), "Stiff clay with gravel": (1.4, 1.0, .025, .25), "Soft rock": (2.4, .5, .035, None),
         "Concrete, cast in place": (2.5, 1.0, .015, None), "Bricks": (1.4, 1.0, .015, None), "Stone masonry": (1.6, 1.0, .020, None)}
LINED = ("Concrete, cast in place", "Bricks", "Stone masonry")
CARE = {"Clean and looked after": 1.0, "Some grass and weeds": 1.3, "Dense weeds": 1.6}          # n .025 → .032 → .040, FAO table 37
SLOW = .3                                                   # m/s; slower water lets mud and weeds settle (rule of thumb)
PIPES = (.6, .8, .9, 1.0, 1.2, 1.5)                         # m; smaller than .6 m is hard to clean
KU = 1 / math.sqrt(.3048)                                   # 1.811: feet to metres in Q / (A √D)
C, Y = .0398, .67                                           # HDS-5, chart 1


class NoCanal(Exception):
    """The message says why there is no answer and what to do."""


def flow(b: float, y: float, z: float, n: float, slope: float) -> dict:
    """Manning: flow and what belongs to it for a water depth y."""
    a = (b + z * y) * y
    p = b + 2 * y * math.sqrt(1 + z * z)
    r = a / p
    v = r ** (2 / 3) * math.sqrt(slope) / n
    return {"b": b, "y": y, "z": z, "n": n, "slope": slope, "a": a, "p": p, "r": r, "v": v, "q": a * v, "top": b + 2 * z * y, "froude": v / math.sqrt(G * a / (b + 2 * z * y))}


def depth(q: float, b: float, z: float, n: float, slope: float) -> dict:
    """The depth that carries the flow q."""
    if not (q > 0 and slope > 0 and n > 0 and b >= 0 and z >= 0 and b + z > 0):
        raise NoCanal("Flow, slope and width must be larger than zero.")
    lo, hi = 0.0, 1.0
    while flow(b, hi, z, n, slope)["q"] < q:
        hi *= 2
        if hi > 1000:
            raise NoCanal("No depth carries this flow. Make the canal wider or steeper.")
    for _ in range(60):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if flow(b, m, z, n, slope)["q"] < q else (lo, m)
    return flow(b, (lo + hi) / 2, z, n, slope)


def width(q: float, z: float, n: float, slope: float) -> float:
    """Bed width (steps of 10 cm, at least 30 cm so that a spade fits) that is about as wide as the water is deep."""
    b = .3
    while b < 20 and depth(q, b, z, n, slope)["y"] > b * 1.05:
        b = round(b + .1, 1)
    return b


def slope_for(q: float, b: float, z: float, n: float, v: float) -> float:
    """The slope at which the water has the speed v."""
    lo, hi = 1e-6, .5
    for _ in range(60):
        m = math.sqrt(lo * hi)
        lo, hi = (m, hi) if depth(q, b, z, n, m)["v"] < v else (lo, m)
    return math.sqrt(lo * hi)


def freeboard(y: float, lined: bool) -> float:
    """FAO: 20 to 50 cm in earth, 10 to 20 cm when lined. Inside these limits a third of the depth (rule of thumb), in steps of 5 cm."""
    lo, hi = (.10, .20) if lined else (.20, .50)
    return min(max(math.ceil(y / 3 / .05 - 1e-9) * .05, lo), hi)


def loss(p: float, length: float, rate: float | None) -> float | None:
    """Water lost through the walls, m³/s."""
    return None if rate is None else p * length * rate / 86400


def checks(c: dict, v_max: float, q_loss: float | None) -> list[tuple[str, str, str, str]]:
    """(state, what, why, what next); state = good, look, bad"""
    out = []
    if c["v"] > v_max * 1.001:
        out.append(("bad", f"The water is too fast: {c['v']:.2f} m/s, this wall holds {v_max:.1f} m/s", "The water will dig away the bed and the sides, and the canal gets deeper after each season.",
                    f"Give the bed a slope of at most {100 * slope_for(c['q'], c['b'], c['z'], c['n'], v_max):.2f} % and add drop structures, or line the canal."))
    elif c["v"] < SLOW:
        out.append(("look", f"The water is slow: {c['v']:.2f} m/s", "Under about 0.3 m/s mud and weeds settle and the canal fills up.", "Make the bed steeper if the ground allows it, make the canal narrower, or plan to clean it every season."))
    else:
        out.append(("good", f"The speed is right: {c['v']:.2f} m/s", f"It is slower than the {v_max:.1f} m/s that this wall holds and fast enough to carry mud away.", "Keep the bed clean: weeds make the water slower and higher."))
    if .8 < c["froude"] < 1.2:
        out.append(("bad", f"The water surface will be restless (Froude number {c['froude']:.2f})", "Near 1.0 small changes of the bed make high waves that can flow over the banks.", "Choose a gentler slope or a wider bed until the number is under 0.8."))
    elif c["froude"] >= 1.2:
        out.append(("bad", f"The water shoots (Froude number {c['froude']:.2f})", "Shooting water digs out the canal and jumps at each bend.", "Use a gentler bed slope with drop structures. A steep chute needs an engineer."))
    if q_loss is not None and q_loss > .2 * c["q"]:
        out.append(("bad" if q_loss > .5 * c["q"] else "look", f"{min(100 * q_loss / c['q'], 100):.0f} % of the water is lost in the ground on the way", "FAO counts 10 to 20 % for a normal earth canal.", "Line the canal or use a pipe, at least where the soil is sandy."))
    return out


# ---------------- culverts ----------------
def pipe_flow(d: float, high: float = 1.2) -> float:
    """m³/s that enters one round pipe when the water in front stands `high` times its diameter over its bottom. Inlet control: the pipe must fall
    enough (about 1 % or more) and its end must be free."""
    x = math.sqrt((high - Y) / C)
    return x * math.pi * d * d / 4 * math.sqrt(d) / KU


def pipes(q: float, most: int = 3) -> tuple[int, float] | None:
    """(number, diameter) of the smallest set of pipes that takes the flow; None = a bridge or a box culvert is needed."""
    for n in range(1, most + 1):
        for d in PIPES:
            if n * pipe_flow(d) >= q:
                return n, d
    return None
