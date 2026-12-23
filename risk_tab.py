"""Page "Insight maps": what is happening, where, why it matters and what to do next, for every sector or area of the country.

Three questions of the customers: agricultural monitoring, climate risk, and the impact of a project."""
from __future__ import annotations

import io

import pandas as pd
import streamlit as st

import areas
import design as ds
import downloads
import i18n
import insight as ins
import map_view as mv
import risk_maps as rm

RISK_COLOURS, FIT_COLOURS, CROP_MAP, _limits = mv.RISK_COLOURS, mv.FIT_COLOURS, mv.CROP_MAP, mv.risk_limits
ICON = {"drought": "🏜️", "rain": "🌧️", "erosion": "⛰️", "heat": "🌡️"}
MARK = ["🟢", "🟡", "🟠", "🔴"]


def _start(crop: dict) -> str:
    return "–" if crop["start"] is None else rm.MON[crop["start"]]


def _name(code: str) -> str:
    i = areas.info(code)
    return f"{i['sector']}, {i['district'].split(' (')[0]}"


def _rows(country: str, codes) -> pd.DataFrame:
    """Everything of these areas in one table, for the Excel file."""
    out = []
    for c in codes:
        i, r, k = areas.info(c), rm.record(c), rm.risks(c)
        p, n, f, (key, lv) = ins.plants(c), ins.rain(c), ins.flood(c), ins.reading(c)
        out.append({"District": i["district"], "Sector or area": i["sector"], "Code": c, "What to do": ins.LEVELS[lv] if lv is not None else "–", "What is happening": ins.READINGS[key][0],
                    "Greenness now (NDVI)": p and p["now"], "Normal greenness (NDVI)": p and p["normal"], "Greenness against normal (%)": p and p["pct"],
                    "Rain of the last 3 months (mm)": n["mm"], "Normal rain of these months (mm)": n["normal"], "Land under water at times (%)": f and f["pct"],
                    "Rain a year (mm)": round(sum(r["rain"])),
                    **{f"{rm.RISKS[x][0]}: value": v for x, (v, _) in k.items()}, **{f"{rm.RISKS[x][0]}: risk": rm.LEVELS[lv] for x, (_, lv) in k.items()},
                    "Average height (m)": r["height"][0], "Average slope (%)": r["slope"], "Land steeper than 16 % (%)": r["steep"][0],
                    "Soil pH (estimate)": r["soil"] and r["soil"]["ph"],
                    **{x: rm.FIT[rm.crop_fit(x, country)[c]["fit"]] for x in rm.CROPS}})
    return pd.DataFrame(out)


def explain(key: str, more: str = "") -> None:
    """The four answers: what, (where is said by the caller,) why, what next."""
    _, what, why, todo = ins.READINGS[key]
    a, b, c = st.columns(3)
    a.markdown(f"**{i18n.tr('What is happening')}**")
    a.write(what)
    b.markdown(f"**{i18n.tr('Why it matters')}**")
    b.write(why)
    if more:
        b.write(more)
    c.markdown(f"**{i18n.tr('What to do next')}**")
    for x in todo:
        c.markdown("- " + i18n.tr(x))


