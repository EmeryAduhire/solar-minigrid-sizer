"""Question helper for the farm page: free, no key, no outside service.

It finds the topic of the question (plus any crop and field size in it) and answers with
numbers calculated by the app. If it does not know the topic it says so; it never invents.
"""
from __future__ import annotations

import re
from dataclasses import replace

import farm_climate as fc
import hazards as hz

TOPICS = {
    "season": ["season", "el nino", "el niño", "la nina", "forecast", "next month", "coming month",
               "this year", "prediction", "predict"],
    "diesel": ["diesel", "petrol", "fuel", "generator"],
    "cost": ["cost", "price", "money", "expensive", "cheap", "budget", "pay", "invest", "usd", "dollar", "kwacha"],
    "plant": ["plant", "sow", "when to start", "start farming", "rain start", "rains start", "rainy season"],
    "pump": ["pump", "panel", "solar", "kwp", "kw", "tank", "storage", "system"],
    "water": ["water", "irrigat", "litre", "liter", "m3"],
    "dry": ["dry", "rain", "rainfall", "no rain"],
    "heat": ["hot", "heat", "temperature", "warm"],
    "flood": ["flood", "flooding", "heavy rain", "too much rain", "cyclone"],
    "erosion": ["erosion", "soil loss", "gully", "gullies", "washed away", "losing soil", "landslide"],
    "wind": ["wind", "windy", "strong wind", "storm", "windbreak"],
    "climate": ["climate change", "climate", "global warming", "future", "2050"],
    "drought": ["drought", "dry spell"],
    "method": ["drip", "sprinkler", "furrow", "method", "save water"],
    "trust": ["accurate", "trust", "sure", "reliable", "correct", "source", "where does the data", "real data"],
}
CROP_WORDS = {
    "maize": "Maize", "corn": "Maize", "chimanga": "Maize", "bean": "Beans", "irish potato": "Irish potatoes",
    "sweet potato": "Sweet potatoes", "potato": "Irish potatoes",
    "vegetable": "Vegetables (tomato, cabbage, onion)", "tomato": "Vegetables (tomato, cabbage, onion)",
    "cabbage": "Vegetables (tomato, cabbage, onion)", "onion": "Vegetables (tomato, cabbage, onion)",
    "rice": "Rice", "banana": "Banana", "coffee": "Coffee", "avocado": "Fruit trees (avocado, mango)",
    "mango": "Fruit trees (avocado, mango)", "fruit": "Fruit trees (avocado, mango)",
    "pasture": "Pasture / fodder", "fodder": "Pasture / fodder", "tobacco": "Tobacco",
    "groundnut": "Groundnuts", "peanut": "Groundnuts", "soya": "Soya beans", "soy": "Soya beans",
    "cotton": "Cotton", "sugar": "Sugar cane", "tea": "Tea", "cassava": "Cassava", "sorghum": "Sorghum",
}
# General advice for common problems: no doses, no local prices, always who to ask next.
ADVICE = {
    "armyworm": (["armyworm", "army worm", "caterpillar", "worms in maize", "worms", "holes", "eating my"],
        "**Fall armyworm in maize:** look in the leaf centre for window-like holes and wet sawdust-like droppings. Check the "
        "field twice a week while plants are young. Crush eggs and caterpillars by hand, plant early and at the same time as "
        "neighbours, and mix with beans. If many plants are attacked, ask the extension officer which product is allowed."),
    "yellow": (["yellow", "pale leaves", "leaves turning"],
        "**Yellow leaves** have several causes. Old leaves first: often too little nitrogen. Young leaves first: often iron or "
        "sulphur. Whole plant weak in wet soil: too much water or root rot. Yellow streaks or patches: perhaps a virus carried "
        "by insects. Check the roots and soil wetness first, then show a plant to the extension officer."),
    "wilt": (["wilt", "drying plant", "plants die", "plants are dying", "dying"],
        "**Wilting plants:** if the soil is dry, water early in the morning. If the soil is wet and plants still wilt, suspect root "
        "rot or bacterial wilt. Pull out sick plants, do not compost them, improve drainage and change the crop family next season."),
    "pest": (["pest", "insect", "aphid", "whitefly", "bugs", "pesticide", "spray"],
        "**Pests:** find out which insect it is before spraying. Remove badly attacked leaves, keep weeds down, rotate crops and "
        "protect helpful insects. If you must spray, use only a registered product, follow its label, wear protection and respect "
        "the waiting days before harvest. The extension officer can identify the pest."),
    "disease": (["disease", "fungus", "blight", "mildew", "spots", "rot"],
        "**Plant disease:** remove sick leaves, water the soil and not the leaves, leave space between plants and do not work in the "
        "field when leaves are wet. Use clean seed and rotate crops. Show a sick plant to the extension officer to know the cause."),
    "fertiliser": (["fertiliser", "fertilizer", "manure", "compost", "npk", "urea"],
        "**Feeding the soil:** test the soil first if you can; the right amount depends on it. Use well-rotted manure or compost, "
        "put fertiliser near the plant but not touching it, and give nitrogen in two or more small parts, not before heavy rain."),
    "soil": (["soil", "acid", "ph", "land preparation"],
        "**Soil:** take small samples from 10 places, mix them and ask the district agriculture office about a soil test. Keep the "
        "ground covered with mulch, add compost each season, rotate with beans or groundnuts, and make ridges across the slope."),
    "storage": (["store", "storing", "weevil", "aflatoxin", "after harvest", "post-harvest", "mould"],
        "**Storing grain:** dry it well on a clean sheet, not on soil; a dry maize grain cracks when you bite it. Clean the store, "
        "use airtight bags, keep them off the floor and away from walls, and check often. Never eat or feed mouldy grain."),
    "borehole": (["borehole", "well", "drill", "groundwater"],
        "**Borehole:** first ask for a groundwater survey, then a licensed driller. After drilling ask for a pumping test: it tells "
        "how many m³ an hour the hole gives. Put that number in 'Does my water source give enough?'. Ask the water office about a permit."),
    "livestock": (["cow", "cattle", "goat", "chicken", "poultry", "pig", "livestock", "animal"],
        "**Animals:** clean water every day, dry housing, vaccination on time and separating sick animals prevent most losses. If an "
        "animal stops eating, has diarrhoea or several fall sick together, call a vet quickly."),
    "market": (["sell", "market", "buyer", "profit"],
        "**Selling:** ask at least three buyers for price, quality and quantity before planting. Vegetables ready when others have "
        "none usually sell better, which is the advantage of dry-season irrigation. Write down all costs to know your real profit."),
}
EXAMPLES = ["How much water do I need?", "What does it cost?", "How do I stop erosion?",
            "What about strong wind?", "What about climate change?"]


