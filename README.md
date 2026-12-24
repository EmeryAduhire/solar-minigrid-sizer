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
9. **Farm businesses:** choose a village, a farm business or cooperative, or both. Farm customers: milk cooling centre, cold room, irrigation pump, agro-processing workshop, crop dryer, grain mill.
10. **Management and money plan:** price per kWh, grant, loan, staff and bill collection → cash each year for 20 years (with battery and inverter replacement), the price that pays all costs, the price that keeps cash above zero, monthly bill per customer, who does what, maintenance calendar and risks.
11. **Report:** download a PDF (design, money plan, bills, management plan) or an Excel file (all tables).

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

## Dashboard and look

- **Dashboard** (`dashboard.py`, opens first): numbers of the farms you may see, country map (NDVI, drought, rain, erosion, heat, temperature, crop fit), short advice from the forecast, crop suitability, climate risk, farm performance, market price, alerts, farms and sustainability. A card without data says so; nothing is invented. Search box, country and language, alerts bell and sign-in are at the top. **Create project** and **Activate project** are under them.
- **Country NDVI** (`ndvi.py`): NASA MODIS MOD13Q1/MYD13Q1, 250 m, the newest good pixel of the last four 16-day pictures. The app looks for newer pictures once a day in the background; `python ndvi.py` renews the saved files `ndvi_rwanda.json.gz` and `ndvi_malawi.json.gz`. A sector value is the average of everything in it: forest, crops, grass and towns.
- **Look** (`design.py`, `.streamlit/config.toml`): colours, cards, rings, small charts and the title (`NAME`). `pic_*.webp` are decorative pictures cut from the design picture Emery supplied.

## Insight maps (`?for=risk`, also on the dashboard)

Every sector or area gets the four answers: **what is happening, where, why it matters, what to do next**. Touch a place on the map and the panel beside it shows them with all its numbers.

- `insight.py`: the measured numbers and the fixed rules that turn them into words (`READINGS`), the list of places to check first, and `impact()`: change of the project places minus change of similar places, with the usual size of such differences. No AI writes these words.
- `map_view.py`: all layers in two groups (monitoring, climate risk), each with kind (observed, forecast, estimate), date, source and limits in `INFO`, and the map page itself.
- `risk_tab.py`: the page, in five parts: map, what needs attention, one place, project impact, download.
- Data: `countries/watch_<code>.json.gz`, made by `build_watch.py`: greenness of the newest 40 days against the same weeks of five years, water in the plants (MODIS band 7 index), rain of three months against 2016–2025 (CHIRPS v3), land under water at times (JRC Global Surface Water 1984–2020). The archive has no MODIS pictures for October to mid-November 2025, so that year is left out.
- **Corrected on 23 December:** big countries are read at a lower detail, where the server averages pixels. NASA's quality bits are wrong after averaging, so the cloud mask of the first Malawi map was partly wrong. The app now uses NASA's pixel reliability, which stays true (0.005 NDVI of difference in a check against full detail).

### Countries

Rwanda, Malawi, Kenya, Uganda, Tanzania, Burundi, Ethiopia, South Sudan, Somalia, Djibouti and Eritrea: 3,371 areas. The country box is at the top of every page. To add one: names in `areas.py` (`CODES`, `SHORT`, `WHO`, `KIND`), `build_countries.py` (`LEVELS`), `build_risk_data.py` (`BOXES`, `HDX`), `places.py` (`FIRST`, `MONEY`), then run in this order: `build_risk_data.py files`, `build_countries.py`, `build_risk_data.py rain soil height temperature`, `build_risk_areas.py`, `ndvi.py <country>`, `build_watch.py plants`, `water`, `join`, `districts`, `build_prices.py`, `build_climate_cache.py`.
Boundaries come from UN OCHA; the names and lines are not a statement about the status of any place. Abyei and the Ilemi Triangle, listed apart by the UN, are left out.

## Menu, projects, business plan, measuring and AI chat

