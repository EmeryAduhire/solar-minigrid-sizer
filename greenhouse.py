"""Greenhouse planner engine: crops, water, electricity, solar, costs, money and climate benefits.

Pure functions, no UI. Units: m², m³, kWh, kg, USD, months.
All crop and price numbers are typical starting values for East and Southern Africa;
the app lets the user change them. First estimate only, not a final design.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

from farm_climate import DAYS, MONTHS, effective_rain, month_et0

# ---------------- Crops (hybrid seed, inside a greenhouse) ----------------
# kc: FAO-56 mid-season crop factor; months: one crop cycle incl. harvest;
# yield_kg_m2: per cycle in a greenhouse with hybrid seed and drip;
# open_kg_m2: same crop in an open field (for comparison);
# price: farm-gate USD/kg; seed_m2: hybrid seed or seedlings USD/m² per cycle;
# tmin: coldest night it grows well (°C); tmax: hottest day before flowers and fruit suffer (°C).
@dataclass(frozen=True)
class Crop:
    name: str
    kc: float
    months: float
    yield_kg_m2: float
    open_kg_m2: float
    price: float
    seed_m2: float
    tmin: float
    tmax: float
    note: str


CROPS = {c.name: c for c in [
    Crop("Tomato (hybrid, tall)", 1.15, 8, 12.0, 2.5, 0.60, 0.45, 12, 32,
         "Most common greenhouse crop. Needs staking, pruning and good airflow (blight)."),
    Crop("Sweet pepper / capsicum", 1.05, 8, 7.0, 1.5, 1.00, 0.60, 14, 32,
         "Coloured peppers sell well to hotels and supermarkets."),
    Crop("Cucumber (seedless)", 1.00, 3.5, 9.0, 2.5, 0.50, 0.45, 15, 35,
         "Fast: about 3 cycles a year. Likes warm places."),
    Crop("Strawberry", 0.85, 8, 2.5, 0.8, 3.00, 1.60, 5, 28,
         "High price. Likes cool highlands. Plants (runners) cost more than seed."),
    Crop("Lettuce and leafy greens", 1.00, 1.5, 2.5, 1.2, 0.80, 0.15, 5, 28,
         "Very fast cycles; good for hydroponics close to towns."),
    Crop("French beans (export)", 1.05, 3, 1.8, 0.8, 1.50, 0.30, 12, 32,
         "Export markets need certification (e.g. GlobalG.A.P.)."),
    Crop("Watermelon / melon", 1.00, 3.5, 5.0, 2.5, 0.40, 0.40, 16, 38,
         "Needs heat and space; good for warm lowlands."),
    Crop("Herbs (basil, coriander, mint)", 1.00, 2, 1.0, 0.5, 2.50, 0.20, 12, 34,
         "Small area, high price, small market: sell to hotels and supermarkets."),
    Crop("Tree and vegetable seedlings (nursery)", 0.80, 3, 0.0, 0.0, 0.0, 3.00, 10, 32,
         "Sell seedlings to farmers and tree-planting projects. Income per seedling, not per kg."),
]}
NURSERY = "Tree and vegetable seedlings (nursery)"
SEEDLINGS_PER_M2 = 250          # trays on benches, per cycle
SEEDLING_PRICE = 0.03           # USD per seedling (typical)
COOLING = ("Natural vents only", "Fans and misting")

# ---------------- Greenhouse types ----------------
@dataclass(frozen=True)
class House:
    name: str
    cost_m2: float       # structure + plastic + insect net, built
    life_years: int
    plastic_m2: float    # plastic replacement cost per m² floor
    plastic_years: int
    shade_cooling: float  # how much it can cool on hot days (°C)


HOUSES = {h.name: h for h in [
    House("Local wooden tunnel", 6.0, 5, 1.0, 3, 2.0),
    House("Steel tunnel (galvanised)", 12.0, 12, 1.0, 4, 3.0),
    House("Multi-span steel with roof vents", 20.0, 15, 1.1, 4, 4.0),
]}

INSIDE_ET_FACTOR = 0.7   # less wind and sun under plastic -> plants use about 30% less water
DRIP_EFF = 0.9
CO2_KG_PER_L_DIESEL = 2.68


@dataclass
class GHInputs:
    crop: str = "Tomato (hybrid, tall)"
    area_m2: float = 1000.0
    house: str = "Steel tunnel (galvanised)"
    n_houses: int = 1
    head_m: float = 15.0                 # water lifted from source to tank
    yield_kg_m2: float | None = None     # None = crop default
    price_usd_kg: float | None = None
    seed_usd_m2: float | None = None
    loss_share: float = 0.10             # crop lost or not sold
    fert_usd_m2: float = 0.60            # fertiliser (fertigation) per cycle
    protect_usd_m2: float = 0.25         # crop protection per cycle
    workers_per_1000m2: float = 2.0
    salary_month: float = 80.0
    cooling: str = COOLING[0]
    cold_store: bool = False             # 10 m³ solar cold room for the harvest
    rain_harvest: bool = True            # collect rain from the roof
    diesel_price: float = 1.4
    cost_pv_kwp: float = 500.0
    cost_battery_kwh: float = 250.0
    cost_tank_m3: float = 50.0
    drip_usd_m2: float = 1.5
    grant_share: float = 0.0

    def crop_obj(self) -> Crop:
        c = CROPS[self.crop]
        return replace(c,
                       yield_kg_m2=c.yield_kg_m2 if self.yield_kg_m2 is None else self.yield_kg_m2,
                       price=c.price if self.price_usd_kg is None else self.price_usd_kg,
                       seed_m2=c.seed_m2 if self.seed_usd_m2 is None else self.seed_usd_m2)


# ---------------- Climate fit ----------------
def climate_fit(crop: Crop, clim: dict, house: House, fans: bool = False) -> dict:
    """How well the place suits the crop inside this greenhouse.

    Under plastic, days are about 4 °C hotter; vents, shade net and fans take some of it away.
    Nights are about 1 °C warmer when the greenhouse is closed in the evening.
    """
    hot, cold = [], []
    for i, m in enumerate(MONTHS):
        day_in = clim["day_max"][i] + 4.0 - house.shade_cooling - (3.0 if fans else 0.0)
        night = clim["day_min"][i] + 1.0
        if day_in > crop.tmax:
            hot.append(m.title())
        if night < crop.tmin:
            cold.append(m.title())
    score = max(0, 100 - 8 * len(hot) - 8 * len(cold))
    word = "Very good" if score >= 85 else "Good" if score >= 65 else "Possible with care" if score >= 40 else "Hard"
    return {"score": score, "word": word, "hot_months": hot, "cold_months": cold}


# ---------------- Water ----------------
def water(crop: Crop, clim: dict, lat: float, area_m2: float, rain_harvest: bool) -> dict:
    months = []
    for i, m in enumerate(MONTHS):
        et0 = month_et0(clim, lat, i)
        etc_mm = et0 * INSIDE_ET_FACTOR * crop.kc
        need_m3 = etc_mm * area_m2 / 1000 / DRIP_EFF
        roof = clim["rain_mm"][i] * area_m2 * 1.1 * 0.8 / 1000 if rain_harvest else 0.0
        months.append({"month": m.title(), "need_m3": round(need_m3, 1),
                       "per_day_m3": round(need_m3 / DAYS[i], 2), "roof_rain_m3": round(roof, 1)})
    year_need = sum(r["need_m3"] for r in months)
    year_roof = sum(min(r["roof_rain_m3"], r["need_m3"]) for r in months)
    peak = max(months, key=lambda r: r["per_day_m3"])
    # tank: 3 days of the hardest month, or bigger to keep rain for dry months
    tank = max(3 * peak["per_day_m3"], 0.0)
    if rain_harvest:
        tank = max(tank, min(year_roof * 0.15, 10 * peak["per_day_m3"]))
    return {"months": months, "year_m3": round(year_need), "peak_day_m3": peak["per_day_m3"],
            "peak_month": peak["month"], "roof_m3_used": round(year_roof),
            "rain_share": round(year_roof / year_need, 2) if year_need else 0, "tank_m3": round(tank, 1)}


def open_field_water(crop: Crop, clim: dict, lat: float, area_m2: float) -> float:
    """Yearly water for the same area in an open field with drip (after useful rain)."""
    total = 0.0
    for i in range(12):
        et0 = month_et0(clim, lat, i)
        need = max(et0 * crop.kc - effective_rain(clim["rain_mm"][i]), 0)
        total += need * area_m2 / 1000 / DRIP_EFF
    return total


# ---------------- Electricity ----------------
def electricity(inp: GHInputs, crop: Crop, clim: dict, w: dict, house: House) -> dict:
    a = inp.area_m2
    pump = w["peak_day_m3"] * inp.head_m * 9.81 / 3600 / 0.45 * 1.2          # kWh/day, incl. fertigation
    loads = [("Water pump and fertigation", round(pump, 2))]
    if inp.cooling == COOLING[1]:
        # sized for the hottest month: fans about 3.3 W per m² for 8 h, misting 0.5 W per m² for 4 h
        loads += [("Fans for air (hot hours)", round(a * 3.3 / 1000 * 8, 2)),
                  ("Misting / fogging to cool", round(a * 0.5 / 1000 * 4, 2))]
    loads += [("Sensors, controller, phone alerts", 0.5),
              ("Work lights and security light", round(0.4 + a * 0.5 / 1000 * 2, 2))]
    if inp.cold_store:
        loads.append(("Cold room 10 m³ for the harvest", 21.1))
    kwh = sum(v for _, v in loads)
    psh = min(clim["psh"]) if clim.get("psh") else 4.5
    pv_kwp = kwh / (psh * 0.75 * 0.86)
    battery = kwh * 0.6 / 0.8                       # most loads run in the day; battery for evening + cold room
    capex = pv_kwp * inp.cost_pv_kwp + battery * inp.cost_battery_kwh
    capex *= 1.25                                   # wiring, mounting, installation
    diesel_l = kwh * 365 * 0.35                     # small generator, about 0.35 L per kWh
    return {"loads": loads, "kwh_day": round(kwh, 1), "worst_psh": round(psh, 2), "pv_kwp": round(pv_kwp, 2),
            "battery_kwh": round(battery, 1), "solar_capex": round(capex), "diesel_l_year": round(diesel_l),
            "diesel_usd_year": round(diesel_l * inp.diesel_price), "co2_t_year": round(diesel_l * CO2_KG_PER_L_DIESEL / 1000, 2)}


# ---------------- Money ----------------
def money(inp: GHInputs, crop: Crop, house: House, w: dict, e: dict) -> dict:
    a = inp.area_m2
    cycles = 12 / crop.months
    if crop.name == NURSERY:
        cycles = min(cycles, 3.0)        # seedlings sell mainly before the rainy seasons
        sold = SEEDLINGS_PER_M2 * a * (1 - inp.loss_share)
        income_cycle = sold * SEEDLING_PRICE
        kg_cycle = 0.0
    else:
        kg_cycle = crop.yield_kg_m2 * a * (1 - inp.loss_share)
        income_cycle = kg_cycle * crop.price
    build = {
        "Greenhouse structure and plastic": round(house.cost_m2 * a),
        "Drip and fertigation kit": round(inp.drip_usd_m2 * a),
        "Water tank": round(w["tank_m3"] * inp.cost_tank_m3),
        "Solar power (panels, battery, pump wiring)": e["solar_capex"],
    }
    if inp.cold_store:
        build["Cold room 10 m³"] = 4000
    build_total = sum(build.values())
    run_cycle = {
        "Hybrid seed / seedlings": round(crop.seed_m2 * a),
        "Fertiliser": round(inp.fert_usd_m2 * a),
        "Crop protection": round(inp.protect_usd_m2 * a),
    }
    workers = max(1, math.ceil(inp.workers_per_1000m2 * a / 1000))
    yearly = {
        "Seed, fertiliser, protection": round(sum(run_cycle.values()) * cycles),
        "Workers": round(workers * inp.salary_month * 12),
        "Plastic replacement (saving)": round(house.plastic_m2 * a / house.plastic_years),
        "Repairs and spare parts": round(build_total * 0.02),
        "Battery replacement (saving)": round(e["battery_kwh"] * inp.cost_battery_kwh / 8),
    }
    cost_year = sum(yearly.values())
    income_year = income_cycle * cycles
    profit = income_year - cost_year
    own_money = build_total * (1 - inp.grant_share)
    payback = own_money / profit if profit > 0 else None
    depreciation = house.cost_m2 * a / house.life_years
    return {"cycles": round(cycles, 2), "kg_year": round(kg_cycle * cycles), "income_year": round(income_year),
            "build": build, "build_total": round(build_total), "run_cycle": run_cycle, "yearly": yearly,
            "cost_year": round(cost_year), "profit_year": round(profit), "workers": workers,
            "own_money": round(own_money), "payback_years": round(payback, 1) if payback else None,
            "profit_after_rebuild": round(profit - depreciation),
            "cost_per_kg": round(cost_year / (kg_cycle * cycles), 2) if kg_cycle else None,
            "seedlings_year": round(SEEDLINGS_PER_M2 * a * (1 - inp.loss_share) * cycles) if crop.name == NURSERY else 0}


# ---------------- Climate and food benefits ----------------
def benefits(inp: GHInputs, crop: Crop, clim: dict, lat: float, w: dict, e: dict, m: dict) -> dict:
    open_w = open_field_water(crop, clim, lat, inp.area_m2)
    kg = m["kg_year"]
    open_kg_year = crop.open_kg_m2 * inp.area_m2 * (12 / max(crop.months, 3)) * 0.8 if crop.open_kg_m2 else 0
    land_ha = kg / (crop.open_kg_m2 * 10000 * (12 / max(crop.months, 3)) * 0.8) if crop.open_kg_m2 and kg else 0
    gh_l_per_kg = w["year_m3"] * 1000 / kg if kg else None
    open_l_per_kg = open_w * 1000 / open_kg_year if open_kg_year else None
    return {
        "water_l_per_kg": round(gh_l_per_kg) if gh_l_per_kg else None,
        "open_l_per_kg": round(open_l_per_kg) if open_l_per_kg else None,
        "open_field_ha_same_food": round(land_ha, 2),
        "co2_t_year": e["co2_t_year"], "diesel_l_year": e["diesel_l_year"],
        "rain_share": w["rain_share"], "jobs": m["workers"],
        "people_fed_veg": round(kg / 75) if kg else 0,   # about 75 kg of vegetables per person per year
    }


def plan(inp: GHInputs, clim: dict, lat: float) -> dict:
    crop, house = inp.crop_obj(), HOUSES[inp.house]
    fit = climate_fit(crop, clim, house, fans=inp.cooling == COOLING[1])
    w = water(crop, clim, lat, inp.area_m2, inp.rain_harvest)
    e = electricity(inp, crop, clim, w, house)
    m = money(inp, crop, house, w, e)
    b = benefits(inp, crop, clim, lat, w, e, m)
    return {"crop": crop, "house": house, "fit": fit, "water": w, "power": e, "money": m, "benefits": b}


def best_crops(clim: dict, lat: float, house: str, area_m2: float = 1000.0, cooling: str = COOLING[0]) -> list[dict]:
    """Every crop compared for this place, best first."""
    rows = []
    for name in CROPS:
        p = plan(GHInputs(crop=name, area_m2=area_m2, house=house, cooling=cooling), clim, lat)
        rows.append({"Crop": name, "Climate fit": p["fit"]["word"], "score": p["fit"]["score"],
                     "Profit per year (USD)": p["money"]["profit_year"],
                     "Water per year (m³)": p["water"]["year_m3"],
                     "Litres per kg": p["benefits"]["water_l_per_kg"],
                     "Too hot in": ", ".join(p["fit"]["hot_months"]) or "-",
                     "Too cold in": ", ".join(p["fit"]["cold_months"]) or "-"})
    rows.sort(key=lambda r: (r["score"] >= 65, r["Profit per year (USD)"]), reverse=True)
    return rows


def programme(p: dict, n: int, grant_share: float) -> dict:
    """Totals for a programme of n greenhouses (company, cooperative or government)."""
    m, b, w, e = p["money"], p["benefits"], p["water"], p["power"]
    return {"greenhouses": n, "budget": m["build_total"] * n, "grant": round(m["build_total"] * n * grant_share),
            "farmers_pay": round(m["build_total"] * n * (1 - grant_share)), "jobs": b["jobs"] * n,
            "food_t": round(m["kg_year"] * n / 1000, 1), "seedlings": m["seedlings_year"] * n,
            "people_fed": b["people_fed_veg"] * n, "water_m3": w["year_m3"] * n,
            "profit": m["profit_year"] * n, "solar_kwp": round(e["pv_kwp"] * n, 1),
            "co2_t": round(e["co2_t_year"] * n, 1), "land_saved_ha": round(b["open_field_ha_same_food"] * n, 1)}


TIPS = [
    "Buy certified hybrid seed from a registered dealer; keep the receipt and lot number.",
    "Start seedlings in trays in a clean nursery corner; plant out after 3-5 weeks.",
    "Test the soil or use clean substrate (cocopeat) to avoid soil diseases; rotate crops.",
    "Water early morning with drip; give fertiliser with the water (fertigation) a little every day.",
    "Open vents and doors on hot days; use shade net above 30 °C; close in the evening.",
    "Insect net on all openings and a double door stop most pests; check leaves twice a week.",
    "Use rain from the roof: gutters to a covered tank save money and protect rivers.",
    "Sell before you plant: agree with a hotel, supermarket, school or exporter first.",
    "Keep a logbook: water, fertiliser, sprays, harvest and money every week.",
]
