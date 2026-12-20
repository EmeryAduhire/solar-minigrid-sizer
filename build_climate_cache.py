"""Run on your computer (python build_climate_cache.py) to refresh climate_cache.json.
The app uses this file first, so the listed districts work even when NASA is slow or down."""
import json
import pathlib
from concurrent.futures import ThreadPoolExecutor

import farm_climate as fc
from places import PLACES

START, END = 2016, 2025


def one(item):
    name, (lat, lon) = item
    h = fc.site_history(lat, lon, START, END)
    return name, {"lat": lat, "lon": lon, "hottest": fc.hottest_days(lat, lon),
                  "rows": [[r["year"], fc.MONTHS.index(r["month"]), round(r["tmax"], 2), round(r["tmin"], 2),
                            round(r["tmean"], 2), round(r["rain_mm"], 1), round(r["psh"], 3)] for r in h]}


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as ex:
        out = dict(ex.map(one, [(k, v) for k, v in PLACES.items() if v]))
    assert all(len(v["rows"]) == 120 for v in out.values()), {k: len(v["rows"]) for k, v in out.items()}
    p = pathlib.Path(__file__).with_name("climate_cache.json")
    p.write_text(json.dumps(out, separators=(",", ":")), encoding="utf8")
    print(len(out), "places,", p.stat().st_size // 1024, "KB")