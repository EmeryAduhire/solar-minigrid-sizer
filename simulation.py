"""Hour-by-hour and month-by-month energy simulations.

Daily: a typical design day (24 h). PV follows a bell-shaped clear-sky curve
scaled to the peak sun hours; each customer type has an hourly load shape.
The battery charges from PV surplus and discharges at night.

Monthly: PV yield per month from NASA monthly peak sun hours vs demand.
"""
from __future__ import annotations

import math

from sizing import DesignInputs, DesignResult

# Hourly share of each customer type's daily energy (24 values, sum = 1).
def _norm(v):
    s = sum(v)
    return [x / s for x in v]

LOAD_SHAPES = {
    # evening peak (lights, TV), small morning peak
    "household": _norm([1, 1, 1, 1, 1, 2, 4, 4, 2, 1, 1, 1, 1, 1, 1, 1, 2, 4, 9, 12, 12, 9, 5, 2]),
    # daytime business hours
    "business": _norm([1, 1, 1, 1, 1, 1, 2, 4, 6, 7, 7, 7, 7, 7, 7, 7, 7, 6, 5, 4, 3, 2, 1, 1]),
    # school: mostly 8h-16h
    "school": _norm([0.2] * 7 + [4, 8, 9, 9, 9, 8, 9, 9, 8, 4] + [0.5] * 7),
    # health centre: 24h fridge + day equipment + night lights
    "health": _norm([3, 3, 3, 3, 3, 3, 4, 5, 6, 6, 6, 6, 6, 6, 6, 6, 5, 5, 5, 5, 4, 4, 3, 3]),
    # mill: productive use in daytime
    "mill": _norm([0] * 8 + [10, 15, 15, 15, 10, 10, 15, 10] + [0] * 8),
    # milk: chilling after morning and evening milking
    "milk": _norm([1, 1, 1, 1, 1, 2, 8, 10, 10, 8, 4, 2, 2, 2, 2, 2, 4, 8, 10, 8, 4, 2, 1, 1]),
    # cold room: all day, more in the hot hours
    "cold": _norm([3, 3, 3, 3, 3, 3, 3, 4, 5, 6, 7, 8, 8, 8, 8, 7, 6, 5, 4, 4, 3, 3, 3, 3]),
    # pump / dryer: only in sunshine hours
    "pump": _norm([0] * 8 + [6, 10, 12, 13, 13, 12, 10, 6] + [0] * 8),
}

SHAPE_OF = {
    "Household (basic)": "household",
    "Household (medium)": "household",
    "Shop / kiosk": "business",
    "School": "school",
    "Health centre": "health",
    "Grain mill": "mill",
    "Milk cooling centre": "milk",
    "Cold room (fruit/vegetables)": "cold",
    "Irrigation pump": "pump",
    "Agro-processing workshop": "mill",
    "Crop dryer (electric fan)": "pump",
}


def pv_shape(sunrise: float = 6.0, sunset: float = 18.0) -> list[float]:
    """Normalised PV production shape over 24 h (sine between sunrise and sunset)."""
    vals = []
    for h in range(24):
        t = h + 0.5
        if sunrise < t < sunset:
            vals.append(math.sin(math.pi * (t - sunrise) / (sunset - sunrise)))
        else:
            vals.append(0.0)
    return _norm(vals)


def hourly_load_kw(res: DesignResult, growth: float = 1.0) -> list[float]:
    by_type: dict[str, float] = {}
    for r in res.load_table:
        by_type[r["customer_type"]] = by_type.get(r["customer_type"], 0) + r["energy_Wh_day"] / 1000
    load = [0.0] * 24
    for ctype, kwh in by_type.items():
        shape = LOAD_SHAPES[SHAPE_OF.get(ctype, "household")]
        for h in range(24):
            load[h] += kwh * shape[h] * growth
    return load


