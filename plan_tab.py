"""Page "Profit or loss?": a farmer writes what they plan, sees at once if it brings income or loss, and learns why."""
from __future__ import annotations

import io
import json

import pandas as pd
import streamlit as st

import crop_inputs as ci
import downloads
import i18n
import places
import plan_calc as pc

DEFAULTS = {"bp_months": 6, "bp_equipment": 0.0, "bp_years": 5, "bp_days": 0.0, "bp_wage": 0.0, "bp_cash": 0.0, "bp_loan": 0.0, "bp_rate": 18.0,
            "bp_name": "", "bp_crop": "Irish potatoes", "bp_area": 1000.0}
SALES = {"what": "What you sell", "qty": "Quantity", "unit": "Unit", "price": "Price for one", "lost": "Lost or eaten at home (%)", "month": "Month of sale"}
COSTS = {"what": "What you pay for", "amount": "Amount", "month": "Month"}
NUMBERS = {"bp_months": "months", "bp_equipment": "equipment", "bp_years": "equipment_years", "bp_days": "own_days", "bp_wage": "day_wage",
           "bp_cash": "cash", "bp_loan": "loan", "bp_rate": "loan_rate"}
EMPTY = {"sales": [{"what": "", "qty": None, "unit": "", "price": None, "lost": 0.0, "month": 1}], "costs": [{"what": "", "amount": None, "month": 1}]}


def _load(sales: list, costs: list) -> None:
    """New tables: a new version number, so that the old typing is forgotten."""
    s = st.session_state
    s.bp_ver = s.get("bp_ver", 0) + 1
    s.bp_sales, s.bp_costs = sales, costs


def _table(name: str, cols: dict, config: dict) -> list[dict]:
    s = st.session_state
    key, base = f"bp_ed_{name}_{s.bp_ver}", f"bp_base_{name}"
    if key not in s or base not in s:                        # first time, or back from another page: start from the last result
        s[base] = pd.DataFrame(s[f"bp_{name}"] or EMPTY[name], columns=list(cols)).rename(columns=cols)
    out = st.data_editor(s[base], key=key, num_rows="dynamic", hide_index=True, use_container_width=True, column_config=config)
    back = {v: k for k, v in cols.items()}
    rows = [{k: None if pd.isna(v) else v for k, v in r.items()} for r in out.rename(columns=back).to_dict("records")]
    s[f"bp_{name}"] = [{**r, "what": r["what"] or "", **({"unit": r["unit"] or ""} if "unit" in r else {})}
                       for r in rows if r["what"] or pc.num(r.get("qty") or r.get("amount"))]
    return s[f"bp_{name}"]


def render(country: str) -> None:
    s = st.session_state
    cur, fx = places.MONEY[country]
    st.title("💼 Profit or loss?")
    st.caption("Write what you plan to grow, raise or sell. The app shows if it brings income or loss, what happens in a bad season, "
               "and when your money runs out. Short lessons explain each number.")
    if s.get("bp_cur") != cur:                               # first visit or another country: typical prices in its money
        s.bp_cur = cur
        got = pc.from_crop(s.bp_crop, s.bp_area, fx)
        _load(got["sales"], got["costs"])
        s.bp_months = got["months"]
    steps = st.tabs(["✍️ My plan", "🌧️ Bad season", "📅 Cash each month", "🎓 Learn", "⬇️ Save"])
    answer = steps[0].container()
    with steps[0]:
        _start(cur, fx)
        p = _write(cur)
    with answer:
        _answer(p, cur)
        if pc.verdict(p) != "empty":
            downloads.buttons("plan_top", "business_plan", _excel(p, cur))
    with steps[1]:
        _what_if(p, cur)
    with steps[2]:
        _cash(p, cur)
    with steps[3]:
        _learn(p, cur)
    with steps[4]:
        _save(p, cur)
    st.caption("A planning help, not a promise and not advice to take a loan. Prices and harvests change: use your own numbers and ask buyers, "
               "neighbours and the local agronomist.")


