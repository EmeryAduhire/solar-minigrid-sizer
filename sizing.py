"""Off-grid solar / mini-grid sizing engine.

Pure functions, no UI. Units: W, Wh, kWh, kW, USD.
Method: daily energy demand -> PV array from worst-month peak sun hours,
battery from days of autonomy and depth of discharge, inverter from
coincident peak load, then a simple capital cost and levelised cost of energy.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# Typical loads for rural customer types in East Africa (editable in the app).
# Each appliance: (name, power W, hours per day, quantity per customer)
DEFAULT_CUSTOMER_TYPES: dict[str, list[tuple[str, float, float, int]]] = {
    "Household (basic)": [
        ("LED bulb", 7, 5, 3),
        ("Phone charging", 5, 3, 2),
        ("Radio", 10, 4, 1),
    ],
    "Household (medium)": [
        ("LED bulb", 7, 5, 5),
        ("Phone charging", 5, 3, 3),
        ("TV (LED 32in)", 40, 4, 1),
        ("Fridge (efficient)", 60, 10, 1),
    ],
    "Shop / kiosk": [
        ("LED bulb", 7, 8, 3),
        ("Fridge (efficient)", 60, 12, 1),
        ("Phone charging station", 5, 6, 10),
    ],
    "School": [
        ("LED bulb", 10, 4, 20),
        ("Laptop", 50, 6, 10),
        ("Projector", 150, 3, 1),
    ],
    "Health centre": [
        ("LED bulb", 10, 12, 15),
        ("Vaccine fridge", 80, 24, 1),
        ("Medical equipment", 200, 4, 1),
        ("Laptop", 50, 8, 2),
    ],
    "Grain mill": [
        ("Mill motor (3 kW)", 3000, 4, 1),
    ],
    # ---- Agri-business customers (productive use) ----
    "Milk cooling centre": [
        ("Milk chiller (1,000 L)", 2500, 8, 1),
        ("Water heater for cleaning", 2000, 1, 1),
        ("LED bulb", 10, 10, 4),
    ],
    "Cold room (fruit/vegetables)": [
        ("Cold room unit (10 m³)", 1500, 14, 1),
        ("LED bulb", 10, 6, 2),
    ],
    "Irrigation pump": [
        ("Solar water pump (2.2 kW)", 2200, 6, 1),
    ],
    "Agro-processing workshop": [
        ("Oil press / juice machine", 4000, 4, 1),
        ("Packaging sealer", 500, 4, 1),
        ("LED bulb", 10, 8, 4),
    ],
    "Crop dryer (electric fan)": [
        ("Dryer fans", 750, 8, 2),
    ],
}

AGRI_TYPES = ["Grain mill", "Milk cooling centre", "Cold room (fruit/vegetables)", "Irrigation pump",
              "Agro-processing workshop", "Crop dryer (electric fan)"]


@dataclass
class DesignInputs:
    customers: dict[str, int]                       # customer type -> count
    loads: dict[str, list[tuple[str, float, float, int]]] = field(
        default_factory=lambda: DEFAULT_CUSTOMER_TYPES)
    peak_sun_hours: float = 4.5     # design PSH (worst month), kWh/m2/day
    performance_ratio: float = 0.75  # PV losses: temperature, dust, wiring, MPPT
    autonomy_days: float = 1.5       # days the battery must cover without sun
    depth_of_discharge: float = 0.8  # lithium ~0.8-0.9, lead-acid ~0.5
    battery_efficiency: float = 0.92
    inverter_efficiency: float = 0.94
    coincidence_factor: float = 0.6  # share of connected load running at the same time
    inverter_margin: float = 1.25
    growth_factor: float = 1.2       # allowance for future demand growth
    system_voltage: float = 48.0
    panel_watt: float = 550.0
    # Costs (USD) - indicative, edit for local quotes
    cost_pv_per_kwp: float = 450.0
    cost_battery_per_kwh: float = 250.0
    cost_inverter_per_kw: float = 200.0
    bos_share: float = 0.25          # balance of system + installation, share of equipment
    om_share_per_year: float = 0.02  # O&M per year, share of capex
    lifetime_years: int = 20
    battery_life_years: int = 10
    discount_rate: float = 0.08


@dataclass
class DesignResult:
    load_table: list[dict]
    daily_energy_kwh: float
    design_energy_kwh: float
    peak_load_kw: float
    pv_kwp: float
    n_panels: int
    battery_kwh: float
    battery_ah: float
    inverter_kw: float
    capex_usd: dict[str, float]
    lcoe_usd_per_kwh: float


def load_table(inp: DesignInputs) -> list[dict]:
    rows = []
    for ctype, count in inp.customers.items():
        if count <= 0:
            continue
        for name, watt, hours, qty in inp.loads.get(ctype, []):
            rows.append({
                "customer_type": ctype,
                "customers": count,
                "appliance": name,
                "power_W": watt,
                "hours_per_day": hours,
                "qty_per_customer": qty,
                "connected_W": watt * qty * count,
                "energy_Wh_day": watt * hours * qty * count,
            })
    return rows


def crf(rate: float, years: int) -> float:
    """Capital recovery factor."""
    if rate == 0:
        return 1 / years
    return rate * (1 + rate) ** years / ((1 + rate) ** years - 1)


def size_system(inp: DesignInputs) -> DesignResult:
    rows = load_table(inp)
    daily_kwh = sum(r["energy_Wh_day"] for r in rows) / 1000
    connected_kw = sum(r["connected_W"] for r in rows) / 1000

    design_kwh = daily_kwh * inp.growth_factor
    # energy the PV must deliver, after battery and inverter losses
    pv_energy_kwh = design_kwh / (inp.battery_efficiency * inp.inverter_efficiency)
    pv_kwp = pv_energy_kwh / (inp.peak_sun_hours * inp.performance_ratio)
    n_panels = max(1, -(-int(round(pv_kwp * 1000)) // int(inp.panel_watt)))  # ceil
    pv_kwp_installed = n_panels * inp.panel_watt / 1000

    battery_kwh = (design_kwh * inp.autonomy_days) / (
        inp.depth_of_discharge * inp.inverter_efficiency)
    battery_ah = battery_kwh * 1000 / inp.system_voltage

    peak_kw = connected_kw * inp.coincidence_factor * inp.growth_factor
    inverter_kw = peak_kw * inp.inverter_margin

    pv_cost = pv_kwp_installed * inp.cost_pv_per_kwp
    batt_cost = battery_kwh * inp.cost_battery_per_kwh
    inv_cost = inverter_kw * inp.cost_inverter_per_kw
    equipment = pv_cost + batt_cost + inv_cost
    bos = equipment * inp.bos_share
    capex = equipment + bos

    # LCOE: annualised capex + O&M + battery replacement(s), over energy served
    replacements = max(0, (inp.lifetime_years - 1) // inp.battery_life_years)
    repl_pv = sum(batt_cost / (1 + inp.discount_rate) ** (inp.battery_life_years * k)
                  for k in range(1, replacements + 1))
    annual_cost = (capex + repl_pv) * crf(inp.discount_rate, inp.lifetime_years) \
        + capex * inp.om_share_per_year
    annual_kwh = daily_kwh * 365
    lcoe = annual_cost / annual_kwh if annual_kwh else 0.0

    return DesignResult(
        load_table=rows,
        daily_energy_kwh=round(daily_kwh, 2),
        design_energy_kwh=round(design_kwh, 2),
        peak_load_kw=round(peak_kw, 2),
        pv_kwp=round(pv_kwp_installed, 2),
        n_panels=n_panels,
        battery_kwh=round(battery_kwh, 1),
        battery_ah=round(battery_ah, 0),
        inverter_kw=round(inverter_kw, 1),
        capex_usd={
            "PV array": round(pv_cost),
            "Battery": round(batt_cost),
            "Inverter": round(inv_cost),
            "Balance of system + installation": round(bos),
            "Total": round(capex),
        },
        lcoe_usd_per_kwh=round(lcoe, 3),
    )