def _map_tab(country: str, all_codes: list[str], here: str | None) -> tuple[list[str], str]:
    s = st.session_state
    st.session_state.setdefault("rk_group", next(iter(mv.GROUPS)))
    group = st.radio("What do you want to know?", list(mv.GROUPS), key="rk_group", horizontal=True)
    a, b, c = st.columns(3)
    if s.get("rk_map") not in mv.GROUPS[group]:
        s["rk_map"] = mv.GROUPS[group][0]
    what = a.selectbox("Map", mv.GROUPS[group], key="rk_map")
    crop = b.selectbox("Crop", list(rm.CROPS), key="rk_crop") if what == CROP_MAP else ""
    names = sorted({areas.info(x)["district"] for x in all_codes})
    whole = "Whole country"
    if s.get("rk_district") not in (whole, *names):
        s["rk_district"] = whole
    district = c.selectbox(areas.KIND[country][0], [whole, *names], key="rk_district")
    mv.show(country, what, crop, here, 620, None if district == whole else district)
    x = mv.layer(country, what, crop)
    codes = [c for c in all_codes if district in (whole, areas.info(c)["district"])]
    n = len(codes)
    count = [sum(x["class"][c] == i for c in codes) for i in range(len(x["names"]))]
    empty = n - sum(count)
    first = "Risk" if what in mv.RISK else "Class"
    st.dataframe(pd.DataFrame({first: x["names"] + (["No value"] if empty else []), "Sectors or areas": count + ([empty] if empty else []),
                               "Share": [f"{100 * k / n:.0f} %" for k in count + ([empty] if empty else [])]}), hide_index=True, use_container_width=True)
    with st.expander("See the list of sectors and areas"):
        order = sorted(codes, key=lambda c: (-(x["class"][c] if x["class"][c] is not None else -1), _name(c)))
        if what in (mv.GREEN, mv.RAIN3, mv.WET):                      # the worst is the lowest class
            order = sorted(codes, key=lambda c: (x["class"][c] if x["class"][c] is not None else 99, _name(c)))
        fit = rm.crop_fit(crop, country) if crop else None
        df = pd.DataFrame([{"District": areas.info(c)["district"], "Sector or area": areas.info(c)["sector"], first: x["names"][x["class"][c]] if x["class"][c] is not None else "–",
                            "Value": x["text"][c], **({"What limits it": fit[c]["why"] or "–", "Best planting month": _start(fit[c])} if crop else {})} for c in order])
        st.dataframe(df, hide_index=True, use_container_width=True)
    kind, source, about, limits = mv.INFO[what]
    downloads.buttons("risk", "map_table", downloads.excel({"Table": df, "Sources": pd.DataFrame({"Notes": [f"{what}: {about}", f"{i18n.tr(kind)}. {mv.dates(country, what)}. {i18n.tr(source)}", limits, ins.SOURCE]})}))
    return codes, district if district != whole else ""


def _attention_tab(country: str, all_codes: list[str], district: str) -> None:
    w, kind = ins.watch(country), areas.KIND[country]
    st.header("What needs attention")
    st.caption(f"Satellite {mv.day(w['from'])} – {mv.day(w['to'])}, against the same weeks of five years before. Rain: {mv.dates(country, mv.RAIN3)}, against 2016–2025. The words come from fixed rules, not from AI.")
    got = ins.groups(country)
    if district:
        got = [{**g, "codes": c} for g in got if (c := [x for x in g["codes"] if areas.info(x)["district"] == district])]
        st.caption(f"Only {district}. Choose the whole country on the first tab to see everything.")
    if not got:
        st.success("Nothing unusual now: plants and rain are near normal or better.")
    for g in got:
        with st.container(border=True):
            st.subheader(f"{MARK[g['level']]} {i18n.tr(ins.READINGS[g['key']][0])}")
            st.markdown(f"**{i18n.tr('Where')}:** {len(g['codes'])} {i18n.tr(kind[1 if len(g['codes']) == 1 else 2]).lower()}. " + "; ".join(_name(c) for c in g["codes"][:8]) + (" …" if len(g["codes"]) > 8 else ""))
            explain(g["key"])
            with st.expander("See all these places with their numbers"):
                st.dataframe(pd.DataFrame([{"Place": _name(c), "What to do": ins.LEVELS[ins.reading(c)[1]], "Greenness against normal (%)": (p := ins.plants(c)) and p["pct"],
                                            "Rain against normal (%)": ins.rain(c)["pct"], "Rain of the last 3 months (mm)": ins.rain(c)["mm"], "More": i18n.tr(ins.extra(c)) or "–"} for c in g["codes"]]),
                             hide_index=True, use_container_width=True)
    calm = sum(ins.reading(c)[1] == 0 for c in all_codes)
    none = sum(ins.reading(c)[1] is None for c in all_codes)
    st.caption(f"Nothing unusual in {calm} places. Not enough data in {none} places.")
    st.info(ins.LIMITS)