def _has(word: str, q: str) -> bool:
    return re.search(r"(?<![a-z])" + re.escape(word), q) is not None


def topic_of(question: str) -> str | None:
    q = question.lower()
    score = {t: sum(len(w.split()) for w in words if _has(w, q)) for t, words in TOPICS.items()}
    adv = {t: sum(len(w.split()) for w in words if _has(w, q)) for t, (words, _) in ADVICE.items()}
    top = max(adv, key=adv.get)
    if adv[top] and adv[top] >= max(score.values()):
        return top
    best = max(score, key=score.get)          # on a tie the first topic in the list wins
    return best if score[best] else None


def read_details(question: str) -> dict:
    """Crop and field size written in the question."""
    q = question.lower()
    out = {}
    for w, crop in CROP_WORDS.items():
        if re.search(r"(?<![a-z])" + w + r"(s|es)?(?![a-z])", q):
            out["crop"] = crop
            break
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(hectares?|ha|acres?)(?![a-z])", q)
    if m:
        v = float(m.group(1).replace(",", "."))
        v = v * 0.4047 if m.group(2).startswith("acre") else v
        if 0 < v <= 10000:
            out["area_ha"] = round(v, 2)
    return out


def _join(months: list[str]) -> str:
    return ", ".join(months) if months else "none"


