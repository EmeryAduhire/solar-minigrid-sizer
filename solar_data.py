"""Monthly solar resource from the free NASA POWER API (no key needed).

ALLSKY_SFC_SW_DWN = all-sky surface shortwave irradiance on a horizontal
surface, kWh/m2/day, which equals peak sun hours (PSH).
"""
from __future__ import annotations

import requests

MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
          "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
URL = "https://power.larc.nasa.gov/api/temporal/climatology/point"


def monthly_psh(lat: float, lon: float, timeout: int = 30) -> dict[str, float]:
    """Return {'JAN': psh, ..., 'DEC': psh, 'ANN': psh} for a point."""
    params = {
        "parameters": "ALLSKY_SFC_SW_DWN",
        "community": "RE",
        "latitude": round(lat, 4),
        "longitude": round(lon, 4),
        "format": "JSON",
    }
    r = requests.get(URL, params=params, timeout=timeout)
    r.raise_for_status()
    data = r.json()["properties"]["parameter"]["ALLSKY_SFC_SW_DWN"]
    out = {m: float(data[m]) for m in MONTHS if m in data}
    if "ANN" in data:
        out["ANN"] = float(data["ANN"])
    if not out or any(v < 0 for v in out.values()):
        raise ValueError("NASA POWER returned no valid data for this point")
    return out


def design_psh(monthly: dict[str, float]) -> tuple[str, float]:
    """Worst month (lowest PSH) - the safe design value for off-grid systems."""
    month = min((m for m in MONTHS if m in monthly), key=lambda m: monthly[m])
    return month, monthly[month]