def _place_tab(country: str, names: list[str], here: str | None, district: str) -> None:
    s, by = st.session_state, areas.districts()
    st.header("Look at one place")
    first = areas.info(here)["district"] if here else (district or names[0])
    a, b = st.columns(2)
    if s.get("rk_d1") not in names or s.get("rk_from") != (country, here):
        s["rk_d1"], s["rk_from"] = first, (country, here)
        s["rk_s1"] = areas.info(here)["sector"] if here else None
    d1 = a.selectbox(areas.KIND[country][0], names, key="rk_d1")
    if s.get("rk_s1") not in by[d1]:
        s["rk_s1"] = next(iter(by[d1]))
    code = by[d1][b.selectbox(areas.KIND[country][1], list(by[d1]), key="rk_s1")]
    r, k, (key, lv) = rm.record(code), rm.risks(code), ins.reading(code)
    with st.container(border=True):
        st.subheader(f"{MARK[lv] if lv is not None else '⚪'} {i18n.tr(ins.READINGS[key][0])}")
        explain(key, i18n.tr(ins.extra(code)))
    p, n, w = ins.plants(code), ins.rain(code), ins.watch(country)
    st.subheader("Agricultural monitoring")
    a, b = st.columns(2)
    with a:
        st.markdown(f"**{i18n.tr('Greenness (NDVI) in the same weeks of each year')}**")
        line = w["areas"][code]["n"]
        st.bar_chart(pd.DataFrame({"NDVI": line}, index=[str(y) for y in w["years"]]), color="#35a55a", height=220)
        gone = [y for y in range(w["years"][0], w["years"][-1]) if y not in w["years"]]
        st.caption((f"Now {p['pct']:+d} % against normal. " if p else "No clear picture now. ") + (f"{gone[0]}: the archive has no pictures for all these weeks." if gone else ""))
    with b:
        st.markdown(f"**{i18n.tr('Rain of the last 3 months')}** · {mv.dates(country, mv.RAIN3)}")
        st.bar_chart(pd.DataFrame({"mm": [n["mm"], n["normal"]]}, index=[i18n.tr("Now"), i18n.tr("Normal")]), color="#2a6f97", height=220)
        st.caption(f"{n['pct']} % of the normal rain of these months." if n["pct"] is not None else "Dry season here: the normal rain of these months is very small.")
    st.subheader("Climate risk")
    cols = st.columns(4)
    for col, (x, (v, lv_)) in zip(cols, k.items()):
        col.metric(f"{ICON[x]} {rm.RISKS[x][0]}", rm.LEVELS[lv_], help=rm.RISKS[x][1])
        col.caption(f"{v:,} {rm.RISKS[x][2]}".strip())
    f = ins.flood(code)
    if f:
        st.write(f"Land that was under water at times, 1984–2020: {f['pct']:.1f} %.")
    st.write(f"Average height {r['height'][0]:,} m, average slope {r['slope']} %. Land steeper than 16 %: {r['steep'][0]} %. "
             f"Rain in a normal year: {sum(r['rain']):,.0f} mm.")
    if r["soil"]:
        st.write(f"Soil (estimate): pH {r['soil']['ph']}, clay {r['soil']['clay']} %, sand {r['soil']['sand']} %.")
    if r["steep"][0] >= 30:
        st.warning("Much of this land is steep: grow crops here only with terraces, grass strips or trees.")
    st.bar_chart(pd.DataFrame({"Rain (mm)": r["rain"]}, index=[f"{i + 1:02d} {m}" for i, m in enumerate(rm.MON)]), color="#2a6f97",
                 y_label="mm a month", height=230)
    st.subheader("Crops that fit here")
    best = rm.best_crops(code)
    st.dataframe(pd.DataFrame([{"Crop": x["crop"], "Fit": rm.FIT[x["fit"]], "Score (0–100)": round(100 * x["score"]), "What limits it": x["why"] or "–",
                                "Best planting month": _start(x)} for x in best]), hide_index=True, use_container_width=True)
    st.caption("“Soil too acid” can often be corrected with lime, and “not enough rain” with irrigation: ask the agronomist and test the soil first.")
    todo = rm.advice(code)
    if todo:
        st.subheader("How to prepare for the high risks")
        for x in todo:
            st.markdown("- " + i18n.tr(x))


