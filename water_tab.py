"""Screen 🧮 Water calculator: problems in words, all formulas, average rainfall of several gauges."""
from __future__ import annotations

import pandas as pd
import streamlit as st

import downloads
import farm_ai
import hydro

EXAMPLES = {
    "Canal": "An irrigation canal has a cross-sectional area of 4 m² and an average water velocity of 2.5 m/s. It runs for 12 hours "
             "and irrigates 5000 ha. Calculate the discharge, the total volume of water supplied and the duty of water.",
    "Storm and runoff": "Rainfall of 90 mm fell during 3 hours over a catchment area of 2 km² with a runoff coefficient of 0.4. "
                        "Calculate the average rainfall intensity, the runoff depth, the runoff volume and the peak runoff discharge.",
    "When to irrigate": "Field capacity is 28% and wilting point is 14%, root depth 0.6 m, depletion 50% and crop evapotranspiration "
                        "6 mm/day. Find the irrigation interval.",
    "Groundwater": "An aquifer has a hydraulic conductivity of 10 m/day, a hydraulic gradient of 0.005 and a cross-sectional area of "
                   "2000 m². Calculate the groundwater flow.",
}


def render() -> None:
    st.title("🧮 Water calculator")
    st.caption(f"Type a problem in your own words, or choose one of {len(hydro.RULES)} formulas: canals, irrigation, rain, runoff, floods, "
               "evaporation, infiltration, percolation, groundwater and watersheds. Every step is shown.")
    steps = st.tabs(["📝 Your problem", "🧮 All formulas", "🌧️ Average rainfall"])
    for step, part in zip(steps, (_words, _formulas, _gauges)):
        with step:
            part()
    st.caption("For learning and first estimates. A dam, bridge, canal or borehole needs field measurements and a qualified engineer.")


# ---------------- 1. in words ----------------
def _words() -> None:
    st.header("1. Type your problem")

    def put(text: str) -> None:
        st.session_state.wt_text = text

    for c, (name, text) in zip(st.columns(len(EXAMPLES)), EXAMPLES.items()):
        c.button(name, on_click=put, args=(text,), use_container_width=True, key=f"wt_ex_{name}")
    text = st.text_area("Your problem, with numbers and units", key="wt_text", max_chars=1500, height=120,
                        placeholder="Example: A river has a cross-sectional area of 15 m² and an average velocity of 2 m/s. "
                                    "Calculate the discharge.").strip()
    cfg, use_ai = farm_ai.config(), False
    if cfg:
        use_ai = st.checkbox("Let the AI read my problem. I am 18 or older and I am not in the EU, EEA, UK or Switzerland.", key="fm_ai_ok")
        st.caption("The AI (Google Gemini) only finds the numbers; the app does the calculation. Your text goes to Google and people "
                   "there may read it, so write no names or private things.")
    st.button("Solve", type="primary", key="wt_go")          # leaving the box also solves it
    if not text:
        return
    p = hydro.read_text(text)
    a = hydro.answer(p)
    note, ai_down = "", False
    complete = a["found"] and not a["missing"] and not p.unread or a["mean"] is not None and not a["missing"]
    if use_ai and not complete:                 # the free helper is tried first; the AI is used for the harder texts
        q = _ai("read", text, lambda: farm_ai.read_problem(text, cfg))
        ai_down = q is None
        if q:
            b = hydro.answer(q)
            if len(b["found"]) >= len(a["found"]) and b["found"]:
                p, a, note = q, b, "Read by the AI, calculated by the app."
    if p.known:
        st.write("**I read these values. Check them:**")
        st.dataframe(pd.DataFrame([{"Quantity": hydro.VARS[k].name, "Value": hydro.num(v), "Unit": u}
                                   for k, (v, u) in p.known.items()]), hide_index=True, use_container_width=True)
    if p.unread:
        st.warning("I could not place: " + ", ".join(p.unread) + ". Say what each number is, for example *velocity of 2 m/s*.")
    if a["mean"] is not None:
        st.metric("Average rainfall", f"{a['mean']:.4g} mm")
        st.caption(f"({' + '.join(f'{x:g}' for x in p.stations)}) ÷ {len(p.stations)} stations")
    if a["found"]:
        for i in range(0, len(a["found"]), 3):
            for c, (k, steps) in zip(st.columns(3), a["found"][i:i + 3]):
                c.metric(hydro.VARS[k].name, hydro.shown(k, steps[-1].value))
        st.write("**How it was calculated**")
        n, notes = 0, []
        units = {k: u for k, (_, u) in p.known.items()}
        for k, steps in a["found"]:
            for s in steps:
                n += 1
                head, given, res = s.lines(units).split("\n")
                st.markdown(f"{n}. {head}  \n   {given}  \n   **{res}**")
                if s.rule.note and s.rule.note not in notes:
                    notes.append(s.rule.note)
        if any(s.rule.id == "rational" and s.used.get("Aw", 0) > 2e6 for _, steps in a["found"] for s in steps):
            st.warning("The catchment is larger than 2 km², so the simple rational method usually gives a peak that is too high. "
                       "It is fine for an exercise; for a real project use the SCS method in All formulas (it needs the time to peak).")
        for x in notes:
            st.caption("ℹ️ " + x)
        if note:
            st.caption(note)
        c = st.columns(2)
        given = pd.DataFrame([{"Quantity": hydro.VARS[k].name, "Value": float(v), "Unit": u} for k, (v, u) in p.known.items()])
        done = pd.DataFrame([dict(zip(("Formula", "Numbers", "Answer"), s.lines(units).split("\n"))) for _, steps in a["found"] for s in steps])
        downloads.buttons("water", "water_problem", downloads.excel({"Solution": done, "Given": given, "Problem": pd.DataFrame({"Problem": [text]})}), columns=c)
        c[1].download_button("⬇️ Download the solution", _text(text, p, a, units), file_name="water_problem_solution.txt", mime="text/plain", use_container_width=True)
    for e in dict.fromkeys(a["errors"]):
        st.error(e)
    for k, need in a["missing"]:
        names = ", ".join(hydro.VARS[x].name.lower() for x in need)
        st.info(f"To find **{hydro.VARS[k].name.lower()}** I still need: **{names}**." if names else
                f"I cannot find **{hydro.VARS[k].name.lower()}** from these numbers.")
    if not a["found"] and a["mean"] is None:
        if use_ai and not ai_down:
            out = _ai("explain", text, lambda: farm_ai.explain(text, cfg))
            if out:
                st.markdown(out)
                st.caption("Solved by the AI (Google Gemini), not by the app's formulas. It can be wrong: check the numbers.")
        elif not a["missing"] and not use_ai:
            st.info("I did not understand this one. Write each number with its name and unit and say what to calculate, "
                    "or open All formulas.")