def facts() -> str:
    """The plan in one paragraph for the AI, or nothing when there is no plan."""
    s = st.session_state
    if not s.get("bp_sales") and not s.get("bp_costs"):
        return ""
    p = {"sales": s.get("bp_sales") or [], "costs": s.get("bp_costs") or [], **{v: s.get(k, DEFAULTS[k]) for k, v in NUMBERS.items()}}
    r = pc.result(p)
    return (f"BUSINESS PLAN ({s.get('bp_cur')}, {p['months']} months). Sells: "
            + "; ".join(f"{x['what']} {pc.num(x['qty']):g} {x['unit']} at {pc.num(x['price']):g}" for x in p["sales"][:8])
            + ". Costs: " + "; ".join(f"{x['what']} {pc.num(x['amount']):.0f}" for x in p["costs"][:12])
            + f". Income {r['income']:.0f}, money out {r['spent']:.0f}, profit {r['profit']:.0f}, in a bad season {pc.result(p, **pc.BAD)['profit']:.0f}.")


# ---------------- the plan ----------------
def _start(cur: str, fx: float) -> None:
    s = st.session_state

    def crop() -> None:
        got = pc.from_crop(s.bp_crop, s.bp_area, fx)
        _load(got["sales"], got["costs"])
        s.bp_months = got["months"]
    with st.expander("🔄 Start from a crop, or from an empty plan"):
        a, b = st.columns(2)
        a.selectbox("Crop", list(ci.BOOK), key="bp_crop")
        b.number_input("Field size (m²)", key="bp_area", min_value=10.0, step=100.0)
        a, b = st.columns(2)
        a.button("🌱 Fill with typical numbers for this crop", on_click=crop, use_container_width=True, type="primary")
        b.button("📄 Empty plan (chickens, milk, shop, anything)", on_click=_load, args=([], []), use_container_width=True)
        st.caption("This replaces the numbers below.")


def _write(cur: str) -> dict:
    s = st.session_state
    num = st.column_config.NumberColumn
    st.subheader(f"💰 What you will sell ({cur})")
    sales = _table("sales", SALES, {SALES["qty"]: num(min_value=0.0), SALES["price"]: num(min_value=0.0),
                                    SALES["lost"]: num(min_value=0.0, max_value=100.0), SALES["month"]: num(min_value=1, max_value=pc.MAX_MONTHS, step=1)})
    st.subheader(f"🧾 What you will pay ({cur})")
    costs = _table("costs", COSTS, {COSTS["amount"]: num(min_value=0.0), COSTS["month"]: num(min_value=1, max_value=pc.MAX_MONTHS, step=1)})
    st.caption("The first numbers are typical values for the chosen crop, not your farm: change them. Add a line for transport, bags, land rent and market fees. "
               "Month 1 is the first month of your plan.")
    with st.expander("⚙️ Equipment, your own work, savings and loan"):
        a, b, c = st.columns(3)
        a.number_input("Length of the plan (months)", key="bp_months", min_value=1, max_value=pc.MAX_MONTHS)
        a.number_input(f"Tools and equipment to buy ({cur})", key="bp_equipment", min_value=0.0, step=1000.0)
        a.number_input("How many years will they last?", key="bp_years", min_value=1, max_value=30)
        b.number_input("Days you and your family will work", key="bp_days", min_value=0.0, step=5.0, help="Only the days you do not pay for.")
        b.number_input(f"Pay for one day of work here ({cur})", key="bp_wage", min_value=0.0, step=100.0)
        b.number_input(f"Money you have now ({cur})", key="bp_cash", min_value=0.0, step=1000.0)
        c.number_input(f"Loan ({cur})", key="bp_loan", min_value=0.0, step=1000.0)
        c.number_input("Loan interest a year (%)", key="bp_rate", min_value=0.0, max_value=200.0, step=1.0, help="Ask the bank, SACCO or group for the real rate.")
    return {"sales": sales, "costs": costs, **{v: s[k] for k, v in NUMBERS.items()}}


def _m(x: float, cur: str) -> str:
    return f"{cur} {x:,.0f}"


