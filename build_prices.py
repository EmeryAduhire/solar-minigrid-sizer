"""Makes prices.json.gz (Rwanda, Malawi) and countries/prices_<code>.json.gz: market prices per crop, market and month, from the
World Food Programme files.

1. python build_risk_data.py files     downloads them from data.humdata.org (CC BY-IGO); those of Rwanda and Malawi by hand
2. python build_prices.py              the newer countries       python build_prices.py <folder>    Rwanda and Malawi
Prices per kg (fertiliser: per 50 kg bag) in the country's own money. A price for a bag of 100 kg is divided by 100; nothing else is
changed, filled in or estimated. Retail prices, except in Tanzania: there the newest retail prices are of 2022, so wholesale is used.
Somalia (last prices 2021) and Eritrea (2009) are left out: they are too old to help anybody.
"""
import datetime as dt
import gzip
import json
import pathlib
import sys

import re

import pandas as pd

import areas
from build_risk_data import DATA

FROM = 2012
# our crop name -> names in the WFP file; when a market has two of them in one month, the first one counts
RWANDA = {"Irish potatoes": ["Potatoes (Irish)"], "Maize (hybrid)": ["Maize"], "Beans (bush)": ["Beans (dry)"], "Cabbage": ["Cabbage"],
          "Cassava": ["Cassava"], "Sorghum": ["Sorghum"], "Rice (lowland, transplanted)": ["Rice (local)"], "Bananas": ["Bananas"]}
# "Potatoes" in the Rwanda file is a second, cheaper series without an explanation: left out
MALAWI = {"Maize (hybrid)": ["Maize", "Maize (new harvest)"], "Beans (bush)": ["Beans", "Beans (new harvest)"], "Cassava": ["Cassava"],
          "Groundnuts": ["Groundnuts (shelled)"], "Rice (lowland, transplanted)": ["Rice"], "Soybeans": ["Soybeans"], "Sorghum": ["Sorghum"],
          "Sweet potatoes": ["Sweet potatoes"], "Tomato (open field)": ["Tomatoes"], "Cowpeas": ["Cowpeas"], "Pigeon peas": ["Pigeon peas"],
          "Millet": ["Millet"], "NPK (50 kg)": ["Fertilizer (NPK)"], "Urea (50 kg)": ["Fertilizer (urea)"]}
BEAN, RICE, TOM, ONION = "Beans (bush)", "Rice (lowland, transplanted)", "Tomato (open field)", "Onion (bulb)"
EAST = {
    "Kenya": ("KES", "Retail", {"Maize (hybrid)": ["Maize (white, dry)", "Maize"], BEAN: ["Beans (dry)", "Beans"], "Irish potatoes": ["Potatoes (Irish)"],
              RICE: ["Rice"], "Sorghum": ["Sorghum"], "Cowpeas": ["Cowpeas (dry)"], "Pigeon peas": ["Pigeon peas (dry)"], "Kale (sukuma wiki)": ["Kale"]}),
    "Uganda": ("UGX", "Retail", {"Maize (hybrid)": ["Maize (white)", "Maize"], BEAN: ["Beans"], "Sorghum": ["Sorghum"], "Cassava": ["Cassava (fresh)"], "Millet": ["Millet"]}),
    "Tanzania": ("TZS", "Wholesale", {"Maize (hybrid)": ["Maize"], BEAN: ["Beans"], "Irish potatoes": ["Potatoes (Irish)"], RICE: ["Rice"], "Sorghum": ["Sorghum"],
                 "Wheat": ["Wheat"], "Millet": ["Millet (finger)"]}),
    "Burundi": ("BIF", "Retail", {"Maize (hybrid)": ["Maize (white)"], BEAN: ["Beans (haricot, yellow)", "Beans"], "Irish potatoes": ["Potatoes (Irish)"],
                "Sweet potatoes": ["Sweet potatoes"], RICE: ["Rice (low quality, local)"], TOM: ["Tomatoes"], ONION: ["Onions"], "Bananas": ["Bananas"]}),
    "Ethiopia": ("ETB", "Retail", {"Maize (hybrid)": ["Maize (white)"], "Sorghum": ["Sorghum (white)"], "Wheat": ["Wheat (white)", "Wheat"], BEAN: ["Beans (haricot)"],
                 "Irish potatoes": ["Potatoes"], ONION: ["Onions"], TOM: ["Tomatoes"], "Groundnuts": ["Groundnuts"], "Soybeans": ["Soybeans"], "Sweet potatoes": ["Sweet potatoes"],
                 "Carrot": ["Carrots"], "Cabbage": ["Cabbage"], "Bananas": ["Bananas"], "Mangoes": ["Mangoes"], "Avocado": ["Avocados"]}),
    "South Sudan": ("SSP", "Retail", {"Maize (hybrid)": ["Maize (white)", "Maize"], "Sorghum": ["Sorghum (white)", "Sorghum"], BEAN: ["Beans (red)"], "Groundnuts": ["Groundnuts (shelled)"],
                    ONION: ["Onions"], TOM: ["Tomatoes"], "Cabbage": ["Cabbage"], "Kale (sukuma wiki)": ["Sukuma wiki"], RICE: ["Rice"]}),
    "Djibouti": ("DJF", "Retail", {TOM: ["Tomatoes"], ONION: ["Onions (white)"], "Irish potatoes": ["Potatoes"], "Cabbage": ["Cabbage"], "Carrot": ["Carrots"], "Mangoes": ["Mangoes"],
                 "Sorghum": ["Sorghum (white)", "Sorghum"]})}