def _ai(kind: str, text: str, call):
    """One AI call per text, remembered for this visit."""
    log = st.session_state.setdefault("wt_ai_log", {})
    if (kind, text) not in log:
        try:
            with st.spinner("Reading your problem..." if kind == "read" else "Thinking..."):
                log[(kind, text)] = call()
        except RuntimeError as e:
            st.info(str(e))
            return None
    return log[(kind, text)]


def _text(text: str, p: hydro.Problem, a: dict, units: dict) -> str:
    out = ["PROBLEM", text, "", "GIVEN"] + [f"- {hydro.VARS[k].name}: {hydro.num(v)} {u}" for k, (v, u) in p.known.items()] + ["", "SOLUTION"]
    n = 0
    for _, steps in a["found"]:
        for s in steps:
            n += 1
            out += [f"{n}. " + s.lines(units).replace("\n", "\n   ")]
    return "\ufeff" + "\r\n".join("\r\n".join(out).splitlines()) + ("\r\n\r\nMade with the Solar & Farm Planner by Emery ADUHIRE. "
                                                                    "For learning and first estimates.\r\n")


# ---------------- 2. all formulas ----------------
def _formulas() -> None:
    st.header("2. Choose a formula")
    groups = list(dict.fromkeys(r.group for r in hydro.RULES))
    c1, c2 = st.columns(2)
    g = c1.selectbox("Subject", groups, key="wt_group")
    rules = {r.title: r for r in hydro.RULES if r.group == g}
    r = rules[c2.selectbox("Formula", list(rules), key=f"wt_rule_{groups.index(g)}")]
    opts = [r.out] + [k for k in r.ins if hydro.VARS[k].kind != "temp"]
    want = st.selectbox("What do you want to find?", opts, format_func=lambda k: hydro.VARS[k].name, key=f"wt_want_{r.id}")
    ex = {k: hydro.si(k, v, hydro.VARS[k].unit) for k, v in r.example.items()}
    ex[r.out] = hydro.solve_rule(r, ex, r.out)
    known, cols = {}, st.columns(2)
    for i, k in enumerate(x for x in [*r.ins, r.out] if x != want):
        v = hydro.VARS[k]
        a, b = cols[i % 2].columns([2, 1])
        units = list(hydro.UNITS[v.kind])
        unit = b.selectbox("Unit", units, index=units.index(v.unit), key=f"wt_u_{r.id}_{k}", format_func=lambda u: u or "–")
        val = a.number_input(f"{v.name} ({v.sym.replace('_', '')})", value=float(f"{ex[k] / hydro.UNITS[v.kind][v.unit]:.4g}"), format="%g",
                             min_value=None if v.kind == "temp" or k == "dS" else 0.0, key=f"wt_v_{r.id}_{k}")
        known[k] = hydro.si(k, val, unit)
    st.markdown(f"**Formula:** {r.formula.replace('_', '')}")
    v = hydro.VARS[want]
    try:
        x = hydro.solve_rule(r, known, want)
    except hydro.NoAnswer as e:
        st.error(str(e))
        return
    st.metric(v.name, hydro.shown(want, x))
    other = [hydro.shown(want, x, u) for u in hydro.UNITS[v.kind] if u and hydro.shown(want, x, u) != hydro.shown(want, x)]
    if other:
        st.caption("Same value: " + " = ".join(o.replace(" (0 to 1)", "") for o in other[:6]))
    if r.note:
        st.caption("ℹ️ " + r.note)
    table = {**{hydro.VARS[k].name: hydro.shown(k, z) for k, z in known.items()}, "Formula": r.formula.replace("_", ""), v.name: hydro.shown(want, x)}
    downloads.buttons("formula", "water_formula", downloads.excel({"Solution": downloads.pairs(table)}))
    _curve(r, known, want)


