"""Farm management, group Nature: trees and soil records, carbon estimate, impact report (page, Excel, PDF)."""
from __future__ import annotations

import datetime as dt
import io

import pandas as pd
import streamlit as st
from matplotlib.backends.backend_pdf import PdfPages

import areas as rg
import downloads
import farm_mgmt as fm
import sustain as sn
from manage_pdf import _cut, _Doc
from minigrid_pdf import ORANGE, _foot, _rows


def _t(v: float) -> str:
    return f"{v + 0:,.2f}" if abs(v) < 10 else f"{v:,.0f}"


def _range(c: dict) -> str:
    return f"{_t(c['low'])} to {_t(c['high'])} t"


def render(book: dict, clim, today: dt.date, table) -> None:
    """table = the editable table of Farm management."""
    st.subheader("🌳 Trees")
    st.caption("Write each group of trees once. Count the living trees again every year and change the number.")
    num = lambda **k: st.column_config.NumberColumn(min_value=0, **k)                                                 # noqa: E731
    pick = lambda opts, **k: st.column_config.SelectboxColumn(options=list(opts), **k)                                 # noqa: E731
    table("trees", {"id": "id", "date": "Planted on", "species": "Kind of tree", "system": "How they stand", "planted": "Trees planted", "alive": "Alive now",
                    "area_m2": "Land with these trees (m²)", "note": "Note"}, dates=("date",),
          config={"planted": num(), "alive": num(help="Empty = not counted yet"), "area_m2": num(), "system": pick(sn.SYSTEMS, width="medium")})
    t = sn.trees(book)
    k = st.columns(3)
    k[0].metric("Trees planted", f"{t['planted']:,.0f}")
    k[1].metric("Alive at the last count", f"{t['alive']:,.0f}" if t["counted"] else "–")
    k[2].metric("Survival", f"{t['survival']:.0%}" if t["survival"] is not None else "–")
    if t["survival"] is not None and t["survival"] < .7:
        st.warning("Many trees died. Water them in the first dry season, keep animals away, weed around them and replace the dead ones at the start of the rain.")

    st.subheader("🌿 Soil and land protection")
    plots = [p["name"] for p in book["plots"] if p.get("name")]
    table("practices", {"id": "id", "date": "Date", "practice": "What was done", "plot": "Plot", "area_m2": "Land (m²)", "length_m": "Length (m)", "note": "Note"},
          dates=("date",), config={"practice": pick(sn.PRACTICES, width="medium"), "plot": pick(plots), "area_m2": num(), "length_m": num()})
    st.caption("Terraces, hedges and trenches: write the length. Mulch, compost and cover crops: write the land.")

    st.subheader("🌍 Change in how you treat the soil")
    f = book["farm"]
    rain = sum(clim["rain_mm"]) if clim else None
    high = [fm.num(p.get("elevation_m")) for p in book["plots"] if fm.num(p.get("elevation_m"))]
    hint = sn.zone_hint(rain, max(high) if high else None)
    a, b = st.columns(2)
    none = "Not chosen"
    zone = a.selectbox("Climate zone (IPCC)", [none, *sn.ZONES], index=1 + sn.ZONES.index(f["ipcc_zone"]) if f.get("ipcc_zone") in sn.ZONES else 0, key="mg_ipcc_zone")
    soil = b.selectbox("Main soil", [none, *sn.SOILS], index=1 + sn.SOILS.index(f["ipcc_soil"]) if f.get("ipcc_soil") in sn.SOILS else 0, key="mg_ipcc_soil")
    f["ipcc_zone"], f["ipcc_soil"] = "" if zone == none else zone, "" if soil == none else soil
    if hint and zone == none:
        a.caption(f"By the rain and the height of your plots it is probably: **{hint}**.")
    if soil == none:
        b.caption("Not sure? Ask the agronomist or the soil laboratory. A wrong soil gives a wrong number.")
    table("soil_change", {"id": "id", "start": "Changed on", "area_m2": "Land (m²)", "till0": "Digging before", "input0": "Inputs before", "till1": "Digging now",
                          "input1": "Inputs now", "note": "Note"}, dates=("start",),
          config={"area_m2": num(), "till0": pick(sn.TILL), "till1": pick(sn.TILL), "input0": pick(sn.INPUT), "input1": pick(sn.INPUT)})
    for p in sn.problems(book, today):
        st.warning(p)
    st.caption("The carbon and the report are in 📄 Impact report.")