- **Home and menu** (`menu.py`): the app opens on Home with one card per group; the same groups are on the left. Long pages are split into tabs. To add a page: one line in `GROUPS` and its screen in `app.py`.
- **Excel and PDF beside the results** (`downloads.py`): BOQ, farm water, greenhouse, electricity, business plan, measuring, risk maps, districts and water calculator show a "📊 Download Excel" button next to the numbers. Each crop plan in Farm management has its own BOQ in Excel. Full records of a farm or cooperative are in their Reports section. For a new page: `downloads.buttons(key, name, downloads.excel({"Sheet": table}), pdf)`.
- **My projects** (`?for=projects`, `workspace.py`): choose a project or make a new one at the top of every page. Each project keeps its own place, budgets, plans, drawings and AI chats; the open one is saved before another opens. Signed in: kept in the account (`app_projects`, `data.kind = "workspace"`, no new SQL). Not signed in: kept during the visit; download the project file to keep it. Farm books and cooperatives stay on their own pages.
- **Profit or loss?** (`?for=plan`, `plan_calc.py`, `plan_tab.py`): what you sell and pay → income or loss, a bad season (price and harvest 20 % lower, costs 10 % higher), lowest price that pays the costs, money in hand each month, 8 short lessons and a quiz. The first numbers are typical values to change.
- **Measure on the map** (`?for=measure`, `measure_map.py`): draw a field or a line and see m², hectares, acres, border and distance at once; GeoJSON and KML download. The BOQ and greenhouse pages can also take their size from a drawing. For planning, not for land titles.
- **AI centre** (`?for=ai`, `ai_centre.py`; the thinking is in `copilot.py`, fixed rules without AI):
  - **Risk radar**: eight parts of the open farm (weather, water, plants, soil and flood, work, inputs, money, rotation), each with what, where, why and what to do next. A part without data says so. A signed-in person can check all their farms at once.
  - **What if**: rain, heat, price and cost sliders on the farm's own crop plans. Rain-fed crops lose harvest by FAO's yield response (Irrigation and Drainage Paper 56, table 24); watered crops need more water.
  - **Weekly report**: first things, tasks, water, purchases, weather and money; as PDF, Excel and WhatsApp text. Made when the page is opened, not sent by itself.
  - **Farm answers without AI**, and for AI answers a check that marks every number that is not in the farm data. Names of farms, plots and people are not sent to the AI: plots become PLOT1, PLOT2…