def _curve(r: hydro.Rule, known: dict, want: str) -> None:
    ins = [k for k in known if known[k] > 0 and hydro.VARS[k].kind != "temp"]
    if not ins:
        return
    with st.expander("📈 See how the answer changes"):
        k = st.selectbox("Change this value", ins, format_func=lambda q: hydro.VARS[q].name, key=f"wt_c_{r.id}_{want}")
        vk, vw, rows = hydro.VARS[k], hydro.VARS[want], []
        for j in range(21):
            z = known[k] * (.5 + j * .05)
            try:
                y = hydro.solve_rule(r, {**known, k: z}, want)
            except hydro.NoAnswer:
                continue
            rows.append((z / hydro.UNITS[vk.kind][vk.unit], y / hydro.UNITS[vw.kind][vw.unit]))
        if rows:
            st.line_chart(pd.DataFrame(rows, columns=["x", "y"]), x="x", y="y", height=260, color="#2a6f97",
                          x_label=f"{vk.name} {vk.unit}".strip(), y_label=f"{vw.name} {vw.unit}".strip())


# ---------------- 3. average rainfall ----------------
def _gauges() -> None:
    st.header("3. Average rainfall of several gauges")
    st.write("Write the rain at each gauge. If you also know the area each gauge covers, you get the Thiessen average.")
    start = pd.DataFrame({"Gauge": ["A", "B", "C"], "Rain (mm)": [20.0, 35.0, 50.0], "Area (km²)": [None, None, None]})
    df = st.data_editor(start, num_rows="dynamic", hide_index=True, use_container_width=True, key="wt_gauges", column_config={
        "Rain (mm)": st.column_config.NumberColumn(min_value=0.0), "Area (km²)": st.column_config.NumberColumn(min_value=0.0)})
    df = df[pd.to_numeric(df["Rain (mm)"], errors="coerce").notna()]
    if df.empty:
        return
    rain, area = [float(x) for x in df["Rain (mm)"]], pd.to_numeric(df["Area (km²)"], errors="coerce")
    c = st.columns(2)
    out = {"Simple average": hydro.mean_rain(rain)}
    c[0].metric("Simple average", f"{hydro.mean_rain(rain):.4g} mm")
    if area.notna().all() and area.sum() > 0:
        out["Thiessen average"] = hydro.mean_rain(rain, [float(x) for x in area])
        c[1].metric("Thiessen average", f"{out['Thiessen average']:.4g} mm")
    elif area.notna().any():
        c[1].info("Fill the area of every gauge to get the Thiessen average.")
    downloads.buttons("gauges", "average_rainfall", downloads.excel({
        "Average rainfall": pd.DataFrame([{"Item": k, "Average rainfall (mm)": round(x, 2)} for k, x in out.items()]), "Gauges": df}))
