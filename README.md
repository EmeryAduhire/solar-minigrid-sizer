# ☀️ Solar Mini-Grid Sizer

A free web tool to size an off-grid solar system or a village mini-grid in minutes:
load estimation, PV array, battery bank, inverter, capital cost and levelised cost of energy (LCOE).
Solar data comes automatically from **NASA POWER** for any location in the world.

Built by **Emery ADUHIRE**, civil engineer (Rwanda) – a personal project, using only public data.
**Live app: https://solar-minigrid-sizer.streamlit.app** · Code: https://github.com/EmeryAduhire/solar-minigrid-sizer

## What it does
1. **Site:** enter latitude/longitude → downloads monthly peak sun hours from NASA POWER and picks the worst month for design.
2. **Customers & loads:** number of households, shops, schools, health centres, mills; editable appliance lists.
3. **Sizing:**
   - PV (kWp) = design energy ÷ (battery × inverter efficiency) ÷ (peak sun hours × performance ratio)
   - Battery (kWh) = design energy × days of autonomy ÷ (depth of discharge × inverter efficiency)
   - Inverter (kW) = connected load × coincidence factor × growth × margin
4. **Cost:** PV, battery, inverter, balance of system → capital cost and LCOE (with battery replacement and discounting).
5. **Daily simulation:** hour-by-hour solar production, village demand and battery charge; a slider tests cloudy days and shows any energy not supplied.
6. **Month by month:** usable solar energy vs demand for each month (NASA data), with shortfall warnings.
7. **Solar vs diesel:** 20-year cost comparison, litres of diesel avoided and tonnes of CO₂ saved.
8. **Rwanda district presets** and help tips on every input, so non-experts can use it.
9. **Report:** download an Excel file (summary, loads, costs, daily simulation, monthly balance, solar vs diesel).

## Example – sample village near Huye, Rwanda
80 basic + 20 medium households, 5 shops, 1 school, 1 health centre → 49 kWh/day →
**19.8 kWp PV (36 × 550 W), 118 kWh battery, 7.5 kW inverter, ≈ USD 50,000, ≈ USD 0.42/kWh.**

## Run it
```
pip install -r requirements.txt
streamlit run app.py
```

## Limits
Pre-feasibility sizing only (indicative costs and typical loads). Detailed design should check
hourly load profiles, cable sizing, protection and local supplier quotes.

## Next ideas
- Distribution network length and cable cost from a village map
- PDF report
- Kinyarwanda / French interface
- Put online (Streamlit Community Cloud) and publish on GitHub

## Water for a farm
Choose the farm screen at the top: district or Google Maps position, crop, field size and water lift give the water need, solar pump size, cost estimate, PDF page and season outlook. The question helper answers only from calculated numbers.
Direct link: https://solar-minigrid-sizer.streamlit.app/?for=farm&place=Mangochi
Malawi and Rwanda district climate is stored in `climate_cache.json` (refresh with `python build_climate_cache.py`).

### Map, AI and districts page
- Satellite, terrain and street map: draw or upload parcels (GeoJSON/KML), land height, nearby rivers, wells, roads.
- Water calendar and 7-day forecast (Open-Meteo, non-commercial free use).
- Districts and projects page for Malawi: compare districts and budget an irrigation programme. Link: `?for=gov`
- Optional AI answers: add `[ai]` with `key` to the Streamlit secrets (see farm_ai.py). Never put the key in this repository.

### Water calculator and weather risks
- Start page for all of Malawi (`?for=malawi`): touch a district to open its farm plan.
- Water calculator (`?for=water`): type a problem in words or choose a formula (canals, irrigation, runoff, evaporation, infiltration, groundwater, watersheds). The app shows every step.
- Farm page: 16-day alerts, wind, erosion score, climate models to 2050, and what to do.
- `build_hazard_cache.py` refreshes the stored wind and climate data. Open-Meteo is free for non-commercial use only.

### Where to find water (Malawi)
- Farm page: nearest river, lake, dam, spring and well, the chance of underground water, and the irrigation type that fits. All are marked on the map.
- `malawi_water.json.gz`: © OpenStreetMap contributors, [ODbL](https://opendatacommons.org/licenses/odbl/). Many small rivers and wells are missing.
- `malawi_groundwater.png`: simplified and recoloured from British Geological Survey, Africa Groundwater Atlas Country Hydrogeology Maps, © UKRI, shared under [CC BY-SA](https://creativecommons.org/licenses/by-sa/3.0/). A very general map, not for choosing a drilling point.
- `build_water_places.py` makes both files.