def _answer(p: dict, cur: str) -> None:
    v, r = pc.verdict(p), pc.result(p)
    if v == "empty":
        st.info("Write what you will sell and what you will pay. The answer shows here.")
        return
    if v == "loss":
        st.error(f"### 🔴 Loss: {_m(-r['profit'], cur)}\nYou would pay more than you earn. Change the plan before you spend money: a better price, lower costs or another crop.")
    elif v == "risky":
        st.warning(f"### 🟠 Income, but risky: {_m(r['profit'], cur)}\nA normal season brings profit, but a bad season turns it into a loss. Look at 🌧️ Bad season.")
    else:
        st.success(f"### 🟢 Income: {_m(r['profit'], cur)}\nThe plan makes a profit, also in a bad season (price and harvest 20 % lower, costs 10 % higher).")
    k = st.columns(4)
    k[0].metric("Money in", _m(r["income"], cur))
    k[1].metric("Money out", _m(r["spent"], cur), help="Costs, a share of the equipment and the loan interest.")
    k[2].metric("Profit" if r["profit"] >= 0 else "Loss", _m(r["profit"], cur))
    k[3].metric("For each 100 spent you get back", f"{100 * r['income'] / r['spent']:,.0f}" if r["spent"] else "–")
    if r["own"]:
        (st.info if r["after_own"] >= 0 else st.warning)(f"If you also paid yourself for your own work ({_m(r['own'], cur)}), the result would be **{_m(r['after_own'], cur)}**.")
    gap = pc.short_of(p)
    if gap:
        st.warning(f"💸 Your money is not enough: about **{_m(gap[0], cur)}** is missing in month {gap[1]}. Look at 📅 Cash each month.")


# ---------------- what if ----------------
def _what_if(p: dict, cur: str) -> None:
    st.subheader("What if the season is bad?")
    if pc.verdict(p) == "empty":
        st.info("First write your plan in the first tab.")
        return
    cases = {"Normal season": {}, "Price 20 % lower": {"price": .8}, "Harvest 20 % lower": {"qty": .8}, "Costs 10 % higher": {"cost": 1.1}, "All three together": pc.BAD}
    st.dataframe(pd.DataFrame([{"Season": n, "Money in": _m(x["income"], cur), "Money out": _m(x["spent"], cur), "Profit or loss": _m(x["profit"], cur),
                                "Answer": "🟢 Income" if x["profit"] > 0 else "🔴 Loss"} for n, x in ((n, pc.result(p, **c)) for n, c in cases.items())]),
                 hide_index=True, use_container_width=True)
    b = pc.break_even(p)
    if b["share"] is not None:
        if b["share"] > 0:
            st.success(f"Your income can fall by **{100 * b['share']:.0f} %** before you lose money.")
        else:
            st.error(f"Your income must grow by **{-100 * b['share']:.0f} %** only to pay the costs.")
        st.markdown("**The lowest price that still pays all costs**")
        st.dataframe(pd.DataFrame([{"What you sell": x["what"], "Unit": x["unit"], "Your price": round(x["price"], 2), "Lowest price": round(x["min_price"], 2),
                                    "Or lowest quantity at your price": round(x["min_qty"])} for x in b["rows"]]), hide_index=True, use_container_width=True)
    with st.expander("See every price and harvest together"):
        t = lambda x: "=" if x == 1 else f"{round(100 * (x - 1)):+d} %"                            # noqa: E731
        df = pd.DataFrame(pc.grid(p), columns=[f"{i18n.tr('Price')} {t(x)}" for x in pc.STEPS], index=[f"{i18n.tr('Harvest')} {t(x)}" for x in pc.STEPS])
        st.dataframe(df.style.format("{:,.0f}").map(lambda x: "background-color:#c0392b55" if x <= 0 else "background-color:#2e7d3255"), use_container_width=True)
        st.caption(f"Profit in {cur}. Green is income, red is loss.")


def _cash(p: dict, cur: str) -> None:
    st.subheader("Is there enough money each month?")
    if pc.verdict(p) == "empty":
        st.info("First write your plan in the first tab.")
        return
    rows, gap = pc.cash(p), pc.short_of(p)
    if gap:
        st.error(f"About **{_m(gap[0], cur)}** is missing in month {gap[1]}. Start smaller, pay some costs later, sell something earlier, or find the money before you begin.")
    else:
        st.success("Your money is enough in every month.")
    df = pd.DataFrame(rows)
    st.bar_chart(pd.DataFrame({"Money in hand": df["hand"].values}, index=df["month"].values), x_label="Month", y_label=cur, color="#2a6f97", height=280)
    st.dataframe(pd.DataFrame({"Month": df["month"], "Money in": df["in"].round(), "Money out": df["out"].round(), "Money in hand": df["hand"].round()}),
                 hide_index=True, use_container_width=True)
    st.caption("It starts with the money you have now and the loan. Costs are paid before the sales of the same month. The loan and its interest are paid back in the last month.")


