"""Run on your computer (python build_hazard_cache.py) to refresh hazard_cache.json.
Slow on purpose: the free Open-Meteo service has hourly limits. It can be stopped and started again."""
import json
import math
import pathlib
import time

import requests

import hazards as hz
from places import PLACES

P = pathlib.Path(__file__).with_name("hazard_cache.json")


def patient(fn, *a):
    for wait in (30, 90, 600, 1800, 3600, 0):
        try:
            return fn(*a)
        except (requests.RequestException, ValueError, KeyError) as e:
            code = getattr(getattr(e, "response", None), "status_code", type(e).__name__)
            print("   waiting", wait, "s after", code, flush=True)
            if not wait:
                raise
            time.sleep(wait)


if __name__ == "__main__":
    db = json.loads(P.read_text(encoding="utf8")) if P.exists() else {}
    first = ["Mangochi", "Lilongwe", "Mzuzu", "Salima", "Kasungu", "Nsanje", "Karonga"]
    todo = sorted(((k, v) for k, v in PLACES.items() if v and k not in db),
                  key=lambda kv: (next((i for i, f in enumerate(first) if f in kv[0]), 9), "Malawi" not in kv[0]))
    for name, (lat, lon) in todo:
        if any(math.hypot(c["lat"] - lat, c["lon"] - lon) < .4 for c in db.values()):
            continue                          # the app uses the nearest stored place within 0.45 degrees
        db[name] = {"lat": lat, "lon": lon, "wind": patient(hz.fetch_wind, lat, lon),
                    "change": patient(hz.fetch_change, lat, lon)}
        P.write_text(json.dumps(db, separators=(",", ":")), encoding="utf8")
        print(len(db), name, flush=True)
        time.sleep(5)
