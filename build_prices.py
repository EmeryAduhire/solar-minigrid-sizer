"""Makes prices.json.gz (market prices per crop, market and month) from the World Food Programme files.

1. Download the four CSV files of "Rwanda - Food Prices" and "Malawi - Food Prices" from data.humdata.org (CC BY-IGO).
2. python build_prices.py <folder with the files>
Only retail prices per kg (fertiliser: per 50 kg bag) in the country's own money are used. Nothing is filled in or estimated.
"""
import datetime as dt
import gzip
import json
import pathlib
import sys

import pandas as pd

FROM = 2012
# our crop name -> names in the WFP file; when a market has two of them in one month, the first one counts
RWANDA = {"Irish potatoes": ["Potatoes (Irish)"], "Maize (hybrid)": ["Maize"], "Beans (bush)": ["Beans (dry)"], "Cabbage": ["Cabbage"],
          "Cassava": ["Cassava"], "Sorghum": ["Sorghum"], "Rice (lowland, transplanted)": ["Rice (local)"], "Bananas": ["Bananas"]}
# "Potatoes" in the Rwanda file is a second, cheaper series without an explanation: left out
MALAWI = {"Maize (hybrid)": ["Maize", "Maize (new harvest)"], "Beans (bush)": ["Beans", "Beans (new harvest)"], "Cassava": ["Cassava"],
          "Groundnuts": ["Groundnuts (shelled)"], "Rice (lowland, transplanted)": ["Rice"], "Soybeans": ["Soybeans"], "Sorghum": ["Sorghum"],
          "Sweet potatoes": ["Sweet potatoes"], "Tomato (open field)": ["Tomatoes"], "Cowpeas": ["Cowpeas"], "Pigeon peas": ["Pigeon peas"],
          "Millet": ["Millet"], "NPK (50 kg)": ["Fertilizer (NPK)"], "Urea (50 kg)": ["Fertilizer (urea)"]}
FILES = {"Rwanda": ("wfp_food_prices_rwa.csv", "RWF", RWANDA), "Malawi": ("wfp_food_prices_mwi.csv", "MWK", MALAWI)}


def month(date: str) -> int:
    """Months since January of year 0."""
    return int(date[:4]) * 12 + int(date[5:7]) - 1


def country(csv: pathlib.Path, currency: str, names: dict) -> dict:
    t = pd.read_csv(csv, low_memory=False)
    t = t[(t.pricetype == "Retail") & (t.currency == currency) & t.market_id.notna() & t.latitude.notna() & (t.price > 0) & (t.date >= str(FROM))]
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
        products[ours] = {"wfp": theirs, "data": data}
    return {"currency": currency, "last": t.date.max()[:7], "markets": markets, "products": products}


if __name__ == "__main__":
    folder = pathlib.Path(sys.argv[1])
    out = {"made": dt.date.today().isoformat(), "countries": {c: country(folder / f, cur, n) for c, (f, cur, n) in FILES.items()}}
    p = pathlib.Path(__file__).with_name("prices.json.gz")
    p.write_bytes(gzip.compress(json.dumps(out, separators=(",", ":"), ensure_ascii=False).encode("utf8"), 9, mtime=0))
    print(p.name, p.stat().st_size, {c: (len(v["markets"]), v["last"]) for c, v in out["countries"].items()})
