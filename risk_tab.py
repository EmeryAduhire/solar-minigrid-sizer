"""Page "Risk and crop maps": climate risk and crop suitability by sector (Rwanda) or area (Malawi)."""
from __future__ import annotations

import io
import math

import pandas as pd
import pydeck as pdk
import streamlit as st

import areas
import downloads
import i18n
import risk_maps as rm

RISK_COLOURS = [(253, 232, 205), (247, 179, 106), (217, 107, 39), (150, 52, 8), (84, 20, 10)]    # light to dark = low to extreme
FIT_COLOURS = [(224, 224, 220), (209, 231, 196), (146, 201, 134), (65, 148, 82), (12, 84, 46)]
ICON = {"drought": "🏜️", "rain": "🌧️", "erosion": "⛰️", "heat": "🌡️"}
CROP_MAP = "Crop suitability"


def _legend(names: list[str], colours: list, notes: list[str]) -> None:
    t = i18n.translate
    st.markdown("<div style='display:flex;flex-wrap:wrap;gap:6px 18px;font-size:.88rem'>" + "".join(
        f"<span><span style='display:inline-block;width:14px;height:14px;border-radius:3px;margin-right:6px;vertical-align:-2px;"
        f"background:rgb{c}'></span>{t(n, i18n.lang())}{' · ' + x if x else ''}</span>" for n, c, x in zip(names, colours, notes))
        + "</div>", unsafe_allow_html=True)


def _limits(risk: str) -> list[str]:
    _, _, unit, x, low = rm.RISKS[risk]
    u = f" {unit}" if unit else ""
    if low:
        return [f"≥ {x[0]}{u}", *(f"{b}–{a}{u}" for a, b in zip(x, x[1:])), f"< {x[-1]}{u}"]
    return [f"< {x[0]}{u}", *(f"{a}–{b}{u}" for a, b in zip(x, x[1:])), f"≥ {x[-1]}{u}"]


def _view(codes: list[str]) -> pdk.ViewState:
    b = [areas._all()[c]["box"] for c in codes]
    w, s, e, n = min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b)
    # the whole shape must fit in about 330 x 480 pixels (a phone)
    zoom = min(math.log2(330 * 360 / 512 / max(e - w, .01)), math.log2(480 * 360 / 512 / max(n - s, .01)))
    return pdk.ViewState(latitude=(s + n) / 2, longitude=(w + e) / 2, zoom=max(4.5, min(11.0, zoom)))


def _map(country: str, codes: list[str], fill: dict, label: dict, here: str | None) -> None:
    shapes = rm.light_shapes()
    feats = [{"type": "Feature", "geometry": shapes[c], "properties": {}, "label": label[c], "fill": list(fill[c]),
              "line": [20, 20, 20] if c == here else [255, 255, 255], "w": 3 if c == here else .6}
             for c in sorted(codes, key=lambda c: c == here)]
    st.pydeck_chart(pdk.Deck(map_style=None, tooltip={"text": "{label}"}, initial_view_state=_view(codes), layers=[
        pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": feats}, pickable=True, opacity=.9, get_fill_color="fill",
                  get_line_color="line", get_line_width="w", line_width_units="'pixels'")]), use_container_width=True, height=540)


def _start(crop: dict) -> str:
    return "–" if crop["start"] is None else rm.MON[crop["start"]]


def _rows(country: str, codes) -> pd.DataFrame:
    """Everything of these areas in one table, for the Excel file."""
    out = []
    for c in codes:
        i, r, k = areas.info(c), rm.record(c), rm.risks(c)
        out.append({"District": i["district"], "Sector or area": i["sector"], "Code": c, "Rain a year (mm)": round(sum(r["rain"])),
                    **{f"{rm.RISKS[x][0]}: value": v for x, (v, _) in k.items()}, **{f"{rm.RISKS[x][0]}: risk": rm.LEVELS[lv] for x, (_, lv) in k.items()},
                    "Average height (m)": r["height"][0], "Average slope (%)": r["slope"], "Land steeper than 16 % (%)": r["steep"][0],
                    "Soil pH (estimate)": r["soil"] and r["soil"]["ph"],
                    **{x: rm.FIT[rm.crop_fit(x, country)[c]["fit"]] for x in rm.CROPS}})
    return pd.DataFrame(out)