def _impact_tab(country: str, names: list[str], here: str | None) -> None:
    """Did the place of a project become greener than similar places without it?"""
    s, by, w = st.session_state, areas.districts(), ins.watch(country)
    st.header("Project impact")
    st.write("Choose where the project works and when it started. The app compares the greenness of these places, before and after, with similar places. "
             "This shows if something changed that did not change everywhere, for example only because it rained more.")
    a, b, c = st.columns([1.3, 2, 1])
    if s.get("rk_i_d") not in names:
        s["rk_i_d"], s["rk_i_s"] = (areas.info(here)["district"] if here else names[0]), []
    d = a.selectbox(areas.KIND[country][0], names, key="rk_i_d")
    s["rk_i_s"] = [x for x in s.get("rk_i_s") or [] if x in by[d]]
    chosen = b.multiselect(f"{areas.KIND[country][2]} of the project", list(by[d]), key="rk_i_s", placeholder="All of them")
    years = [y for i, y in enumerate(w["years"]) if i >= 2]
    start = c.selectbox("The project started in", years, index=years.index(2024) if 2024 in years else 0, key="rk_i_y")
    codes = [by[d][x] for x in (chosen or by[d])]
    others = [x for x in ins.similar(codes, country, 60) if areas.info(x)["district"] != d][:20]
    x = ins.impact(codes, others, country, start)
    if not x:
        st.info("There is not enough clear satellite data for this comparison. Choose more places or another year.")
        return
    a, b, c = st.columns(3)
    a.metric("Change in the project places", f"{x['project']:+.3f}", help="Average NDVI after the start minus before")
    b.metric("Change in similar places", f"{x['similar']:+.3f}")
    c.metric("Difference", f"{x['difference']:+.3f}")
    if not x["clear"]:
        st.info(f"**{i18n.tr('No clear effect')}.** " + i18n.tr(f"The difference is not larger than the usual difference between such places (±{x['usual']:.3f}). It can be chance."))
    elif x["difference"] > 0:
        st.success(f"**{i18n.tr('The project places became greener than similar places')}.** " + i18n.tr(f"The difference is larger than usual (±{x['usual']:.3f}). The project may be a reason: check it in the field."))
    else:
        st.warning(f"**{i18n.tr('The project places became less green than similar places')}.** " + i18n.tr(f"The difference is larger than usual (±{x['usual']:.3f}). Find out why: cleared land, new buildings, drought or pests."))
    mine, same = ins.series(codes, country), ins.series(others, country)
    chart = pd.DataFrame({i18n.tr("Project places"): mine, i18n.tr("Similar places"): same})
    chart.index = [str(y) for y in chart.index]
    st.line_chart(chart, color=["#35c759", "#8fa3b0"], height=260, y_label="NDVI")
    st.caption(f"Same weeks of every year ({mv.dates(country, mv.GREEN)}). {x['areas']} project places, {x['compared']} similar places: {'; '.join(_name(c) for c in others[:6])} …")
    st.markdown(f"**{i18n.tr('What to do next')}**")
    for t in ("Write the harvest, income and trees of the project farms in Farm management: greenness alone does not show income.",
              "Visit a few project places and a few similar places in the same week and compare them.",
              "Look again after each season: one season is not enough to prove an effect."):
        st.markdown("- " + i18n.tr(t))
    st.warning("A first signal, not a proof. Whole areas are compared: a project on a few small fields cannot be seen here. Forest and grass count too.")
    book = {"Result": pd.DataFrame([{"District": d, "Project places": "; ".join(_name(c) for c in codes), "Start year": start, "Years before": ", ".join(map(str, x["years_before"])), "Years after": ", ".join(map(str, x["years_after"])),
                                     "Change in the project places": x["project"], "Change in similar places": x["similar"], "Difference": x["difference"], "Usual difference (±)": x["usual"], "Larger than usual": "yes" if x["clear"] else "no"}]).T.reset_index().set_axis(["Item", "Value"], axis=1),
            "Years": chart.reset_index(names="Year"), "Similar places": pd.DataFrame({"Place": [_name(c) for c in others], "Code": others}), "Sources": pd.DataFrame({"Notes": [ins.SOURCE, ins.LIMITS]})}
    downloads.buttons("risk_impact", "project_impact", downloads.excel(book))


