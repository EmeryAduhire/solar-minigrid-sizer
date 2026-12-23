# AgriClimate Intelligence: audit and staged integration plan

Version 2, 22 December 2026. App audited: the **Solar & Farm Planner** (folder `Solar_MiniGrid_Sizer`). The live site
solar-minigrid-sizer.streamlit.app runs stages 0 to 6 and the Excel buttons (22 December).

**From 23 December 2026 the plan for the commercial product is in `ENTERPRISE_AUDIT_AND_PLAN.md`** (three pillars, eight phases, database migration, risks). This file stays as the record of stages 0 to 8.

Goal: a professional, scalable agricultural intelligence platform (GIS, remote sensing, AI, climate science, farm
management and analytics) for farmers, cooperatives, agri-businesses, government and NGOs, Rwanda first.
Method: keep what works, add one stage at a time, test each stage before the next one starts.

---

## 1. Technology stack (now)

| Layer | Today | Keep? |
|---|---|---|
| Screens + server | Streamlit 1.53 (Python), one app with modes (`?for=farm / manage / boq / greenhouse / water / gov / malawi`) | Keep for now (see §5) |
| Science engines | Pure Python modules, no UI (listed in §2) | Keep: reusable by any future API |
| Maps | Folium / Leaflet via streamlit-folium, Esri imagery, OpenStreetMap | Keep |
| Charts / reports | Streamlit charts, matplotlib PDF, openpyxl Excel | Keep |
| Storage | Supabase Postgres via REST (`app_users`, `app_projects` with a JSON field); local JSON when no Supabase | Farm tables added (stage 1) |
| Accounts | Email + password (PBKDF2), owner approval, lockout, 6 roles | Password reset still missing |
| AI | Google Gemini free tier (text and photos), built-in fallbacks without AI | Keep |
| Hosting | Streamlit Community Cloud, from GitHub `EmeryAduhire/solar-minigrid-sizer` | Keep; git is not installed on this computer |

Size: 40 Python files, about 9,500 lines.

## 2. Modules and their state

| Module | Files | State |
|---|---|---|
| Irrigation water and solar pump | `farm_tab.py`, `farm_climate.py`, `sizing.py`, `simulation.py`, `farm_map.py` | ✅ online |
| Village / agri-business mini-grid + money plan | `app.py`, `management.py`, `minigrid_pdf.py` | ✅ (money plan local only) |
| Climate hazards, forecast, season outlook | `hazards.py`, `hazard_tab.py`, `ai_outlook.py` | ✅ online |
| Water calculator (engineering problems) | `hydro.py`, `water_tab.py` | ✅ online |
| District page, Malawi water points | `gov_tab.py`, `malawi_tab.py`, `water_places.py` | ✅ online |
| AI farm assistant (streaming answers) | `farm_ai.py`, `farm_assistant.py` | ✅ streaming local only |
| Greenhouse planner | `greenhouse*.py` | ✅ local |
| Crop inputs and BOQ (18 crops) | `crop_inputs.py`, `crops_tab.py`, `crops_pdf.py` | ✅ local |
| **Farm management** (plan, plots, seasons, crops, tasks, workers, stock, money, water, harvest, reports) | `farm_mgmt.py`, `manage_tab.py`, `manage_pdf.py` | ✅ local, tested |
| **Satellite monitoring** (Sentinel-2 NDVI / NDMI / NDWI per plot) | `satellite.py`, `satellite_tab.py` | ✅ local, tested with real images |
| **Plant doctor** (photo AI + symptom key, records, farm map) | `plant_doctor.py`, `doctor_tab.py` | ✅ local; symptom check tested in the browser; photo AI tested with simulated replies only (no AI key on this computer) |

## 3. Requirements compared with what exists

✅ done · 🟡 partly · ❌ missing