def render(country: str, lat: float, lon: float) -> None:
    s, t = st.session_state, i18n.translate
    kind = "sector" if country == "Rwanda" else "area"
    st.title("🗺️ Risk and crop maps")
    st.caption("Where is drought, heavy rain, soil erosion or heat a problem, and which crop fits where? "
               "One colour for each official sector of Rwanda or area of Malawi.")
    all_codes = list(rm.codes(country))
    here = areas.locate(lat, lon)
    here = here["code"] if here and here["country"] == country else None

    steps = st.tabs(["🗺️ Map", "📍 One place", "⬇️ Download"])
    with steps[0]:
        st.header("1. Choose a map")
        a, b, c = st.columns(3)
        what = a.selectbox("Map", [*(f"{ICON[k]} {v[0]}" for k, v in rm.RISKS.items()), f"🌱 {CROP_MAP}"], key="rk_map")
        crop = b.selectbox("Crop", list(rm.CROPS), key="rk_crop") if CROP_MAP in what else None
        names = sorted({areas.info(x)["district"] for x in all_codes})
        whole = "Whole country"
        if s.get("rk_district") not in (whole, *names):
            s["rk_district"] = whole
        district = c.selectbox("District", [whole, *names], key="rk_district")
        codes = [x for x in all_codes if district in (whole, areas.info(x)["district"])]
        place = {x: f"{areas.info(x)['sector']}, {areas.info(x)['district']}" for x in codes}

        if crop:
            fit = rm.crop_fit(crop, country)
            level = {x: fit[x]["fit"] for x in codes}
            word, colours, values = rm.FIT, FIT_COLOURS, {x: "" for x in codes}
            st.markdown(f"**How well does this crop fit the climate and the soil?** · {crop}")
            _legend(rm.FIT[::-1], FIT_COLOURS[::-1], [""] * 5)
        else:
            risk = next(k for k, v in rm.RISKS.items() if what.endswith(v[0]))
            name, number, unit, *_ = rm.RISKS[risk]
            got = {x: rm.risks(x)[risk] for x in codes}
            level = {x: got[x][1] for x in codes}
            word = rm.LEVELS[:len(rm.RISKS[risk][3]) + 1]
            colours = RISK_COLOURS
            values = {x: f"{got[x][0]:,} {unit}".strip() for x in codes}
            st.markdown(f"**{number}**")
            _legend(word, colours, _limits(risk))
        label = {x: " · ".join(p for p in (place[x], t(word[level[x]], i18n.lang()), values[x],
                                           t(fit[x]["why"], i18n.lang()) if crop else "") if p) for x in codes}
        _map(country, codes, {x: colours[level[x]] for x in codes}, label, here if here in codes else None)
        st.caption("Touch a sector or area to see its value. The one with a black line is your position.")
        st.caption(areas.source([areas.info(codes[0])["district"]]))

        count = [sum(v == i for v in level.values()) for i in range(len(word))]
        st.dataframe(pd.DataFrame({("Fit" if crop else "Risk"): word, "Sectors or areas": count,
                                   "Share": [f"{100 * n / len(codes):.0f} %" for n in count]}), hide_index=True, use_container_width=True)
        with st.expander("See the list of sectors and areas"):
            df = pd.DataFrame([{"District": areas.info(x)["district"], "Sector or area": areas.info(x)["sector"],
                                **({"Fit": rm.FIT[level[x]], "What limits it": fit[x]["why"] or "–", "Best planting month": _start(fit[x])} if crop else
                                   {"Risk": rm.LEVELS[level[x]], number: got[x][0]})} for x in
                               sorted(codes, key=lambda x: (-level[x], place[x]))])
            st.dataframe(df, hide_index=True, use_container_width=True)
        downloads.buttons("risk", "map_table", downloads.excel({"Table": df, "Sources": pd.DataFrame({"Notes": [rm.SOURCE, LIMITS]})}))

    with steps[1]:
        st.header("2. Look at one place")
        by = areas.districts()
        first = areas.info(here)["district"] if here else (district if district != whole else names[0])
        a, b = st.columns(2)
        if s.get("rk_d1") not in names or s.get("rk_from") != (country, here):
            s["rk_d1"], s["rk_from"] = first, (country, here)
            s["rk_s1"] = areas.info(here)["sector"] if here else None
        d1 = a.selectbox("District", names, key="rk_d1")
        if s.get("rk_s1") not in by[d1]:
            s["rk_s1"] = next(iter(by[d1]))
        code = by[d1][b.selectbox("Sector" if kind == "sector" else "Area (Traditional Authority)", list(by[d1]), key="rk_s1")]
        r, k = rm.record(code), rm.risks(code)
        cols = st.columns(4)
        for col, (x, (v, lv)) in zip(cols, k.items()):
            col.metric(f"{ICON[x]} {rm.RISKS[x][0]}", rm.LEVELS[lv], help=rm.RISKS[x][1])
            col.caption(f"{v:,} {rm.RISKS[x][2]}".strip())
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
            st.subheader("What to do first")
            for x in todo:
                st.markdown("- " + x)

    with steps[2]:
        st.header("3. Download")
        if st.button("Prepare the table for Excel", key="rk_go"):
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine="openpyxl") as xw:
                _rows(country, codes).to_excel(xw, sheet_name="Risk and crops", index=False)
                pd.DataFrame({"Notes": [rm.SOURCE, areas.source([areas.info(codes[0])["district"]]), LIMITS]}).to_excel(xw, sheet_name="Sources", index=False)
                downloads.polish(xw)
            st.download_button("⬇️ Risk and crop table (Excel)", data=buf.getvalue(), file_name="risk_and_crops.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.warning(LIMITS)
    st.caption(rm.SOURCE)


LIMITS = ("A planning estimate, not an official risk or land-suitability map. The numbers are averages of a whole sector or area: one valley or hill can be very "
          "different. Heavy rain is not a flood map: it does not show where rivers overflow. The erosion score compares places; it is not a measured soil loss. "
          "Crop fit looks only at temperature, rain and soil pH, not at markets, pests, soil depth or drainage. Check with the local agronomist.")
