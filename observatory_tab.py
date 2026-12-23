"""Page 🌍 Countries side by side: compare the countries, one map over the borders, one crop, places like mine, quality of the data.

The numbers are made in observatory.py, the map and the PDF in observatory_draw.py.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

import areas
import design as ds
import downloads
import i18n
import map_view as mv
import observatory as ob
import observatory_draw as dr
import risk_maps as rm

STEPS = ["🌍 Side by side", "🗺️ One map", "🌱 One crop", "👯 Places like mine", "✅ Is the data complete?", "⬇️ Reports"]
LEVEL = {"good": ("Good", ds.GREEN, "check_circle"), "look": ("Look at it", ds.AMBER, "visibility"), "bad": ("Check first", ds.RED, "error")}
COLOUR = (ds.GREEN, ds.AMBER, ds.VIOLET)
# total area with inland water, as printed in the table of Wikipedia read on 23 December 2026
OFFICIAL = {"Rwanda": 26338, "Malawi": 118484, "Kenya": 580367, "Uganda": 241550, "Tanzania": 947303, "Burundi": 27834, "Ethiopia": 1104300, "South Sudan": 644329, "Somalia": 637657, "Djibouti": 23200, "Eritrea": 117600}
OFFICIAL_SOURCE = "Official size: Wikipedia list of countries by area, read on 23 December 2026. It uses the United Nations Statistics Division, and the CIA World Factbook for some countries (Malawi, Ethiopia, South Sudan, Eritrea, Djibouti)."


@st.cache_data(show_spinner=False, max_entries=40)
def _map(names: tuple, what: str, crop: str, here: tuple | None, lang: str, stamp: str) -> tuple[bytes, dict]:
    return dr.picture(names, what, crop, here)


def render(country: str, lat: float, lon: float) -> None:
    st.title("🌍 Countries side by side")
    st.caption("Compare the climate, the risks and the season of the countries in the app, see one map over the borders, and find places in other countries that are like yours and can teach you something.")
    names = st.multiselect("Countries", list(ob.COUNTRIES), default=list(ob.COUNTRIES), key="ob_names")
    if len(names) < 2:
        st.info("Choose at least two countries.")
        return
    names = [n for n in ob.COUNTRIES if n in names]
    here = areas.locate(lat, lon)
    steps = st.tabs(STEPS)
    with steps[0]:
        _side(names, country)
    with steps[1]:
        _one_map(names, (lat, lon) if here and here["country"] in names else None)
    with steps[2]:
        crop = _crop(names, country)
    with steps[3]:
        place, twins = _twins(names, here)
    with steps[4]:
        _data(names)
    with steps[5]:
        _report(names, crop, place, twins)


def _side(names: list[str], country: str) -> None:
    st.subheader("What the comparison tells you")
    ds.show(*(ds.row(what, f"{i18n.tr(why)} {i18n.tr('Next')}: {i18n.tr(nxt)}", *LEVEL[state]) for state, what, why, nxt in ob.findings(names)))
    st.subheader("Compare one number")
    key = st.selectbox("Number", list(ob.METRICS), format_func=lambda k: ob.METRICS[k][0], key="ob_metric")
    _, unit, about, worse, _ = ob.METRICS[key]
    rows = ob.ranking(key, names)
    top = max((v for _, v in rows if v is not None), default=1) or 1
    ds.show(*(ds.row(n, "Your country" if n == country else "", ob.number(key, v), ds.BLUE if n == country else ds.GREEN, "location_on" if n == country else "public") + ds.bar((v or 0) / top, ds.BLUE if n == country else ds.GREEN) for n, v in rows))
    st.caption(i18n.tr(about) + (f" {mv.dates(names[0], mv.FIRST)}." if key in ob.NOW else "") + (" " + i18n.tr("The worst is at the top.") if worse else ""))
    if key == "dry_now":
        off = [n for n in names if ob.country(n)["season"] < 50]
        if off:
            st.info(i18n.tr("Mostly dry season now, so the number covers only a part of the land:") + " " + ", ".join(i18n.tr(n) for n in off))
    st.subheader("All numbers")
    st.dataframe(table(names), hide_index=True, use_container_width=True)
    st.subheader("Rain of each year against the average of ten years")
    st.dataframe(years(names), hide_index=True, use_container_width=True)
    st.caption("100 % = the average of 2016–2025 of that country. Under 85 % was a dry year, over 115 % a wet year for the country as a whole.")
    with st.expander("⚠️ Read this before you compare"):
        for t in ob.LIMITS:
            st.markdown("- " + i18n.tr(t))


def table(names) -> pd.DataFrame:
    return pd.DataFrame([{"Country": n, **{f"{i18n.tr(m[0])} ({m[1]})": None if (v := ob.country(n)["values"][k]) is None else round(v, m[4]) for k, m in ob.METRICS.items()}} for n in names])


def years(names) -> pd.DataFrame:
    out = []
    for n in names:
        y = ob.country(n)
        out.append({"Country": n, "Average (mm)": round(y["values"]["rain"]), **{str(k): f"{100 * v / y['values']['rain']:.0f} %" for k, v in y["years"].items()}, "Driest year": str(y["driest_year"])})
    return pd.DataFrame(out)


def _one_map(names: list[str], here: tuple | None) -> None:
    st.subheader("One map over the borders")
    a, b = st.columns(2)
    what = a.selectbox("Map", dr.LAYERS, key="ob_layer")
    crop = b.selectbox("Crop", list(rm.CROPS), key="ob_map_crop") if what == mv.CROP_MAP else ""
    kind, source, about, limits = mv.INFO[what]
    with st.spinner("Drawing the map…"):
        png, share = _map(tuple(names), what, crop, here, i18n.lang(), ob.country(names[0])["to"])
    st.image(png, use_container_width=True)
    st.caption(f"{i18n.tr(kind)} · {mv.dates(names[0], what)} · {i18n.tr(source)}. {i18n.tr(about)} {i18n.tr(limits)}" + (f" {i18n.tr('Yellow star: your place.')}" if here else ""))
    st.info("To touch a sector and read all its numbers, open the page Insight maps and choose the country.")
    st.download_button("🖼️ Map as a picture (PNG)", png, "map_of_countries.png", "image/png", key="ob_png")


def _crop(names: list[str], country: str) -> str:
    st.subheader("One crop in all countries")
    crop = st.selectbox("Crop", list(rm.CROPS), index=list(rm.CROPS).index("Irish potatoes"), key="ob_crop")
    rows = [r for r in ob.crop(crop) if r["country"] in names]
    ds.show(*(ds.row(r["country"], i18n.tr("Best planting months") + f": {dr.months(r['months'])}" if r["months"] else i18n.tr("Stays in the field all year") if r["good"] else i18n.tr("No good land by climate and soil"), f"{r['good']:.0f} %", ds.BLUE if r["country"] == country else ds.GREEN, "grass") + ds.bar(r["good"] / 100, ds.BLUE if r["country"] == country else ds.GREEN) for r in rows))
    st.caption("Share of the land where the climate and the soil fit well (good or very good). Not all of this land is free: forests, parks, towns and other crops are counted too.")
    st.dataframe(crop_table(rows), hide_index=True, use_container_width=True)
    best = rows[0]
    mine = next((r for r in rows if r["country"] == country), None)
    if mine and mine["good"] < 20 and best["good"] >= 50:
        st.warning(f"{crop} fits little of the land in {country}. Look at the best crops of your place in Insight maps before you invest.")
    elif mine and mine["months"] and (other := [r for r in rows if r["country"] != country and r["good"] >= 30 and r["months"] and not set(r["months"]) & set(mine["months"])]):
        st.info(i18n.tr("Next: these countries plant in other months, so their harvest comes at another time. Look at their market prices when yours is still in the field:") + " " + ", ".join(i18n.tr(r["country"]) for r in other[:4]))
    return crop


def crop_table(rows) -> pd.DataFrame:
    return pd.DataFrame([{"Country": r["country"], "Good or very good land (%)": round(r["good"]), "Very good land (%)": round(r["very"]), "Fair land (%)": round(r["fair"]), "Good land (km²)": round(r["km2"]), "Best planting months": dr.months(r["months"]), "What limits it elsewhere": r["why"] or "–"} for r in rows])


def _twins(names: list[str], here: dict | None) -> tuple[str, list[dict]]:
    st.subheader("Places like mine in other countries")
    st.write("A method, a seed or a project that works in one place has the best chance where climate, height, slope and soil are alike. The app looks for such places over the borders.")
    if not here:
        st.info("Your place is outside the countries of the app. Choose a district on the Home page.")
        return "", []
    place = f"{here['sector']}, {here['district']}"
    others = [n for n in names if n != here["country"]]
    f = ob._facts(here["code"])
    ds.kpis([("location_on", "My place", here["sector"], here["district"], ds.BLUE), ("water_drop", "Rain in one year", f"{f['rain']:,.0f} mm", f"Average temperature {f['temp']:.1f} °C", ds.VIOLET), ("landscape", "Height", f"{f['height']:,} m", f"Average slope {f['slope']:.0f} %", ds.AMBER),
             ("grass", "Soil pH", f"{f['ph']:.1f}" if f["ph"] else "–", "Estimate from a model", ds.GREEN)])
    got = ob.twins(here["code"], others)
    ds.show(*(ds.row(f"{areas.info(r['code'])['sector']}, {areas.info(r['code'])['district']}", f"{i18n.tr('Rain')} {r['rain']:,.0f} mm · {r['temp']:.1f} °C · {r['height']:,} m · {i18n.tr('slope')} {r['slope']:.0f} %" + (f" · pH {r['ph']:.1f}" if r["ph"] else "")
                     + f". {i18n.tr('Crops that fit both')}: {', '.join(i18n.tr(c) for c in ob.shared_crops(here['code'], r['code'])[:4]) or '–'}", dr.ALIKE[k], COLOUR[k], "public") for r in got for k in [ob.alike(r["distance"])]))
    if got and ob.alike(got[0]["distance"]) == 2:
        st.warning("No place in these countries is really like yours. Be careful when you copy a method from there.")
    st.markdown(f"**{i18n.tr('What to do next')}**")
    for t in ("Ask the farm advisers or a university of these districts which varieties and methods work there.", "Try a new method first on a small plot next to your usual one, and write both harvests down in Farm management.",
              "In a project proposal, these places show where your solution can be used next."):
        st.markdown("- " + i18n.tr(t))
    st.caption("Alike = small differences in yearly rain, months of the rain, temperature, height, slope and soil pH, each counted the same. Customs, markets, laws and pests can still be very different.")
    return place, got


def data_table(names) -> pd.DataFrame:
    out = []
    for n in names:
        x = ob.country(n)
        km = x["values"]["km2"]
        out.append({"Country": n, "Sectors or areas": x["areas"], "Land in the app (km²)": round(km), "Official size with lakes (km²)": OFFICIAL[n], "Difference (%)": round(100 * (km / OFFICIAL[n] - 1), 1), **{k: round(x["have"][q], 1) for k, q in (("Climate (% of the land)", "climate"), ("Soil (% of the land)", "soil"), ("Plants from space (% of the land)", "plants"), ("Rain now (% of the land)", "rain now"))},
                    "Plants seen until": x["to"], "Rain until": x["months"][1]})
    return pd.DataFrame(out)


def _data(names: list[str]) -> None:
    st.subheader("Is the data of each country complete?")
    t = data_table(names)
    st.dataframe(t, hide_index=True, use_container_width=True)
    worst = t.iloc[t["Difference (%)"].abs().argmax()]
    st.write(f"The largest difference with the official size is {worst['Difference (%)']:+.1f} % in {worst['Country']}. Large lakes, coast lines and disputed borders can explain such differences; borders here are for planning only.")
    st.caption(OFFICIAL_SOURCE)
    st.markdown(f"**{i18n.tr('Where the borders come from')}**")
    for n in names:
        st.markdown("- " + i18n.tr(areas.SOURCES[n]))
    st.info("More countries (for example Ghana and Senegal) need new open data first. A country is only added when its borders, climate and satellite data are complete and checked like here.")


def _report(names: list[str], crop: str, place: str, twins: list[dict]) -> None:
    st.subheader("Tables, map and report")
    if not st.toggle("Prepare the report and the files", key="ob_ready", help="This takes some seconds."):
        return
    sheets = {"Countries": table(names), "Rain of each year": years(names), "One crop": crop_table([r for r in ob.crop(crop) if r["country"] in names]).assign(Crop=crop),
              "Places like mine": pd.DataFrame([{"My place": place, "Place": areas.info(r["code"])["sector"], "District": areas.info(r["code"])["district"], "How alike": dr.ALIKE[ob.alike(r["distance"])], "Rain in one year (mm)": round(r["rain"]), "Average temperature (°C)": round(r["temp"], 1), "Height (m)": r["height"], "Slope (%)": r["slope"], "Soil pH": r["ph"]} for r in twins]),
              "Quality of the data": data_table(names), "What it tells": pd.DataFrame([{"What": a, "Why": b, "Next": c} for _, a, b, c in ob.findings(names)]), "Sources": pd.DataFrame({"Notes": [*ob.LIMITS, rm.SOURCE, *(areas.SOURCES[n] for n in names), OFFICIAL_SOURCE]})}
    pdf = None
    try:
        pdf = dr.report(names, crop, place, twins)
    except Exception as e:
        print("countries pdf:", repr(e))
        st.caption("The PDF is not available right now; the Excel report still works.")
    downloads.buttons("countries", "countries_side_by_side", downloads.excel(sheets), pdf)