def report(book: dict, today: dt.date) -> None:
    st.subheader("📄 Impact report")
    st.caption("What this farm did for trees, soil and climate, with the method written down, for a donor, a buyer or your cooperative.")
    t, c, pr = sn.trees(book), sn.carbon(book, today), sn.practices(book)
    if not t["groups"] and not pr and not book.get("soil_change"):
        st.info("Write your trees and soil work first: 🌳 Nature → 🌳 Trees & soil.")
        return
    k = st.columns(3)
    k[0].metric("Trees planted", f"{t['planted']:,.0f}")
    k[1].metric("Survival", f"{t['survival']:.0%}" if t["survival"] is not None else "–")
    k[2].metric("Kinds of soil and land work", len(pr))
    if pr:
        st.dataframe(pd.DataFrame(pr), hide_index=True, use_container_width=True)
    st.markdown("#### 🌍 Carbon, estimate")
    if c["total"]["used"]:
        k = st.columns(3)
        for col, name, x in zip(k, ("Trees", "Soil", "Together"), (c["trees"], c["soil"], c["total"])):
            col.metric(f"{name} (t CO₂)", _t(x["co2"]) if x["used"] else "–", _range(x) if x["used"] else None, delta_color="off")
        st.write(f"Every year now: about **{_t(c['total']['year'])} t CO₂**.")
        st.caption("The big number is the middle; the small line is the range where the real value is most probably. "
                   "A wide range is normal for this simple method. Below zero = carbon is lost.")
    else:
        st.info("No carbon can be estimated yet. Trees need: how they stand, the land, the planting day and the living trees. "
                "Soil needs: climate zone, soil, land, day, and digging and inputs before and now.")
    if c["left_out"]:
        st.caption(f"{c['left_out']} records are not in the carbon number, because something is missing.")
    if c["capped"]:
        st.caption("The soil number was cut at 0.8 tonnes of carbon for each hectare and year, the most the UN tool accepts.")
    st.warning(sn.WARNING)
    with st.expander("📘 Method and sources"):
        for x in (*sn.METHOD, *sn.SOURCES):
            st.markdown(f"- {x}")
    for p in sn.problems(book, today):
        st.warning(p)
    try:
        pdf = build_pdf(book, today)
    except Exception as e:
        print("impact pdf:", repr(e))
        pdf = None
    downloads.buttons("impact", f"{book['farm']['name'].replace(' ', '_')[:40]}_impact_report", workbook(book, today), pdf)


def _summary(book: dict, today: dt.date) -> list[tuple[str, str]]:
    t, c = sn.trees(book), sn.carbon(book, today)
    rows = [("Trees planted", f"{t['planted']:,.0f}"), ("Alive at the last count", f"{t['alive']:,.0f}" if t["counted"] else "-"),
            ("Survival", f"{t['survival']:.0%}" if t["survival"] is not None else "-")]
    for name, x in (("Trees", c["trees"]), ("Soil", c["soil"]), ("Together", c["total"])):
        rows.append((f"{name} (t CO₂)", f"{_t(x['co2'])} ({_range(x)})" if x["used"] else "-"))
    return rows


def _records(book: dict, today: dt.date) -> tuple[list[dict], list[dict]]:
    f = book["farm"]
    tr = [(t, sn.tree_carbon(t, today)) for t in book.get("trees") or []]
    so = [(x, sn.soil_carbon(x, f.get("ipcc_zone"), f.get("ipcc_soil"), today)) for x in book.get("soil_change") or []]
    nums = lambda c: {"CO₂ (t)": round(c["co2"], 2), "Lowest (t)": round(c["low"], 2), "Highest (t)": round(c["high"], 2)} if c else {     # noqa: E731
        "CO₂ (t)": None, "Lowest (t)": None, "Highest (t)": None}
    return ([{"Planted on": t.get("date"), "Kind of tree": t.get("species"), "How they stand": t.get("system"), "Trees planted": t.get("planted"),
              "Alive now": t.get("alive"), "Land (m²)": t.get("area_m2"), **nums(c)} for t, c in tr],
            [{"Changed on": x.get("start"), "Land (m²)": x.get("area_m2"), "Digging before": x.get("till0"), "Inputs before": x.get("input0"),
              "Digging now": x.get("till1"), "Inputs now": x.get("input1"), **nums(c)} for x, c in so])