FILES = {"Rwanda": ("wfp_food_prices_rwa.csv", "RWF", RWANDA), "Malawi": ("wfp_food_prices_mwi.csv", "MWK", MALAWI)}


def month(date: str) -> int:
    """Months since January of year 0."""
    return int(date[:4]) * 12 + int(date[5:7]) - 1


def kilos(unit: str) -> float:
    """'KG' -> 1, '100 KG' -> 100, '3.5 KG' -> 3.5; other units -> 0."""
    m = re.fullmatch(r"([\d.]+ )?KG", str(unit).strip().upper())
    return float(m[1]) if m and m[1] else float(bool(m))


def country(csv: pathlib.Path, currency: str, names: dict, kind: str = "Retail", units: bool = False) -> dict:
    t = pd.read_csv(csv, low_memory=False)
    t = t[(t.pricetype == kind) & (t.currency == currency) & t.market_id.notna() & t.latitude.notna() & (t.price > 0) & (t.date >= str(FROM))]
    if units:                                                       # other weights -> one kilogram
        kg = t.unit.map(kilos)
        t = t[kg > 0].assign(price=t.price / kg, unit="KG")
    markets, products = {}, {}
    for ours, theirs in names.items():
        unit = "50 KG" if "50 kg" in ours else "KG"
        x = t[t.commodity.isin(theirs) & (t.unit == unit)].copy()
        x["rank"] = x.commodity.map(theirs.index)
        x = x.sort_values("rank").drop_duplicates(["market_id", "date"]).sort_values(["market_id", "date"])
        data: dict = {}
        for r in x.itertuples():
            m = str(int(r.market_id))
            markets[m] = [r.market, "" if pd.isna(r.admin2) or "not available" in r.admin2 else r.admin2, round(r.latitude, 3), round(r.longitude, 3)]
            data.setdefault(m, []).append([month(r.date), round(float(r.price), 1)])
        if data:
            products[ours] = {"wfp": theirs, "data": data}
    return {"currency": currency, "kind": kind, "last": t.date.max()[:7], "markets": markets, "products": products}


def east(name: str) -> None:
    cur, kind, names = EAST[name]
    x = country(DATA / "wfp_prices" / f"wfp_food_prices_{areas.SHORT[name]}.csv", cur, names, kind, True)
    # a crop that fewer than 3 markets report in one month, or that nobody reported for 18 months, is left out
    for crop in list(x["products"]):
        by: dict = {}
        for rows in x["products"][crop]["data"].values():
            for m, _ in rows:
                by[m] = by.get(m, 0) + 1
        good = [m for m, n in by.items() if n >= 3]
        if not good or max(good) < month(dt.date.today().isoformat()) - 18:
            print("   left out:", name, crop, max(by.values()), "markets, last", max(by) // 12, max(by) % 12 + 1)
            del x["products"][crop]
    used = {m for p in x["products"].values() for m in p["data"]}
    x["markets"] = {k: v for k, v in x["markets"].items() if k in used}
    p = areas.FOLDER / f"prices_{areas.SHORT[name]}.json.gz"
    p.write_bytes(gzip.compress(json.dumps(x, separators=(",", ":"), ensure_ascii=False).encode("utf8"), 9, mtime=0))
    last = {c: sorted((r[-1][0], r[-1][1]) for r in v["data"].values()) for c, v in x["products"].items()}
    print(name, cur, kind, p.stat().st_size // 1000, "kB,", len(x["markets"]), "markets to", x["last"], {c: (len(v), v[len(v) // 2][1]) for c, v in last.items()})


if __name__ == "__main__":
    if len(sys.argv) < 2:
        for c in EAST:
            east(c)
        sys.exit()
    folder = pathlib.Path(sys.argv[1])
    out = {"made": dt.date.today().isoformat(), "countries": {c: country(folder / f, cur, n) for c, (f, cur, n) in FILES.items()}}
    p = pathlib.Path(__file__).with_name("prices.json.gz")
    p.write_bytes(gzip.compress(json.dumps(out, separators=(",", ":"), ensure_ascii=False).encode("utf8"), 9, mtime=0))
    print(p.name, p.stat().st_size, {c: (len(v["markets"]), v["last"]) for c, v in out["countries"].items()})
