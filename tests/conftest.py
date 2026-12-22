"""Shared test data. Tests never call the internet: climate comes from the saved cache in the repository."""
import datetime as dt
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import farm_climate as fc  # noqa: E402
import places  # noqa: E402


@pytest.fixture(scope="session")
def musanze():
    lat, lon = places.PLACES["Musanze"]
    saved = fc.saved_climate(lat, lon)
    assert saved, "saved climate for Musanze is missing"
    return lat, lon, fc.climate_normals(saved["history"])


@pytest.fixture
def today():
    return dt.date(2027, 2, 1)