def workbook(book: dict, today: dt.date) -> bytes:
    tr, so = _records(book, today)
    f = book["farm"]
    return downloads.excel({
        "Summary": downloads.pairs({"Farm": f["name"], "Date": f"{today:%d %b %Y}", "Climate zone (IPCC)": f.get("ipcc_zone") or "-", "Main soil": f.get("ipcc_soil") or "-",
                                    **dict(_summary(book, today)), "Important": sn.WARNING}),
        "Trees": pd.DataFrame(tr), "Soil": pd.DataFrame(so), "Land work": pd.DataFrame(sn.practices(book)),
        "Method": pd.DataFrame({"Method and sources": [*sn.METHOD, *sn.SOURCES]})})


def build_pdf(book: dict, today: dt.date) -> bytes:
    f = book["farm"]
    at = rg.info(f.get("sector_code"))
    place = f"{at['sector']}, {at['district']}" if at else f.get("district") or ""
    T = "Impact report"
    doc = _Doc(f"{f.get('name')}  ·  {place}  ·  {today:%d %b %Y}")
    doc.page(T)
    if f.get("name", "").startswith("DEMO"):
        doc.fig.text(.08, doc.y, "DEMO farm: example data, not records of a real farm.", fontsize=10, color=ORANGE, fontweight="bold")
        doc.y -= .022
    doc.y = _rows(doc.fig, doc.y, _summary(book, today), step=.023, size=9.8)
    doc.y -= .012
    doc.text(sn.WARNING, T)
    tr, so = _records(book, today)
    n = lambda v: f"{fm.num(v):,.0f}" if v is not None else "-"                                                         # noqa: E731
    co = lambda r: _t(r["CO₂ (t)"]) if r["CO₂ (t)"] is not None else "-"                                                # noqa: E731
    if tr:
        doc.heading("Trees", T)
        doc.table(["Planted on", "Kind of tree", "How they stand", "Planted", "Alive", "t CO₂"],
                  [(r["Planted on"] or "-", _cut(r["Kind of tree"], 20), _cut(r["How they stand"], 42), n(r["Trees planted"]), n(r["Alive now"]), co(r)) for r in tr],
                  [(.08, "left"), (.19, "left"), (.37, "left"), (.77, "right"), (.85, "right"), (.92, "right")], T, size=7.8)
    pr = sn.practices(book)
    if pr:
        doc.heading("Soil and land protection", T)
        doc.table(["What was done", "Records", "Land (m²)", "Length (m)"], [(_cut(p["Practice"], 60), p["Records"], n(p["Land (m²)"]), n(p["Length (m)"])) for p in pr],
                  [(.08, "left"), (.62, "right"), (.77, "right"), (.92, "right")], T)
    if so:
        doc.heading("Change in how the soil is treated", T)
        for r in so:
            doc.text(f"• {r['Changed on'] or '-'}, {n(r['Land (m²)'])} m²: {co(r)} t CO₂", T)
            for a, b in (("Before", (r["Digging before"], r["Inputs before"])), ("Now", (r["Digging now"], r["Inputs now"]))):
                doc.text(f"   {_cut(a, 20)}: {_cut(b[0], 60)}; {_cut(b[1], 70)}", T, 8.2)
    doc.heading("Method and sources", T)
    for x in (*sn.METHOD, *sn.SOURCES):
        doc.text(x, T, 8.2, 120)
        doc.y -= .004
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        for i, fg in enumerate(doc.pages, 1):
            _foot(fg, i)
            pdf.savefig(fg)
    return buf.getvalue()
