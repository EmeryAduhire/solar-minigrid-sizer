"""Run on your computer (python build_climate_cache.py) to add missing places to climate_cache.json;
with --all every place is fetched again.
The app uses this file first, so the listed districts work even when NASA is slow or down."""
import json
import pathlib
import sys
from concurrent.futures import ThreadPoolExecutor

import farm_climate as fc
from places import SAVED

START, END = 2016, 2025


def one(item):
    name, (lat, lon) = item
    h = fc.site_history(lat, lon, START, END)
    return name, {"lat": lat, "lon": lon, "hottest": fc.hottest_days(lat, lon),
                  "rows": [[r["year"], fc.MONTHS.index(r["month"]), round(r["tmax"], 2), round(r["tmin"], 2),
                            round(r["tmean"], 2), round(r["rain_mm"], 1), round(r["psh"], 3), round(r["day_max"], 2), round(r["day_min"], 2),
                            round(r["et0"], 2)] for r in h]}


if __name__ == "__main__":
    p = pathlib.Path(__file__).with_name("climate_cache.json")
    old = {} if "--all" in sys.argv or not p.exists() else json.loads(p.read_text(encoding="utf8"))
    with ThreadPoolExecutor(4) as ex:
        out = old | dict(ex.map(one, [(k, v) for k, v in SAVED.items() if v and k not in old]))
    assert all(len(v["rows"]) == 120 for v in out.values()), {k: len(v["rows"]) for k, v in out.items()}
    p.write_text(json.dumps(out, separators=(",", ":")), encoding="utf8")
    print(len(out), "places,", p.stat().st_size // 1024, "KB")