"""Crop inputs and Bill of Quantities (BOQ): from planting to harvest.

Pure functions, no UI. Quantities are typical per-hectare values for East and Southern Africa
(open field, good practice), scaled to the farmer's area. Prices are starting values in USD:
the app lets the user change every rate. Products are named by type and active ingredient,
not brand. Always follow the product label and the local agronomist.
"""
from __future__ import annotations

import calendar
import datetime as dt
import math
from dataclasses import dataclass

from farm_climate import CROPS as KC, DAYS, METHODS, MONTHS, effective_rain, month_et0

SPRAY_L_PER_HA = 400       # knapsack spray volume per hectare
TANK_L = 20                # one knapsack


@dataclass(frozen=True)
class Item:
    cat: str        # Seed, Soil, Fertiliser, Crop protection, Materials, Labour
    name: str
    qty_ha: float   # per application
    unit: str
    rate: float     # USD per unit
    days: tuple     # days after planting for each application (negative = before planting)
    note: str = ""


@dataclass(frozen=True)
class CropBook:
    name: str
    kc_key: str
    season_days: int
    yield_t_ha: float
    price_kg: float
    spacing: str
    items: tuple


def _sprays(start: int, every: int, n: int) -> tuple:
    return tuple(start + every * i for i in range(n))


LABOUR = "Labour"
BOOK = {b.name: b for b in [
    CropBook("Irish potatoes", "Irish potatoes", 110, 20.0, 0.30, "75 cm × 30 cm (about 44,000 plants/ha)", (
        Item("Seed", "Certified seed potatoes (35–55 mm)", 2000, "kg", 0.45, (0,), "Sprouted, healthy seed from a registered multiplier."),
        Item("Soil", "Farmyard manure / compost", 20000, "kg", 0.01, (-14,), "Mix into the soil 2 weeks before planting."),
        Item("Fertiliser", "NPK 17-17-17", 300, "kg", 0.90, (0,), "In the planting furrow, cover with soil before placing seed."),
        Item("Fertiliser", "Urea (46% N)", 100, "kg", 0.80, (35,), "Top dressing at first hilling, then cover with soil."),
        Item("Crop protection", "Fungicide: mancozeb 80% WP (late blight)", 2.5, "kg", 8.0, _sprays(30, 10, 6), "Protective spray every 7–10 days in rainy weather."),
        Item("Crop protection", "Fungicide: metalaxyl + mancozeb (systemic)", 2.5, "kg", 14.0, (45, 65), "When blight pressure is high; do not use more than 3 times a season."),
        Item("Crop protection", "Insecticide: lambda-cyhalothrin 5% EC (aphids, tuber moth)", 0.4, "L", 20.0, (40, 70), "Only if pests are seen."),
        Item("Materials", "Harvest bags (50 kg)", 400, "bags", 0.30, (110,), "About 1 bag per 50 kg of harvest."),
        Item(LABOUR, "Land preparation and ridging", 40, "person-days", 2.0, (-10,)),
        Item(LABOUR, "Planting and fertiliser", 25, "person-days", 2.0, (0,)),
        Item(LABOUR, "Weeding and hilling (2 times)", 35, "person-days", 2.0, (25, 45)),
        Item(LABOUR, "Spraying", 12, "person-days", 2.0, (30,)),
        Item(LABOUR, "Harvest, sorting and bagging", 40, "person-days", 2.0, (110,)),
    )),
    CropBook("Maize (hybrid)", "Maize", 120, 5.0, 0.30, "75 cm × 25 cm, 1 seed per hole (about 53,000 plants/ha)", (
        Item("Seed", "Hybrid maize seed", 25, "kg", 2.50, (0,), "Certified seed; buy new seed every season."),
        Item("Soil", "Farmyard manure / compost", 10000, "kg", 0.01, (-14,)),
        Item("Fertiliser", "DAP (18-46-0)", 100, "kg", 0.95, (0,), "In the planting hole, not touching the seed."),
        Item("Fertiliser", "Urea (46% N)", 100, "kg", 0.80, (35,), "Top dressing at knee height, after weeding, on moist soil."),
        Item("Crop protection", "Insecticide: emamectin benzoate 5% (fall armyworm)", 0.4, "L/kg", 25.0, (20, 35), "Spray into the funnel early morning when worms are seen."),
        Item("Materials", "Harvest bags (50 kg)", 100, "bags", 0.30, (120,)),
        Item("Materials", "Hermetic storage bags", 20, "bags", 2.50, (125,), "Stops weevils without chemicals."),
        Item(LABOUR, "Land preparation", 30, "person-days", 2.0, (-10,)),
        Item(LABOUR, "Planting and fertiliser", 15, "person-days", 2.0, (0,)),
        Item(LABOUR, "Weeding (2 times) and top dressing", 30, "person-days", 2.0, (21, 40)),
        Item(LABOUR, "Spraying", 6, "person-days", 2.0, (20,)),
        Item(LABOUR, "Harvest, drying and shelling", 30, "person-days", 2.0, (120,)),
    )),
    CropBook("Beans (bush)", "Beans", 90, 1.5, 0.90, "40 cm × 10 cm, 1 seed per hole (about 250,000 plants/ha)", (
        Item("Seed", "Improved bean seed", 100, "kg", 1.20, (0,)),
        Item("Soil", "Farmyard manure / compost", 10000, "kg", 0.01, (-14,)),
        Item("Fertiliser", "DAP (18-46-0)", 100, "kg", 0.95, (0,), "Beans fix their own nitrogen; phosphorus helps roots."),
        Item("Crop protection", "Fungicide: mancozeb 80% WP (leaf spots)", 2.0, "kg", 8.0, _sprays(25, 14, 3)),
        Item("Crop protection", "Insecticide: lambda-cyhalothrin 5% EC (bean fly, aphids)", 0.4, "L", 20.0, (14,), "Only if pests are seen."),
        Item("Materials", "Harvest bags (50 kg)", 30, "bags", 0.30, (90,)),
        Item(LABOUR, "Land preparation", 30, "person-days", 2.0, (-10,)),
        Item(LABOUR, "Planting", 15, "person-days", 2.0, (0,)),
        Item(LABOUR, "Weeding (2 times)", 25, "person-days", 2.0, (20, 40)),
        Item(LABOUR, "Spraying", 5, "person-days", 2.0, (25,)),
        Item(LABOUR, "Harvest, drying and threshing", 20, "person-days", 2.0, (90,)),
    )),
    CropBook("Tomato (open field)", "Vegetables (tomato, cabbage, onion)", 120, 25.0, 0.40,
             "100 cm × 50 cm, staked (about 20,000 plants/ha)", (
        Item("Seed", "Hybrid tomato seed", 0.15, "kg", 1500.0, (-30,), "Raise seedlings in trays; plant out after 4 weeks."),
        Item("Seed", "Seedling trays and substrate", 120, "trays", 1.5, (-30,)),
        Item("Soil", "Farmyard manure / compost", 20000, "kg", 0.01, (-14,)),
        Item("Fertiliser", "NPK 17-17-17", 300, "kg", 0.90, (0,)),
        Item("Fertiliser", "CAN (26% N, with calcium)", 100, "kg", 0.80, (30, 60), "Calcium helps stop blossom-end rot."),
        Item("Crop protection", "Fungicide: mancozeb 80% WP (blight)", 2.5, "kg", 8.0, _sprays(14, 10, 8)),
        Item("Crop protection", "Fungicide: metalaxyl + mancozeb (systemic)", 2.5, "kg", 14.0, (45, 75, 95)),
        Item("Crop protection", "Insecticide: abamectin 1.8% EC (Tuta absoluta, mites)", 0.5, "L", 25.0, _sprays(20, 14, 4), "Rotate with a different insecticide group; use pheromone traps."),
        Item("Crop protection", "Pheromone traps for Tuta absoluta", 20, "traps", 3.0, (7,)),
        Item("Materials", "Stakes (1.5–2 m)", 20000, "pieces", 0.05, (14,)),
        Item("Materials", "Twine", 20, "kg", 3.0, (14,)),
        Item("Materials", "Harvest crates", 100, "crates", 4.0, (75,)),
        Item(LABOUR, "Nursery and land preparation", 50, "person-days", 2.0, (-20,)),
        Item(LABOUR, "Transplanting and fertiliser", 30, "person-days", 2.0, (0,)),
        Item(LABOUR, "Staking, pruning, weeding", 70, "person-days", 2.0, (14, 40, 70)),
        Item(LABOUR, "Spraying", 25, "person-days", 2.0, (14,)),
        Item(LABOUR, "Harvest and grading", 75, "person-days", 2.0, (75,)),
    )),
    CropBook("Cabbage", "Vegetables (tomato, cabbage, onion)", 100, 30.0, 0.15, "60 cm × 45 cm (about 37,000 plants/ha)", (
        Item("Seed", "Hybrid cabbage seed", 0.3, "kg", 300.0, (-30,), "Nursery for 4–5 weeks."),
        Item("Soil", "Farmyard manure / compost", 20000, "kg", 0.01, (-14,)),
        Item("Fertiliser", "NPK 17-17-17", 250, "kg", 0.90, (0,)),
        Item("Fertiliser", "CAN (26% N)", 150, "kg", 0.80, (30,)),
        Item("Crop protection", "Insecticide: Bacillus thuringiensis or spinosad (diamondback moth)", 0.5, "L/kg", 25.0, _sprays(20, 14, 4)),
        Item("Crop protection", "Fungicide: copper oxychloride (black rot)", 2.0, "kg", 7.0, (40, 60)),
        Item("Materials", "Harvest bags / nets", 300, "bags", 0.30, (100,)),
        Item(LABOUR, "Nursery and land preparation", 40, "person-days", 2.0, (-20,)),
        Item(LABOUR, "Transplanting and fertiliser", 25, "person-days", 2.0, (0,)),
        Item(LABOUR, "Weeding (2 times)", 30, "person-days", 2.0, (25, 50)),
        Item(LABOUR, "Spraying", 15, "person-days", 2.0, (20,)),
        Item(LABOUR, "Harvest", 40, "person-days", 2.0, (100,)),
    )),
    CropBook("Onion (bulb)", "Vegetables (tomato, cabbage, onion)", 120, 20.0, 0.40, "30 cm × 10 cm (about 330,000 plants/ha)", (
        Item("Seed", "Onion seed (hybrid or improved)", 4, "kg", 80.0, (-45,), "Nursery for 6 weeks."),
        Item("Soil", "Farmyard manure / compost", 15000, "kg", 0.01, (-14,)),
        Item("Fertiliser", "NPK 17-17-17", 250, "kg", 0.90, (0,)),
        Item("Fertiliser", "CAN (26% N)", 150, "kg", 0.80, (30, 55)),
        Item("Crop protection", "Fungicide: mancozeb 80% WP (purple blotch, downy mildew)", 2.5, "kg", 8.0, _sprays(30, 14, 4)),
        Item("Crop protection", "Insecticide: spinosad or abamectin (thrips)", 0.5, "L", 25.0, (35, 55, 75)),
        Item("Materials", "Onion net bags (25 kg)", 800, "bags", 0.20, (120,)),
        Item(LABOUR, "Nursery and land preparation", 40, "person-days", 2.0, (-30,)),
        Item(LABOUR, "Transplanting", 50, "person-days", 2.0, (0,)),
        Item(LABOUR, "Weeding (3 times)", 60, "person-days", 2.0, (20, 45, 70)),
        Item(LABOUR, "Spraying", 15, "person-days", 2.0, (30,)),
        Item(LABOUR, "Harvest, curing and bagging", 40, "person-days", 2.0, (120,)),
    )),
    CropBook("Carrot", "Vegetables (tomato, cabbage, onion)", 100, 20.0, 0.25, "30 cm rows, thinned to 5 cm", (
        Item("Seed", "Carrot seed", 4, "kg", 40.0, (0,)),
        Item("Soil", "Farmyard manure / compost (well rotted)", 15000, "kg", 0.01, (-21,), "Fresh manure makes forked roots."),
        Item("Fertiliser", "NPK 17-17-17", 200, "kg", 0.90, (0,)),
        Item("Fertiliser", "CAN (26% N)", 100, "kg", 0.80, (35,)),
        Item("Crop protection", "Insecticide: lambda-cyhalothrin 5% EC (aphids)", 0.4, "L", 20.0, (40,), "Only if pests are seen."),
        Item("Materials", "Harvest bags (50 kg)", 400, "bags", 0.30, (100,)),
        Item(LABOUR, "Land preparation (fine seedbed)", 40, "person-days", 2.0, (-10,)),
        Item(LABOUR, "Sowing", 15, "person-days", 2.0, (0,)),
        Item(LABOUR, "Thinning and weeding", 50, "person-days", 2.0, (21, 45)),
        Item(LABOUR, "Harvest and washing", 45, "person-days", 2.0, (100,)),
    )),
    CropBook("Sweet potatoes", "Sweet potatoes", 120, 15.0, 0.20, "100 cm ridges, vines every 30 cm (about 33,000/ha)", (
        Item("Seed", "Clean vine cuttings (30 cm)", 33000, "cuttings", 0.005, (0,), "From a clean, virus-free multiplier."),
        Item("Soil", "Farmyard manure / compost", 5000, "kg", 0.01, (-14,)),
        Item("Fertiliser", "NPK 17-17-17", 150, "kg", 0.90, (0,)),
        Item("Crop protection", "Insecticide: lambda-cyhalothrin 5% EC (weevils)", 0.4, "L", 20.0, (60,), "Hill up soil to close cracks: fewer weevils."),
        Item("Materials", "Harvest bags (50 kg)", 300, "bags", 0.30, (120,)),
        Item(LABOUR, "Land preparation and ridging", 45, "person-days", 2.0, (-10,)),
        Item(LABOUR, "Planting vines", 20, "person-days", 2.0, (0,)),
        Item(LABOUR, "Weeding and re-ridging", 30, "person-days", 2.0, (30, 60)),
        Item(LABOUR, "Harvest", 30, "person-days", 2.0, (120,)),
    )),
    CropBook("Rice (lowland, transplanted)", "Rice", 150, 6.0, 0.45, "20 cm × 20 cm, 2–3 seedlings per hill", (
        Item("Seed", "Improved rice seed", 40, "kg", 1.00, (-25,), "Nursery bed for 3–4 weeks."),
        Item("Fertiliser", "DAP (18-46-0)", 100, "kg", 0.95, (0,), "Before transplanting, mixed into the puddled soil."),
        Item("Fertiliser", "Urea (46% N)", 50, "kg", 0.80, (21, 50), "Drain the field a little, spread, then re-flood after 2 days."),
        Item("Crop protection", "Fungicide: tricyclazole 75% WP (rice blast)", 0.5, "kg", 30.0, (60,), "Only if blast spots appear."),
        Item("Crop protection", "Insecticide: chlorantraniliprole (stem borer)", 0.15, "L", 120.0, (40,), "Only if dead hearts are seen."),
        Item("Materials", "Harvest bags (50 kg)", 120, "bags", 0.30, (150,)),
        Item(LABOUR, "Land preparation and puddling", 40, "person-days", 2.0, (-10,)),
        Item(LABOUR, "Nursery and transplanting", 50, "person-days", 2.0, (-25, 0)),
        Item(LABOUR, "Weeding (2 times)", 40, "person-days", 2.0, (20, 45)),
        Item(LABOUR, "Bird scaring", 20, "person-days", 2.0, (110,)),
        Item(LABOUR, "Harvest, threshing and drying", 40, "person-days", 2.0, (150,)),
    )),
    CropBook("Soybeans", "Soya beans", 110, 2.0, 0.60, "45 cm × 5 cm (about 440,000 plants/ha)", (
        Item("Seed", "Improved soybean seed", 70, "kg", 1.20, (0,)),
        Item("Seed", "Rhizobium inoculant (for soybean)", 0.5, "kg", 10.0, (0,), "Mix with seed in the shade just before planting: free nitrogen."),
        Item("Fertiliser", "DAP (18-46-0)", 100, "kg", 0.95, (0,)),
        Item("Crop protection", "Insecticide: lambda-cyhalothrin 5% EC (pod pests)", 0.4, "L", 20.0, (55,), "Only if pests are seen."),
        Item("Materials", "Harvest bags (50 kg)", 40, "bags", 0.30, (110,)),
        Item(LABOUR, "Land preparation", 30, "person-days", 2.0, (-10,)),
        Item(LABOUR, "Planting", 15, "person-days", 2.0, (0,)),
        Item(LABOUR, "Weeding (2 times)", 25, "person-days", 2.0, (20, 40)),
        Item(LABOUR, "Harvest and threshing", 20, "person-days", 2.0, (110,)),
    )),
    CropBook("Sorghum", "Sorghum", 120, 3.0, 0.35, "60 cm × 20 cm (about 85,000 plants/ha)", (
        Item("Seed", "Improved sorghum seed", 10, "kg", 1.50, (0,)),
        Item("Soil", "Farmyard manure / compost", 5000, "kg", 0.01, (-14,)),
        Item("Fertiliser", "DAP (18-46-0)", 75, "kg", 0.95, (0,)),
        Item("Fertiliser", "Urea (46% N)", 50, "kg", 0.80, (30,)),
        Item("Crop protection", "Insecticide: lambda-cyhalothrin 5% EC (stem borer)", 0.4, "L", 20.0, (25,), "Only if pests are seen."),
        Item("Materials", "Harvest bags (50 kg)", 60, "bags", 0.30, (120,)),
        Item(LABOUR, "Land preparation", 30, "person-days", 2.0, (-10,)),
        Item(LABOUR, "Planting and thinning", 15, "person-days", 2.0, (0,)),
        Item(LABOUR, "Weeding (2 times)", 25, "person-days", 2.0, (20, 40)),
        Item(LABOUR, "Bird scaring", 20, "person-days", 2.0, (90,)),
        Item(LABOUR, "Harvest and threshing", 25, "person-days", 2.0, (120,)),
    )),
    CropBook("Wheat", "Beans", 120, 3.0, 0.45, "20 cm rows, drilled", (
        Item("Seed", "Improved wheat seed", 120, "kg", 0.80, (0,)),
        Item("Fertiliser", "DAP (18-46-0)", 100, "kg", 0.95, (0,)),
        Item("Fertiliser", "Urea (46% N)", 75, "kg", 0.80, (30,)),
        Item("Crop protection", "Fungicide: tebuconazole 250 EC (rust)", 0.5, "L", 25.0, (50, 70), "When rust spots appear on leaves."),
        Item("Materials", "Harvest bags (50 kg)", 60, "bags", 0.30, (120,)),
        Item(LABOUR, "Land preparation", 35, "person-days", 2.0, (-10,)),
        Item(LABOUR, "Sowing and fertiliser", 10, "person-days", 2.0, (0,)),
        Item(LABOUR, "Weeding", 20, "person-days", 2.0, (25,)),
        Item(LABOUR, "Harvest and threshing", 35, "person-days", 2.0, (120,)),
    )),
    CropBook("Cassava", "Cassava", 365, 20.0, 0.12, "1 m × 1 m (10,000 plants/ha)", (
        Item("Seed", "Clean cassava cuttings (25 cm)", 10000, "cuttings", 0.02, (0,), "Disease-free (mosaic, brown streak) from a certified multiplier."),
        Item("Soil", "Farmyard manure / compost", 5000, "kg", 0.01, (-14,)),
        Item("Fertiliser", "NPK 17-17-17", 200, "kg", 0.90, (30,)),
        Item("Materials", "Harvest bags (50 kg)", 400, "bags", 0.30, (365,)),
        Item(LABOUR, "Land preparation", 40, "person-days", 2.0, (-10,)),
        Item(LABOUR, "Planting", 15, "person-days", 2.0, (0,)),
        Item(LABOUR, "Weeding (3 times)", 45, "person-days", 2.0, (30, 75, 120)),
        Item(LABOUR, "Harvest", 40, "person-days", 2.0, (365,)),
    )),
    CropBook("Groundnuts", "Groundnuts", 120, 2.0, 1.00, "45 cm × 15 cm (about 150,000 plants/ha)", (
        Item("Seed", "Shelled groundnut seed", 100, "kg", 2.00, (0,)),
        Item("Fertiliser", "DAP (18-46-0)", 75, "kg", 0.95, (0,)),
        Item("Fertiliser", "Gypsum (calcium)", 200, "kg", 0.15, (40,), "At flowering: gives full pods."),
        Item("Crop protection", "Fungicide: chlorothalonil 75% WP (leaf spot)", 2.0, "kg", 10.0, (45, 65)),
        Item("Materials", "Harvest bags (50 kg)", 50, "bags", 0.30, (120,)),
        Item(LABOUR, "Land preparation", 30, "person-days", 2.0, (-10,)),
        Item(LABOUR, "Planting", 20, "person-days", 2.0, (0,)),
        Item(LABOUR, "Weeding and earthing up", 30, "person-days", 2.0, (20, 40)),
        Item(LABOUR, "Harvest, drying and plucking", 45, "person-days", 2.0, (120,)),
    )),
    CropBook("Garden peas", "Beans", 90, 4.0, 0.80, "45 cm × 5 cm, staked", (
        Item("Seed", "Garden pea seed", 100, "kg", 2.00, (0,)),
        Item("Soil", "Farmyard manure / compost", 10000, "kg", 0.01, (-14,)),
        Item("Fertiliser", "DAP (18-46-0)", 100, "kg", 0.95, (0,)),
        Item("Crop protection", "Fungicide: wettable sulphur 80% (powdery mildew)", 2.5, "kg", 4.0, (40, 55)),
        Item("Materials", "Sticks for support", 10000, "sticks", 0.02, (21,)),
        Item("Materials", "Harvest bags / crates", 80, "bags", 0.30, (65,)),
        Item(LABOUR, "Land preparation", 30, "person-days", 2.0, (-10,)),
        Item(LABOUR, "Planting and staking", 30, "person-days", 2.0, (0, 21)),
        Item(LABOUR, "Weeding", 20, "person-days", 2.0, (20,)),
        Item(LABOUR, "Picking (many times)", 60, "person-days", 2.0, (65,)),
    )),
    CropBook("Kale (sukuma wiki)", "Vegetables (tomato, cabbage, onion)", 120, 30.0, 0.15,
             "60 cm × 45 cm; pick leaves every week from about day 45", (
        Item("Seed", "Kale seed", 0.5, "kg", 60.0, (-30,), "Nursery for 4 weeks."),
        Item("Soil", "Farmyard manure / compost", 20000, "kg", 0.01, (-14,)),
        Item("Fertiliser", "NPK 17-17-17", 200, "kg", 0.90, (0,)),
        Item("Fertiliser", "CAN (26% N)", 100, "kg", 0.80, (30, 60, 90), "Small doses keep new leaves coming."),
        Item("Crop protection", "Insecticide: Bacillus thuringiensis or spinosad (caterpillars, aphids)", 0.5, "L/kg", 25.0, _sprays(25, 21, 4)),
        Item("Materials", "Harvest bags", 300, "bags", 0.30, (45,)),
        Item(LABOUR, "Nursery and land preparation", 35, "person-days", 2.0, (-20,)),
        Item(LABOUR, "Transplanting", 20, "person-days", 2.0, (0,)),
        Item(LABOUR, "Weeding and top dressing", 30, "person-days", 2.0, (25, 60)),
        Item(LABOUR, "Picking leaves (weekly)", 80, "person-days", 2.0, (45,)),
    )),
    CropBook("Sweet pepper (open field)", "Vegetables (tomato, cabbage, onion)", 120, 15.0, 0.60, "60 cm × 45 cm (about 37,000 plants/ha)", (
        Item("Seed", "Hybrid sweet pepper seed", 0.25, "kg", 1200.0, (-40,), "Nursery for 5–6 weeks."),
        Item("Seed", "Seedling trays and substrate", 150, "trays", 1.5, (-40,)),
        Item("Soil", "Farmyard manure / compost", 20000, "kg", 0.01, (-14,)),
        Item("Fertiliser", "NPK 17-17-17", 300, "kg", 0.90, (0,)),
        Item("Fertiliser", "CAN (26% N, with calcium)", 100, "kg", 0.80, (30, 60)),
        Item("Crop protection", "Fungicide: mancozeb 80% WP (leaf spots, blight)", 2.5, "kg", 8.0, _sprays(20, 14, 5)),
        Item("Crop protection", "Insecticide: abamectin 1.8% EC (mites, thrips)", 0.5, "L", 25.0, _sprays(25, 21, 4)),
        Item("Materials", "Harvest crates", 80, "crates", 4.0, (75,)),
        Item(LABOUR, "Nursery and land preparation", 45, "person-days", 2.0, (-30,)),
        Item(LABOUR, "Transplanting and fertiliser", 25, "person-days", 2.0, (0,)),
        Item(LABOUR, "Weeding and staking", 40, "person-days", 2.0, (20, 50)),
        Item(LABOUR, "Spraying", 20, "person-days", 2.0, (20,)),
        Item(LABOUR, "Harvest and grading", 50, "person-days", 2.0, (75,)),
    )),
    CropBook("Watermelon", "Vegetables (tomato, cabbage, onion)", 90, 30.0, 0.20, "2 m × 1 m (5,000 plants/ha)", (
        Item("Seed", "Hybrid watermelon seed", 1.0, "kg", 200.0, (0,)),
        Item("Soil", "Farmyard manure / compost", 10000, "kg", 0.01, (-14,)),
        Item("Fertiliser", "NPK 17-17-17", 250, "kg", 0.90, (0,)),
        Item("Fertiliser", "CAN (26% N)", 100, "kg", 0.80, (30,)),
        Item("Crop protection", "Fungicide: mancozeb 80% WP (leaf diseases)", 2.5, "kg", 8.0, (30, 45, 60)),
        Item("Crop protection", "Insecticide: lambda-cyhalothrin 5% EC (aphids, beetles)", 0.4, "L", 20.0, (20, 40)),
        Item(LABOUR, "Land preparation and holes", 30, "person-days", 2.0, (-10,)),
        Item(LABOUR, "Planting", 10, "person-days", 2.0, (0,)),
        Item(LABOUR, "Weeding and vine training", 25, "person-days", 2.0, (20, 40)),
        Item(LABOUR, "Harvest and loading", 25, "person-days", 2.0, (85,)),
    )),
]}

