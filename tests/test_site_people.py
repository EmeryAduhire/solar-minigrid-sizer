"""Site position and check-ins: who may see what, old ones removed, the real page."""
import datetime as dt

import pytest

import site_people as sp
from test_app_roles import _btn, _ok, db as app_db    # noqa: F401
from test_areas import _farm, _page, _save, db        # noqa: F401

NOW = dt.datetime(2027, 3, 1, 8, tzinfo=dt.timezone.utc)
HERE = {"lat": -1.5, "lon": 29.63, "acc": 10}          # the farm's position in _farm()


def _shared(db, *who):    # noqa: F811
    book = _farm("F")
    p = _save(db, "own@x.rw", book)
    return db.save_project({**db.get_project(p["id"]), "shared_with": list(who)}), book


def test_position_from_the_browser_is_checked():
    assert sp._clean({"lat": -1.5, "lon": 29.6, "acc": 12.4}) == {"lat": -1.5, "lon": 29.6, "acc": 12}
    for bad in (None, {}, {"lat": 95, "lon": 0, "acc": 1}, {"lat": "x", "lon": 0, "acc": 1}, {"lat": float("nan"), "lon": 0, "acc": 1}):
        assert sp._clean(bad) is None


def test_distance():
    assert 1100 < sp.distance_m(-1.5, 29.63, -1.51, 29.63) < 1120
    b = _farm()
    assert sp.to_site_m(b, -1.5, 29.63) < 1
    b["plots"][0]["ring"] = [[29.7, -1.6], [29.71, -1.6], [29.71, -1.61], [29.7, -1.61], [29.7, -1.6]]
    assert sp.to_site_m(b, -1.605, 29.705) == 0


def test_owner_sees_everybody_others_only_themselves(db):    # noqa: F811
    farm, book = _shared(db, "a@x.rw", "b@x.rw")
    sp.check(db, "a@x.rw", farm, book, HERE, "in", NOW)
    sp.check(db, "b@x.rw", farm, book, {"lat": -1.6, "lon": 29.63, "acc": 10}, "in", NOW)        # 11 km away
    got = {r["email"]: r["on_site"] for r in sp.people(db, "own@x.rw", farm, NOW)}
    assert got == {"a@x.rw": True, "b@x.rw": False}
    assert [r["email"] for r in sp.people(db, "a@x.rw", farm, NOW)] == ["a@x.rw"]
    with pytest.raises(PermissionError):
        sp.check(db, "stranger@x.rw", farm, book, HERE, "in", NOW)
    farm["shared_with"] = ["b@x.rw"]                                     # no longer shared: gone from the owner's list
    assert [r["email"] for r in sp.people(db, "own@x.rw", farm, NOW)] == ["b@x.rw"]


def test_check_out_long_shift_and_old_ones(db):    # noqa: F811
    farm, book = _shared(db, "a@x.rw")
    sp.check(db, "a@x.rw", farm, book, HERE, "in", NOW)
    assert not sp.people(db, "own@x.rw", farm, NOW + dt.timedelta(hours=13))[0]["on_site"]
    sp.check(db, "a@x.rw", farm, book, HERE, "out", NOW + dt.timedelta(hours=1))
    assert not sp.people(db, "own@x.rw", farm, NOW + dt.timedelta(hours=1))[0]["on_site"]
    later = NOW + dt.timedelta(days=31, hours=2)
    assert sp.people(db, "own@x.rw", farm, later) == []
    r = sp.check(db, "a@x.rw", farm, book, HERE, "in", later)
    assert len(r["data"]["log"]) == 1 and r["shared_with"] == ["own@x.rw"]


def test_a_forged_record_is_not_read(db):    # noqa: F811
    farm, _ = _shared(db, "a@x.rw")
    db.save_project({"id": sp.record_id(farm["id"], "a@x.rw"), "name": "x", "owner": "bad@x.rw", "shared_with": [],
                     "data": {"kind": sp.KIND, "farm_id": farm["id"], "log": [{"at": NOW.isoformat(), "what": "in", **HERE, "dist_m": 0}]}})
    assert sp.people(db, "own@x.rw", farm, NOW) == []


def test_page(app_db):    # noqa: F811
    at = _page(_farm())
    _ok(at.radio(key="mg_sec").set_value("📍 Site & people").run())
    assert any("Sign in" in i.value for i in at.info)
    farm, book = _shared(app_db, "far@x.rw")
    sp.check(app_db, "far@x.rw", farm, book, HERE, "in", dt.datetime.now(dt.timezone.utc))
    at = _page(book, user="far@x.rw")
    at.session_state["mg_project"] = {k: farm[k] for k in ("id", "name", "owner", "shared_with", "updated_at")}
    _ok(at.radio(key="mg_sec").set_value("📍 Site & people").run())
    assert not at.error and not [m for m in at.metric if m.label == "On site now"]          # only the owner sees the count
    at.session_state["sp_pos"] = {**HERE, "farm": farm["id"], "t": dt.datetime.now(dt.timezone.utc).timestamp()}
    _ok(at.run())
    _ok(_btn(at, "Check out").click().run())
    assert not at.error and app_db.get_project(sp.record_id(farm["id"], "far@x.rw"))["data"]["log"][-1]["what"] == "out"
    _ok(_btn(at, "Delete my check-ins").click().run())
    assert app_db.get_project(sp.record_id(farm["id"], "far@x.rw")) is None
