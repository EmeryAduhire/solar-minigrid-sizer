"""Page "Where to start" for NGOs, government and field officers: a short list of places in order, why, and the first work there. The rules are in first.py."""
from __future__ import annotations

import pandas as pd
import streamlit as st

import areas
import design as ds
import downloads
import first
import hazards
import i18n
import insight as ins
import map_view as mv
import risk_maps as rm

WHOLE = "Whole country"
REST, PICKED = "#24495c", "#ef4444"


def _name(code: str) -> str:
    i = areas.info(code)
    return f"{i['sector']}, {i['district'].split(' (')[0]}"


@st.cache_data(show_spinner=False, max_entries=60)
def _map(country: str, chosen: tuple) -> str:
    shapes = rm.light_shapes()
    return ds.shape_map([(shapes[c], PICKED if c in chosen else REST) for c in sorted(rm.codes(country), key=lambda c: c in chosen)], 560, 420)


def _why(r: dict, key: str | None, country: str) -> str:
    """One line: the number of this place, and what else is bad there."""
    if key == "now":
        return i18n.tr(ins.READINGS[ins.reading(r["code"])[0]][0])
    also = [i18n.tr(first.NAMES[k]) for k in r["also"]]
    if key:
        return first.text(key, r["value"]) + (f" · {i18n.tr('also')}: {', '.join(also)}" if also else "")
    return ", ".join(also) or i18n.tr("Everything a little")


def _todo(r: dict, key: str | None, country: str) -> str:
    if key == "now":
        return ins.READINGS[ins.reading(r["code"])[0]][3][0]
    return hazards.ACTIONS[first.ACTION[first.main_key(r, key, country)]][1][0]


def render(country: str) -> None:
    kind, by, s = areas.KIND[country], areas.districts(), st.session_state
    codes = list(rm.codes(country))
    st.title("🚩 Where to start")
    st.caption("You cannot help everywhere at once. Say what you want to work on and how many places you can reach. The app gives a short list in order, says why, and what to do there first.")
    names = sorted({areas.info(c)["district"] for c in codes})
    if s.get("ft_district") not in (WHOLE, *names):
        s.ft_district = WHOLE
    a, b, c = st.columns(3)
    question = a.selectbox("What do you want to work on?", list(first.QUESTIONS), key="ft_q")
    district = b.selectbox("Where do you work?", [WHOLE, *names], key="ft_district")
    n = int(c.number_input("How many places can you help first?", min_value=1, max_value=100, value=10, key="ft_n"))
    key = first.QUESTIONS[question]
    mine = codes if district == WHOLE else list(by[district].values())
    rows = first.rank(country, question, [x for x in mine if x in set(codes)])
    if not rows:
        st.success("Nothing unusual now: plants and rain are near normal or better.") if key == "now" else st.info("There are no numbers for this question here. Choose another one.")
        return
    top, near = rows[:n], first.close(rows, n, key)

    with st.container(border=True, key="ft_answer"):
        st.header(f"🚩 {i18n.tr('Start with')}: {'; '.join(_name(r['code']) for r in top[:3])}")
        st.write(f"These {len(top)} places come first out of {len(rows)}.")
        if district == WHOLE and len(top) > 3:
            st.markdown(f"**{i18n.tr('Most of them are in')}:** " + ", ".join(f"{d} ({k})" for d, k in first.districts(top)[:4]))
        if key and key != "now":
            st.write(f"{i18n.tr(rm.RISKS[key][1] if key in rm.RISKS else 'Land that was under water at times, 1984–2020')}. {i18n.tr('Here')}: {first.text(key, top[-1]['value'])} – {first.text(key, top[0]['value'])}. "
                     f"{i18n.tr('The middle place of the country')}: {first.text(key, first.middle(country, key))}.")
        if near:
            st.warning(f"{near} more places are nearly the same as the last one of the list. Choose between them with people who know the area.")
        ds.show("<div class='ac-flex'>", _map(country, tuple(r["code"] for r in top)), ds.legend([("Start with these", PICKED), ("Later", REST)]), "</div>")

    st.subheader("👉 What to do first in these places")
    for r in top[:3]:
        with st.container(border=True):
            st.markdown(f"**{_name(r['code'])}** · {_why(r, key, country)}")
            st.markdown("➡️ " + i18n.tr(_todo(r, key, country)))
    share = "Worse than (% of places)" if key else "Score (0–100)"
    st.subheader("📋 The list, in order")
    table = pd.DataFrame([{"No": i, "Place": _name(r["code"]), **({} if key == "now" else {share: round(r["score"])}), "Why": _why(r, key, country), "What to do first": i18n.tr(_todo(r, key, country))}
                          for i, r in enumerate(top, 1)])
    st.dataframe(table, hide_index=True, use_container_width=True)
    st.subheader("👉 What to do next")
    for t in ("Call the agronomist or leader of the first three places and ask if they see the same problem.",
              "Visit them before you decide the budget: the list shows averages, not single fields.",
              "Write the places, the work and today's numbers in a programme, so that you can show later what changed."):
        st.markdown("- " + i18n.tr(t))
    everything = pd.DataFrame([{"No": i, "District": areas.info(r["code"])["district"], "Sector or area": areas.info(r["code"])["sector"], "Code": r["code"], share: round(r["score"], 1),
                                **{first.NAMES[k]: v for k in first.NAMES if (v := first.value(r["code"], k)) is not None}, "Why": _why(r, key, country), "What to do first": i18n.tr(_todo(r, key, country))}
                               for i, r in enumerate(rows, 1)])
    notes = pd.DataFrame({"Notes": [f"{i18n.tr(question)}. {country}. {i18n.tr(district)}", LIMITS, ins.SOURCE, rm.SOURCE]})
    a, b = st.columns(2)
    downloads.buttons("first", "where_to_start", downloads.excel({"In order": everything, "Sources": notes}), columns=(a, a))
    if b.button("🎯 Open the programme page", key="ft_programme", use_container_width=True):
        import menu
        menu.go("programme")
        st.rerun()
    with st.expander("ℹ️ How does the app decide?"):
        st.write("Every place is compared with all the other places of the country.")
        st.write("“Worse than 92 %” means that 92 of 100 places have a smaller problem.")
        st.write("“All risks together” gives a score from 0 to 100: the plain average "
                 "of this comparison for erosion, drought, heavy rain, heat and land under water.")
        if key == "now":
            st.write(f"Satellite and rain: {mv.dates(country, mv.FIRST)}.")
        st.write(LIMITS)
    st.caption(f"{ins.SOURCE if key in ('now', 'flood') else rm.SOURCE}")


LIMITS = ("The list does not know how many people live there, how poor they are, or what others already do there. Ask the district before you decide. "
          "The numbers are averages of a whole sector or area, and erosion is an estimate, not a measured soil loss.")
