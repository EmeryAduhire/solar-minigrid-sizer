"""Irrigation design engine: drip, sprinkler and furrow for one rectangular field. No screen code here.

From the water need to the pump: soil water and interval -> outlets -> blocks -> laterals and submains (pressure of every
outlet) -> main pipe -> total head -> pump, energy -> quantities. Pipe friction is Darcy-Weisbach with the Swamee-Jain
factor. Lengths in m, slopes in %, flows inside the engine in m³/s, pressure as metres of water (10 m = 1 bar).

The corner (0, 0) of the field is where the water arrives. Rows run along x (0 to L); the field is W wide along y.
A preliminary design for planning: it must be checked and signed by a licensed engineer before construction.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, replace

import farm_climate as fc

DRIP, SPRINKLER, FURROW = METHODS = ("Drip", "Sprinkler", "Furrow")
G, NU, ROUGH = 9.81, 1.0e-6, 1.5e-6                 # m/s², water at 20 °C (m²/s), smooth plastic pipe (m)

# FAO-56 table 19: share of the soil volume at field capacity and at wilting point (middle of the range)
# last value: group of the FAO furrow table
SOILS = {"Sand": (.12, .045, "Sand"), "Loamy sand": (.15, .065, "Sand"), "Sandy loam": (.23, .11, "Sand"), "Loam": (.25, .12, "Loam"),
         "Silt loam": (.29, .15, "Loam"), "Silt clay loam": (.335, .205, "Loam"), "Silty clay": (.36, .23, "Clay"), "Clay": (.36, .22, "Clay")}
# basic infiltration rate in mm/hour: the low end of FAO training manual 5, table 7 (sand below 30, sandy loam 20-30, loam 10-20, clay loam 5-10, clay 1-5);
# loamy sand, silt loam and silty clay are not in that table: values between their neighbours
SOAK = {"Sand": 30, "Loamy sand": 25, "Sandy loam": 20, "Loam": 10, "Silt loam": 8, "Silt clay loam": 5, "Silty clay": 3, "Clay": 1}
# FAO-56 table 22: root depth used for the design (m, the smaller end of the range) and share of soil water the crop may use
ROOTS = {"Maize": (1.0, .55), "Beans": (.6, .45), "Irish potatoes": (.4, .35), "Vegetables (tomato, cabbage, onion)": (.5, .40), "Rice": (.5, .20),
         "Banana": (.5, .35), "Coffee": (.9, .40), "Fruit trees (avocado, mango)": (.5, .50), "Pasture / fodder": (.5, .60), "Groundnuts": (.5, .50),
         "Soya beans": (.6, .50), "Cotton": (1.0, .65), "Sweet potatoes": (1.0, .65), "Sugar cane": (1.2, .65), "Tea": (.9, .40), "Cassava": (.5, .35), "Sorghum": (1.0, .55)}
NOT_FAO = ("Tobacco",)                              # not in table 22: values of a crop with middle roots are used
# FAO training manual 5, table 3: slope %, largest stream (litre/s), longest furrow (m) for 50 and 75 mm of water
FURROWS = [(0.0, 3.0, {"Clay": (100, 150), "Loam": (60, 90), "Sand": (30, 45)}), (0.1, 3.0, {"Clay": (120, 170), "Loam": (90, 125), "Sand": (45, 60)}),
           (0.2, 2.5, {"Clay": (130, 180), "Loam": (110, 150), "Sand": (60, 95)}), (0.3, 2.0, {"Clay": (150, 200), "Loam": (130, 170), "Sand": (75, 110)}),
           (0.5, 1.2, {"Clay": (150, 200), "Loam": (130, 170), "Sand": (75, 110)})]
SIZES = (25, 32, 40, 50, 63, 75, 90, 110, 125, 140, 160, 200, 250, 315)        # outside diameter, mm
PN = {6: 26, 8: 21, 10: 17, 12.5: 13.6, 16: 11}     # PE100 (ISO 4427): pressure class in bar -> diameter ÷ wall
MOTORS = (.37, .55, .75, 1.1, 1.5, 2.2, 3, 4, 5.5, 7.5, 11, 15, 18.5, 22, 30, 37, 45, 55, 75, 90, 110)
SUN_HOURS = 6                                       # a solar pump without tank or battery: hours near full power on a clear day
GOOD, FAIR = .10, .20                               # difference of flow between outlets of one block


@dataclass
class Design:
    """What the person chooses. Everything has a normal value."""
    method: str = DRIP
    crop: str = "Vegetables (tomato, cabbage, onion)"
    length: float = 100.0           # along the rows
    width: float = 100.0            # across the rows
    slope_l: float = 0.0            # % along the rows, + = the land rises away from the water corner
    slope_w: float = 0.0            # % across the rows
    et0: float = 4.0                # mm/day in the design month
    kc: float = 1.10
    rain: float = 0.0               # useful rain that is counted, mm/day
    margin: float = .10
    soil: str = "Loam"
    root: float = .5
    p: float = .40
    wetted: float = .40             # drip: share of the soil that gets wet
    eff: float = .90
    hours: float = 8.0              # hours a day the pump may work
    interval: int = 0               # days between waterings, 0 = the app chooses
    sets: int = 0                   # parts of the field watered one after the other, 0 = the app chooses
    row: float = 1.0                # distance between drip lines, sprinkler lines or furrows
    out: float = .30                # distance between drippers or sprinklers on the line
    q: float = 1.6                  # litre/hour of one dripper or sprinkler at h0; furrow: litre/second of one furrow
    h0: float = 10.0                # pressure at the dripper or sprinkler, m
    x: float = .5                   # q = q0 × (h/h0)^x; about 0.5 for normal outlets, 0 to 0.1 for pressure-compensating ones
    line_id: float = 13.8           # inside diameter of the drip line, mm
    wet_d: float = 26.0             # sprinkler: wetted diameter in the catalogue, m
    supply: float = 100.0           # pipe from the water to the field corner, m
    lift: float = 10.0              # height from the water level to the field corner, m
    suction: float = 0.0            # height of the pump above the water, m (0 = pump in the water)
    altitude: float = 1500.0
    station: float = 8.0            # pressure lost in filter, fertiliser unit, meter and valves, m
    v_max: float = 1.5              # m/s
    j_max: float = 1.5              # m lost on 100 m of main pipe
    pump_eff: float = .55
    motor_eff: float = .85
    psh: float = 4.5                # sun hours of the design month
    source: float = 0.0             # flow the water source can give, m³/h, 0 = not known


# usual equipment for each method; the person puts the values of the catalogue
NORMAL = {DRIP: dict(row=1.0, out=.30, q=1.6, h0=10.0, x=.5, eff=.90, station=8.0, hours=6.0),
          SPRINKLER: dict(row=12.0, out=12.0, q=1040.0, h0=30.0, x=.5, eff=.75, station=4.0, hours=10.0),
          FURROW: dict(row=.75, out=.75, q=1.0, h0=1.0, x=.5, eff=.60, station=1.0, hours=8.0)}


class NoDesign(Exception):
    """The numbers do not give a working system; the message says why and what to change."""


# ---------------- water ----------------
def adjusted_p(p: float, etc: float) -> float:
    """FAO-56 table 22, note 2: a thirsty day leaves less room."""
    return min(max(p + .04 * (5 - etc), .1), .8)


def month_need(clim: dict, lat: float, kc: float, months: list[int], rain: bool) -> dict:
    """The hardest of the given months (0 = January): ET0, useful rain and net need in mm/day."""
    rows = []
    for i in months:
        e, r = fc.month_et0(clim, lat, i) / fc.DAYS[i], fc.effective_rain(clim["rain_mm"][i]) / fc.DAYS[i]
        rows.append({"i": i, "month": fc.MONTHS[i].title(), "et0": e, "rain": r, "net": max(kc * e - (r if rain else 0), 0), "psh": clim["psh"][i]})
    return max(rows, key=lambda x: x["net"])


def nozzle_flow(mm: float, head: float, cd: float = .95) -> float:
    """Flow of a round nozzle in litre/hour: Cd × area × √(2 g h)."""
    return cd * math.pi / 4 * (mm / 1000) ** 2 * math.sqrt(2 * G * head) * 3.6e6


def equal_rectangle(rings: list[list[tuple[float, float]]]) -> tuple[float, float]:
    """(length, width) in m of the tightest rectangle around the shapes, made smaller to the true area; points in metres."""
    pts = [p for r in rings for p in r]
    area = sum(abs(sum(r[i - 1][0] * r[i][1] - r[i][0] * r[i - 1][1] for i in range(len(r)))) / 2 for r in rings)
    best = None
    for r in rings:
        for i in range(len(r)):
            dx, dy = r[i][0] - r[i - 1][0], r[i][1] - r[i - 1][1]
            n = math.hypot(dx, dy)
            if n < 1e-6:
                continue
            u, v = [(x * dx + y * dy) / n for x, y in pts], [(y * dx - x * dy) / n for x, y in pts]
            a, b = max(u) - min(u), max(v) - min(v)
            if best is None or a * b < best[0] * best[1]:
                best = (a, b)
    if best is None or area <= 0:
        return 0.0, 0.0
    k = math.sqrt(area / (best[0] * best[1]))
    return max(best) * k, min(best) * k


# ---------------- pipes ----------------
def inside(od: float, pn: float) -> float:
    """Inside diameter (mm) of a PE100 pipe; walls are never thinner than 2 mm."""
    return od - 2 * max(od / PN[pn], 2.0)


def velocity(q: float, d_mm: float) -> float:
    return q / (math.pi / 4 * (d_mm / 1000) ** 2)


def friction(q: float, d_mm: float) -> float:
    """Metres of pressure lost on each metre of pipe (Darcy-Weisbach)."""
    if q <= 0:
        return 0.0
    d = d_mm / 1000
    v = q / (math.pi / 4 * d * d)
    re = v * d / NU
    if re < 2000:
        f = 64 / re
    else:
        f = .25 / math.log10(ROUGH / d / 3.7 + 5.74 / re ** .9) ** 2           # Swamee-Jain
        if re < 4000:                                                           # between smooth and turbulent flow: in a straight line
            f = .032 + (.25 / math.log10(ROUGH / d / 3.7 + 5.74 / 4000 ** .9) ** 2 - .032) * (re - 2000) / 2000
    return f / d * v * v / (2 * G)


def _root(f, a: float, b: float, tol: float = 1e-5) -> float:
    """x with f(x) = 0 between a and b (f grows)."""
    fa, fb = f(a), f(b)
    if fa >= 0:
        return a
    if fb <= 0:
        return b
    side = 0
    for _ in range(60):
        c = (fa * b - fb * a) / (fa - fb)
        fc_ = f(c)
        if abs(fc_) < tol or b - a < 1e-7:
            return c
        if fc_ > 0:
            b, fb = c, fc_
            fa, side = (fa / 2 if side == 1 else fa), 1
        else:
            a, fa = c, fc_
            fb, side = (fb / 2 if side == -1 else fb), -1
    return c


def line(end: float, n: int, gap: float, d_mm: float, rise: float, q0: float, h0: float, x: float) -> dict:
    """A pipe with n equal outlets, calculated outlet by outlet from the far end, where the pressure is `end`.
    rise = m of height gained on each m away from the inlet."""
    h, total, low, high, lost = end, 0.0, end, end, 0.0
    for _ in range(n):
        low, high = min(low, h), max(high, h)
        total += q0 * (max(h, 0) / h0) ** x
        z = friction(total, d_mm) * gap
        lost += z
        h += z + rise * gap
    return {"inlet": h, "flow": total, "low": low, "high": high, "lost": lost, "n": n}


def feed(parts: list[tuple[int, float]], gap: float, d_mm: float, q0: float, h0: float, x: float) -> dict:
    """One or two lines from the same inlet; parts = [(outlets, rise)]. The average outlet gives q0."""
    parts = [p for p in parts if p[0] > 0]
    n = sum(p[0] for p in parts)
    top = h0 * 4 + 60
    if len(parts) == 1 or len({r for _, r in parts}) == 1 and len({k for k, _ in parts}) == 1:
        k, r = parts[0]
        e = _root(lambda e: line(e, k, gap, d_mm, r, q0, h0, x)["flow"] / (k * q0) - 1, .01 * h0, top)
        ls = [line(e, k, gap, d_mm, r, q0, h0, x)] * len(parts)
    else:
        def at(h_in: float) -> list[dict]:
            out = []
            for k, r in parts:
                e = _root(lambda e, k=k, r=r: line(e, k, gap, d_mm, r, q0, h0, x)["inlet"] / h_in - 1, .01 * h0, top)
                out.append(line(e, k, gap, d_mm, r, q0, h0, x))
            return out
        ls = at(_root(lambda h: sum(z["flow"] for z in at(h)) / (n * q0) - 1, .3 * h0, top, 1e-4))
    low, high = min(z["low"] for z in ls), max(z["high"] for z in ls)
    return {"inlet": ls[0]["inlet"], "flow": sum(z["flow"] for z in ls), "low": low, "high": high, "n": n, "lost": max(z["lost"] for z in ls),
            "uneven": 1 - (max(low, 0) / high) ** x if high > 0 else 1.0}


def christiansen(n: int, m: float = 1.852) -> float:
    """Reduction factor F of a pipe with n equal outlets (first one a full distance from the inlet)."""
    return 1 / (m + 1) + 1 / (2 * n) + math.sqrt(m - 1) / (6 * n * n)


# ---------------- the design ----------------
def furrow_limits(slope: float, soil: str, net_mm: float) -> tuple[float, float]:
    """(longest furrow in m, largest stream in litre/s) from the FAO table, in a straight line between its rows and columns."""
    kind, s = SOILS[soil][2], min(abs(slope), .5)
    i = max(k for k, r in enumerate(FURROWS) if r[0] <= s + 1e-9)
    a, b = FURROWS[i], FURROWS[min(i + 1, len(FURROWS) - 1)]
    t = (s - a[0]) / (b[0] - a[0]) if b[0] > a[0] else 0.0
    w = min(max((net_mm - 50) / 25, 0), 1)
    v = lambda r: r[2][kind][0] + w * (r[2][kind][1] - r[2][kind][0])           # noqa: E731
    return v(a) + t * (v(b) - v(a)), a[1] + t * (b[1] - a[1])


def _pick(q: float, pn: float, v_max: float, j_max: float) -> int:
    """Smallest main pipe that is slow enough and loses little."""
    for od in SIZES:
        d = inside(od, pn)
        if velocity(q, d) <= v_max and friction(q, d) * 100 <= j_max:
            return od
    raise NoDesign("The flow is too large for one pipe of 315 mm. Divide the field into more parts or water more hours a day.")


def design(d: Design) -> dict:
    """The whole system. Raises NoDesign when the numbers cannot work."""
    if min(d.length, d.width, d.et0, d.kc, d.q, d.h0, d.row, d.out, d.hours, d.eff) <= 0:
        raise NoDesign("Sizes, flow, pressure and hours must be more than zero.")
    ha = d.length * d.width / 1e4
    # 1. water and soil
    etc = d.kc * d.et0
    net = max(etc - d.rain, 0) * (1 + d.margin)
    if net <= 0:
        raise NoDesign("Rain covers the need in this month, so there is nothing to design. Choose a drier month.")
    fcap, wilt, _ = SOILS[d.soil]
    p = adjusted_p(d.p, etc)
    taw = 1000 * (fcap - wilt) * d.root
    raw = p * taw * (d.wetted if d.method == DRIP else 1)
    longest = raw / net
    every = d.interval or (1 if d.method == DRIP else max(1, min(int(longest), 10)))
    depth = net * every
    gross = depth / d.eff
    # 2. outlets: how fast the water comes, how long one watering takes
    if d.method == FURROW:
        l_max, s_max = furrow_limits(d.slope_l, d.soil, depth)
        cols = max(1, math.ceil(d.length / l_max - 1e-6))
        q_out = d.q / 1000                                                      # m³/s in one furrow
        rate = q_out * 3.6e6 / (d.row * d.length / cols)
    else:
        l_max, s_max, cols = None, None, None
        q_out = d.q / 3.6e6
        rate = d.q / (d.row * d.out)                                            # litre/hour on m² = mm/hour
    hours = gross / rate
    a_day = int(d.hours / hours + 1e-6)
    if a_day < 1:
        raise NoDesign(f"One watering takes {hours:.1f} hours, longer than the {d.hours:g} hours the pump may work. Water more often, choose outlets with more flow or closer together, or give the pump more hours.")
    most = a_day * every
    # 3. the lines with outlets: as few columns as possible with an even flow
    side, lat = "one side", None
    if d.method != FURROW:
        sizes = [d.line_id] if d.method == DRIP else [inside(o, 6) for o in SIZES if o <= 110]
        found = None
        for c in range(1, 41):
            for side in ("one side", "both sides"):
                part = d.length / c / (2 if side == "both sides" else 1)
                n = int(part / d.out + 1e-6)
                if n < 1:
                    continue
                parts = [(n, d.slope_l / 100)] if side == "one side" else [(n, d.slope_l / 100), (n, -d.slope_l / 100)]
                for i, di in enumerate(sizes):
                    if velocity(q_out * n, di) > max(d.v_max, 2.0):
                        continue
                    z = feed(parts, d.out, di, q_out, d.h0, d.x)
                    if z["uneven"] <= .6 * GOOD:
                        found = (c, side, di, z, None if d.method == DRIP else [o for o in SIZES if o <= 110][i])
                        break
                if found:
                    break
            if found:
                break
        if not found:
            raise NoDesign("The land is too steep along the rows for these outlets: the flow would be very uneven. Lay the rows along the contour, or choose pressure-compensating drippers (exponent 0.05).")
        cols, side, line_d, lat, line_od = found
    # 4. blocks and sets
    sets = min(d.sets or (30 if d.method == FURROW else 8), most)
    down = max(1, sets // cols)                                                 # blocks across the rows
    rows = max(1, int(d.width / d.row + 1e-6))
    down = min(down, rows)
    blocks = cols * down
    together = math.ceil(blocks / most) if blocks > most else max(1, math.ceil(blocks / sets))
    turns = math.ceil(blocks / together)
    n_rows = math.ceil(rows / down)
    lb, wb = d.length / cols, d.width / down
    # 5. submain of one block: gives water to every line of the block
    if d.method == FURROW:
        q_line, h_line = q_out, d.h0
        lat = {"inlet": d.h0, "low": d.h0, "high": d.h0, "uneven": 0.0, "n": 1, "flow": q_out, "lost": 0.0}
        line_d = line_od = None
    else:
        q_line, h_line = lat["flow"], lat["inlet"]
    tried = []
    for od in SIZES:
        di = inside(od, 6)
        if velocity(q_line * n_rows, di) > d.v_max:
            continue
        z = feed([(n_rows, d.slope_w / 100)], d.row, di, q_line, h_line, d.x)
        low, high = z["low"] * lat["low"] / h_line, z["high"] * lat["high"] / h_line
        tried.append(z | {"od": od, "d": di, "v": velocity(z["flow"], di), "least": low, "uneven_all": 1 - (max(low, 0) / high) ** d.x if high > 0 else 1.0})
    best = min((z["uneven_all"] for z in tried), default=0)                     # on a slope a larger pipe does not help any more: take the smallest that is nearly as good
    sub = next((z for z in tried if z["uneven_all"] <= max(GOOD, best + .015)), None)
    if sub is None:
        raise NoDesign("The flow of one block is too large for one pipe of 315 mm. Divide the field into more parts or water more hours a day.")
    q_block = q_line * n_rows
    q_set = q_block * together
    # 6. main pipe and total head; the pressure class of the pipe follows from the head
    at = [(lb * (i + (.5 if side == "both sides" else 1 if d.method == FURROW and d.slope_l > 0 else 0)), wb * j) for i in range(cols) for j in range(down)]
    riser = 1.0 if d.method == SPRINKLER else 0.0
    for pn in PN:
        main = _pick(q_set, pn, d.v_max, d.j_max)
        di = inside(main, pn)
        j = friction(q_set, di) * 1.1                                           # 10 % for bends and joints
        need = [(x0 + y0) * j + (x0 * d.slope_l + y0 * d.slope_w) / 100 + sub["inlet"] + riser for x0, y0 in at]
        head = d.lift + d.supply * j + d.station + max(need)
        if pn * 10.2 >= 1.3 * head:
            break
    else:
        raise NoDesign("The pressure is too high for plastic pipe. Use two pumps with a tank between them.")
    if head <= 0:
        raise NoDesign("The water falls to the field with enough pressure: no pump is needed. This page sizes pumped systems.")
    # 7. pump and energy
    water_kw = 9.81 * q_set * head
    shaft = water_kw / d.pump_eff
    motor = next((m for m in MOTORS if m >= shaft * 1.15), None)
    if motor is None:
        raise NoDesign("The pump would be larger than 110 kW. Divide the field into separate systems.")
    elec = shaft / d.motor_eff
    a_day_h = turns * hours / every                                             # average pump hours a day
    kwh = elec * a_day_h
    pv = max(kwh / (d.psh * .8), elec * 1.25)
    air = 10.33 * ((293 - .0065 * d.altitude) / 293) ** 5.26
    n_out = lat["n"] * rows * cols
    trunk = max(x0 for x0, _ in at)
    branch = wb * (down - 1) * cols
    r = {"d": d, "ha": ha, "etc": etc, "net": net, "p": p, "taw": taw, "raw": raw, "longest": longest, "every": every, "depth": depth, "gross": gross, "rate": rate, "hours": hours,
         "a_day": min(a_day, turns), "most": most, "cols": cols, "down": down, "blocks": blocks, "together": together, "turns": turns, "side": side, "lb": lb, "wb": wb, "rows": rows,
         "rows_block": n_rows, "lat": lat, "line_d": line_d, "line_od": line_od, "sub": sub, "q_block": q_block, "q_set": q_set, "main": main, "main_d": di, "pn": pn, "j": j, "v": velocity(q_set, di),
         "at": at, "need": need, "head": head, "water_kw": water_kw, "shaft": shaft, "motor": motor, "elec": elec, "run": a_day_h, "kwh": kwh, "pv": pv, "outlets": n_out,
         "suction_max": air - .24 - 3.0 - 1.0, "main_m": d.supply + trunk + branch, "sub_m": wb * blocks, "line_m": lb * rows * cols if d.method != FURROW else 0.0,
         "l_max": l_max, "s_max": s_max, "day_m3": gross / every * ha * 10}
    r["checks"] = checks(r)
    return r


# ---------------- what is right, what is wrong, what to do ----------------
OK, LOOK, BAD = 0, 1, 2


def checks(r: dict) -> list[dict]:
    """[{'level', 'title', 'what', 'why', 'next'}], the worst first."""
    d, out = r["d"], []

    def add(level, title, what, why="", nxt=""):
        out.append({"level": level, "title": title, "what": what, "why": why, "next": nxt if level else ""})
    u = r["sub"]["uneven_all"]
    if d.method != FURROW:
        add(OK if u <= GOOD + 1e-6 else LOOK if u <= FAIR else BAD, "Even watering", f"The driest outlet of a block gives {100 * u:.0f} % less water than the wettest one.",
            "Where the flow is uneven, one part of the crop is dry while another part loses fertiliser.", "Lay the rows along the contour, divide the field into more parts, or use pressure-compensating drippers.")
    add(OK if r["every"] <= r["longest"] else LOOK if r["longest"] >= .5 else BAD, "Days between waterings", f"The soil keeps enough water for {r['longest']:.1f} days; the plan waters {'every day' if r['every'] == 1 else 'every ' + str(r['every']) + ' days'}.",
        "If you wait longer, the crop suffers before the next watering.", "Water more often, or divide one watering into two on the same day.")
    if d.method == SPRINKLER:
        soak = SOAK[d.soil]
        add(OK if r["rate"] <= soak else BAD, "Rain speed of the sprinklers", f"The sprinklers give {r['rate']:.1f} mm an hour; this soil takes in about {soak} mm an hour.",
            "Water that cannot enter the soil runs off and carries the soil away.", "Choose a smaller nozzle or put the sprinklers farther apart, inside the limit of the wetted circle.")
        far = max(d.row, d.out) / d.wet_d
        add(OK if far <= .5 + 1e-9 else LOOK if far <= .65 else BAD, "Overlap of the sprinklers", f"The distance is {100 * far:.0f} % of the wetted circle.",
            "Too little overlap leaves dry places, and wind makes them larger.", "Put them at half of the wetted diameter, closer in windy places.")
    if d.method == FURROW:
        add(OK if abs(d.slope_l) <= .5 else BAD, "Slope of the furrows", f"The furrows have a slope of {abs(d.slope_l):g} %. FAO advises 0.5 % at most.",
            "Fast water in the furrow takes the soil away.", "Lay the furrows along the contour, or choose drip.")
        add(OK if d.q <= r["s_max"] + 1e-9 else BAD, "Water in each furrow", f"{d.q:g} litres a second; the FAO table allows up to {r['s_max']:.1f} on this slope.",
            "Too much water washes the furrow away.", "Give less water to each furrow.")
    lo, hi = min(r["need"]), max(r["need"])
    if r["blocks"] > 1 and hi - lo > .2 * max(r["sub"]["inlet"], 1):
        add(LOOK, "Different pressure in the blocks", f"The highest and the lowest block need pressures that differ by {hi - lo:.0f} m.", "Without control, low blocks get too much water.", "Put a pressure-regulating valve at the start of each block.")
    if d.suction > 0:
        add(OK if d.suction <= r["suction_max"] else BAD, "Suction height", f"The pump stands {d.suction:g} m above the water. At {d.altitude:,.0f} m above the sea the limit is about {max(r['suction_max'], 0):.1f} m.",
            "Above the limit the water breaks into vapour and the pump stops lifting.", "Put the pump lower, or use a pump that hangs in the water.")
    add(OK if r["run"] <= SUN_HOURS else LOOK, "Hours of the pump", f"The pump works {r['run']:.1f} hours a day. Solar panels alone give full power for about {SUN_HOURS:g} hours.",
        "In weak sun the pump gives less pressure, so the last blocks get less water.", "Allow fewer hours, so the app chooses a larger pump, or add a high tank, a battery or grid power.")
    if d.source:
        add(OK if r["q_set"] * 3600 <= d.source else BAD, "Flow of the water source", f"The system takes {r['q_set'] * 3600:.1f} m³ an hour; the source gives {d.source:g}.",
            "A pump that takes more than the source gives runs dry and breaks.", "Divide the field into more parts and water more hours, fill a tank at night, or irrigate a smaller field.")
    else:
        add(LOOK, "Flow of the water source", f"The system takes {r['q_set'] * 3600:.1f} m³ an hour and {r['day_m3']:.0f} m³ a day. The app does not know if your source can give it.",
            "Without this number the design can fail in the dry season.", "Measure the source at the end of the dry season and write it in the box. Ask for the water permit.")
    if d.method == DRIP and min(r["lat"]["low"], r["sub"]["least"]) < .5 * d.h0:
        add(BAD, "Pressure at the last dripper", f"Only {r['sub']['least']:.1f} m is left at the weakest dripper.", "A dripper with little pressure gives little water and blocks sooner.", "Divide the field into more parts.")
    return sorted(out, key=lambda c: -c["level"])


# ---------------- quantities and money ----------------
PRICES = {"pipe_kg": 2.5, "dripline_m": .15, "sprinkler": 15.0, "gate": 1.5, "valve": 45.0, "filter": 250.0, "pump_kw": 900.0, "pv_kwp": 500.0, "trench_m": 1.5, "fittings": .10, "install": .10}


def pipe_kg(od: float, pn: float) -> float:
    """Weight of one metre of PE pipe (0.955 kg per litre)."""
    w = max(od / PN[pn], 2.0)
    return math.pi * (od - w) * w / 1000 * .955


def quantities(r: dict, prices: dict | None = None) -> list[dict]:
    """Bill of quantities in USD with 5 % extra on pipes. The first prices are examples: local prices must replace them."""
    d, c, rows = r["d"], {**PRICES, **(prices or {})}, []

    def add(item, qty, unit, price, note=""):
        q = math.ceil(qty)
        rows.append({"Item": item, "Quantity": q, "Unit": unit, "Price (USD)": round(price, 2), "Amount (USD)": round(q * price, 2), "Note": note})
    add(f"Main pipe PE100 {r['main']} mm PN{r['pn']:g}", r["main_m"] * 1.05, "m", pipe_kg(r["main"], r["pn"]) * c["pipe_kg"], "From the water to the blocks")
    add(f"Block pipe (submain) PE100 {r['sub']['od']} mm PN6", r["sub_m"] * 1.05, "m", pipe_kg(r["sub"]["od"], 6) * c["pipe_kg"], "One for each block")
    if d.method == DRIP:
        add(f"Drip line, inside {d.line_id:g} mm, dripper {d.q:g} litre/h every {d.out:g} m", r["line_m"] * 1.05, "m", c["dripline_m"])
        add("Connector and end plug for each drip line", r["rows"] * r["cols"] * (2 if r["side"] == "both sides" else 1), "set", c["gate"])
    elif d.method == SPRINKLER:
        add(f"Sprinkler line PE100 {r['line_od']} mm PN6", r["line_m"] * 1.05, "m", pipe_kg(r["line_od"], 6) * c["pipe_kg"])
        add("Sprinkler with riser of 1 m", r["outlets"], "piece", c["sprinkler"], f"{d.q:g} litre/h at {d.h0:g} m")
    else:
        add("Gate or siphon for each furrow", r["outlets"], "piece", c["gate"])
    add("Valve for each block", r["blocks"], "piece", c["valve"], "With pressure regulator where needed" if r["blocks"] > 1 else "")
    add("Filter, fertiliser unit, water meter and air valves", 1, "set", c["filter"] if d.method == DRIP else c["filter"] * .6)
    add(f"Pump {r['q_set'] * 3600:.1f} m³/h at {r['head']:.0f} m, motor {r['motor']:g} kW", 1, "piece", r["motor"] * c["pump_kw"])
    add("Solar panels", math.ceil(r["pv"] * 10) / 10 if r["pv"] < 1 else r["pv"], "kWp", c["pv_kwp"])
    add("Trench for main and block pipes", r["main_m"] + r["sub_m"], "m", c["trench_m"])
    part = sum(x["Amount (USD)"] for x in rows)
    add("Fittings, bends and glue", 1, "lump sum", part * c["fittings"], f"{100 * c['fittings']:.0f} % of the lines above")
    add("Installation and testing", 1, "lump sum", part * c["install"], f"{100 * c['install']:.0f} % of the lines above")
    return rows


# ---------------- tables for the page and the report ----------------
def timetable(r: dict, start: float = 7.0) -> list[dict]:
    """Which block gets water, when: one full round."""
    out = []
    for k in range(r["turns"]):
        day, turn = divmod(k, r["a_day"])
        t = start + turn * r["hours"]
        names = [block_name(b) for b in range(k * r["together"], min((k + 1) * r["together"], r["blocks"]))]
        hm = lambda v: f"{int(v + 1e-6) % 24:02d}:{int(round((v % 1) * 60)) % 60:02d}" if round((v % 1) * 60) < 60 else f"{int(v + 1) % 24:02d}:00"     # noqa: E731
        out.append({"Day": day + 1, "Block": ", ".join(names), "From": hm(t), "To": hm(t + r["hours"]), "Hours": round(r["hours"], 1), "Water (m³)": round(r["q_block"] * len(names) * 3600 * r["hours"], 1)})
    return out


def block_name(k: int) -> str:
    return (chr(65 + k // 26 - 1) if k >= 26 else "") + chr(65 + k % 26)


def steps(r: dict) -> list[tuple[str, str, str, str]]:
    """(what, formula, with the numbers, answer): the whole calculation, to be checked by hand."""
    d, L, S = r["d"], r["lat"], r["sub"]
    q = r["q_set"]
    out = [("Crop water use", "ETc = Kc × ET₀", f"{d.kc:g} × {d.et0:.2f}", f"{r['etc']:.2f} mm/day"),
           ("Net need with margin", "net = (ETc − rain) × (1 + margin)", f"({r['etc']:.2f} − {d.rain:.2f}) × {1 + d.margin:.2f}", f"{r['net']:.2f} mm/day"),
           ("Water the soil can hold", "TAW = 1000 × (FC − WP) × root depth", f"1000 × ({SOILS[d.soil][0]:g} − {SOILS[d.soil][1]:g}) × {d.root:g}", f"{r['taw']:.0f} mm"),
           ("Share the crop may use", "p = p₅ + 0.04 × (5 − ETc)", f"{d.p:g} + 0.04 × (5 − {r['etc']:.2f})", f"{r['p']:.2f}"),
           ("Water easy to take", "RAW = p × TAW" + (" × wetted share" if d.method == DRIP else ""), f"{r['p']:.2f} × {r['taw']:.0f}" + (f" × {d.wetted:g}" if d.method == DRIP else ""), f"{r['raw']:.1f} mm"),
           ("Longest time between waterings", "T = RAW ÷ net", f"{r['raw']:.1f} ÷ {r['net']:.2f}", f"{r['longest']:.1f} days"),
           ("Water for one watering", "gross = net × days ÷ efficiency", f"{r['net']:.2f} × {r['every']} ÷ {d.eff:g}", f"{r['gross']:.1f} mm")]
    if d.method == FURROW:
        out.append(("Watering speed", "i = 3600 × q ÷ (row × furrow length)", f"3600 × {d.q:g} ÷ ({d.row:g} × {r['lb']:.0f})", f"{r['rate']:.2f} mm/h"))
    else:
        out.append(("Watering speed", "i = q ÷ (outlet distance × row distance)", f"{d.q:g} ÷ ({d.out:g} × {d.row:g})", f"{r['rate']:.2f} mm/h"))
    out += [("Time for one block", "t = gross ÷ i", f"{r['gross']:.1f} ÷ {r['rate']:.2f}", f"{r['hours']:.2f} h"),
            ("Turns that fit", "turns = whole number(hours a day ÷ t) × days", f"{int(d.hours / r['hours'] + 1e-6)} × {r['every']}", f"{r['most']}")]
    if d.method != FURROW:
        out.append(("Pressure at the start of a line", "outlet by outlet: h = h + J × distance ± height; q = q₀ × (h ÷ h₀)^x", f"{L['n']} outlets, {L['flow'] * 3.6e6:,.0f} litre/h, inside {r['line_d']:.1f} mm, loss {L['lost']:.2f} m", f"{L['inlet']:.2f} m"))
    out += [("Pressure at the start of a block", "the same, line by line along the submain", f"{S['n']} line{'s' if S['n'] > 1 else ''}, {r['q_block'] * 3600:.1f} m³/h, inside {S['d']:.1f} mm, loss {S['lost']:.2f} m", f"{S['inlet']:.2f} m"),
            ("Flow of the pump", "Q = flow of one block × blocks together", f"{r['q_block'] * 3600:.2f} × {r['together']}", f"{q * 3600:.1f} m³/h"),
            ("Speed in the main pipe", "v = Q ÷ (π d² ÷ 4)", f"{q:.5f} ÷ (3.1416 × {r['main_d'] / 1000:.4f}² ÷ 4)", f"{r['v']:.2f} m/s"),
            ("Loss in the main pipe", "J = f ÷ d × v² ÷ (2 g), f from Swamee-Jain, + 10 % for bends", f"d = {r['main_d']:.1f} mm, v = {r['v']:.2f} m/s", f"{100 * r['j']:.2f} m on 100 m"),
            ("Total head", "H = lift + supply pipe + filter station + hardest block", f"{d.lift:.1f} + {d.supply * r['j']:.1f} + {d.station:.1f} + {max(r['need']):.1f}", f"{r['head']:.1f} m"),
            ("Power of the pump", "P = 9.81 × Q × H ÷ efficiency", f"9.81 × {q:.5f} × {r['head']:.1f} ÷ {d.pump_eff:g}", f"{r['shaft']:.2f} kW"),
            ("Energy", "E = P ÷ motor efficiency × hours", f"{r['shaft']:.2f} ÷ {d.motor_eff:g} × {r['run']:.1f}", f"{r['kwh']:.1f} kWh/day"),
            ("Solar panels", "the larger of E ÷ (sun hours × 0.8) and 1.25 × electric power", f"{r['kwh']:.1f} ÷ ({d.psh:.1f} × 0.8); 1.25 × {r['elec']:.2f}", f"{r['pv']:.1f} kWp")]
    return out


def compare(d: Design, prices: dict | None = None) -> list[dict]:
    """The same field with the three methods and their usual equipment; the chosen method keeps the person's equipment."""
    out = []
    for m in METHODS:
        try:
            r = design(d if m == d.method else replace(d, method=m, sets=0, interval=0, **NORMAL[m]))
        except NoDesign as e:
            out.append({"method": m, "error": str(e)})
            continue
        out.append({"method": m, "error": "", "day": r["day_m3"], "flow": r["q_set"] * 3600, "head": r["head"], "kw": r["motor"], "kwh": r["kwh"], "pv": r["pv"], "cost": sum(x["Amount (USD)"] for x in quantities(r, prices)),
                    "bad": [c["title"] for c in r["checks"] if c["level"] == BAD]})
    return out


def system_curve(r: dict, points: int = 13) -> list[tuple[float, float]]:
    """(m³/h, m) the system asks from the pump: the lift, plus pressure and friction that grow with the flow."""
    far = sum(r["at"][r["need"].index(max(r["need"]))])                         # pipe inside the field to the hardest block
    moving = (r["d"].supply + far) * r["j"] + r["d"].station
    fixed = r["head"] - moving
    return [(q * r["q_set"] * 3600, fixed + moving * q ** 1.852) for q in (1.5 * i / (points - 1) for i in range(points))]


def inputs(d: Design) -> dict:
    return asdict(d)