# ---------------- lessons ----------------
QUIZ = [("You sell potatoes for 300,000 and your costs were 260,000. What is your profit?", ["300,000", "40,000", "260,000"], 1,
         "Profit is what stays after all costs: 300,000 − 260,000 = 40,000."),
        ("A pump costs 500,000 and works for 5 years. How much of it belongs to one year?", ["500,000", "0", "100,000"], 2,
         "500,000 ÷ 5 years = 100,000 for each year."),
        ("Your costs are 200,000 and you harvest 1,000 kg. Which price only pays the costs?", ["200", "100", "300"], 0,
         "200,000 ÷ 1,000 kg = 200 for each kg. Below this price you lose money."),
        ("Your plan makes a profit at harvest, but in month 2 you cannot buy fertiliser. What was missing?", ["A better crop", "A cash plan", "A higher price"], 1,
         "Profit comes at the end. A cash plan shows if you can pay every month until then."),
        ("When is it safer to take a loan?", ["When the best season can pay it back", "When a neighbour took one", "When a bad season can also pay it back"], 2,
         "Prices and rain can be bad. Borrow only what a bad season can still pay back.")]


def _learn(p: dict, cur: str) -> None:
    st.subheader("Learn to plan like a business")
    r, ok = pc.result(p), pc.verdict(p) != "empty"
    bad, b, gap = pc.result(p, **pc.BAD), pc.break_even(p), pc.short_of(p)
    lessons = [
        ("1. Income is not profit", "Income is all the money you receive. Profit is what stays after you pay **every** cost. A big harvest can still be a loss.",
         f"Your plan: {_m(r['income'], cur)} in − {_m(r['spent'], cur)} out = **{_m(r['profit'], cur)}**"),
        ("2. Count every cost", "Many plans forget transport, bags, land rent, market fees, phone calls and your own work. Seed you saved also has a value: you could have sold it. "
         "A tool that lasts 5 years costs one fifth each year.",
         f"Your plan has {len(p['costs'])} cost lines. Own work counted: {_m(r['own'], cur)}."),
        ("3. Know your lowest price", "Divide all costs by the quantity you will sell. Below this price you lose money. Keep this number in your head when a buyer makes an offer.",
         f"Your lowest price for {b['rows'][0]['what']}: **{b['rows'][0]['min_price']:,.2f}** {cur}. Your planned price: {b['rows'][0]['price']:,.2f} {cur}." if b["rows"] else ""),
        ("4. Find the buyer before you plant", "Ask at least three buyers what they buy, when, and at what price. At harvest time everybody sells and the price is low. "
         "Selling together, storing well or planting at another time can give a better price.", ""),
        ("5. Cash is not the same as profit", "You pay seed and fertiliser first and get money only after the harvest. Write what goes in and out each month. "
         "If one month is below zero, start smaller or find the money before you begin.",
         f"Your plan: about {_m(gap[0], cur)} is missing in month {gap[1]}." if gap else "Your plan: the money is enough in every month."),
        ("6. Plan for a bad season", "Rain, disease and prices change. Test the plan with a lower price and a smaller harvest. Do not put all your land and money in one crop.",
         f"Your plan in a bad season: **{_m(bad['profit'], cur)}**"),
        ("7. A loan has a price", "Interest is a cost. Ask for the interest of the whole period, the fees and the day you must pay back. Borrow for things that earn money, not for daily life.",
         f"Your loan costs {_m(r['interest'], cur)} of interest in this plan." if r["interest"] else ""),
        ("8. Write what really happens", "After the season compare the real numbers with the plan. This is how you make a better plan next time. "
         "You can do it in 🧑‍🌾 Farm management → Finance.", "")]
    for name, text, mine in lessons:
        with st.expander(name):
            st.write(text)
            if ok and mine:
                st.info(mine)
    st.markdown("**📝 Test yourself**")
    right = 0
    for i, (q, options, good, why) in enumerate(QUIZ):
        got = st.radio(q, options, index=None, key=f"bp_q{i}")
        if got is not None:
            right += got == options[good]
            (st.success if got == options[good] else st.error)(f"{i18n.tr('✅ Right.' if got == options[good] else '❌ Not yet.')} {i18n.tr(why)}")
    if all(st.session_state.get(f"bp_q{i}") is not None for i in range(len(QUIZ))):
        st.metric("Your score", f"{right} / {len(QUIZ)}")