| Requirement (from the master prompts) | State | What exists / what is missing |
|---|---|---|
| Farmer registration and profiles, language, history | ❌ | Only app accounts. Needs `farmer_profiles` (stage 2). |
| Farms, drawn boundaries, area, elevation, slope, water nearby | 🟡 | Plots drawn in Farm management with area, height, slope estimate; nearby water in the water page. Saved inside a farm file, not in spatial tables. |
| Crop management, seasons, rotation, intercropping | 🟡 | Crop plans, Rwanda seasons A/B/C, rotation check. Intercropping advice not yet. |
| Weather: current, forecast, history, alerts | 🟡 | 16-day forecast, history, hazard alerts, weather checks for planned tasks. No "current conditions" card; alerts only in the app (no SMS/email). |
| Climate: drought/flood/heat/erosion, trends, projections, calendar | 🟡 | Per point. **No risk maps over districts/sectors.** |
| Satellite NDVI/NDWI, history, stress | 🟡 | Sentinel-2 per plot, change maps, Landsat since 2000 and land cover done. Missing: district maps. |
| Soil records (measured / estimated / external) | ❌ | Only "acid soil" tick. |
| Irrigation intelligence | ✅ | FAO-56 crop water, weekly schedule corrected by forecast. Soil moisture: not available from a reliable free source per field. |
| AI assistant, 3 languages | 🟡 | Answers in the language of the question. Screens English only. |
| Disease photos with confidence, records, map | 🟡 | Done for one farm. Cross-farm disease map needs the database. |
| Marketplace, market prices | ❌ | Needs a verified price source and user listings. |
| Farm finance, budgets, planned vs actual | ✅ | In Farm management. |
| Farm management (tasks, workers, stock, harvest, reports) | ✅ | In Farm management. |
| Cooperatives | ❌ | Members, member farms, input distribution, collective harvest. |
| Sustainability, trees, carbon | ❌ | Only agroforestry advice. |
| Digital farm twin | 🟡 | Parts exist (plots, crops, weather, satellite, records); no single combined page yet. |
| Crop suitability and land intelligence | 🟡 | Rain-fed planting windows per crop; greenhouse climate fit. No suitability maps. |
| Institutional dashboard and command centre | 🟡 | District page exists; no aggregated farm statistics (needs database). |
| Rwanda districts and sectors, Malawi districts and areas | ✅ | Official boundaries, every farm can carry its sector or area (stage 3). |
| Offline collection | ❌ | The farm file works without an account but needs internet to open the app. |
| Role-based access | ✅ | Farmer, agronomist, cooperative manager, institution, admin, owner (stage 1). |
| Automated tests, logging, backups, API docs | 🟡 | 156 automated tests; logs are print lines; Supabase backups depend on the plan. |

## 4. Technical weaknesses (to fix before scaling)

1. ✅ *Fixed in stage 0.* **Not online.** About two weeks of work (BOQ, greenhouse, management, satellite, plant doctor, faster AI) exists only on this computer. Git is not installed, so publishing means uploading files by hand or installing git.
2. ✅ *Fixed in stage 0.* **No automated tests.** Every check so far was a one-off script.
3. ✅ *Fixed in stage 1.* **Farm data is one JSON document per farm.** Fine for one farm; impossible to total across farms for cooperatives or government.
4. **Sign-in**: ✅ wrong passwords are limited; still no password reset and no check that an email really belongs to the person.
5. ✅ *Fixed in stage 1.* **Roles**: only owner / user.
6. **AI limits** are counted in memory (reset when the app restarts).
7. ✅ *Fixed in stage 0.* **Backup folders** `.backup_20Dec2026` and `_v2` are inside the project and could be uploaded.
8. **Satellite first run is slow** (30-90 s per field); later runs come from a 12-hour cache.
9. **Demo data**: the DEMO farm and the sample village are labelled, and this must stay so everywhere.
10. **Prices** in the BOQ are typical values in code; they should come from an editable price list per country.

## 5. Architecture decision