def answer(question: str, ctx: dict) -> str:
    """ctx: lat, clim, risk (rows), inputs (PumpInputs), season (function returning text)."""
    det = read_details(question)
    inp = replace(ctx["inputs"], **det)
    topic = topic_of(question) or ("water" if "area_ha" in det else None)
    risk = ctx["risk"]
    if topic is None:
        return ("I don't know that one. I can answer about **rain, dry months, planting time, water need, "
                "pump and panels, cost, diesel, heat, heavy rain, this season, erosion, wind, drought, climate change, pests, diseases, soil, fertiliser, "
                "storage, boreholes, animals and selling**. "
                "Example: *How much water for 2 hectares of maize?*")
    if topic in ADVICE:
        return ADVICE[topic][1]
    if topic == "season":
        return ctx["season"]()
    if topic in ("erosion", "wind", "climate", "drought"):
        kind = {"drought": "dry"}.get(topic, topic)
        word = {"erosion": "Soil erosion", "wind": "Wind 20", "climate": "Climate models"}.get(topic)
        fact = next((x for x in ctx.get("hazards", "").split("\n") if word and x.startswith(word)), "")
        title, steps = hz.ACTIONS[kind]
        return (fact + ".\n\n" if fact else "") + f"**{title}: what to do**\n\n" + "\n".join("- " + x for x in steps)
    if topic == "trust":
        return ("Climate numbers come from NASA satellites and weather models, averaged over squares of about "
                "55 km, so your farm can be wetter or drier. Crop water uses the FAO-56 method. Use this to plan "
                "and compare. Before buying, check local rain records, measure your water source and get supplier quotes.")
    if topic == "dry":
        dry = [r["month"] for r in risk if "Dry" in r["water_risk"]]
        low = min(risk, key=lambda r: r["rain_mm"])
        if not dry:
            return f"No month is normally very dry here. The least rain is in {low['month']}, about {low['rain_mm']} mm."
        return (f"Dry months (less than {fc.DRY_MM:.0f} mm of rain): **{_join(dry)}**. The driest is "
                f"**{low['month']}**, about {low['rain_mm']} mm. Crops need irrigation in these months.")
    if topic == "plant":
        ok = [r["rain_mm"] >= 0.5 * r["crop_water_ET0_mm"] and r["rain_mm"] >= fc.DRY_MM for r in risk]
        starts = [risk[i]["month"] for i in range(12) if ok[i] and not ok[i - 1]]
        if not starts:
            return "Rain here does not show one clear start month. Follow local advice for planting dates."
        return (f"In a normal year, rain becomes enough for crops from about **{' and '.join(starts)}**. "
                "Wait for the real rains and follow your local agriculture officer; a single early storm can be a false start.")
    if topic == "heat":
        hot = [r["month"] for r in risk if "High" in r["heat_risk"]]
        top = max(risk, key=lambda r: r["avg_max_temp_C"])
        return (f"The hottest month is **{top['month']}**: afternoons average {top['avg_max_temp_C']} °C. "
                f"Months with high heat risk: {_join(hot)}. Try not to have crops flowering then; mulch and shade help.")
    if topic == "flood":
        wet = [r["month"] for r in risk if "Heavy" in r["water_risk"]]
        return (f"Months with heavy rain (over {fc.HEAVY_MM:.0f} mm): **{_join(wet)}**. Keep drains open, protect "
                "slopes and watch for fungal disease. This does not show if your own field floods; ask people who live there.")

    p = fc.size_pump(ctx["lat"], ctx["clim"], inp)
    what = f"{inp.area_ha:g} ha of {inp.crop.split(' (')[0].lower()}, {_join(inp.months)}"
    if not p["needed"]:
        return f"For {what}: normal rain covers the crop, so no irrigation is needed."
    if topic == "method":
        rows = [(m, fc.size_pump(ctx["lat"], ctx["clim"], replace(inp, method=m))["water_m3_day"]) for m in fc.METHODS]
        return (f"For {what}, water needed per day in the hardest month: "
                + "; ".join(f"**{m}** {v:.0f} m³" for m, v in rows) + ". Drip uses the least.")
    if topic == "water":
        return (f"For {what}: up to **{p['water_m3_day']:.0f} m³ a day** ({p['water_m3_day'] * 1000:,.0f} litres) "
                f"with {inp.method.lower()}, in {p['design_month']}, the hardest month.")
    if topic == "pump":
        return (f"For {what}, lifting water {inp.head_m:g} m with {inp.method.lower()}: **{p['pv_kwp']:.1f} kWp of "
                f"solar panels**, a **{p['pump_kw']:.1f} kW pump** and {p['tank_m3']:.0f} m³ of water storage.")
    if topic == "diesel":
        d, s = p["diesel_total_usd"], p["solar_total_usd"]
        return (f"For {what}, over {p['years']} years: solar about **USD {s:,}**, fuel pump about **USD {d:,}**. "
                f"The fuel pump would burn about {p['diesel_litres_season']:,} litres each season. "
                f"This uses a fuel price of USD {inp.diesel_price:g} per litre and example equipment prices; "
                "put in your local prices to be sure.")
    return (f"For {what}: panels, pump and water storage come to about **USD {p['capex']['Total']:,}** with the prices "
            "entered on this page. Drip pipes, borehole, transport and installation are extra. Ask local suppliers for quotes.")