LIME = Item("Soil", "Agricultural lime (acid soil)", 2500, "kg", 0.05, (-30,), "Spread 4 weeks before planting if soil pH is below 5.5.")
NUTRIENTS = {"NPK 17-17-17": (17, 17, 17), "DAP (18-46-0)": (18, 46, 0), "Urea (46% N)": (46, 0, 0),
             "CAN (26% N, with calcium)": (26, 0, 0), "CAN (26% N)": (26, 0, 0), "Gypsum (calcium)": (0, 0, 0)}


def item_key(it: Item) -> str:
    return f"{it.cat}|{it.name}"


def boq(crop: str, area_m2: float, plant: dt.date, clim: dict | None, lat: float, method: str = "Drip",
        acid_soil: bool = False, rates: dict | None = None, water_rate: float = 0.0,
        yield_t_ha: float | None = None, price_kg: float | None = None) -> dict:
    b = BOOK[crop]
    ha = area_m2 / 10000
    rates = rates or {}
    items = list(b.items) + ([LIME] if acid_soil else [])
    rows, schedule = [], []
    for it in items:
        n = len(it.days) if it.cat != LABOUR else 1        # labour qty is the total for that job
        qty = it.qty_ha * ha * n
        qty = math.ceil(qty) if it.unit in ("bags", "pieces", "traps", "crates", "trays", "cuttings", "sticks") \
            else round(qty, 2)
        rate = rates.get(item_key(it), it.rate)
        buy = ""
        if it.unit == "kg" and it.cat in ("Fertiliser", "Soil") and "manure" not in it.name.lower():
            buy = f"{math.ceil(qty / 50)} bag(s) of 50 kg" if qty >= 25 else f"{qty:g} kg loose"
        rows.append({"Category": it.cat, "Item": it.name, "Quantity": qty, "Unit": it.unit, "Rate (USD)": rate,
                     "Amount (USD)": round(qty * rate, 2), "To buy": buy, "When": _when(it.days), "Note": it.note})
        if it.cat == LABOUR:
            for d in it.days:
                schedule.append({"day": d, "date": plant + dt.timedelta(days=d), "category": LABOUR,
                                 "task": it.name, "amount": f"about {_fmt(qty / len(it.days))} person-days"})
            continue
        for d in it.days:
            per = it.qty_ha * ha
            line = {"day": d, "date": plant + dt.timedelta(days=d), "category": it.cat,
                    "task": it.name, "amount": f"{_fmt(per)} {it.unit}"}
            if it.cat == "Crop protection" and it.unit in ("kg", "L", "L/kg"):
                tanks = max(1, math.ceil(SPRAY_L_PER_HA * ha / TANK_L))
                per_tank = per / tanks * 1000
                line["amount"] += f" ({tanks} knapsacks of {TANK_L} L, about {per_tank:.0f} {'g' if it.unit == 'kg' else 'ml'} per knapsack)"
            schedule.append(line)
    schedule.append({"day": b.season_days, "date": plant + dt.timedelta(days=b.season_days), "category": "Harvest",
                     "task": "Harvest starts", "amount": ""})
    schedule.sort(key=lambda r: r["day"])

    water = _water(b, area_m2, plant, clim, lat, method) if clim else None
    if water and water["total_m3"] and water_rate:
        rows.append({"Category": "Water", "Item": f"Irrigation water ({method.lower()})", "Quantity": water["total_m3"],
                     "Unit": "m³", "Rate (USD)": water_rate, "Amount (USD)": round(water["total_m3"] * water_rate, 2),
                     "To buy": "", "When": "dry weeks", "Note": "Own source: put the pumping cost per m³."})

    total = round(sum(r["Amount (USD)"] for r in rows), 2)
    by_cat: dict[str, float] = {}
    for r in rows:
        by_cat[r["Category"]] = round(by_cat.get(r["Category"], 0) + r["Amount (USD)"], 2)
    yt = b.yield_t_ha if yield_t_ha is None else yield_t_ha
    pk = b.price_kg if price_kg is None else price_kg
    harvest_kg = yt * 1000 * ha
    income = harvest_kg * pk
    n = p = k = 0.0
    for r in rows:
        if r["Item"] in NUTRIENTS:
            a, bb, c = NUTRIENTS[r["Item"]]
            n += r["Quantity"] * a / 100
            p += r["Quantity"] * bb / 100
            k += r["Quantity"] * c / 100
    return {"crop": b, "area_m2": area_m2, "plant": plant, "harvest": plant + dt.timedelta(days=b.season_days),
            "rows": rows, "schedule": schedule, "water": water, "total": total, "by_cat": by_cat,
            "harvest_kg": round(harvest_kg), "income": round(income), "profit": round(income - total),
            "cost_per_kg": round(total / harvest_kg, 3) if harvest_kg else None,
            "nutrients_kg": {"N": round(n, 1), "P₂O₅": round(p, 1), "K₂O": round(k, 1)},
            "labour_days": round(sum(r["Quantity"] for r in rows if r["Category"] == LABOUR), 1)}


