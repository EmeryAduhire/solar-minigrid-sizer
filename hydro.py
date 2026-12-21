"""Irrigation, hydraulics, hydrology and groundwater formulas, solved for ANY unknown.

VARS  = every quantity (name, symbol, kind of unit, usual unit, words people use for it)
RULES = every formula, written once as  target = f(inputs)  in SI units.
solve_rule() finds any one missing value of a formula (by bisection when it is not the target).
solve()      works backwards from the question and joins formulas (area + velocity -> discharge -> volume).
read_text()  reads numbers, units and questions from a problem written in simple English.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

DAY = 86400.0
UNITS = {
    "length": {"m": 1, "mm": .001, "cm": .01, "km": 1000, "ft": .3048, "in": .0254},
    "area": {"m²": 1, "ha": 1e4, "km²": 1e6, "acre": 4046.86, "cm²": 1e-4},
    "volume": {"m³": 1, "litre": .001, "million m³": 1e6, "ha·m": 1e4},
    "speed": {"m/s": 1, "mm/h": 1 / 3.6e6, "mm/day": .001 / DAY, "m/day": 1 / DAY, "cm/h": .01 / 3600, "cm/s": .01, "km/h": 1 / 3.6},
    "flow": {"m³/s": 1, "litre/s": .001, "m³/h": 1 / 3600, "m³/day": 1 / DAY, "litre/min": .001 / 60, "litre/h": .001 / 3600},
    "time": {"s": 1, "min": 60, "h": 3600, "day": DAY, "year": 365.25 * DAY},
    "share": {"(0 to 1)": 1, "%": .01},
    "slope": {"m/m": 1, "%": .01},
    "number": {"": 1},
    "temp": {"°C": 1},
    "power": {"kW": 1000, "W": 1},
    "salt": {"dS/m": 1},
    "duty": {"ha per m³/s": 1e4},
    "trans": {"m²/day": 1 / DAY, "m²/s": 1},
    "rate": {"per hour": 1 / 3600, "per day": 1 / DAY},
    "dens": {"km/km²": .001},
    "speccap": {"m³/h per m": 1 / 3600, "litre/s per m": .001},
}
TOP = {"share": 1.0, "slope": 10.0}


@dataclass
class Var:
    name: str
    sym: str
    kind: str
    unit: str
    words: list[str] = field(default_factory=list)


VARS: dict[str, Var] = {k: Var(*v) for k, v in {
    # canals, rivers, pipes
    "Ax": ("Cross-sectional area of the flow", "A", "area", "m²", ["cross sectional area", "cross section area", "cross section", "area of flow", "flow area", "wetted area"]),
    "v": ("Average flow velocity", "v", "speed", "m/s", ["average flow velocity", "average velocity", "average water velocity", "flow velocity", "velocity", "speed of the water", "flow speed"]),
    "Q": ("Discharge", "Q", "flow", "m³/s", ["discharge", "flow rate", "canal capacity", "flow"]),
    "t": ("Time the water flows", "t", "time", "h", ["time", "runs for", "flows for", "irrigates for", "hours of", "for", "duration", "supplied for", "during"]),
    "V": ("Volume of water supplied", "V", "volume", "m³", ["total volume of water", "volume of water", "total volume", "volume supplied", "water supplied", "volume"]),
    "b": ("Bottom width of the canal", "b", "length", "m", ["bottom width", "bed width", "base width", "width"]),
    "y": ("Depth of water in the canal", "y", "length", "m", ["flow depth", "depth of flow", "water depth", "depth of water in the canal", "normal depth", "deep"]),
    "z": ("Side slope (horizontal to 1 vertical)", "z", "number", "", ["side slope", "side slopes"]),
    "Pw": ("Wetted perimeter", "P", "length", "m", ["wetted perimeter"]),
    "Rh": ("Hydraulic radius", "R", "length", "m", ["hydraulic radius", "hydraulic mean depth"]),
    "n": ("Manning roughness", "n", "number", "", ["manning", "roughness", "n ="]),
    "So": ("Bed slope", "S", "slope", "m/m", ["bed slope", "longitudinal slope", "channel slope", "canal slope", "slope"]),
    "Dp": ("Inside diameter of the pipe", "D", "length", "mm", ["diameter"]),
    "Lp": ("Length of the pipe", "L", "length", "m", ["pipe length", "length of pipe", "length of the pipe", "long", "length"]),
    "Ch": ("Hazen-Williams number (plastic 150, steel 120)", "C", "number", "", ["hazen"]),
    "hf": ("Head lost by friction", "h_f", "length", "m", ["head loss", "friction loss", "head lost"]),
    "Lw": ("Length of the weir crest", "L", "length", "m", ["weir length", "crest length", "crest"]),
    "Hw": ("Water height above the weir crest", "H", "length", "m", ["head over the weir", "head on the weir", "head above the weir", "above the crest"]),
    "Hv": ("Water height above the V-notch", "H", "length", "m", ["v-notch head", "head over the notch", "above the notch", "notch"]),
    "Ao": ("Opening area of the gate", "a", "area", "m²", ["gate opening", "orifice area", "opening"]),
    "ho": ("Water height above the gate centre", "h", "length", "m", ["head above the gate", "head on the orifice", "head above the orifice"]),
    "Cd": ("Discharge coefficient", "C_d", "share", "(0 to 1)", ["discharge coefficient", "coefficient of discharge"]),
    # irrigation
    "Af": ("Irrigated area", "A", "area", "ha", ["irrigated area", "command area", "area irrigated", "culturable", "field", "farm", "irrigate", "irrigates", "crop area", "plot"]),
    "d": ("Depth of water on the field (delta)", "Δ", "length", "mm", ["delta", "total depth of water", "depth of water", "water depth required", "depth of irrigation", "irrigation depth", "depth applied"]),
    "B": ("Base period of the crop", "B", "time", "day", ["base period", "growing period", "crop period", "base"]),
    "D": ("Duty of water", "D", "duty", "ha per m³/s", ["duty of water", "duty"]),
    "ET0": ("Reference evapotranspiration ET₀", "ET₀", "speed", "mm/day", ["reference evapotranspiration", "eto", "et0", "potential evapotranspiration"]),
    "Kc": ("Crop coefficient", "K_c", "number", "", ["crop coefficient", "kc"]),
    "ETc": ("Crop water use ETc", "ET_c", "speed", "mm/day", ["crop evapotranspiration", "crop water requirement", "crop water use", "etc", "consumptive use", "evapotranspiration"]),
    "Pe": ("Effective rain", "P_e", "speed", "mm/day", ["effective rainfall", "effective rain"]),
    "NIR": ("Net irrigation need", "NIR", "speed", "mm/day", ["net irrigation requirement", "net irrigation"]),
    "GIR": ("Gross irrigation need", "GIR", "speed", "mm/day", ["gross irrigation requirement", "gross irrigation"]),
    "Qf": ("Flow the field needs, day and night", "Q", "flow", "litre/s", ["flow needed by the field", "water demand", "irrigation flow"]),
    "Ea": ("Application efficiency", "E_a", "share", "%", ["application efficiency", "irrigation efficiency", "field efficiency", "efficiency"]),
    "Ec": ("Conveyance efficiency", "E_c", "share", "%", ["conveyance efficiency", "canal efficiency"]),
    "Eo": ("Overall (project) efficiency", "E_o", "share", "%", ["overall efficiency", "project efficiency"]),
    "Vs": ("Water stored in the root zone", "V_s", "volume", "m³", ["stored in the root zone", "stored in root zone", "water stored"]),
    "Vd": ("Water delivered to the field", "V_f", "volume", "m³", ["delivered to the field", "applied to the field", "water applied", "delivered"]),
    "Vc": ("Water taken from the source", "V_c", "volume", "m³", ["taken from the source", "diverted", "released from the canal", "pumped from"]),
    "FC": ("Field capacity (share of soil volume)", "FC", "share", "%", ["field capacity"]),
    "WP": ("Wilting point (share of soil volume)", "WP", "share", "%", ["wilting point"]),
    "Zr": ("Root depth", "Z", "length", "m", ["root zone depth", "root depth", "rooting depth", "depth of root zone", "root zone"]),
    "TAW": ("Water the soil can hold for plants", "TAW", "length", "mm", ["total available water", "available water", "available moisture"]),
    "MAD": ("Share of soil water you allow to be used", "p", "share", "%", ["depletion", "allowable"]),
    "RAW": ("Water easy for plants to take", "RAW", "length", "mm", ["readily available water", "net irrigation depth"]),
    "Ti": ("Days between two irrigations", "T", "time", "day", ["irrigation interval", "irrigation frequency", "interval between irrigations", "days between"]),
    "dn": ("Net depth to put in the soil", "d", "length", "mm", ["net depth"]),
    "ti": ("Time to irrigate the field", "t", "time", "h", ["time to irrigate", "time required to irrigate", "irrigation time"]),
    "H": ("Total height to lift the water", "H", "length", "m", ["total head", "pumping head", "lift", "head"]),
    "ep": ("Pump efficiency", "η", "share", "%", ["pump efficiency", "efficiency of the pump", "pump is"]),
    "P_": ("Pump power", "P", "power", "kW", ["pump power", "power of the pump", "power required", "power"]),
    "ECw": ("Salt in the irrigation water", "EC_w", "salt", "dS/m", ["water salinity", "salinity of irrigation water", "ecw"]),
    "ECe": ("Salt the crop can stand in the soil", "EC_e", "salt", "dS/m", ["soil salinity", "crop tolerance", "ece"]),
    "LR": ("Extra water to wash salt away (leaching)", "LR", "share", "%", ["leaching requirement", "leaching fraction", "leaching"]),
    "qe": ("Flow of one dripper", "q", "flow", "litre/h", ["emitter flow", "dripper flow", "emitter discharge", "dripper"]),
    "se": ("Distance between drippers", "s_e", "length", "m", ["emitter spacing", "dripper spacing"]),
    "sl": ("Distance between drip lines", "s_l", "length", "m", ["line spacing", "lateral spacing", "row spacing"]),
    "Ir": ("Watering speed of the drip system", "I", "speed", "mm/h", ["application rate"]),
    # rain, runoff
    "P": ("Rain depth", "P", "length", "mm", ["total rainfall", "rainfall depth", "depth of rainfall", "precipitation", "rainfall", "rain", "storm"]),
    "T": ("Duration of the rain", "t", "time", "h", ["duration", "storm of", "lasting", "lasted", "in", "during", "within", "for", "time"]),
    "i": ("Rainfall intensity", "i", "speed", "mm/h", ["average rainfall intensity", "rainfall intensity", "intensity of rainfall", "intensity"]),
    "Aw": ("Catchment (watershed) area", "A", "area", "km²", ["catchment area", "watershed area", "drainage area", "basin area", "area of the watershed", "area of the catchment", "catchment", "watershed", "drainage basin", "basin"]),
    "Rd": ("Runoff depth", "R", "length", "mm", ["depth of runoff", "runoff depth", "direct runoff", "surface runoff", "runoff"]),
    "Vr": ("Runoff volume", "V_r", "volume", "m³", ["volume of runoff", "runoff volume", "total runoff"]),
    "C": ("Runoff coefficient", "C", "share", "(0 to 1)", ["runoff coefficient", "coefficient of runoff", "coefficient", "c ="]),
    "qp": ("Peak runoff discharge", "Q_p", "flow", "m³/s", ["peak runoff discharge", "peak runoff rate", "peak discharge", "peak runoff", "peak flow", "maximum discharge", "flood discharge", "peeak"]),
    "CN": ("Curve number", "CN", "number", "", ["curve number", "cn"]),
    "Lc": ("Longest water path in the catchment", "L", "length", "m", ["longest flow path", "length of the watercourse", "length of the main channel", "channel length", "flow length", "stream length"]),
    "Sc": ("Average slope of that path", "S", "slope", "m/m", ["average slope", "watershed slope", "catchment slope", "slope"]),
    "tc": ("Time of concentration", "t_c", "time", "min", ["time of concentration"]),
    "Tp": ("Time to the peak", "T_p", "time", "h", ["time to peak"]),
    # evaporation, infiltration, balance
    "ETd": ("Evapotranspiration (depth)", "ET", "length", "mm", ["evapotranspiration", "evaporation", "et"]),
    "Es": ("Evaporation from the soil", "E", "length", "mm", ["soil evaporation", "evaporation from the soil", "evaporation"]),
    "Tr": ("Transpiration by plants", "T", "length", "mm", ["transpiration"]),
    "Ep": ("Pan evaporation", "E_pan", "speed", "mm/day", ["pan evaporation"]),
    "Kp": ("Pan coefficient", "K_p", "share", "(0 to 1)", ["pan coefficient"]),
    "El": ("Evaporation from open water", "E", "speed", "mm/day", ["lake evaporation", "reservoir evaporation", "evaporation from the lake", "evaporation from the reservoir", "evaporation rate", "evaporation"]),
    "As": ("Water surface area", "A_s", "area", "ha", ["surface area", "lake area", "reservoir area", "water surface", "lake", "reservoir", "pond"]),
    "te": ("Number of days counted", "t", "time", "day", ["days", "in", "for", "during", "over"]),
    "Ve": ("Water lost by evaporation", "V_e", "volume", "m³", ["evaporation loss", "volume of evaporation", "volume evaporated", "water lost", "lost by evaporation", "evaporated"]),
    "Ra": ("Sun energy above the air (as water)", "R_a", "speed", "mm/day", ["extraterrestrial radiation", "ra ="]),
    "Tx": ("Highest temperature", "T_max", "temp", "°C", ["maximum temperature", "max temperature", "tmax", "highest temperature"]),
    "Tn": ("Lowest temperature", "T_min", "temp", "°C", ["minimum temperature", "min temperature", "tmin", "lowest temperature"]),
    "F": ("Infiltration (depth into the soil)", "F", "length", "mm", ["infiltration depth", "total infiltration", "infiltrated", "infiltration"]),
    "phi": ("Average loss rate (φ-index)", "φ", "speed", "mm/h", ["phi index", "φ index", "φ-index", "phi-index", "average infiltration rate", "loss rate"]),
    "f0": ("Infiltration rate at the start", "f₀", "speed", "mm/h", ["initial infiltration", "f0"]),
    "fc": ("Final steady infiltration rate", "f_c", "speed", "mm/h", ["final infiltration", "constant infiltration", "steady infiltration", "fc"]),
    "k": ("Horton decay number", "k", "rate", "per hour", ["decay", "k ="]),
    "ft": ("Infiltration rate at that time", "f", "speed", "mm/h", ["infiltration rate", "infiltration capacity"]),
    "Fh": ("Total infiltration since the start (Horton)", "F", "length", "mm", ["cumulative infiltration", "horton"]),
    "I": ("Irrigation given", "I", "length", "mm", ["irrigation"]),
    "dS": ("Change of water stored in the soil", "ΔS", "length", "mm", ["change in storage", "storage change", "soil moisture change", "change in soil moisture"]),
    "DP": ("Deep percolation", "DP", "length", "mm", ["deep percolation", "percolation"]),
    # groundwater
    "K": ("Hydraulic conductivity", "K", "speed", "m/day", ["hydraulic conductivity", "permeability", "conductivity"]),
    "ig": ("Hydraulic gradient", "i", "slope", "m/m", ["hydraulic gradient", "gradient"]),
    "dh": ("Difference of water level", "Δh", "length", "m", ["head difference", "difference in head", "drop in head", "difference of water level", "head drop"]),
    "Lg": ("Distance between the two points", "L", "length", "m", ["distance", "apart"]),
    "Aq": ("Cross-section of the aquifer", "A", "area", "m²", ["aquifer cross section", "cross sectional area", "cross section"]),
    "Qg": ("Groundwater flow", "Q", "flow", "m³/day", ["groundwater flow", "groundwater discharge", "seepage"]),
    "ne": ("Effective porosity", "n_e", "share", "%", ["effective porosity", "porosity"]),
    "vs": ("Real speed of the groundwater", "v_s", "speed", "m/day", ["seepage velocity", "groundwater velocity", "pore velocity"]),
    "bq": ("Thickness of the aquifer", "b", "length", "m", ["aquifer thickness", "thickness", "thick"]),
    "Tm": ("Transmissivity", "T", "trans", "m²/day", ["transmissivity"]),
    "Qw": ("Pumping rate of the well", "Q_w", "flow", "m³/day", ["pumping rate", "well discharge", "well yield", "yield of the well", "pumped at"]),
    "s1": ("Drawdown in the near observation well", "s₁", "length", "m", ["drawdown in the near", "s1"]),
    "s2": ("Drawdown in the far observation well", "s₂", "length", "m", ["drawdown in the far", "s2"]),
    "r1": ("Distance to the near well", "r₁", "length", "m", ["r1"]),
    "r2": ("Distance to the far well", "r₂", "length", "m", ["r2"]),
    "h1": ("Water height in the near well", "h₁", "length", "m", ["h1"]),
    "h2": ("Water height in the far well", "h₂", "length", "m", ["h2"]),
    "sw": ("Drawdown in the pumped well", "s", "length", "m", ["drawdown"]),
    "SC": ("Specific capacity of the well", "Q/s", "speccap", "m³/h per m", ["specific capacity"]),
    "Sy": ("Specific yield", "S_y", "share", "%", ["specific yield", "storage coefficient"]),
    "Ag": ("Area of the aquifer", "A", "area", "km²", ["aquifer area", "area of the aquifer", "aquifer"]),
    "dw": ("Rise or fall of the water table", "Δh", "length", "m", ["water table drop", "water table rise", "water table falls", "water table rises", "water table", "fall of"]),
    "Vg": ("Groundwater volume gained or lost", "V", "volume", "m³", ["groundwater volume", "volume of groundwater", "change in groundwater storage", "groundwater storage"]),
    "Rg": ("Groundwater recharge (depth)", "R_g", "length", "mm", ["groundwater recharge", "recharge"]),
    # watershed and frequency
    "Ls": ("Total length of all streams", "ΣL", "length", "km", ["total stream length", "total length of streams", "length of all streams", "streams"]),
    "Dd": ("Drainage density", "D_d", "dens", "km/km²", ["drainage density"]),
    "Lb": ("Length of the basin", "L_b", "length", "km", ["basin length", "length of the basin", "watershed length"]),
    "Ff": ("Form factor", "F_f", "number", "", ["form factor"]),
    "N": ("Years of records", "n", "number", "", ["years of record", "years of records", "years of data", "of record", "of records", "of data"]),
    "m": ("Rank (1 = largest)", "m", "number", "", ["rank", "ranked"]),
    "RP": ("Return period (years)", "T", "number", "", ["return period", "recurrence interval", "flood", "storm"]),
    "Ly": ("Life of the structure (years)", "N", "number", "", ["design life", "life of the structure", "lifetime", "next"]),
    "Rk": ("Chance it happens at least once", "Risk", "share", "%", ["risk", "probability", "chance"]),
    "xm": ("Average of the yearly maximum", "x̄", "length", "mm", ["mean annual maximum", "average annual maximum", "mean of annual maximum"]),
    "sd": ("Standard deviation", "s", "length", "mm", ["standard deviation"]),
    "xT": ("Design rain for that return period", "x_T", "length", "mm", ["design rainfall", "design rain"]),
    "Vb": ("Useful water in the reservoir", "V", "volume", "m³", ["reservoir capacity", "useful storage", "tank holds", "stored in the reservoir", "reservoir holds"]),
    "Qd": ("Water used each day", "Q_d", "flow", "m³/day", ["daily demand", "daily use", "demand", "consumption"]),
    "Ts": ("Days the reservoir lasts", "T", "time", "day", ["how long", "days will it last", "last"]),
}.items()}


@dataclass
class Rule:
    id: str
    group: str
    title: str
    out: str
    ins: list[str]
    f: object
    formula: str
    example: dict                       # inputs in the usual unit of each quantity
    note: str = ""
    assume: dict = field(default_factory=dict)      # SI values used when a quantity is not given


def _scs(p, cn):
    s = 25.4 / cn - .254                           # metres (25400/CN - 254 mm)
    return (p - .2 * s) ** 2 / (p + .8 * s) if p > .2 * s else 0.0


def _gumbel(m, s, t):
    return m - math.sqrt(6) / math.pi * (.5772 + math.log(math.log(t / (t - 1)))) * s


def _manning(b, y, z, n, s):
    a, p = (b + z * y) * y, b + 2 * y * math.sqrt(1 + z * z)
    return a * (a / p) ** (2 / 3) * math.sqrt(s) / n


CAN, IRR, RAI, ETI, GRO, WAT = ("🏞️ Canals, rivers and pipes", "🌾 Irrigation", "🌧️ Rain, runoff and floods",
                                "☀️ Evaporation, infiltration and water balance", "🕳️ Groundwater and wells", "🗺️ Watershed and return period")
_R = Rule
RULES = [
    _R("q_av", CAN, "Discharge of a canal or river", "Q", ["Ax", "v"], lambda a, v: a * v, "Q = A × v", {"Ax": 4, "v": 2.5}),
    _R("vol", CAN, "Volume of water supplied", "V", ["Q", "t"], lambda q, t: q * t, "V = Q × t", {"Q": 10, "t": 6}),
    _R("manning", CAN, "Canal flow or canal size (Manning)", "Q", ["b", "y", "z", "n", "So"], _manning,
       "Q = (1/n) × A × R^(2/3) × S^(1/2), with A = (b + z·y)·y and R = A / (b + 2y·√(1+z²))",
       {"b": 2, "y": 1, "z": 1.5, "n": .025, "So": .0005},
       "Roughness n: smooth concrete 0.013, clean earth canal 0.022–0.025, canal with weeds 0.03–0.05. Rectangular canal: z = 0.",
       {"z": 0.0}),
    _R("a_trap", CAN, "Flow area of a canal", "Ax", ["b", "y", "z"], lambda b, y, z: (b + z * y) * y, "A = (b + z·y) × y",
       {"b": 2, "y": 1, "z": 1.5}, "Rectangular canal: z = 0.", {"z": 0.0}),
    _R("p_trap", CAN, "Wetted perimeter of a canal", "Pw", ["b", "y", "z"], lambda b, y, z: b + 2 * y * math.sqrt(1 + z * z),
       "P = b + 2y × √(1 + z²)", {"b": 2, "y": 1, "z": 1.5}, "Rectangular canal: z = 0.", {"z": 0.0}),
    _R("rh", CAN, "Hydraulic radius", "Rh", ["Ax", "Pw"], lambda a, p: a / p, "R = A / P", {"Ax": 3.5, "Pw": 5.6}),
    _R("v_man", CAN, "Velocity in a canal (Manning)", "v", ["Rh", "So", "n"], lambda r, s, n: r ** (2 / 3) * math.sqrt(s) / n,
       "v = (1/n) × R^(2/3) × S^(1/2)", {"Rh": .62, "So": .0005, "n": .025}),
    _R("a_pipe", CAN, "Inside area of a full pipe", "Ax", ["Dp"], lambda d: math.pi * d * d / 4, "A = π × D² / 4", {"Dp": 110}),
    _R("hazen", CAN, "Pressure lost in a pipe (Hazen-Williams)", "hf", ["Lp", "Q", "Ch", "Dp"],
       lambda l, q, c, d: 10.67 * l * q ** 1.852 / (c ** 1.852 * d ** 4.8704), "h_f = 10.67 × L × Q^1.852 / (C^1.852 × D^4.87)",
       {"Lp": 200, "Q": .005, "Ch": 150, "Dp": 90}, "For water in full pipes. Bends and valves add a little more."),
    _R("weir", CAN, "Flow over a wide weir", "Q", ["Lw", "Hw"], lambda l, h: 1.84 * l * h ** 1.5, "Q = 1.84 × L × H^1.5",
       {"Lw": 1, "Hw": .3}, "Sharp-crested weir over the full canal width, free fall."),
    _R("vnotch", CAN, "Flow over a 90° V-notch", "Q", ["Hv"], lambda h: 1.38 * h ** 2.5, "Q = 1.38 × H^2.5", {"Hv": .2},
       "Good for measuring small flows."),
    _R("gate", CAN, "Flow through a gate or hole", "Q", ["Cd", "Ao", "ho"], lambda c, a, h: c * a * math.sqrt(2 * 9.81 * h),
       "Q = C_d × a × √(2 g h)", {"Cd": .6, "Ao": .25, "ho": 1.2}, "Free flow. C_d is often about 0.6."),

    _R("duty", IRR, "Duty of water from base period and delta", "D", ["B", "d"], lambda b, d: b / d, "D = 8.64 × B / Δ  (B in days, Δ in metres)",
       {"B": 120, "d": 600}),
    _R("area_duty", IRR, "Area a canal can irrigate (or duty from area)", "Af", ["D", "Q"], lambda d, q: d * q, "A = D × Q", {"D": 1728, "Q": 10},
       "Duty = irrigated area ÷ discharge."),
    _R("vol_area", IRR, "Volume of water for a field", "V", ["Af", "d"], lambda a, d: a * d, "V = A × Δ  (1 mm on 1 ha = 10 m³)", {"Af": 2, "d": 50}),
    _R("vol_base", IRR, "Water supplied in the whole base period", "V", ["Q", "B"], lambda q, b: q * b, "V = Q × B", {"Q": 1, "B": 120}),
    _R("etc", IRR, "Crop water use", "ETc", ["Kc", "ET0"], lambda k, e: k * e, "ET_c = K_c × ET₀", {"Kc": 1.15, "ET0": 5},
       "K_c in the middle of the season: maize 1.20, beans 1.15, vegetables 1.10, rice 1.20, cassava 0.80."),
    _R("nir", IRR, "Net irrigation need", "NIR", ["ETc", "Pe"], lambda e, p: max(0.0, e - p), "NIR = ET_c − P_e", {"ETc": 5.75, "Pe": 1.5}, "", {"Pe": 0.0}),
    _R("gir", IRR, "Gross irrigation need", "GIR", ["NIR", "Ea"], lambda n, e: n / e, "GIR = NIR / E_a", {"NIR": 4.25, "Ea": 75},
       "Usual efficiency: drip 90 %, sprinkler 75 %, furrow 60 %."),
    _R("qf", IRR, "Flow a field needs", "Qf", ["GIR", "Af"], lambda g, a: g * a, "Q = GIR × A", {"GIR": 5.7, "Af": 10},
       "If you irrigate only some hours a day, multiply by 24 ÷ hours."),
    _R("ea", IRR, "Application efficiency", "Ea", ["Vs", "Vd"], lambda s, d: s / d, "E_a = V_s / V_f × 100", {"Vs": 700, "Vd": 1000}),
    _R("ec", IRR, "Conveyance efficiency", "Ec", ["Vd", "Vc"], lambda d, c: d / c, "E_c = V_f / V_c × 100", {"Vd": 1000, "Vc": 1250}),
    _R("eo", IRR, "Overall efficiency", "Eo", ["Ea", "Ec"], lambda a, c: a * c, "E_o = E_a × E_c", {"Ea": 70, "Ec": 80}),
    _R("taw", IRR, "Water the soil can hold", "TAW", ["FC", "WP", "Zr"], lambda f, w, z: (f - w) * z, "TAW = (FC − WP) × Z",
       {"FC": 28, "WP": 14, "Zr": .6}, "FC and WP are shares of the soil VOLUME. If you have % by weight, multiply by the bulk density first."),
    _R("raw", IRR, "Water easy for plants to take", "RAW", ["MAD", "TAW"], lambda p, t: p * t, "RAW = p × TAW", {"MAD": 50, "TAW": 84}),
    _R("ti", IRR, "Days between irrigations", "Ti", ["RAW", "ETc"], lambda r, e: r / e, "T = RAW / ET_c", {"RAW": 42, "ETc": 6}),
    _R("tirr", IRR, "Time to irrigate a field", "ti", ["Af", "dn", "Q", "Ea"], lambda a, d, q, e: a * d / (q * e), "t = A × d / (Q × E_a)",
       {"Af": 1, "dn": 40, "Q": .02, "Ea": 70}),
    _R("pump", IRR, "Pump power", "P_", ["Q", "H", "ep"], lambda q, h, e: 9810 * q * h / e, "P = 9.81 × Q × H / η  (kW, Q in m³/s)",
       {"Q": .01, "H": 20, "ep": 60}),
    _R("lr", IRR, "Leaching requirement (salt)", "LR", ["ECw", "ECe"], lambda w, e: w / (5 * e - w) if 5 * e > w else 1.0,
       "LR = EC_w / (5 × EC_e − EC_w)", {"ECw": 1.2, "ECe": 2.5}),
    _R("drip", IRR, "Watering speed of a drip system", "Ir", ["qe", "se", "sl"], lambda q, a, b: q / (a * b), "I = q / (s_e × s_l)",
       {"qe": 2, "se": .3, "sl": 1}),

    _R("inten", RAI, "Average rainfall intensity", "i", ["P", "T"], lambda p, t: p / t, "i = P / t", {"P": 60, "T": 2}),
    _R("rd", RAI, "Runoff depth from runoff volume", "Rd", ["Vr", "Aw"], lambda v, a: v / a, "R = V_r / A", {"Vr": 150000, "Aw": 5}),
    _R("coef", RAI, "Runoff from the runoff coefficient", "Rd", ["C", "P"], lambda c, p: c * p, "R = C × P", {"C": .4, "P": 60},
       "Rough values of C: forest 0.1–0.3, farm land 0.2–0.5, bare slopes 0.5–0.7, roofs and roads 0.8–0.95."),
    _R("cn", RAI, "Runoff depth from the curve number (SCS)", "Rd", ["P", "CN"], _scs, "R = (P − 0.2S)² / (P + 0.8S), with S = 25400/CN − 254 (mm)",
       {"P": 80, "CN": 78}, "Curve number: forest 55–75, crops in rows 70–88, bare soil 77–94, roads and roofs 98."),
    _R("rational", RAI, "Peak runoff discharge (rational method)", "qp", ["C", "i", "Aw"], lambda c, i, a: c * i * a,
       "Q_p = C × i × A  (= 0.278 × C × i[mm/h] × A[km²])", {"C": .4, "i": 30, "Aw": 2},
       "Best for small catchments, up to about 1–2 km². For larger ones it usually gives too much. The rain must last at least as long as the time of concentration."),
    _R("kirpich", RAI, "Time of concentration (Kirpich)", "tc", ["Lc", "Sc"], lambda l, s: 60 * .0195 * l ** .77 * s ** -.385,
       "t_c = 0.0195 × L^0.77 × S^−0.385  (minutes, L in metres)", {"Lc": 2000, "Sc": .02}),
    _R("tp", RAI, "Time to peak (SCS)", "Tp", ["T", "tc"], lambda d, c: d / 2 + .6 * c, "T_p = t/2 + 0.6 × t_c", {"T": 2, "tc": 35}),
    _R("scspeak", RAI, "Peak runoff discharge (SCS triangle)", "qp", ["Aw", "Rd", "Tp"],
       lambda a, r, t: .208 * (a / 1e6) * (r * 1000) / (t / 3600), "Q_p = 0.208 × A[km²] × R[mm] / T_p[h]", {"Aw": 5, "Rd": 30, "Tp": 1.35},
       "For catchments larger than the rational method can handle."),

    _R("harg", ETI, "Reference evapotranspiration (Hargreaves)", "ET0", ["Ra", "Tx", "Tn"],
       lambda r, x, n: .0023 * r * ((x + n) / 2 + 17.8) * math.sqrt(max(x - n, 0)), "ET₀ = 0.0023 × R_a × (T_mean + 17.8) × √(T_max − T_min)",
       {"Ra": 15, "Tx": 32, "Tn": 20}, "The farm page calculates this automatically for every month at your place."),
    _R("pan", ETI, "Evaporation from open water (pan)", "El", ["Kp", "Ep"], lambda k, e: k * e, "E = K_p × E_pan", {"Kp": .7, "Ep": 7}, "K_p is usually about 0.7."),
    _R("evol", ETI, "Water a lake or pond loses", "Ve", ["El", "As", "te"], lambda e, a, t: e * a * t, "V_e = E × A_s × t", {"El": 5, "As": 2, "te": 30}),
    _R("transp", ETI, "Transpiration by plants", "Tr", ["ETd", "Es"], lambda e, s: e - s, "T = ET − E", {"ETd": 120, "Es": 40}),
    _R("inf", ETI, "Infiltration from the water balance", "F", ["P", "Rd", "Es"], lambda p, r, e: p - r - e, "F = P − R − E", {"P": 80, "Rd": 30, "Es": 5},
       "During a short storm evaporation is almost zero.", {"Es": 0.0}),
    _R("phi", ETI, "Average loss rate (φ-index)", "phi", ["P", "Rd", "T"], lambda p, r, t: (p - r) / t, "φ = (P − R) / t", {"P": 80, "Rd": 30, "T": 4},
       "For rain that stays stronger than φ during the whole storm."),
    _R("horton", ETI, "Infiltration rate after some time (Horton)", "ft", ["fc", "f0", "k", "T"], lambda c, o, k, t: c + (o - c) * math.exp(-k * t),
       "f = f_c + (f₀ − f_c) × e^(−k·t)", {"fc": 10, "f0": 60, "k": 2, "T": 1}),
    _R("hortonF", ETI, "Total infiltration (Horton)", "Fh", ["fc", "f0", "k", "T"],
       lambda c, o, k, t: c * t + (o - c) / k * (1 - math.exp(-k * t)), "F = f_c·t + (f₀ − f_c)/k × (1 − e^(−k·t))", {"fc": 10, "f0": 60, "k": 2, "T": 1},
       "Only when the rain is at least as strong as the infiltration rate."),
    _R("perc", ETI, "Deep percolation (soil water balance)", "DP", ["P", "I", "Rd", "ETd", "dS"], lambda p, i, r, e, s: p + i - r - e - s,
       "DP = P + I − R − ET − ΔS", {"P": 150, "I": 40, "Rd": 30, "ETd": 110, "dS": 10}, "", {"I": 0.0, "dS": 0.0}),
    _R("basin", ETI, "Runoff of a basin in a long period", "Rd", ["P", "ETd", "dS"], lambda p, e, s: p - e - s, "R = P − ET − ΔS",
       {"P": 1200, "ETd": 850, "dS": 0}, "For a whole year or longer.", {"dS": 0.0}),

    _R("darcy", GRO, "Groundwater flow (Darcy)", "Qg", ["K", "ig", "Aq"], lambda k, i, a: k * i * a, "Q = K × i × A", {"K": 10, "ig": .005, "Aq": 2000},
       "K: clay below 0.001, silt 0.01–1, sand 1–50, gravel 100–1000 m/day."),
    _R("grad", GRO, "Hydraulic gradient", "ig", ["dh", "Lg"], lambda h, l: h / l, "i = Δh / L", {"dh": 2, "Lg": 400}),
    _R("seep", GRO, "Real speed of groundwater", "vs", ["K", "ig", "ne"], lambda k, i, n: k * i / n, "v_s = K × i / n_e", {"K": 10, "ig": .005, "ne": 25}),
    _R("trans", GRO, "Transmissivity", "Tm", ["K", "bq"], lambda k, b: k * b, "T = K × b", {"K": 10, "bq": 20}),
    _R("thiem", GRO, "Well in a confined aquifer (Thiem)", "Qw", ["Tm", "s1", "s2", "r1", "r2"],
       lambda t, a, b, r, q: 2 * math.pi * t * (a - b) / math.log(q / r), "Q = 2π × T × (s₁ − s₂) / ln(r₂ / r₁)",
       {"Tm": 200, "s1": 2, "s2": .8, "r1": 10, "r2": 60}, "After long steady pumping."),
    _R("dupuit", GRO, "Well in an open (unconfined) aquifer", "Qw", ["K", "h1", "h2", "r1", "r2"],
       lambda k, a, b, r, q: math.pi * k * (b * b - a * a) / math.log(q / r), "Q = π × K × (h₂² − h₁²) / ln(r₂ / r₁)",
       {"K": 10, "h1": 16, "h2": 19, "r1": 10, "r2": 60}, "After long steady pumping."),
    _R("speccap", GRO, "Specific capacity of a well", "SC", ["Qw", "sw"], lambda q, s: q / s, "Q / s", {"Qw": 240, "sw": 4},
       "Pumping rate for each metre the water level goes down."),
    _R("gwvol", GRO, "Groundwater gained or lost", "Vg", ["Sy", "Ag", "dw"], lambda s, a, h: s * a * h, "V = S_y × A × Δh", {"Sy": 15, "Ag": 10, "dw": 1.5}),
    _R("rech", GRO, "Recharge from the water table rise", "Rg", ["Sy", "dw"], lambda s, h: s * h, "R_g = S_y × Δh", {"Sy": 15, "dw": 1.2}),

    _R("dd", WAT, "Drainage density", "Dd", ["Ls", "Aw"], lambda l, a: l / a, "D_d = ΣL / A", {"Ls": 60, "Aw": 25}),
    _R("ff", WAT, "Form factor of a watershed", "Ff", ["Aw", "Lb"], lambda a, l: a / l ** 2, "F_f = A / L_b²", {"Aw": 25, "Lb": 9},
       "Low value = long basin, slower and lower floods."),
    _R("weib", WAT, "Return period from records", "RP", ["N", "m"], lambda n, m: (n + 1) / m, "T = (n + 1) / m", {"N": 24, "m": 2}),
    _R("risk", WAT, "Chance of a flood during the life of a structure", "Rk", ["RP", "Ly"], lambda t, n: 1 - (1 - 1 / t) ** n if t > 1 else 1.0,
       "Risk = 1 − (1 − 1/T)^N", {"RP": 50, "Ly": 25}),
    _R("gumbel", WAT, "Design rain for a return period (Gumbel)", "xT", ["xm", "sd", "RP"], _gumbel,
       "x_T = x̄ − (√6/π) × (0.5772 + ln ln(T/(T−1))) × s", {"xm": 80, "sd": 25, "RP": 25}, "Use at least 20–30 years of yearly maximum rain."),
    _R("store", WAT, "How long a reservoir lasts", "Ts", ["Vb", "Qd"], lambda v, q: v / q, "T = V / Q_d", {"Vb": 5000, "Qd": 80},
       "Add evaporation and leaks to the daily use."),
]
RULE = {r.id: r for r in RULES}


# ---------------- units and numbers ----------------
def si(key: str, value: float, unit: str) -> float:
    return value * UNITS[VARS[key].kind][unit]


def shown(key: str, value: float, unit: str | None = None) -> str:
    """Value with a unit that is easy to read."""
    kind, u = VARS[key].kind, unit or VARS[key].unit
    v = value / UNITS[kind][u]
    if unit is None and v and kind in ("volume", "flow", "area", "length", "time", "speed") and not .01 <= abs(v) < 1e7:
        order = {"volume": ["litre", "m³", "million m³"], "flow": ["litre/s", "m³/s"], "area": ["m²", "ha", "km²"],
                 "length": ["mm", "m", "km"], "time": ["min", "h", "day"], "speed": ["mm/day", "mm/h", "m/s"]}[kind]
        u = min(order, key=lambda x: abs(math.log10(abs(value / UNITS[kind][x])) - 1))
        v = value / UNITS[kind][u]
    u = "days" if u == "day" and num(v) != "1" else u
    return f"{num(v)} {u}".strip().replace(" (0 to 1)", "")


def num(v: float) -> str:
    if v == 0:
        return "0"
    a = abs(v)
    return f"{v:,.0f}" if a >= 1000 else f"{v:.4g}" if a >= 1e-4 else f"{v:.2e}"


# ---------------- solving ----------------
class NoAnswer(ValueError):
    pass


def solve_rule(rule: Rule, known: dict[str, float], want: str) -> float:
    """The missing quantity of one formula, in SI units."""
    args = {k: known[k] for k in rule.ins if k != want}
    if want == rule.out:
        try:
            r = rule.f(*(args[k] for k in rule.ins))
        except (ZeroDivisionError, ValueError, OverflowError) as e:
            raise NoAnswer("These numbers do not give an answer. Check for zero or impossible values.") from e
    else:
        goal, kind = known[rule.out], VARS[want].kind

        def g(x):
            try:
                y = rule.f(*(x if k == want else args[k] for k in rule.ins))
                return y - goal if isinstance(y, float) or isinstance(y, int) else None
            except (ZeroDivisionError, ValueError, OverflowError):
                return None
        top = TOP.get(kind, 1e14)
        if want == "CN":
            top = 100.0
        lo_e, hi_e = -12.0, math.log10(top)
        if VARS[want].kind == "temp":
            raise NoAnswer("This calculator cannot find a temperature.")
        xs = [0.0] + [10 ** (lo_e + (hi_e - lo_e) * i / 520) for i in range(521)]
        prev, r = None, None
        tol = 1e-9 * max(abs(goal), 1e-12)
        for x in xs:
            y = g(x)
            if y is None or isinstance(y, complex):
                prev = None
                continue
            if abs(y) <= tol and not (prev and abs(prev[1]) <= tol):
                r = x
                break
            if prev and (prev[1] < 0) != (y < 0):
                a, b, fa = prev[0], x, prev[1]
                for _ in range(200):
                    c = (a + b) / 2
                    fc_ = g(c)
                    if fc_ is None:
                        break
                    if (fc_ < 0) == (fa < 0):
                        a, fa = c, fc_
                    else:
                        b = c
                r = (a + b) / 2
                break
            prev = (x, y)
        if r is None:
            raise NoAnswer("No possible value gives this result. Check the numbers you entered.")
    if isinstance(r, complex) or not math.isfinite(r):
        raise NoAnswer("These numbers do not give an answer. Check them.")
    if r < 0 and VARS[want].kind != "temp" and want not in ("dS", "Qw", "DP", "F", "Tr", "Rd", "xT"):
        raise NoAnswer("The answer would be negative, so one of the numbers cannot be right.")
    if VARS[want].kind == "share" and r > 1.000001:
        raise NoAnswer(f"{VARS[want].name} would be more than 100 %, so one of the numbers cannot be right.")
    return float(r)


@dataclass
class Step:
    rule: Rule
    want: str
    value: float
    used: dict[str, float]
    assumed: dict[str, float]

    def lines(self, units: dict[str, str] | None = None) -> str:
        units = units or {}
        v = VARS[self.want]
        given = ", ".join(f"{VARS[k].sym} = {shown(k, x, units.get(k))}" for k, x in self.used.items())
        extra = "".join(f" ({VARS[k].name.lower()} taken as {num(x)})" for k, x in self.assumed.items())
        how = "" if self.want == self.rule.out else f", turned around to find {v.sym}"
        return f"{self.rule.title}: {self.rule.formula}{how}\n{given}{extra}\n{v.sym} = {shown(self.want, self.value, units.get(self.want))}".replace("_", "")


def solve(known: dict[str, float], want: str, depth: int = 5) -> list[Step] | None:
    """Shortest chain of formulas from the known values to `want` (None if it cannot be reached)."""
    memo: dict = {}

    def go(target, left, busy):
        if target in known:
            return 0, []
        if left == 0:
            return None
        k = (target, left, busy)
        if k in memo:
            return memo[k]
        best = None
        for r in RULES:
            members = [r.out, *r.ins]
            if target not in members:
                continue
            cost, steps, assumed, ok = 1.0 + (.2 if target != r.out else 0), [], {}, True
            for m in members:
                if m == target:
                    continue
                if m in busy:
                    ok = False
                    break
                sub = go(m, left - 1, busy | {target})
                if sub is None and m in r.assume and m != r.out:
                    assumed[m] = r.assume[m]
                    cost += .6
                    continue
                if sub is None:
                    ok = False
                    break
                if m in r.assume and sub[0] > 0:          # do not derive a value that is normally zero
                    assumed[m] = r.assume[m]
                    cost += .6
                    continue
                cost += sub[0]
                steps += [s for s in sub[1] if s not in steps]
            if ok and (best is None or cost < best[0]):
                best = (cost, steps + [(r, target, assumed)])
        memo[k] = best
        return best

    plan = go(want, depth, frozenset())
    if plan is None:
        return None
    vals, out = dict(known), []
    for r, target, assumed in plan[1]:
        if target in vals:
            continue
        have = {**assumed, **{k: v for k, v in vals.items() if k not in assumed}}
        x = solve_rule(r, have, target)
        out.append(Step(r, target, x, {k: vals[k] for k in [r.out, *r.ins] if k != target and k not in assumed}, assumed))
        vals[target] = x
    return out


def missing(known: dict[str, float], want: str) -> list[str]:
    """The fewest quantities that would let us find `want`."""
    best = None
    for r in RULES:
        if r.out == want or want in r.ins:
            need = [k for k in [r.out, *r.ins] if k != want and k not in known and k not in r.assume
                    and solve(known, k, 3) is None]
            score = (len(need), want != r.out)
            if need and (best is None or score < best[0]):
                best = (score, need)
    return best[1] if best else []


def mean_rain(depths: list[float], areas: list[float] | None = None) -> float:
    """Arithmetic mean, or Thiessen mean when the area of each station is given."""
    if areas and sum(areas) > 0:
        return sum(d * a for d, a in zip(depths, areas)) / sum(areas)
    return sum(depths) / len(depths)


# ---------------- reading a problem written in words ----------------
_U = [  # pattern, kind, unit
    (r"(?:m3/s(?:ec)?|cumecs?|cubic met(?:er|re)s? per second)", "flow", "m³/s"),
    (r"(?:m3/h(?:r|our)?|cubic met(?:er|re)s? per hour)", "flow", "m³/h"),
    (r"(?:m3/d(?:ay)?|cubic met(?:er|re)s? (?:per|a) day)", "flow", "m³/day"),
    (r"(?:l/s(?:ec)?|lps|lit(?:er|re)s?(?:/s| per second))", "flow", "litre/s"),
    (r"(?:l/min|lit(?:er|re)s? per minute)", "flow", "litre/min"),
    (r"(?:l/h(?:r)?|lit(?:er|re)s? per hour)", "flow", "litre/h"),
    (r"(?:ha/cumecs?|ha/\(?m3/s\)?|hectares? per cumec|ha per m3/s)", "duty", "ha per m³/s"),
    (r"m2/d(?:ay)?", "trans", "m²/day"),
    (r"km/km2", "dens", "km/km²"),
    (r"(?:mm/h(?:r|our)?|mm per hour)", "speed", "mm/h"), (r"(?:cm/h(?:r|our)?|cm per hour)", "speed", "cm/h"),
    (r"(?:mm/d(?:ay)?|mm (?:per|a) day)", "speed", "mm/day"), (r"(?:m/d(?:ay)?|met(?:er|re)s? per day)", "speed", "m/day"),
    (r"(?:m/s(?:ec)?|met(?:er|re)s? per second)", "speed", "m/s"), (r"cm/s", "speed", "cm/s"), (r"(?:km/h(?:r)?|kph)", "speed", "km/h"),
    (r"(?:million m3|mcm)", "volume", "million m³"), (r"(?:m3|cubic met(?:er|re)s?)", "volume", "m³"),
    (r"(?:lit(?:er|re)s?|l)", "volume", "litre"),
    (r"(?:km2|sq\.? ?km|square kilomet(?:er|re)s?)", "area", "km²"), (r"(?:m2|sq\.? ?m|square met(?:er|re)s?)", "area", "m²"),
    (r"cm2", "area", "cm²"), (r"(?:hectares?|ha)", "area", "ha"), (r"acres?", "area", "acre"),
    (r"(?:mm|millimet(?:er|re)s?)", "length", "mm"), (r"(?:cm|centimet(?:er|re)s?)", "length", "cm"),
    (r"(?:km|kilomet(?:er|re)s?)", "length", "km"), (r"(?:m|met(?:er|re)s?)", "length", "m"), (r"(?:ft|feet)", "length", "ft"),
    (r"(?:hours?|hrs?|h)", "time", "h"), (r"(?:minutes?|mins?)", "time", "min"), (r"(?:seconds?|secs?|s)", "time", "s"),
    (r"days?", "time", "day"), (r"years?", "time", "year"), (r"weeks?", "time", "week"),
    (r"kw", "power", "kW"), (r"ds/m", "salt", "dS/m"), (r"(?:°c|degrees? c(?:elsius)?|c)", "temp", "°C"),
    (r"(?:%|percent|per cent)", "pct", "%"),
]
_NUM = r"(?<![\w.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d*\.?\d+)(?:\s*[x×*]\s*10\^?(-?\d+))?"
ASK = re.compile(r"\b(calculate|find|determine|compute|estimate|what|how|work out|solve|get|give)\b")
# words in the question -> quantities they can mean (best first)
WANTS = [
    (["peak runoff discharge", "peeak runoff discharge", "peak runoff rate", "peak discharge", "peak runoff", "peak flow", "flood discharge", "maximum discharge"], ["qp"]),
    (["runoff depth", "depth of runoff", "direct runoff"], ["Rd"]), (["runoff volume", "volume of runoff", "total runoff"], ["Vr"]),
    (["runoff coefficient", "coefficient of runoff"], ["C"]), (["curve number"], ["CN"]),
    (["rainfall intensity", "intensity"], ["i"]), (["time of concentration"], ["tc"]), (["time to peak"], ["Tp"]),
    (["groundwater flow", "groundwater discharge", "seepage"], ["Qg"]), (["groundwater velocity", "seepage velocity"], ["vs"]),
    (["groundwater recharge", "recharge"], ["Rg"]), (["groundwater storage", "volume of groundwater", "groundwater"], ["Vg", "Qg"]),
    (["hydraulic gradient"], ["ig"]), (["hydraulic conductivity", "permeability"], ["K"]), (["transmissivity"], ["Tm"]),
    (["specific capacity"], ["SC"]), (["specific yield"], ["Sy"]),
    (["pumping rate", "well discharge", "well yield"], ["Qw"]),
    (["duty"], ["D"]), (["delta"], ["d"]), (["base period"], ["B"]),
    (["discharge", "flow rate", "capacity of the canal"], ["Q", "qp", "Qg", "Qw", "Qf"]),
    (["bed slope", "slope"], ["So", "Sc"]), (["water depth", "depth of flow", "flow depth"], ["y"]),
    (["cross sectional area", "cross section"], ["Ax"]),
    (["hydraulic radius"], ["Rh"]), (["wetted perimeter"], ["Pw"]), (["velocity"], ["v", "vs"]), (["bottom width", "bed width", "width"], ["b"]),
    (["head loss", "friction loss"], ["hf"]), (["diameter"], ["Dp"]), (["evaporation loss", "volume evaporated", "water lost", "lost by evaporation"], ["Ve"]),
    (["deep percolation", "percolation"], ["DP"]), (["cumulative infiltration"], ["Fh"]), (["phi index", "φ-index", "φ index", "phi-index"], ["phi"]),
    (["infiltration rate", "infiltration capacity"], ["ft", "phi"]), (["infiltration"], ["F", "Fh"]),
    (["reference evapotranspiration", "eto", "et0"], ["ET0"]),
    (["crop evapotranspiration", "crop water requirement", "crop water use", "consumptive use", "etc", "evapotranspiration"], ["ETc", "ETd", "ET0"]),
    (["transpiration"], ["Tr"]), (["evaporation"], ["El", "Es", "Ve"]),
    (["gross irrigation"], ["GIR"]), (["net irrigation"], ["NIR", "RAW"]),
    (["irrigation interval", "irrigation frequency", "days between"], ["Ti"]), (["time to irrigate", "time required to irrigate", "irrigation time"], ["ti", "t"]),
    (["readily available"], ["RAW"]), (["available water", "available moisture"], ["TAW"]),
    (["conveyance efficiency"], ["Ec"]), (["overall efficiency", "project efficiency"], ["Eo"]), (["application efficiency", "irrigation efficiency", "efficiency"], ["Ea"]),
    (["leaching"], ["LR"]), (["pump power", "power"], ["P_"]),
    (["drainage density"], ["Dd"]), (["form factor"], ["Ff"]), (["return period", "recurrence"], ["RP"]), (["risk", "probability", "chance"], ["Rk"]),
    (["design rainfall", "design rain"], ["xT"]),
    (["how long will", "will it last", "how many days"], ["Ts", "Ti", "t"]),
    (["volume", "how much water", "water supplied", "amount of water"], ["V", "Vr", "Ve", "Vg"]),
    (["irrigated area", "area that can be irrigated", "area irrigated", "area can be irrigated", "area"], ["Af", "Aw", "Ax"]),
    (["runoff"], ["Rd", "Vr", "qp"]), (["time", "how long"], ["t", "ti", "Ts"]),
]


@dataclass
class Problem:
    known: dict[str, tuple[float, str]] = field(default_factory=dict)      # key -> (value, unit)
    find: list[list[str]] = field(default_factory=list)                     # each question: possible quantities
    unread: list[str] = field(default_factory=list)                         # numbers we could not place
    stations: list[float] = field(default_factory=list)                     # rain at several stations (mm)

    def si(self) -> dict[str, float]:
        return {k: si(k, *v) for k, v in self.known.items()}


def _clean(t: str) -> str:
    t = t.lower().replace("²", "2").replace("³", "3").replace("⁻¹", "^-1").replace("−", "-").replace("–", "-")
    t = re.sub(r"(m|km|cm)\s?\^\s?([23])", r"\1\2", t)
    t = re.sub(r"(m3?|mm|l|cm)\s?s\^?-1", r"\1/s", t)
    t = re.sub(r"\s?/\s?", "/", t).replace("cross-section", "cross section").replace("across section", "a cross section")
    t = re.sub(r"\b(of|is|and|for|to|in|at|was|by)(\d)", r"\1 \2", t)
    return re.sub(r"\s+", " ", t)


def read_text(text: str) -> Problem:
    t = _clean(text)
    p, hits = Problem(), []
    for m in re.finditer(_NUM, t):
        rest = t[m.end():]
        val = float(m.group(1).replace(",", "")) * (10 ** int(m.group(2)) if m.group(2) else 1)
        kind, unit, end = "none", "", m.end()
        for pat, k, u in _U:
            q = re.match(r"\s?-?" + pat + r"(?![\w/])", rest) if pat != r"(?:%|percent|per cent)" else re.match(r"\s?(?:%|percent|per cent)", rest)
            if q:
                kind, unit, end = k, u, m.end() + q.end()
                break
        if unit == "week":
            val, unit = val * 7, "day"
        hits.append([m.start(), end, val, kind, unit])
    ctx_rain = bool(re.search(r"rain|storm|runoff|catchment|watershed|precipitation|basin", t))
    ctx_eva = bool(re.search(r"evaporat", t) and re.search(r"lake|pond|reservoir|surface area|dam\b", t))
    ctx_gw = bool(re.search(r"aquifer|groundwater|conductivity|darcy|water table", t))
    # several rain gauges: "20 mm, 35 mm and 50 mm ... average rainfall"
    if re.search(r"(average|mean|areal) (areal |annual )?(rainfall|precipitation|rain)\b(?! intensity)", t):
        lst = re.search(r"((?:\d+(?:\.\d+)?(?: ?mm)?(?:, ?| and | ?, and |; ?)){1,}\d+(?:\.\d+)? ?mm)", t)
        if lst and (n := [float(x) for x in re.findall(r"\d+(?:\.\d+)?", lst.group(1))]) and len(n) >= 2:
            p.stations = n
            hits = [h for h in hits if not lst.start() <= h[0] < lst.end()]
    cand = []
    for j, (a, b, val, kind, unit) in enumerate(hits):
        before = t[hits[j - 1][1] if j else 0:a]
        cut = max((before.rfind(c) for c in (". ", "? ", "; ")), default=-1)
        before = before[cut + 1:][-110:]
        after = t[b:hits[j + 1][0] if j + 1 < len(hits) else len(t)]
        stop = [i for i in (after.find(c) for c in (". ", ", ", "? ", "; ", " and ", " with ")) if i >= 0]
        after = after[:min(stop)] if stop else after[:60]
        for key, v in VARS.items():
            if not (v.kind == kind or kind == "pct" and v.kind in ("share", "slope") or kind == "none" and v.kind in ("share", "slope", "number", "rate")
                    or kind == "time" and unit == "year" and key in ("N", "RP", "Ly")):
                continue
            if key in ("t", "T", "ti") and unit == "year" or key == "te" and unit != "day":
                continue
            if key == "RP" and kind == "time" and not re.search(r"return|recurrence", before) and not re.match(r"\s*-?(flood|storm|return|rain)", after):
                continue
            s = 0.0
            for w in v.words:
                w = w.strip()
                pat = r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])"
                bm = [x for x in re.finditer(pat, before)]
                if bm:
                    s = max(s, 3 + len(w) * .12 - (len(before) - bm[-1].end()) * .035)
                if re.search(pat, after):
                    s = max(s, 2.2 + len(w) * .12 - re.search(pat, after).start() * .05)
            if s:
                if key in ("t", "T") and (key == "T") == ctx_rain:
                    s += .6
                if key == "te":
                    s += 1 if ctx_eva else -1.5
                if key in ("Ax", "Aq") and (key == "Aq") == ctx_gw:
                    s += .6
                if key in ("So", "Sc") and (key == "Sc") == ctx_rain:
                    s += .3
                cand.append((s, j, key))
    used = set()
    for s, j, key in sorted(cand, key=lambda c: -c[0]):
        if j in used or key in p.known:
            continue
        a, b, val, kind, unit = hits[j]
        used.add(j)
        _put(p, key, val, kind, unit)
    fallback = {"area": ["Aw", "Af"] if ctx_rain else ["Af"], "speed": ["v"] if not ctx_rain else ["i", "v"], "flow": ["Q"], "volume": ["V"],
                "time": ["T"] if ctx_rain else ["t"], "length": ["P"] if ctx_rain else ["d"]}
    for j, (a, b, val, kind, unit) in enumerate(hits):
        if j in used:
            continue
        key = next((k for k in fallback.get(kind, []) if k not in p.known), None)
        if kind == "speed" and key == "v" and unit != "m/s" or kind == "speed" and key == "i" and unit not in ("mm/h", "cm/h") \
                or kind == "length" and unit not in ("mm", "cm") or kind == "area" and unit in ("m²", "cm²"):
            key = None
        if key:
            _put(p, key, val, kind, unit)
        elif kind != "none" or not re.match(r"\s*[).:]", t[b:b + 3]):       # skip "1)" and "2." list numbers
            p.unread.append(f"{val:g} {unit}".strip())
    # questions: text after "calculate / find / what is ...", without the numbers
    start = [m.start() for m in ASK.finditer(t)]
    ask = " ".join(t[a:b] for a, b in zip(start, start[1:] + [len(t)])) if start else ""
    for words, keys in WANTS:
        for w in words:
            pat = r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])"
            if re.search(pat, ask):
                ask = re.sub(pat, " ", ask)
                left = [k for k in keys if k not in p.known]
                if left and len(left) == len(keys) or left and keys[0] not in p.known:
                    pos = re.search(pat, t[start[0]:])
                    p.find.append((pos.start() if pos else 0, left))
                break
    p.find = [k for _, k in sorted(p.find, key=lambda x: x[0])]
    return p


def _put(p: Problem, key: str, val: float, kind: str, unit: str) -> None:
    v = VARS[key]
    if kind == "none":
        unit = {"share": "(0 to 1)" if val <= 1 else "%", "slope": "m/m", "number": "", "rate": "per hour"}[v.kind]
    elif kind == "time" and v.kind == "number":
        unit = ""
    p.known[key] = (val, unit)


def answer(p: Problem) -> dict:
    """{'found': [(key, [Step])], 'missing': [(key, [keys needed])], 'mean': mm or None}"""
    known = p.si()
    out = {"found": [], "missing": [], "mean": None, "errors": []}
    if p.stations:
        out["mean"] = mean_rain(p.stations)
        known.setdefault("P", out["mean"] / 1000)
    done = dict(known)
    asked = p.find
    if not asked and not p.stations:           # nothing asked: show everything one formula away
        asked = [[r.out] for r in RULES if r.out not in known and all(k in known for k in r.ins)]
    for keys in asked:
        hit = None
        for k in keys:
            try:
                st = solve(done, k)
            except NoAnswer as e:
                out["errors"].append(str(e))
                continue
            if st:
                hit = (k, st)
                break
        if hit:
            if hit[0] not in [f[0] for f in out["found"]]:
                out["found"].append(hit)
                done.update({s.want: s.value for s in hit[1]})
        elif not any(k in done for k in keys):
            opts = sorted(((k, missing(done, k)) for k in keys), key=lambda x: len(x[1]) or 99)
            out["missing"].append(opts[0])
    return out