**Keep Streamlit + the Python engines now; add Supabase Postgres with PostGIS as the real database.**
- All science is already in UI-free modules, so a FastAPI service and a React/Next.js front end can reuse it later without rewriting the calculations.
- **Move to FastAPI + React when one of these happens:** more than a few hundred daily users, a partner needs an API, offline mobile use becomes essential, or a funder pays for a mobile app. Not before: a rewrite now would stop all progress for months.
- Large files (photos, images) go to Supabase Storage (object storage), never into database fields. Today photos are not stored at all.

## 6. External data and services

| Service | Used for | Key / account | Cost / limits | Status |
|---|---|---|---|---|
| NASA POWER | Climate history, solar | none | free | in use |
| Open-Meteo | Forecast, archive, CMIP6, elevation | none | free for non-commercial; commercial plan if the app earns money | in use |
| Microsoft Planetary Computer | Sentinel-2 images and statistics | none | free | in use |
| Google Gemini | AI answers and photos | your key in Streamlit Secrets | free tier with daily limit | in use |
| OpenStreetMap Overpass | Nearby rivers, wells | none | free, fair use | in use |
| NOAA CPC | El Niño index | none | free | in use |
| Supabase | Accounts, database, PostGIS, storage | your project | free tier; paid for backups | in use (2 tables) |
| UN OCHA COD-AB (NISR 2018 for Rwanda, WFP 2025 for Malawi) | Official district, sector and area boundaries | download from data.humdata.org | CC BY-IGO; source must be cited | in the app since stage 3 |
| ESA WorldCover / Dynamic World | Land cover | none (Planetary Computer) | free | stage 6 |
| ISRIC SoilGrids | Estimated soil properties (marked "estimate") | none | free | stage 5 |
| Landsat (Planetary Computer) | NDVI history before 2017 | none | free | stage 6 |
| Market prices (e.g. MINAGRI / NISR bulletins, eSoko) | Price trends | to confirm | to confirm | **needs a verified source, stage 7** |
| KoboToolbox / ODK | Offline field forms | your free account | free | stage 10 |
| SMS (e.g. Africa's Talking) | Alerts by SMS | account | **paid per SMS** | stage 10, your decision |

## 7. Staged integration plan

Each stage ends with: automated tests passing, a browser check, README updated, and your OK before the next stage.

| Stage | Scope | Depends on | Needs from you | Done when |
|---|---|---|---|---|
| **0. Secure and publish what exists** | pytest tests for all engines; sign-in lockout after 5 wrong tries; owner email to Secrets; move backup folders out; publish everything to GitHub / Streamlit | – | Install git **or** upload the files on GitHub yourself; approve publishing | Tests pass; live site shows Farm management, satellite, plant doctor |
| **1. Real database and roles** | Run `supabase_farm_management.sql` (+ `farmer_profiles`, roles table); save farm books into tables (old JSON farms still open); roles farmer / agronomist / cooperative manager / institution / admin | 0 | Run one SQL file in Supabase | A farm saved, reopened and totalled from tables |
| **2. Farmers and cooperatives** | Farmer profiles (contact, language, location), cooperative members, member farms, input distribution, collective harvest estimate, cooperative report | 1 | – | A cooperative with members and totals |
| **3. Rwanda geography** | Official district and sector boundaries with source; every farm tagged with district/sector; filters | 1 | Confirm the dataset licence | Farms listed by sector from the official file |
| **4. Languages** | English and French screen text (one translation file); Kinyarwanda later | – | A native speaker before Kinyarwanda is shown | Whole app switchable |
| **5. Climate risk and suitability maps** | District/sector grid: drought, flood, heat, erosion (slope + rain); crop suitability from climate + slope + SoilGrids (estimate) | 3 | – | Maps with legend, source, date |
| **6. Satellite, more** | Landsat history, pixel change maps, land cover (WorldCover), degradation signals, digital farm twin page | 1 | – | Change map of one farm between two dates |
| **7. Market** | Price trends from a verified source; farmer listings linked to harvests; buyer/supplier profiles | 1, 2 | Choose / confirm the price source | Listing created from a recorded harvest |
| **8. Sustainability and carbon** | Trees planted and survival, conservation practices, restoration; carbon only with IPCC Tier 1 method and its uncertainty | 1 | – | Impact report with written method |
| **9. Institutional dashboard / command centre** | Totals by district and sector (farmers, ha, crops, alerts, NDVI, finance, cooperatives, sustainability); no single farmer shown (groups under 5 farms hidden); exports | 1-3, 5 | Decide who gets institution accounts | Dashboard with real totals only |
| **10. Offline, alerts, notifications** | Import KoboToolbox forms; email alerts; SMS only if you choose to pay | 1, 2 | Kobo account; SMS decision | A form filled offline appears in the app |
| **11. Quality and scale** | Speed (caching, indexes), logging, backups, API documentation, optional FastAPI | all | – | Load test and backup restore tested |

**Stage 0 progress (22 Dec):** ✅ 89 automated tests in `tests/` (`python -m pytest tests`, about 10 s, no internet needed) · ✅ sign-in locked for 15 minutes after 5 wrong passwords · ✅ owner email read from Secrets (`owner_email`) · ✅ backup folders moved to `..\Solar_MiniGrid_Sizer_backups` · ✅ `.gitignore` tightened, no keys found in the files · ✅ clean upload folder `..\Solar_MiniGrid_Sizer_UPLOAD_22Dec` (56 files) · ✅ published 22 Dec (commit "Stage 0: farm management, satellite, plant doctor"); live site checked: all 8 pages and all 12 Farm management sections open with no error, photo AI switched on.

**Stage 1 progress (22 Dec):** ✅ `supabase_farm_management.sql` rewritten and tested on a real Postgres engine (PGlite) · ✅ farms save to the full record and 16 tables in one step; old farms still open · ✅ 6 roles, people panel for owner and admins · ✅ sharing by email, no silent overwriting · ✅ totals by district and crop, groups under 5 owners hidden from institutions · ✅ files published 22 Dec, live page checked after a reboot · ⏳ check on the live database (Totals → Fill the tables).
Changed from the first draft: PostGIS waits for stage 3, when the official boundaries come (plot shapes are stored as GeoJSON now). Budgets, irrigation weeks, harvest plans and risk plans are calculated by the app, so they get no table of their own. `farmer_profiles` is used from stage 2.

**Stage 2 progress (22 Dec):** ✅ Cooperative page: members, crops and harvest estimate, inputs, deliveries, member accounts, PDF and Excel · ✅ farms shared by members come in by themselves, never counted twice · ✅ My profile (name, phone, language, district, sector) · ✅ 14 new tests, browser check · ✅ published 22 Dec, live page checked after a reboot.
Not in stage 2: cooperative totals for institutions (stage 9).

**Stage 3 progress (22 Dec):** ✅ official boundaries of Rwanda and Malawi in one small file (`areas.json.gz`), Malawi added at Emery's request · ✅ sector or area of a farm from its drawn plots or chosen from the list · ✅ totals, map and district filter by sector or area · ✅ all 30 Rwanda districts in the lists, with NASA climate · ✅ privacy: a hidden group can no longer be found by subtracting (this also corrects the crop totals of stage 1) · ✅ 13 new tests, browser check, published 22 Dec and live page checked.
Changed from the plan: PostGIS and a new SQL column are not needed. The sector code is kept inside the farm's full record, so the SQL file does not have to be run again.

## 8. Rules kept in every stage
No invented weather, satellite, soil, market or local statistics; observed, forecast, estimated and AI-generated values are labelled; demo data always marked; no key or password in the code or on GitHub; DS / EDCL / REG data never used; old records never broken; each stage documented and tested.

**Stage 4 progress (22 Dec):** ✅ language switch and one translation file (`translations.csv`, about 2,400 texts) · ✅ all pages, tables, charts, PDF and Excel in French · ✅ saved words stay English, checked by tests · ✅ fixed: changing the language no longer drops what was typed in a table · ✅ country choice (Rwanda, Malawi) and Site & people (phone position, directions, check-ins), added at Emery's request. Not in stage 4: the water calculator's explanations and the built-in helper's guide are in English; names on the maps are not translated; Kinyarwanda is a hidden draft; My farms lists the farms of both countries together.

**Stage 5 progress (22 Dec):** ✅ risk by sector or area: drought, heavy rain, erosion, heat · ✅ suitability of 23 crops (FAO Ecocrop limits: temperature, rain, soil pH) with the limiting factor and planting month · ✅ legend, limits, sources and dates on the page · ✅ English and French, Excel file · ✅ **error found and corrected:** crop water need was 13–30 % too high in all pages that use NASA temperatures (see README). Not in stage 5: river floods (EU JRC service offline until 4 January 2027), bananas, a PDF of the maps.

**Added at Emery's request with stage 5 (22 Dec):** ✅ Home page, grouped menu and tabs, so that not everything is shown at once · ✅ projects that keep their own data, chosen or made at the top of every page · ✅ business plan page: learn, and see income or loss · ✅ measuring on the map (tested with a mouse and with imitated touches, not yet on a real phone) · ✅ AI chat for any question, with photos and options, no limit per person. Everything in English and French; the French was not checked by a second person.

**Stage 6 progress (22 Dec):** ✅ change map of a field between two dates, pixel by pixel · ✅ green cover since 2000 from Landsat, with a tested trend · ✅ land cover (ESA WorldCover 2021) · ✅ Whole farm page: all plots, work, water and signs on one map · ✅ English and French, Excel files · ✅ at Emery's request: the Place box asks for the country first, then the district. Limits: Landsat pixels (30 m) are large for small fields; a trend is a sign to check, not proof of degradation.

**Stage 7 progress (published 23 Dec):** ✅ market prices of Rwanda and Malawi from the World Food Programme (CC BY-IGO), best months to sell, markets near the farm · ✅ Buy and sell page: offers from a recorded harvest, buyers, suppliers, transport · ✅ price hint in the BOQ. The prices are a saved file: run `build_prices.py` to renew them. Not checked on the live database.

**Stage 8 progress (published 23 Dec):** ✅ trees, survival and soil work of a farm · ✅ carbon as an estimate with its range (IPCC Tier 1 factors; sources and limits written in the app) · ✅ impact report in PDF and Excel. It is not a carbon credit.

**Phase 1 and 2 of the commercial plan (published 23 Dec):** ✅ assessment · ✅ new dashboard and menu · ✅ real NDVI map of both countries. See `ENTERPRISE_AUDIT_AND_PLAN.md`.

**Phase 3 of the commercial plan (published 23 Dec):** ✅ insight maps: what, where, why, what next · ✅ greenness and rain against normal, water in the plants, land under water at times, forecast by district · ✅ project impact against similar places · ✅ nine more countries of East Africa · ✅ country choice at the top of every page · ✅ cloud mask of large countries corrected.

**Phase 4 of the commercial plan (published 23 Dec):** ✅ AI centre with chat, risk radar, what if and weekly report (PDF, Excel, WhatsApp text) · ✅ the AI knows the open farm, without names · ✅ numbers that are not in the farm data are marked · ✅ all 11 countries as buttons on Home. No database change. Not checked: the real Google AI with a farm, the signed-in list of farms on the live database.

**Phase 5 of the commercial plan (23 Dec):** ✅ water log against the need of the crop · ✅ field check with advice and tasks · ✅ farm score with visible points · ✅ CSV, GeoJSON and KML files. The risk radar, the alerts and the AI use the new records. No database change: the records are in the farm book. Not included: working without internet, photos inside a field check.