def _water(b: CropBook, area_m2: float, plant: dt.date, clim: dict, lat: float, method: str) -> dict:
    """Irrigation water month by month during the season (crop factor grows from 0.5 to full, then falls)."""
    kc_mid = KC.get(b.kc_key, 1.1)
    eff = METHODS.get(method, 0.9)
    months, day, total, rain_total = [], 0, 0.0, 0.0
    d = plant
    while day < b.season_days:
        i = d.month - 1
        month_len = calendar.monthrange(d.year, d.month)[1]        # 29 days in February of leap years
        days_here = min(month_len - d.day + 1, b.season_days - day)
        frac = (day + days_here / 2) / b.season_days
        kc = 0.5 + (kc_mid - 0.5) * min(1, frac / 0.4) if frac < 0.75 else kc_mid - (kc_mid - 0.7) * (frac - 0.75) / 0.25
        et0 = month_et0(clim, lat, i) * days_here / DAYS[i]
        rain = effective_rain(clim["rain_mm"][i]) * days_here / DAYS[i]
        need_mm = max(et0 * kc - rain, 0)
        m3 = need_mm * area_m2 / 1000 / eff
        months.append({"month": MONTHS[i].title(), "days": days_here, "crop_water_mm": round(et0 * kc),
                       "useful_rain_mm": round(rain), "irrigation_m3": round(m3, 1)})
        total += m3
        rain_total += rain
        day += days_here
        d = d + dt.timedelta(days=days_here)
    peak = max(months, key=lambda r: r["irrigation_m3"] / r["days"])
    return {"months": months, "total_m3": round(total, 1), "peak_day_m3": round(peak["irrigation_m3"] / peak["days"], 2),
            "peak_month": peak["month"], "method": method}


def _when(days: tuple) -> str:
    def one(d):
        return f"{-d} days before planting" if d < 0 else ("at planting" if d == 0 else f"day {d}")
    if len(days) <= 3:
        return ", ".join(one(d) for d in days)
    return f"{one(days[0])}, then every {days[1] - days[0]} days ({len(days)} times)"


def _fmt(x: float) -> str:
    return f"{x:,.0f}" if x >= 100 else f"{x:,.2f}".rstrip("0").rstrip(".")


SAFETY = [
    "Read and follow the label of every product: dose, waiting days before harvest, and protective clothing.",
    "Wear gloves, boots, a mask and long sleeves when spraying; do not spray in wind or before rain.",
    "Respect the pre-harvest interval on the label before you harvest and sell.",
    "Keep chemicals locked away from children, food and water sources; never reuse empty containers.",
    "Rotate products from different groups so pests do not become resistant.",
    "Spray only when needed: check the crop twice a week; use traps, clean seed and crop rotation first.",
    "Test the soil when you can: the right fertiliser for your soil saves money.",
]
