"""PDF report (A4) for a solar mini-grid: design, money plan and management plan."""
import io
import re
import textwrap
import datetime as dt

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

import i18n
import management as mgmt

i18n.figures()

GREEN, BLUE, ORANGE, GREY = "#1d4d3a", "#2a6f97", "#d9822b", "#888888"
A4 = (8.27, 11.69)


def _clean(s) -> str:
    return re.sub("[\U0001F000-\U0001FAFF\uFE0F]+ ?", "", str(s).replace("$", ""))    # "$" switches matplotlib to formula mode; its font has no emoji


def _rows(fig, y, rows, step=.0255, size=10.2):
    for a, b in rows:
        y -= step
        fig.text(.08, y, _clean(a), fontsize=size)
        fig.text(.92, y, _clean(b), fontsize=size, ha="right", fontweight="bold")
        fig.add_artist(Line2D([.08, .92], [y - step * .32] * 2, color="#ccc", lw=.7))
    return y


def _table(fig, y, cols, rows, xs, step=.023, size=9.2):
    for (x, ha), c in zip(xs, cols):
        fig.text(x, y, i18n.title(c), fontsize=size - .4, fontweight="bold", ha=ha, color="#333", va="bottom")
    for r in rows:
        y -= step
        for (x, ha), v in zip(xs, r):
            fig.text(x, y, _clean(v), fontsize=size, ha=ha)
        fig.add_artist(Line2D([.08, .92], [y - step * .3] * 2, color="#ddd", lw=.6))
    return y


def _wrap(fig, x, y, text, width, size=9.2, color="#333", step=.0165):
    lines = textwrap.wrap(i18n.tr(_clean(text)), width) or [""]
    for ln in lines:
        fig.text(x, y, ln, fontsize=size, color=color)
        y -= step
    return y


def _head(fig, title, sub):
    fig.text(.08, .945, title, fontsize=20, fontweight="bold", color=GREEN)
    fig.text(.08, .922, _clean(sub), fontsize=10.5, color="#444")


def _foot(fig, page):
    fig.text(.08, .04, "Made with Solar Mini-Grid Sizer by Emery ADUHIRE, civil engineer · "
                       "aduhireemery@gmail.com", fontsize=8.6, color=GREEN)
    fig.text(.92, .04, f"Page {page}", fontsize=8.6, color=GREY, ha="right")


def build(site, lat, lon, owner, who, psh, inp, res, sim, monthly, dc, plan, plan_inp) -> bytes:
    pages = [_page_design(site, lat, lon, owner, who, psh, inp, res, sim, monthly, dc),
             *_page_money(site, res, plan, plan_inp),
             _page_management(site, owner, plan)]
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        for i, f in enumerate(pages, 1):
            _foot(f, i)
            pdf.savefig(f)
    return buf.getvalue()