def simulate_day(inp: DesignInputs, res: DesignResult, psh: float | None = None,
                 days: int = 3) -> dict:
    """Simulate `days` identical days (to reach a steady battery state) and
    return the last day hour by hour."""
    psh = inp.peak_sun_hours if psh is None else psh
    pv_day_kwh = res.pv_kwp * psh * inp.performance_ratio
    pv = [pv_day_kwh * s for s in pv_shape()]
    load = hourly_load_kw(res)

    cap = res.battery_kwh
    soc_min = cap * (1 - inp.depth_of_discharge)
    soc = cap  # start full
    eta_c = math.sqrt(inp.battery_efficiency)  # split round-trip efficiency
    eta_d = math.sqrt(inp.battery_efficiency)
    out = None
    for d in range(days):
        rows = []
        unmet = spill = 0.0
        for h in range(24):
            need = load[h] / inp.inverter_efficiency      # DC energy needed this hour
            net = pv[h] - need
            if net >= 0:
                charge = min(net * eta_c, cap - soc)
                soc += charge
                spill += net - charge / eta_c
            else:
                deficit = -net
                available = (soc - soc_min) * eta_d
                draw = min(deficit, available)
                soc -= draw / eta_d
                unmet += (deficit - draw) * inp.inverter_efficiency
            rows.append({"hour": h, "pv_kWh": round(pv[h], 2), "load_kWh": round(load[h], 2),
                         "battery_soc_pct": round(100 * soc / cap, 1) if cap else 0})
        out = {"hours": rows, "unmet_kwh": round(unmet, 2), "spilled_kwh": round(spill, 2),
               "min_soc_pct": min(r["battery_soc_pct"] for r in rows),
               "pv_day_kwh": round(pv_day_kwh, 1), "load_day_kwh": round(sum(load), 1)}
    return out


def monthly_balance(inp: DesignInputs, res: DesignResult, monthly_psh: dict[str, float]) -> list[dict]:
    days = {"JAN": 31, "FEB": 28, "MAR": 31, "APR": 30, "MAY": 31, "JUN": 30,
            "JUL": 31, "AUG": 31, "SEP": 30, "OCT": 31, "NOV": 30, "DEC": 31}
    rows = []
    for m, nd in days.items():
        if m not in monthly_psh:
            continue
        pv = res.pv_kwp * monthly_psh[m] * inp.performance_ratio * nd \
            * inp.battery_efficiency * inp.inverter_efficiency
        demand = res.daily_energy_kwh * nd
        rows.append({"month": m.title(), "pv_usable_kWh": round(pv), "demand_kWh": round(demand),
                     "surplus_kWh": round(pv - demand)})
    return rows


def diesel_comparison(res: DesignResult, inp: DesignInputs, diesel_price_usd_l: float = 1.4,
                      gen_cost_per_kw: float = 400.0, litres_per_kwh: float = 0.35,
                      gen_om_per_kwh: float = 0.05, gen_life_years: int = 8) -> dict:
    """Simple diesel-only alternative over the project lifetime (undiscounted)."""
    years = inp.lifetime_years
    annual_kwh = res.daily_energy_kwh * 365
    gen_kw = max(res.inverter_kw, res.peak_load_kw * 1.25)
    n_gens = math.ceil(years / gen_life_years)
    capex = gen_kw * gen_cost_per_kw * n_gens
    fuel = annual_kwh * litres_per_kwh * diesel_price_usd_l * years
    om = annual_kwh * gen_om_per_kwh * years
    diesel_total = capex + fuel + om

    replacements = max(0, (years - 1) // inp.battery_life_years)
    solar_total = res.capex_usd["Total"] + replacements * res.capex_usd["Battery"] \
        + res.capex_usd["Total"] * inp.om_share_per_year * years
    co2_t = annual_kwh * litres_per_kwh * 2.68 * years / 1000  # 2.68 kg CO2 per litre diesel
    return {
        "years": years,
        "diesel_total_usd": round(diesel_total),
        "solar_total_usd": round(solar_total),
        "savings_usd": round(diesel_total - solar_total),
        "diesel_litres_per_year": round(annual_kwh * litres_per_kwh),
        "co2_avoided_tonnes": round(co2_t, 1),
        "generator_kw": round(gen_kw, 1),
    }