def render(country: str, lat: float, lon: float) -> None:
    st.title("🗺️ Insight maps")
    st.caption("What is happening, where, why it matters and what to do next, for every official area of the country: plants, rain, flood, climate risk and crops.")
    all_codes = list(rm.codes(country))
    here = areas.locate(lat, lon)
    here = here["code"] if here and here["country"] == country else None
    names = sorted({areas.info(x)["district"] for x in all_codes})
    steps = st.tabs(["🗺️ Map", "🔎 What needs attention", "📍 One place", "📏 Project impact", "⬇️ Download"])
    with steps[0]:
        codes, district = _map_tab(country, all_codes, here)
    with steps[1]:
        _attention_tab(country, all_codes, district)
    with steps[2]:
        _place_tab(country, names, here, district)
    with steps[3]:
        _impact_tab(country, names, here)
    with steps[4]:
        st.header("Download")
        if st.button("Prepare the table for Excel", key="rk_go"):
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine="openpyxl") as xw:
                _rows(country, codes).to_excel(xw, sheet_name="Risk and crops", index=False)
                pd.DataFrame({"Notes": [ins.SOURCE, f"Satellite: {mv.dates(country, mv.FIRST)}", ins.LIMITS, rm.SOURCE, areas.source([areas.info(codes[0])["district"]]), LIMITS]}).to_excel(xw, sheet_name="Sources", index=False)
                downloads.polish(xw)
            st.download_button("⬇️ Risk and crop table (Excel)", data=buf.getvalue(), file_name="risk_and_crops.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.warning(LIMITS)
    st.caption(ins.SOURCE)
    st.caption(rm.SOURCE)
    st.caption(areas.source([names[0]]))


def attention_html(country: str, most: int = 3) -> str:
    """The same news for the dashboard: one row for each kind of news, with what, where, why and what next."""
    t, kind = ds.t, areas.KIND[country]
    rows = []
    for g in ins.groups(country)[:most]:
        name, what, why, todo = ins.READINGS[g["key"]]
        colour = "#%02x%02x%02x" % mv.LOOK[g["level"]]
        where = f"<b>{len(g['codes'])} {t(kind[1 if len(g['codes']) == 1 else 2]).lower()}</b><br>" + "; ".join(t(_name(c)) for c in g["codes"][:4]) + (" …" if len(g["codes"]) > 4 else "")
        rows.append(f"<div class='ac-news'><div style='border-left:5px solid {colour}'><small>{t('What is happening')}</small><b>{t(name)}</b><p>{t(what)}</p></div>"
                    f"<div><small>{t('Where')}</small><p>{where}</p></div><div><small>{t('Why it matters')}</small><p>{t(why)}</p></div>"
                    f"<div><small>{t('What to do next')}</small><p>{t(todo[0])}</p></div></div>")
    return "".join(rows)


LIMITS = ("A planning estimate, not an official risk or land-suitability map. The numbers are averages of a whole sector or area: one valley or hill can be very "
          "different. Heavy rain is not a flood map: it does not show where rivers overflow. The erosion score compares places; it is not a measured soil loss. "
          "Crop fit looks only at temperature, rain and soil pH, not at markets, pests, soil depth or drainage. Check with the local agronomist.")
