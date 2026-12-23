"""Places for quick selection: {name: (latitude, longitude)} in the district."""
import re
from functools import lru_cache

import areas

RWANDA = {
    "Bugesera": (-2.21, 30.20), "Burera": (-1.47, 29.83), "Gasabo (Kigali)": (-1.92, 30.10),
    "Gatsibo": (-1.58, 30.43), "Gicumbi": (-1.58, 30.07), "Gisagara": (-2.62, 29.83),
    "Huye": (-2.60, 29.74), "Karongi": (-2.06, 29.36), "Kayonza": (-1.90, 30.50),
    "Kirehe": (-2.26, 30.71), "Muhanga": (-2.08, 29.75), "Musanze": (-1.50, 29.63),
    "Ngoma": (-2.16, 30.48), "Nyagatare": (-1.30, 30.33), "Nyamagabe": (-2.47, 29.47),
    "Nyanza": (-2.35, 29.75), "Nyaruguru": (-2.70, 29.57), "Rubavu": (-1.68, 29.26),
    "Rusizi": (-2.48, 28.91), "Rutsiro": (-1.93, 29.33),
    # a point inside the district (not the town), from the official boundaries
    "Gakenke": (-1.71, 29.77), "Kamonyi": (-2.03, 29.90), "Kicukiro (Kigali)": (-2.02, 30.15),
    "Ngororero": (-1.90, 29.57), "Nyabihu": (-1.64, 29.52), "Nyamasheke": (-2.33, 29.16),
    "Nyarugenge (Kigali)": (-1.97, 30.03), "Ruhango": (-2.19, 29.77), "Rulindo": (-1.75, 30.00),
    "Rwamagana": (-1.98, 30.35),
}
RWANDA = dict(sorted(RWANDA.items()))
_MW = {
    "Balaka": (-14.99, 34.96), "Blantyre": (-15.79, 35.00), "Chikwawa": (-16.03, 34.79),
    "Chiradzulu": (-15.70, 35.18), "Chitipa": (-9.70, 33.27), "Dedza": (-14.38, 34.33),
    "Dowa": (-13.66, 33.93), "Karonga": (-9.94, 33.93), "Kasungu": (-13.04, 33.48),
    "Likoma": (-12.06, 34.73), "Lilongwe": (-13.99, 33.77), "Machinga": (-15.18, 35.30),
    "Mangochi": (-14.48, 35.26), "Mchinji": (-13.80, 32.89), "Mulanje": (-16.03, 35.50),
    "Mwanza": (-15.61, 34.52), "Mzimba": (-11.90, 33.60), "Mzuzu": (-11.46, 34.02),
    "Neno": (-15.40, 34.65), "Nkhata Bay": (-11.61, 34.30), "Nkhotakota": (-12.93, 34.30),
    "Nsanje": (-16.92, 35.26), "Ntcheu": (-14.82, 34.64), "Ntchisi": (-13.36, 33.92),
    "Phalombe": (-15.81, 35.65), "Rumphi": (-11.02, 33.86), "Salima": (-13.78, 34.45),
    "Thyolo": (-16.07, 35.15), "Zomba": (-15.39, 35.33),
}
MALAWI = {f"{k} (Malawi)": v for k, v in _MW.items()}
CUSTOM = "Custom location"


def _districts(country: str) -> dict[str, tuple]:
    """A point inside the area that is nearest to the middle of each district."""
    out: dict[str, list] = {}
    for c in areas.codes(country):
        r = areas.index()[c]
        out.setdefault(r["district"], []).append(r["at"])
    for d, pts in out.items():
        y, x = (sum(p[i] for p in pts) / len(pts) for i in (0, 1))
        out[d] = tuple(min(pts, key=lambda p: (p[0] - y) ** 2 + (p[1] - x) ** 2))
    return dict(sorted(out.items()))


COUNTRIES = {"Rwanda": {CUSTOM: None, **RWANDA}, "Malawi": {CUSTOM: None, **MALAWI}, **{c: {CUSTOM: None, **_districts(c)} for c in areas.SHORT}}
PLACES = {CUSTOM: None, **MALAWI, **RWANDA, **{k: v for c in areas.SHORT for k, v in COUNTRIES[c].items() if v}}
# the place shown when a country is chosen
FIRST = {"Rwanda": "Huye", "Malawi": "Lilongwe (Malawi)", "Kenya": "Nakuru (Kenya)", "Uganda": "Mbarara (Uganda)", "Tanzania": "Morogoro (Tanzania)", "Burundi": "Gitega (Burundi)",
         "Ethiopia": "East Shewa (Ethiopia)", "South Sudan": "Central Equatoria (South Sudan)", "Somalia": "Lower Shabelle (Somalia)", "Djibouti": "Arta (Djibouti)", "Eritrea": "Debub (Eritrea)"}
# districts whose climate is saved in the app; other places are read from NASA when they are opened
SAVED = {k: v for k, v in PLACES.items() if v and (k in RWANDA or k in MALAWI or k in FIRST.values())}
# currency and a round rate for 1 USD to start from (December 2026); the user checks it. In Somalia prices are usually agreed in dollars.
MONEY = {"Rwanda": ("RWF", 1400.0), "Malawi": ("MWK", 1750.0), "Kenya": ("KES", 130.0), "Uganda": ("UGX", 4000.0), "Tanzania": ("TZS", 2650.0), "Burundi": ("BIF", 3000.0),
         "Ethiopia": ("ETB", 165.0), "South Sudan": ("SSP", 5900.0), "Somalia": ("USD", 1.0), "Djibouti": ("DJF", 178.0), "Eritrea": ("ERN", 15.0)}
assert all(FIRST[c] in COUNTRIES[c] for c in COUNTRIES) and list(COUNTRIES) == list(areas.CODES.values()) == list(MONEY)


def find(name: str):
    """Place whose name starts with `name` (for links such as ?place=Mangochi)."""
    n = (name or "").strip().lower()
    return next((p for p in PLACES if n and p.lower().startswith(n)), None)


def parse_pin(text: str):
    """'-14.478, 35.264' or a long Google Maps link -> (lat, lon), else None."""
    t = text or ""
    m = (re.search(r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)", t) or re.search(r"@(-?\d+\.\d+),(-?\d+\.\d+)", t)
         or re.search(r"(?:q|query|ll)=(-?\d+\.?\d*)(?:,|%2C)\s*\+?(-?\d+\.?\d*)", t)
         or re.fullmatch(r"\s*\(?\s*(-?\d+\.?\d*)\s*[,; ]\s*(-?\d+\.?\d*)\s*\)?\s*", t))
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    return (lat, lon) if -60 <= lat <= 75 and -180 <= lon <= 180 else None


def region(lat: float, lon: float) -> str:
    if -17.2 <= lat <= -9.3 and 32.6 <= lon <= 36.0:
        return "malawi"
    if -2.9 <= lat <= -1.0 and 28.8 <= lon <= 30.95:
        return "rwanda"
    return "other"


@lru_cache(maxsize=500)
def _country_at(lat: float, lon: float) -> str | None:
    at = areas.locate(lat, lon)
    return at["country"] if at else {"rwanda": "Rwanda", "malawi": "Malawi"}.get(region(lat, lon))


def country(name: str | None, lat=None, lon=None) -> str | None:
    """Country of a listed place, else of the position; None when it is in neither."""
    for c, listed in COUNTRIES.items():
        if name != CUSTOM and name in listed:
            return c
    try:
        return _country_at(round(float(lat), 3), round(float(lon), 3))
    except (TypeError, ValueError):
        return None