def _page_design(site, lat, lon, owner, who, psh, inp, res, sim, monthly, dc):
    fig = Figure(figsize=A4)
    _head(fig, "Solar mini-grid plan", f"{site}  ·  {lat:.4f}, {lon:.4f}  ·  {dt.date.today():%d %b %Y}")
    y = .895
    if owner:
        fig.text(.08, y, _clean(f"Prepared for: {owner}"), fontsize=10.5)
        y -= .022
    who_txt = {"Both": "a village and its farm businesses"}.get(who, who.split(" ", 1)[-1])
    fig.text(.08, y, _clean(f"For: {who_txt}"), fontsize=10.5, color="#444")

    hours = sim["hours"]
    ax = fig.add_axes([.11, .64, .81, .2])
    x = [h["hour"] for h in hours]
    ax.fill_between(x, [h["pv_kWh"] for h in hours], color=ORANGE, alpha=.35, label="Solar production")
    ax.plot(x, [h["load_kWh"] for h in hours], color=BLUE, lw=2, label="Demand")
    ax2 = ax.twinx()
    ax2.plot(x, [h["battery_soc_pct"] for h in hours], color=GREEN, lw=1.4, ls="--", label="Battery charge")
    ax2.set_ylim(0, 105)
    ax2.set_ylabel("Battery %", fontsize=9)
    ax.set_xlabel("Hour of the day", fontsize=9)
    ax.set_ylabel("kWh per hour", fontsize=9)
    ax.set_title("A normal day in the worst month", fontsize=10, loc="left")
    for s in ("top",):
        ax.spines[s].set_visible(False)
        ax2.spines[s].set_visible(False)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, frameon=False, fontsize=8, ncols=3, loc="lower left", bbox_to_anchor=(0, -.42))

    n_cust = sum(r for r in inp.customers.values())
    rows = [("Customers connected", f"{n_cust}"),
            ("Energy used per day", f"{res.daily_energy_kwh} kWh"),
            ("Designed for (with growth)", f"{res.design_energy_kwh} kWh/day"),
            ("Sun in the worst month", f"{psh:.2f} h/day"),
            ("Solar panels", f"{res.pv_kwp} kWp ({res.n_panels} × {inp.panel_watt:g} W)"),
            ("Battery", f"{res.battery_kwh} kWh ({inp.autonomy_days:g} days without sun)"),
            ("Inverter", f"{res.inverter_kw} kW (peak load {res.peak_load_kw} kW)"),
            ("Total investment", f"USD {res.capex_usd['Total']:,}"),
            ("Cost of energy (LCOE)", f"USD {res.lcoe_usd_per_kwh}/kWh"),
            (f"Saving against diesel over {dc['years']} years", f"USD {dc['savings_usd']:,}"),
            (f"CO₂ avoided over {dc['years']} years", f"{dc['co2_avoided_tonnes']} t")]
    fig.text(.08, .53, "Recommended system", fontsize=13, fontweight="bold", color=GREEN)
    y = _rows(fig, .53, rows)

    if monthly:
        short = [m["month"] for m in monthly if m["surplus_kWh"] < 0]
        msg = ("Solar covers the demand in every month of the year." if not short
               else f"Months with a shortfall: {', '.join(short)}. Add panels or battery, or move loads.")
        y = _wrap(fig, .08, y - .03, msg, 100, size=9.6, color=GREEN if not short else ORANGE)
    _wrap(fig, .08, y - .02, "First estimate (pre-feasibility), not a final design. Sun data: NASA POWER. Prices are the "
          "values entered in the app, not supplier quotes. A detailed design needs measured loads, cable sizing, "
          "protection and earthing studies, and local permits.", 112, size=8.4, color="#555", step=.015)
    return fig


