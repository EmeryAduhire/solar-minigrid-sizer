"""Trees, soil protection and carbon of one farm. No page code.

Carbon is an ESTIMATE with the simplest method of the IPCC (Tier 1): area x published average rate x years, always with its range.
Every number in SYSTEMS, SOC_REF and the factor tables was read in the publication named in SOURCES, not taken from memory.
It is never a carbon credit: nobody has measured these trees or this soil."""
from __future__ import annotations

import datetime as dt
import math

import farm_mgmt as fm

CO2 = 44 / 12                       # one tonne of carbon = 3.67 tonnes of CO2
MAX_YEARS = 20                      # soil factors describe 20 years; the trees in the studies were 12 years old on average
Z = 1.96                            # 95 % range of one site = mean +- 1.96 standard deviations

# system: (name shown, carbon above ground, its SD, below ground, its SD (t C/ha/year), trees per ha in the studies, number of sites)
SYSTEMS = {
    "Trees in lines on the boundary (hedge, windbreak)": (.47, .13, .11, .03, 1481, 3),
    "Scattered big trees in the field (parkland)": (.59, .46, .21, .11, 152, 7),
    "Rows of trees between crops": (3.61, 2.87, .89, .73, 880, 22),
    "Shrub hedges inside the field, cut for mulch (alley cropping)": (2.37, 1.45, .55, .34, 8568, 90),
    "Home garden or agroforest (many kinds of trees and crops)": (3.25, 2.54, .80, .60, 929, 51),
    "Coffee or cocoa under shade trees": (2.40, 1.54, .55, .36, 4236, 28),
    "Trees on grazing land": (2.91, 3.94, .79, 1.01, 1609, 18),
}
ZONES = ("Tropical dry", "Tropical moist", "Tropical wet", "Tropical montane (highland)")
SOILS = ("Volcanic soil (Andosol)", "Red or yellow old soil (Ferralsol, Acrisol, Nitisol, Lixisol)", "Other loam or clay (Cambisol, Luvisol, Vertisol)",
         "Sandy soil (more than 70% sand)")
# reference carbon under natural vegetation, 0-30 cm, t C/ha: volcanic, low activity clay, high activity clay, sandy
SOC_REF = {ZONES[0]: (50, 35, 38, 31), ZONES[1]: (70, 47, 65, 39), ZONES[2]: (130, 60, 44, 66), ZONES[3]: (80, 63, 88, 34)}
SOC_REF_ERR = .95
F_LAND = {ZONES[0]: (.92, .13), ZONES[1]: (.83, .11), ZONES[2]: (.83, .11), ZONES[3]: (.83, .11)}               # long-term cropland
TILL = {"Full digging or ploughing": ((1, 0), (1, 0)), "Reduced digging (soil stays 30% covered)": ((.99, .07), (1.04, .07)),
        "No digging (only planting holes)": ((1.04, .07), (1.10, .05))}                                       # (dry, moist/wet/montane)
INPUT = {"Low: residues taken away or burned, little fertiliser": ((.95, .13), (.92, .14), (.94, .50)),
         "Medium: residues stay, or some manure or fertiliser": ((1, 0), (1, 0), (1, 0)),
         "High: many residues, cover crops or green manure": ((1.04, .13), (1.11, .10), (1.08, .50)),
         "High, and manure every year": ((1.37, .12), (1.44, .13), (1.41, .50))}                              # (dry, moist/wet, montane)
SOIL_CAP = .8                       # t C/ha/year: the UN tool never counts more

PRACTICES = ("Terraces", "Grass strips or hedges on the contour", "Trenches or soil bunds", "Mulch", "Cover crop or green manure", "Compost or manure",
             "Reduced or no digging", "Crop rotation with beans or peas", "Rain water kept or harvested", "Gully or landslide repaired",
             "Native trees planted back", "River or wetland edge protected", "Other")
RESTORE = PRACTICES[9:12]
SOURCES = (
    "Trees: Cardinael and others 2018, Environmental Research Letters 13, 124020, table 3, all tropical sites (CC BY 3.0). This study revised the IPCC Tier 1 values.",
    "Soil, reference carbon: IPCC 2006 Guidelines, as printed in the UN tool AR-AM-TOOL-16 v1.1.0, table 3; its margin of 95% from the IPCC Good Practice Guidance 2003, table 3.2.4 (FAO copy).",
    "Soil, change factors with their margins: IPCC defaults, as printed by AgLEDx (CGIAR), table 3.")
