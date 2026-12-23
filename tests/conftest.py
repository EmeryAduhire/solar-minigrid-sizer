"""Shared test data. Tests never call the internet: climate comes from the saved cache in the repository."""
import datetime as dt
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import downloads  # noqa: E402
import farm_climate as fc  # noqa: E402
import places  # noqa: E402

downloads.AT_ONCE = True                                    # the pages make files after a click; the tests make every one


@pytest.fixture(scope="session")
def musanze():
    lat, lon = places.PLACES["Musanze"]
    saved = fc.saved_climate(lat, lon)
    assert saved, "saved climate for Musanze is missing"
    return lat, lon, fc.climate_normals(saved["history"])


@pytest.fixture
def today():
    return dt.date(2027, 2, 1)


def section(at, name):
    """Open a part of Farm management: its group first, then the part."""
    import manage_tab
    group = next(g for g, parts in manage_tab.GROUPS.items() if name in parts)
    if at.radio(key="mg_grp").value != group:
        at.radio(key="mg_grp").set_value(group).run()
    return at.radio(key="mg_sec").set_value(name).run()