def _page_money(site, res, plan, p):
    fig = Figure(figsize=A4)
    _head(fig, "Money plan", f"{site}  ·  price USD {p.tariff_usd_kwh:g}/kWh  ·  {p.years} years")
    rows = plan["rows"]
    ax = fig.add_axes([.11, .655, .81, .21])
    yrs = [r["year"] for r in rows]
    ax.bar(yrs, [r["net_usd"] for r in rows], color=[GREEN if r["net_usd"] >= 0 else ORANGE for r in rows])
    ax.plot(yrs, [r["cash_in_hand_usd"] for r in rows], color=BLUE, lw=2, marker="o", ms=3)
    ax.axhline(0, color="#999", lw=.8)
    ax.set_xticks(yrs[::2] if len(yrs) > 12 else yrs)
    from matplotlib.patches import Patch
    ax.legend([Patch(color=GREEN), Patch(color=ORANGE), Line2D([], [], color=BLUE, lw=2)],
              ["Money left in the year", "Money missing in the year", "Cash in hand"],
              frameon=False, fontsize=8, ncols=3, loc="lower right", bbox_to_anchor=(1, 1))
    ax.set_xlabel("Year", fontsize=9)
    ax.set_ylabel("USD", fontsize=9)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)

    fig.text(.08, .59, "Who pays for the system", fontsize=12.5, fontweight="bold", color=GREEN)
    y = _rows(fig, .59, [
        ("Total investment", f"USD {plan['capex']:,}"),
        (f"Grant ({p.grant_share:.0%})", f"USD {plan['grant']:,}"),
        (f"Loan or owner money ({p.loan_rate:.0%} for {p.loan_years} years)", f"USD {plan['financed']:,}"),
        ("Loan payment per year", f"USD {plan['loan_payment']:,}"),
        ("Connection fees (once)", f"USD {plan['connection_fees']:,}")], step=.024)
    fig.text(.08, y - .04, "Every year", fontsize=12.5, fontweight="bold", color=GREEN)
    y = _rows(fig, y - .04, [
        ("Energy sold", f"{plan['sold_kwh']:,} kWh"),
        (f"Income ({p.collection_rate:.0%} of bills paid)", f"USD {plan['revenue']:,}"),
        (f"Staff ({p.n_staff} × USD {p.staff_month_usd:g}/month)", f"USD {plan['staff']:,}"),
        ("Spare parts and repairs", f"USD {plan['om']:,}"),
        ("Average price that pays all costs (with this grant)", f"USD {plan['breakeven_tariff']}/kWh"),
        ("Average price that pays all costs, no grant", f"USD {plan['breakeven_tariff_no_grant']}/kWh"),
        ("Price that keeps cash above zero every year", f"USD {plan['safe_tariff']}/kWh")], step=.024)
    verdict = (f"The plan works: cash never goes below zero; about USD {plan['cash_end']:,} is left after {p.years} years."
               if plan["ok"] else
               f"Warning: cash goes below zero (lowest USD {plan['lowest_cash']:,} in year {plan['lowest_cash_year']}). "
               f"To stay above zero every year: a price of about USD {plan['safe_tariff']}/kWh, a bigger grant, "
               f"a longer loan, or more day-time farm customers.")
    y = _wrap(fig, .08, y - .03, verdict, 98, size=10, color=GREEN if plan["ok"] else ORANGE)

    figs = [fig]
    bills = plan["bills"]
    if bills:
        if y - .075 - len(bills) * .023 < .08:      # not enough room: own page
            fig = Figure(figsize=A4)
            _head(fig, "Monthly bills", f"{site}  ·  price USD {p.tariff_usd_kwh:g}/kWh")
            figs.append(fig)
            y = .9
        fig.text(.08, y - .03, "Monthly bill per customer", fontsize=12.5, fontweight="bold", color=GREEN)
        xs = [(.08, "left"), (.55, "right"), (.73, "right"), (.92, "right")]
        _table(fig, y - .055, ["Customer", "Number", "kWh per month", "Bill per month"],
               [(b["customer_type"], b["customers"], b["kWh_per_month"], f"USD {b['bill_usd_per_month']:,.2f}")
                for b in bills], xs)
    return figs


def _page_management(site, owner, plan):
    fig = Figure(figsize=A4)
    _head(fig, "Management plan", f"{site}" + (f"  ·  {owner}" if owner else ""))
    fig.text(.08, .885, "Who does what", fontsize=12.5, fontweight="bold", color=GREEN)
    y = .875
    for role, task in mgmt.ROLES:
        y -= .022
        fig.text(.08, y, _clean(role), fontsize=9.4, fontweight="bold")
        y = _wrap(fig, .37, y, task, 72, size=9.2) + .0165
    y -= .03
    fig.text(.08, y, "Maintenance calendar", fontsize=12.5, fontweight="bold", color=GREEN)
    y -= .01
    for when, who, task in mgmt.MAINTENANCE:
        y -= .022
        fig.text(.08, y, when, fontsize=9.2, fontweight="bold")
        fig.text(.22, y, who, fontsize=9.2, color=BLUE)
        y = _wrap(fig, .37, y, task, 72, size=9.2) + .0165
    y -= .03
    fig.text(.08, y, "Risks and what to do", fontsize=12.5, fontweight="bold", color=GREEN)
    y -= .01
    for risk, action in mgmt.RISKS:
        y -= .022
        fig.text(.08, y, _clean(risk), fontsize=9.2, fontweight="bold")
        y = _wrap(fig, .37, y, action, 72, size=9.2) + .0165
    repl = sum(r["replacements_usd"] for r in plan["rows"])
    y -= .03
    _wrap(fig, .08, y, f"Replacement savings: put about USD {repl / max(len(plan['rows']) - 1, 1) / 12:,.0f} per month "
          f"in a separate account, so the battery and inverter (about USD {repl:,} in total) can be replaced "
          "without stopping the power.", 100, size=9.6, color=GREEN)
    return fig