- **Ask** (`ai_chat.py`): a chat about any subject, with photos and options (short or detailed answer, kind of helper, use of the project's numbers). No limit of questions per person. A safety stop of 2,000 AI answers a day for the whole app can be changed with `per_day` under `[ai]` in the secrets; Google's own limits for the key still apply. Without a key the built-in helper answers.

## Farm management (`?for=manage`)
Run a whole farm, cooperative or agri-business in twenty sections: dashboard with alerts (late and coming tasks, stock to buy, weather risks for planned tasks, forecast hazards, bad rotations); business plan and goals; plots drawn on the map (area, height and slope estimate) and seasons (Rwanda A/B/C); crop plans that create the BOQ, task calendar and stock list automatically; tasks and workers (assign, status, productivity); stock (purchases, use, low-stock; a finished task takes its input out of stock); money (expenses, income, planned vs actual budget, gross and net profit); water and climate (rain-fed planting months, weekly irrigation corrected with the 16-day forecast, drought/flood/erosion plans, agroforestry); harvest (expected vs actual, post-harvest losses); reports (season comparison, PDF and Excel). All money is in the farm's own currency.
A farm is saved as a farm file (.json, works without an account) or, when signed in, in the account (`app_projects`, `data.kind = "farm_book"`). A DEMO farm with clearly marked example data shows how it works. Engine: `farm_mgmt.py`; page: `manage_tab.py`; PDF: `manage_pdf.py`.

**Records that give advice** (engine `farm_records.py`, page `records_tab.py`; fixed rules, no AI):
- **🚿 Water log**: water given in litres, jerrycans, m³ or pump hours, against the need of the crop in the last 14 days. "Rain was enough" covers seven days. The need is an average year (FAO-56, NASA POWER), not a measurement.
- **📋 Field check**: five questions for a plot, then what was found, why it matters and what to do. One button makes the tasks; a finding goes away when its task is done. Plots nobody looked at for 14 days are listed.
- **🏅 Farm score**: 0–100, the plain average of up to eight parts (work, checks, water, rotation, soil, money, harvest, records). A part without records is not counted, and with fewer than four parts there is no score. Not a certificate and not a credit rating.
- **🗺️ Files for other programs** (Reports): a zip with every table as CSV and the drawn plots as GeoJSON and KML. Names and phone numbers of people are left out unless the person asks for them.

The two new lists `watering` and `inspections` live in the farm book. Old farm books open as before, and the database does not change.

### Database, roles and sharing (Stage 1)
Run `supabase_setup.sql`, then `supabase_farm_management.sql` in Supabase (SQL Editor). The full farm stays in `app_projects`; the database function `save_farm()` saves it and refreshes 16 tables (plots, plans, tasks, stock, money, harvests…) in one transaction. Before that SQL is run, farms still save as before, only without totals. If somebody else saved the farm after you opened it, nothing is overwritten.

| Role | Can do |
|---|---|
| Farmer (also old "user" accounts) | Own farms; share a farm by email |
| Agronomist | Also change farms shared with them |
| Cooperative manager | Also keep a cooperative, read shared farms and see their totals |
| Institution | Totals only, for groups of 5 or more farm owners, no names |
| Admin | Approve people, give the roles above, see all totals |
| Owner | Everything, also admins and owners |

Code: `farm_tables.py` (rows, rights, totals), `store.py`, `auth.py`, `projects.py`. Tests: `pip install pytest`, then `python -m pytest tests`.

### 📍 Districts, sectors and areas (Stage 3)
- Every farm in a country of the app can carry its official sector (Rwanda) or area such as a Traditional Authority (Malawi): found from the drawn plots, or chosen from the list in 🗺️ Plots & seasons. A choice by hand is never overwritten.
- 📊 Totals shows farms by sector or area, with a district filter and a map. Institutions only see groups of at least 5 farm owners, and never enough to find a hidden group by subtracting.
- Boundaries: National Institute of Statistics of Rwanda (NISR), 2018, and World Food Programme (WFP), 2025, published by UN OCHA on [data.humdata.org](https://data.humdata.org) under CC BY-IGO; simplified. For planning, not for legal limits.
- Code: `areas.py`, data `areas.json.gz`, made by `build_areas.py`.

### 🌍 Country and 🌐 language
- The country box at the top of every page decides the districts, pages, starting currency and totals. It follows the place when a link, a saved farm position or a pasted position is in the other country.
- English and French. Links: `?lang=fr`. All texts are in `translations.csv` (columns en, fr, rw); a text without a translation is shown in English. All pages, the PDF reports and the Excel files are in French; the water calculator reads and explains problems in English. What is saved stays in English words behind the screen, so one farm can be opened in both languages. The French was not checked by a second person. The Kinyarwanda column is an unchecked draft and is not shown.

### 📍 Site & people
- Use the phone's position for a farm, open directions in Google Maps, check in and out on site.
- Privacy: a position is read only when the person presses the button. A check-in can be read by that person and the farm's owner only, is kept for 30 days and can be deleted by the person. Workers need an approved account and the farm must be shared with them. A phone position is not proof of work.
- Code: `site_people.py`; no new SQL.

### 🤝 Cooperative (`?for=coop`, Stage 2)
Member list, what members planted, harvest estimate, inputs received and given out, produce delivered, member accounts, PDF and Excel report. Works as a file without an account; the Cooperative manager role saves it in the account (`app_projects`, `data.kind = "cooperative"`; no new SQL). A member's own farm counts only when the farmer shares it with the manager, and it replaces what the cooperative wrote for that member. The PDF has no names unless asked. People can fill in "My profile" (table `farmer_profiles`). Do not store ID numbers. Code: `coop.py`, `coop_tab.py`, `coop_pdf.py`.

**After uploading new files: reboot the app** (share.streamlit.io → ⋮ → Reboot), because the server can keep old modules in memory.

### 🛰️ Satellite monitoring (inside Farm management)
For each drawn plot (or a 100 m square around the farm point): Sentinel-2 L2A images from Microsoft Planetary Computer (free, no key). The index statistics are computed on Planetary Computer's servers for the plot polygon, so no GIS library is needed. Only pixels that the Sentinel-2 scene classification marks as vegetation, bare soil or water are used (clouds, shadows and haze are left out); images with less than 60% of the field clear are skipped. The +1000 offset of processing baseline 04.00+ (since 25 Jan 2022) is removed.
Shows NDVI (green cover), NDMI (leaf moisture, Gao's NDWI) and NDWI (open water, McFeeters) over time; the same time of year in up to 3 earlier years; two dates side by side as 10 m NDVI or natural-colour pictures on the map; and a reading split into **observation** (measured numbers) and **interpretation** (possible causes to check in the field). Readings can be saved to the farm's monitoring record (dashboard alert, PDF, Excel). The first run for a field takes about 30-90 s, then results are cached for 12 hours. Code: `satellite.py`, `satellite_tab.py`.

The Satellite section has four parts: **Now** (above), and:

- **Two dates:** a change map. Every 10 m pixel seen without cloud on both dates is compared; a change counts from 0.15 NDVI. Harvest or another crop also changes the colour, and the page says so.
- **Since 2000:** green cover per year from Landsat 5, 7, 8 and 9 (30 m pixels, up to 4 clearest images a year, about one minute the first time). Landsat 5 and 7 are corrected to Landsat 8 (Roy et al. 2016). A trend is named only when a Mann-Kendall test supports it (p < 0.05), the total change is at least 0.05 and the years since 2013 go the same way. It is a sign to check, not proof of degradation.
- **Land cover:** ESA WorldCover 2021 (10 m) around the field; about 3 of 4 pixels are right.

**Whole farm** (Farm management, Overview): every plot on one map with its colour (act now, look at it, no warning), crop, work, water, last satellite reading, height, slope and soil, plus the weather and climate risk around it. It uses only what is saved in the other sections. Code: `satellite_land.py`, `farm_twin.py`.
Not yet: Landsat, pixel-by-pixel change maps, land-cover maps, district-wide maps.

### 🩺 Plant doctor (inside Farm management)
Photo check: the photo is reduced and re-saved without metadata (no GPS), then Google Gemini lists up to 4 **possible** causes (disease, pest, nutrient, water/weather) with its own confidence (capped at 90%, at 50% for poor photos), the signs it sees, a field check to confirm, and non-chemical actions first. Any dose the AI writes is removed ("see the label"). Symptom check (no AI): tick what you see for 18+ crops; a built-in key of about 30 common East African problems ranks possible causes. Reports are saved with plot, crop, method and status (Suspected / Confirmed by expert / Ruled out), shown on a farm map, in dashboard alerts, the PDF and Excel. Code: `plant_doctor.py`, `doctor_tab.py`.

## Crop inputs and BOQ (`?for=boq`)
Choose a crop (18 crops: Irish potatoes, hybrid maize, beans, tomato, cabbage, onion, carrot, sweet potatoes, lowland rice, soybeans, sorghum, wheat, cassava, groundnuts, garden peas, kale, sweet pepper, watermelon), field size, planting date and watering. The app lists everything until harvest: seed, manure, lime (acid soil), fertiliser (with bags to buy and N-P-K given), fungicides and insecticides (by active ingredient, with grams or ml per 20-litre knapsack), materials, labour and irrigation water from NASA climate data. Output: a priced Bill of Quantities, a dated task calendar, water by month, profit and cost per kg, in any currency, as PDF or Excel. Every price can be changed. Typical good-practice quantities only: follow product labels and the local agronomist.

## Greenhouse planner (`?for=greenhouse`)
For farmers, agri-companies, cooperatives and governments. Choose a place and greenhouse type (local wood, steel tunnel, multi-span):
- **Best crops here:** 9 hybrid greenhouse crops (tomato, sweet pepper, cucumber, strawberry, lettuce, French beans, melon, herbs, seedling nursery) ranked by climate fit (too hot / too cold months inside) and profit.
- **Water:** monthly need with drip under plastic, rain from the roof, tank size, litres per kg vs open field.
- **Electricity:** pump, fertigation, fans and misting (optional), sensors, lights, optional solar cold room → solar panels and battery.
- **Money:** build cost, yearly costs, income, profit, payback.
- **Climate and food:** water and land saved, diesel and CO₂ avoided, jobs, people fed.
- **Programme:** totals for many greenhouses with a grant share (for governments, NGOs, companies).
- **PDF report** (3 pages). All yields and prices are typical values that users change to local figures.

## Water for a farm
Choose the farm screen at the top: district or Google Maps position, crop, field size and water lift give the water need, solar pump size, cost estimate, PDF page and season outlook. The question helper answers only from calculated numbers.
Direct link: https://solar-minigrid-sizer.streamlit.app/?for=farm&place=Mangochi
Malawi and Rwanda district climate is stored in `climate_cache.json` (`python build_climate_cache.py` adds missing places, `--all` refreshes every place).

### Map, AI and districts page
- Satellite, terrain and street map: draw or upload parcels (GeoJSON/KML), land height, nearby rivers, wells, roads.
- Water calendar and 7-day forecast (Open-Meteo, non-commercial free use).
- Districts and projects page for Malawi: compare districts and budget an irrigation programme. Link: `?for=gov`
- Optional AI answers: add `[ai]` with `key` to the Streamlit secrets (see farm_ai.py). Never put the key in this repository.
  Answers stream word by word, ask the model to think less and stay short, and the same question with the same farm numbers is answered instantly from memory (no quota used).

### Water calculator and weather risks
- Start page for all of Malawi (`?for=malawi`): touch a district to open its farm plan.
- Irrigation design (`?for=design`, `irrigation*.py`): drip, sprinkler or furrow for one rectangular field: soil water, blocks, pipes, pressure outlet by outlet, pump, solar panels, checks with what to do, plan (PNG, DXF), quantities, PDF and Excel with every step. A preliminary design: a licensed engineer must check and sign it before construction.
- Terrain and catchment (`?for=terrain`, `terrain*.py`, `flood.py`, `gis_files.py`): touch a river; border, size, slopes, contour lines, longest way, design rain, flood, reservoir and wall, maps with legend, north arrow and scale. PDF, Excel, Shapefile, GeoPackage and GeoTIFF; own height files (GeoTIFF) can be used. Heights: Terrain Tiles on AWS (Mapzen, SRTM and other public sources). Preliminary, not for construction.
- Canals and roads (`?for=works`, `works*.py`, `earthwork.py`, `canal.py`): draw a line or load survey points (CSV) or a height file; long section, cross-sections, cut and fill, mass curve, canal size, drop structures, streams that cross and their pipes, quantities, cost with your own prices. PDF, Excel, CSV for the field, DXF, Shapefile, GeoPackage. Preliminary, not for construction.
- Programme and donor report (`?for=programme`, `programme*.py`): places, activities, budget, payments, results, field visits (form on the phone or Excel without internet), photos, what needs attention, greenness against similar places, donor report as PDF and Excel, Shapefile and GeoPackage. People are only counted; private data is refused.
- Countries side by side (`?for=countries`, `observatory*.py`): 11 countries with 14 numbers, one map, one crop everywhere, places like yours, completeness of the data, PDF and Excel.
- My organisation (`?for=org`, `customers*.py`): people with roles, shared projects, plan, quotations and invoices. The app takes no payment.
- Account and safety (`?for=safety`, `security.py`, `safety_tab.py`): two-step sign-in, new password, events, backup (`backup.py`), launch list. Load test on the own computer: `python load_test.py http://localhost:8601 5 20`.
- Crop water need everywhere: average of FAO-56 Penman-Monteith and Hargreaves from NASA POWER data. How it was compared with a second source: section 11 of the plan document.
- Water calculator (`?for=water`): type a problem in words or choose a formula (canals, irrigation, runoff, evaporation, infiltration, groundwater, watersheds). The app shows every step.
- Farm page: 16-day alerts, wind, erosion score, climate models to 2050, and what to do.
- `build_hazard_cache.py` refreshes the stored wind and climate data. Open-Meteo is free for non-commercial use only.

### Where to find water (Malawi)
- Farm page: nearest river, lake, dam, spring and well, the chance of underground water, and the irrigation type that fits. All are marked on the map.
- `malawi_water.json.gz`: © OpenStreetMap contributors, [ODbL](https://opendatacommons.org/licenses/odbl/). Many small rivers and wells are missing.
- `malawi_groundwater.png`: simplified and recoloured from British Geological Survey, Africa Groundwater Atlas Country Hydrogeology Maps, © UKRI, shared under [CC BY-SA](https://creativecommons.org/licenses/by-sa/3.0/). A very general map, not for choosing a drilling point.
- `build_water_places.py` makes both files.

## Market and nature (stages 7 and 8)
- **Market prices** (`?for=prices`) and **Buy and sell** (`?for=market`): prices of the World Food Programme (CC BY-IGO); `build_prices.py` renews them.
- **Farm management → Nature**: trees, soil work and an impact report. Carbon is an estimate with a range (IPCC Tier 1), not a carbon credit.

## Risk and crop maps (stage 5)

Page "🗺️ Risk and crop maps" (`?for=risk`), for the 416 sectors of Rwanda and 432 areas of Malawi:

- **Risk:** drought (rain of the driest year in ten), heavy rain (wettest month), soil erosion (score from rain, soil and slope for a row crop without protection) and heat (average afternoon of the hottest month). The limits of the colours are shown on the page and stand in `risk_maps.py`.
- **Crops:** 23 crops with the FAO Ecocrop limits for temperature, rain and soil pH; the weakest of the three decides. The page also says what limits the crop and the best planting month.
- **One place:** all numbers, rain by month, crops from best to worst, first actions. Excel download with the sources.

| Data | Source | Detail | Licence |
|---|---|---|---|
| Rain 2016–2025 | CHIRPS v3.0, Climate Hazards Center, UC Santa Barbara | about 5 km | public domain |
| Temperature 2016–2025 | NASA POWER daily data | about 55 km, moved to the height of the area (estimate) | free |
| Height and slope | Terrain Tiles on AWS (SRTM and others) | about 76 m | public data, see registry.opendata.aws/terrain-tiles |
| Soil | SoilGrids 2.0, ISRIC | read at about 1 km (estimate from a model) | CC BY 4.0 |
| Crop limits | FAO Ecocrop (table of OpenCLIM/ecocrop) | – | – |

To make the data again: `python build_risk_data.py` (about 100 MB, into a folder next to the project; the rain server allows few requests, run it again if some months are missing), then `python build_risk_areas.py`.

Not in these maps: river floods (the EU JRC flood maps were offline on 22 December 2026), soil depth and drainage, bananas (the FAO limits do not fit the East African highland banana).

## Correction of 22 December 2026: crop water need

Until this date the app read `T2M_MAX` and `T2M_MIN` from NASA's **monthly** file as the average afternoon and night. They are the hottest and the coldest **single day** of the month, so water need, pumps, panels and costs came out too high. The app now averages NASA's **daily** data. For one hectare of vegetables with drip, the daily water falls by 13–30 % depending on the district. Reports made before this date should be made again. The greenhouse page still uses the hottest day and the coldest night on purpose.

## Licence

The code is open source under the [MIT licence](LICENSE): anyone may use, change and share it, and must keep the copyright notice.

The data files are **not** covered by the MIT licence. They belong to their owners and keep their own terms, named in the sections above, for example:

- Boundaries (UN OCHA) and food prices (World Food Programme): CC BY-IGO
- Rivers, wells and other places (OpenStreetMap contributors): ODbL
- Groundwater map (British Geological Survey, UKRI): CC BY-SA
- Soil (SoilGrids, ISRIC), land cover (ESA WorldCover) and weather (Open-Meteo): CC BY 4.0

If you share the data again, name the source and follow its terms.