# ---------------- keep it ----------------
def read_file(data: bytes) -> dict:
    """A plan file made by this page. ValueError when it is something else."""
    try:
        d = json.loads(data.decode("utf-8"))
        if d["kind"] != "farm_plan":
            raise ValueError
        out = {"currency": str(d["currency"])[:6], "name": str(d.get("name", ""))[:60]}
        for name, cols in (("sales", SALES), ("costs", COSTS)):
            out[name] = [{c: str(r.get(c) or "")[:80] if c in ("what", "unit") else pc.num(r.get(c)) for c in cols} for r in d[name][:100]]
        for k, v in NUMBERS.items():
            out[k] = type(DEFAULTS[k])(max(pc.num(d["numbers"][v]), 0))
        out["bp_months"], out["bp_years"], out["bp_rate"] = (min(max(out["bp_months"], 1), pc.MAX_MONTHS), min(max(out["bp_years"], 1), 30), min(out["bp_rate"], 200.0))
        return out
    except (KeyError, TypeError, AttributeError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError("not a plan") from e


def _open_file() -> None:
    s = st.session_state
    up, s.bp_file_bad = s.get("bp_file"), None
    if up is None:
        return
    try:
        d = read_file(up.getvalue())
    except ValueError:
        s.bp_file_bad = "This is not a plan file from this page."
        return
    if d["currency"] != s.bp_cur:
        s.bp_file_bad = f"This plan is in {d['currency']}. Choose its country first, then open it again."
        return
    _load(d["sales"], d["costs"])
    s.update({k: d[k] for k in NUMBERS}, bp_name=d["name"])


def _excel(p: dict, cur: str) -> bytes:
    r = pc.result(p)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        pd.DataFrame([("Money in", r["income"]), ("Costs", r["costs"]), ("Share of equipment", r["wear"]), ("Loan interest", r["interest"]), ("Profit or loss", r["profit"]),
                      ("Own work, not paid", r["own"]), ("Profit or loss in a bad season", pc.result(p, **pc.BAD)["profit"])],
                     columns=["Item", f"Amount ({cur})"]).round(0).to_excel(xw, sheet_name="Result", index=False)
        pd.DataFrame(p["sales"], columns=list(SALES)).rename(columns=SALES).to_excel(xw, sheet_name="Sales", index=False)
        pd.DataFrame(p["costs"], columns=list(COSTS)).rename(columns=COSTS).to_excel(xw, sheet_name="Costs", index=False)
        pd.DataFrame(pc.cash(p)).drop(columns="low").rename(columns={"month": "Month", "in": "Money in", "out": "Money out", "hand": "Money in hand"}).round(0).to_excel(
            xw, sheet_name="Cash each month", index=False)
        downloads.polish(xw)
    return buf.getvalue()


def _save(p: dict, cur: str) -> None:
    s = st.session_state
    st.text_input("Name of the plan", key="bp_name", max_chars=60, placeholder="e.g. Potatoes, season A")
    a, b = st.columns(2)
    downloads.buttons("plan", "business_plan", _excel(p, cur), columns=(a, b))
    b.download_button("💾 Save the plan to open it later", json.dumps({"kind": "farm_plan", "name": s.bp_name, "currency": cur, "sales": p["sales"], "costs": p["costs"],
                                                                     "numbers": {v: s[k] for k, v in NUMBERS.items()}}, ensure_ascii=False, default=float),
                      "business_plan.json", "application/json", use_container_width=True)
    st.file_uploader("Open a saved plan (.json)", type=["json"], key="bp_file", on_change=_open_file)
    if s.get("bp_file_bad"):
        st.error(s.bp_file_bad)
    st.caption("To keep the plan with your other work, save it in 📁 My projects. The file here is an extra copy.")