METHOD = (
    "Trees: hectares x average carbon that trees of this kind store in one year x years since planting (at most 20). Only trees counted alive are used.",
    "If the trees are fewer per hectare than in the studies, the carbon is made smaller in the same share. If they are more, it is not made bigger.",
    "Soil: reference carbon x land factor x (digging x inputs now - digging x inputs before) / 20, for each hectare and year, at most 0.8 tonnes of carbon.",
    "Range: 95% range. For trees it comes from the differences between the study sites; for soil from the margins of each factor, added as the root of the squares.",
    "For the highland zone the source has no own land and digging factors: those of the moist zone are used.",
    "The tree study was corrected in 2019 and 2020. The text of the corrections could not be read, so the values here are those of the article page.",
    "Not counted: trees that were there before, wood that was cut, fertiliser, animals, fuel, and carbon in dead wood.")
WARNING = "This is an estimate, not a measurement, and not a carbon credit. It cannot be sold. Buyers of credits ask for field measurements and an independent check."


def trees(book: dict) -> dict:
    """Totals of the tree records. Survival only from the groups that were counted again."""
    rows = [t for t in book.get("trees") or [] if fm.num(t.get("planted")) > 0]
    seen = [t for t in rows if t.get("alive") is not None]
    planted, again = sum(fm.num(t["planted"]) for t in rows), sum(fm.num(t["planted"]) for t in seen)
    alive = sum(min(fm.num(t["alive"]), fm.num(t["planted"])) for t in seen)
    return {"planted": planted, "alive": alive, "counted": again, "survival": alive / again if again else None, "groups": len(rows)}


def problems(book: dict, today: dt.date) -> list[str]:
    out, land = [], fm.plots_area(book)
    for i, t in enumerate(book.get("trees") or [], 1):
        if t.get("alive") is not None and fm.num(t["alive"]) > fm.num(t.get("planted")):
            out.append(f"Trees, line {i}: more trees alive than planted.")
        if fm.d(t.get("date")) and fm.d(t["date"]) > today:
            out.append(f"Trees, line {i}: the planting day is in the future.")
        if land and fm.num(t.get("area_m2")) > land:
            out.append(f"Trees, line {i}: the land with these trees is bigger than all your plots.")
    for i, x in enumerate(book.get("soil_change") or [], 1):
        if land and fm.num(x.get("area_m2")) > land:
            out.append(f"Soil, line {i}: the land is bigger than all your plots.")
        if fm.d(x.get("start")) and fm.d(x["start"]) > today:
            out.append(f"Soil, line {i}: the first day is in the future.")
    return out


def _years(day, today: dt.date) -> float:
    d = fm.d(day)
    return min(max((today - d).days / 365.25, 0), MAX_YEARS) if d else 0.0


def tree_carbon(t: dict, today: dt.date) -> dict | None:
    """Tonnes of CO2 since planting for one group of trees: {co2, low, high, year, years}. None = something is missing."""
    s = SYSTEMS.get(t.get("system"))
    ha, alive, years = fm.num(t.get("area_m2")) / 10000, min(fm.num(t.get("alive")), fm.num(t.get("planted"))), _years(t.get("date"), today)
    if not s or ha <= 0 or years <= 0 or t.get("alive") is None:
        return None
    above, sd_a, below, sd_b, per_ha, _ = s
    year = (above + below) * ha * min(1.0, alive / ha / per_ha) * CO2
    err = Z * (sd_a + sd_b) / (above + below)
    c = year * years
    return {"co2": c, "low": max(0.0, c * (1 - err)), "high": c * (1 + err), "year": year, "years": years}


