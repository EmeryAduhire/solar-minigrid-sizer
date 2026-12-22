"""Management plan for a solar mini-grid: money, bills, staff, maintenance, risks.

Pure functions, no UI. Units: USD, kWh, years.
Simple first estimate for an operator, a cooperative or a farm business.
"""
from __future__ import annotations

from dataclasses import dataclass

from sizing import DesignInputs, DesignResult, crf


@dataclass
class PlanInputs:
    tariff_usd_kwh: float = 0.45      # price charged per kWh
    connection_fee_usd: float = 10.0  # paid once by each customer
    collection_rate: float = 0.9      # share of bills actually paid
    staff_month_usd: float = 150.0    # salary of one operator per month
    n_staff: int = 1
    grant_share: float = 0.5          # share of the investment paid by a grant
    loan_rate: float = 0.12           # interest on the rest (loan or owner money)
    loan_years: int = 7
    om_share_per_year: float = 0.02   # spare parts and repairs, share of investment
    years: int = 20
    inverter_life_years: int = 10


def loan_payment(amount: float, rate: float, years: int) -> float:
    if amount <= 0 or years <= 0:
        return 0.0
    return amount * crf(rate, years)


def safe_tariff(inp: DesignInputs, res: DesignResult, p: PlanInputs, customers: dict[str, int]) -> float:
    """Lowest price per kWh that keeps cash in hand at or above zero in every year."""
    from dataclasses import replace
    lo, hi = 0.0, 5.0
    if plan(inp, res, replace(p, tariff_usd_kwh=hi), customers, _search=False)["lowest_cash"] < 0:
        return hi
    for _ in range(40):
        mid = (lo + hi) / 2
        if plan(inp, res, replace(p, tariff_usd_kwh=mid), customers, _search=False)["lowest_cash"] >= 0:
            hi = mid
        else:
            lo = mid
    return round(hi + 0.005, 2)


def plan(inp: DesignInputs, res: DesignResult, p: PlanInputs, customers: dict[str, int],
         _search: bool = True) -> dict:
    capex = res.capex_usd["Total"]
    sold_kwh = res.daily_energy_kwh * 365
    revenue = sold_kwh * p.tariff_usd_kwh * p.collection_rate
    staff = p.staff_month_usd * 12 * p.n_staff
    om = capex * p.om_share_per_year
    grant = capex * p.grant_share
    financed = capex - grant
    pay = loan_payment(financed, p.loan_rate, p.loan_years)
    n_conn = sum(customers.values())
    fees = n_conn * p.connection_fee_usd

    # the grant and the loan pay the build, so the cash box starts with the connection fees
    rows, cum = [], fees
    for y in range(1, p.years + 1):
        repl = 0.0
        if y % inp.battery_life_years == 0 and y < p.years:
            repl += res.capex_usd["Battery"]
        if y % p.inverter_life_years == 0 and y < p.years:
            repl += res.capex_usd["Inverter"]
        loan = pay if y <= p.loan_years else 0.0
        net = revenue - staff - om - loan - repl
        cum += net
        rows.append({"year": y, "income_usd": round(revenue), "staff_usd": round(staff),
                     "maintenance_usd": round(om), "loan_usd": round(loan),
                     "replacements_usd": round(repl), "net_usd": round(net), "cash_in_hand_usd": round(cum)})

    # tariff that pays every cost over the life (grant part not repaid)
    repl_total = sum(r["replacements_usd"] for r in rows)
    yearly_need = staff + om + pay * p.loan_years / p.years + repl_total / p.years
    breakeven = yearly_need / (sold_kwh * p.collection_rate) if sold_kwh else 0.0
    yearly_need_nogrant = staff + om + loan_payment(capex, p.loan_rate, p.loan_years) * p.loan_years / p.years \
        + repl_total / p.years
    breakeven_nogrant = yearly_need_nogrant / (sold_kwh * p.collection_rate) if sold_kwh else 0.0

    low = min(rows, key=lambda r: r["cash_in_hand_usd"])
    bills = []
    for ctype, count in customers.items():
        if count <= 0:
            continue
        kwh_day = sum(r["energy_Wh_day"] for r in res.load_table if r["customer_type"] == ctype) / 1000 / count
        bills.append({"customer_type": ctype, "customers": count, "kWh_per_month": round(kwh_day * 30, 1),
                      "bill_usd_per_month": round(kwh_day * 30 * p.tariff_usd_kwh, 2)})
    return {
        "safe_tariff": safe_tariff(inp, res, p, customers) if _search else None,
        "capex": capex, "grant": round(grant), "financed": round(financed), "loan_payment": round(pay),
        "sold_kwh": round(sold_kwh), "revenue": round(revenue), "staff": round(staff), "om": round(om),
        "connection_fees": round(fees), "rows": rows, "breakeven_tariff": round(breakeven, 3),
        "breakeven_tariff_no_grant": round(breakeven_nogrant, 3), "lowest_cash": low["cash_in_hand_usd"],
        "lowest_cash_year": low["year"], "cash_end": rows[-1]["cash_in_hand_usd"], "bills": bills,
        "ok": low["cash_in_hand_usd"] >= 0,
    }


MAINTENANCE = [
    ("Every day", "Operator", "Read the battery charge and the inverter screen; write energy sold in the logbook."),
    ("Every week", "Operator", "Clean the panels with clean water and a soft brush, early morning; remove grass and shade."),
    ("Every week", "Operator", "Check meters and tokens; follow up unpaid bills."),
    ("Every month", "Operator", "Check cables, fuses, earthing and the fence; check the battery room is cool and dry."),
    ("Every month", "Manager", "Count money collected against energy sold; pay staff; put money aside for replacements."),
    ("Every 6 months", "Technician", "Tighten connections, test breakers and earth, check the inverter and battery logs."),
    ("Every year", "Technician", "Full inspection; insulation test; update the customer list and the plan."),
    ("About year 10", "Owner", "Replace the battery and the inverter from the replacement savings."),
]

ROLES = [
    ("Owner / cooperative board", "Owns the system, sets the price with customers, keeps the replacement savings."),
    ("Manager (can be part-time)", "Bills, collects money, keeps accounts, reports every month."),
    ("Local operator", "Daily checks, panel cleaning, connections, first repairs."),
    ("Technician (contract)", "Visits every 6 months and for faults, under a service contract."),
]

RISKS = [
    ("Customers do not pay", "Prepaid meters or mobile money; agree the price before building."),
    ("Demand is lower than planned", "Connect farm businesses (cold rooms, mills, pumps) that use power in the day."),
    ("Battery wears out early", "Keep it cool, do not discharge below the set limit, train the operator."),
    ("Theft or damage", "Fence, lights, community guard, insurance."),
    ("No money for replacements", "Put the replacement share in a separate bank account every month."),
    ("The national grid arrives", "Design to grid standards so the mini-grid can connect and sell power."),
]