def soil_carbon(x: dict, zone: str, soil: str, today: dt.date) -> dict | None:
    """Tonnes of CO2 since the change for one piece of land; below zero = the soil loses carbon."""
    ha, years = fm.num(x.get("area_m2")) / 10000, _years(x.get("start"), today)
    if zone not in SOC_REF or soil not in SOILS or ha <= 0 or years <= 0 or not all(
            x.get(k) in d for k, d in (("till0", TILL), ("till1", TILL), ("input0", INPUT), ("input1", INPUT))):
        return None
    dry, high = zone == ZONES[0], zone == ZONES[3]
    till = [TILL[x[k]][0 if dry else 1] for k in ("till0", "till1")]
    inp = [INPUT[x[k]][0 if dry else 2 if high else 1] for k in ("input0", "input1")]
    f = [till[i][0] * inp[i][0] for i in (0, 1)]
    change = f[1] - f[0]
    if x["till0"] == x["till1"] and x["input0"] == x["input1"]:
        return {"co2": 0.0, "low": 0.0, "high": 0.0, "year": 0.0, "years": years, "capped": False}
    ref, (land, land_err) = SOC_REF[zone][SOILS.index(soil)], F_LAND[zone]
    # a factor that is the same before and now has the same error in both: it moves both sides together
    e_till = ([change / till[0][0] * till[0][0] * till[0][1]] if x["till0"] == x["till1"] else [f[i] * till[i][1] for i in (0, 1)])
    e_inp = ([change / inp[0][0] * inp[0][0] * inp[0][1]] if x["input0"] == x["input1"] else [f[i] * inp[i][1] for i in (0, 1)])
    base = ref * land / MAX_YEARS
    err = base * math.sqrt(sum(e * e for e in e_till + e_inp) + change ** 2 * (SOC_REF_ERR ** 2 + land_err ** 2))
    c = base * change
    k = ha * years * CO2
    return {"co2": min(c, SOIL_CAP) * k, "low": min(c - err, SOIL_CAP) * k, "high": min(c + err, SOIL_CAP) * k, "year": min(c, SOIL_CAP) * ha * CO2,
            "years": years, "capped": c > SOIL_CAP}


def carbon(book: dict, today: dt.date) -> dict:
    """{'trees', 'soil', 'total'}: tonnes of CO2 with range, and how many records could not be used."""
    f = book["farm"]
    t = [tree_carbon(x, today) for x in book.get("trees") or []]
    s = [soil_carbon(x, f.get("ipcc_zone"), f.get("ipcc_soil"), today) for x in book.get("soil_change") or []]

    def add(rows, together):
        rows = [r for r in rows if r]
        c = sum(r["co2"] for r in rows)
        # records that use the same published factor are wrong in the same direction: their ranges are added, not averaged away
        lo, hi = ((sum(r["co2"] - r["low"] for r in rows), sum(r["high"] - r["co2"] for r in rows)) if together else
                  tuple(math.sqrt(sum(v * v for v in side)) for side in ([r["co2"] - r["low"] for r in rows], [r["high"] - r["co2"] for r in rows])))
        return {"co2": c, "low": c - lo, "high": c + hi, "year": sum(r["year"] for r in rows), "used": len(rows)}

    a, b = add(t, True), add(s, True)
    return {"trees": a, "soil": b, "total": add([x for x in (a, b) if x["used"]], False), "left_out": sum(r is None for r in t + s),
            "capped": any(r and r.get("capped") for r in s)}


def zone_hint(rain_mm: float | None, height: float | None) -> str | None:
    if height and height > 1000:
        return ZONES[3]
    return None if not rain_mm else ZONES[0] if rain_mm < 1000 else ZONES[1] if rain_mm <= 2000 else ZONES[2]


def practices(book: dict) -> list[dict]:
    """How often and on how much land each practice was written down (the biggest area of one record, land is not counted twice)."""
    out: dict[str, dict] = {}
    for p in book.get("practices") or []:
        if p.get("practice") in PRACTICES:
            o = out.setdefault(p["practice"], {"Practice": p["practice"], "Records": 0, "Land (m²)": 0.0, "Length (m)": 0.0})
            o["Records"] += 1
            o["Land (m²)"] = max(o["Land (m²)"], fm.num(p.get("area_m2")))
            o["Length (m)"] += fm.num(p.get("length_m"))
    return sorted(out.values(), key=lambda o: PRACTICES.index(o["Practice"]))
