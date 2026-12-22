"""Satellite reading, plant doctor safety rules, AI streaming (all without internet)."""
import io
import json
import types

import pytest
from PIL import Image

import farm_ai
import plant_doctor as pdr
import satellite as sat


# ---------- satellite ----------
def test_offset_by_processing_baseline():
    assert sat._offset("05.13") == 1000
    assert sat._offset("04.00") == 1000
    assert sat._offset("02.14") == 0
    assert sat._offset(None) == 0
    assert "-2000" in sat._expr(1000)["_ndvi"] and "-0)" in sat._expr(0)["_ndvi"]


def test_square_is_about_100m():
    g = sat.square(-1.5, 29.6, 50)
    x0, y0, x1, y1 = sat.bounds(g)
    assert (y1 - y0) * 111_320 == pytest.approx(100, rel=0.01)
    assert g["coordinates"][0][0] == g["coordinates"][0][-1]


def _s(date, ndvi, ndmi=0.2, ndwi=-0.5, clear=1.0, sd=0.05):
    return {"date": date, "ndvi": ndvi, "ndmi": ndmi, "ndwi": ndwi, "clear": clear, "ndvi_sd": sd}


def test_clear_series_drops_cloudy():
    ser = sat.clear_series([_s("2026-11-01", .6), _s("2026-11-05", .1, clear=.3), _s("2026-10-01", None, clear=0)])
    assert [x["date"] for x in ser] == ["2026-11-01"]


def test_assess_normal_and_stress():
    ok = sat.assess([_s("2026-11-01", .6), _s("2026-11-20", .62)], [.6, .61])
    assert ok["level"] == "ok"
    bad = sat.assess([_s("2026-11-01", .62), _s("2026-11-20", .41, ndmi=-.05, sd=.2)], [.6, .63, .58])
    assert bad["level"] == "watch"
    assert "possible" in bad["interpretation"].lower() and "Observation" not in bad["interpretation"]
    assert sat.assess([], [])["level"] == "none"


def test_same_time_before_uses_only_earlier_years():
    import datetime as dt
    by_year = {2025: [_s("2025-12-10", .5)], 2024: [_s("2024-08-01", .2)], 2026: [_s("2026-12-10", .9)]}
    assert sat.same_time_before(by_year, dt.date(2026, 12, 15)) == [.5]


# ---------- plant doctor ----------
def test_photo_loses_gps_and_gets_smaller():
    im = Image.new("RGB", (3000, 2000), (30, 120, 30))
    exif = Image.Exif()
    exif[0x8825] = {2: (1.0, 30.0, 0.0)}
    buf = io.BytesIO()
    im.save(buf, "JPEG", exif=exif)
    out = Image.open(io.BytesIO(pdr.prepare_photo(buf.getvalue())))
    assert max(out.size) == pdr.MAX_SIDE and not dict(out.getexif())
    with pytest.raises(ValueError):
        pdr.prepare_photo(b"no image")


def test_ai_answer_is_made_safe():
    raw = json.dumps({"is_plant": True, "photo_quality": "good", "possible": [
        {"name": "Late blight", "type": "Fungus", "confidence_pct": 99,
         "actions": ["Remove sick plants", "Spray mancozeb 50 g per 20 L every week"]},
        {"bad": 1}, {"name": "X"}, {"name": "Y"}, {"name": "Z"}, {"name": "too many"}]})
    r = pdr.parse("text before " + raw)
    p = r["possible"][0]
    assert p["confidence_pct"] == 90 and p["type"] == "Disease"
    assert "50 g" not in p["actions"][1] and "label" in p["actions"][1]
    assert len(r["possible"]) <= 4
    assert pdr.parse('{"is_plant": true, "photo_quality": "poor", "possible": [{"name": "A", "confidence_pct": 80}]}'
                     )["possible"][0]["confidence_pct"] == 50
    assert pdr.parse('{"is_plant": false, "possible": [{"name": "A"}]}')["possible"] == []
    with pytest.raises(RuntimeError):
        pdr.parse("no json here")


@pytest.mark.parametrize("text", ["Use 2.5 kg/ha of NPK", "mix 30 ml in 20 litres", "1 tablespoon per plant"])
def test_no_doses_survive(text):
    assert not any(ch.isdigit() for ch in pdr._no_dose(text).split("[dose")[0][-3:])
    assert "label" in pdr._no_dose(text)


def test_symptom_key():
    r = pdr.symptom_check("Irish potatoes", ["Milky ooze when a cut stem is put in clear water",
                                             "Plant wilts suddenly while leaves stay green"])
    assert r[0]["name"] == "Bacterial wilt"
    for crop in ["Maize (hybrid)", "Beans (bush)", "Cassava", "Tomato", "Banana"]:
        assert pdr.symptom_options(crop)          # at least the general water problems
    for row in pdr.KEY:
        assert not any(pdr._DOSE.search(a) for a in row[5]), row[1]


# ---------- AI streaming ----------
class _Resp:
    def __init__(self, status, lines=None, body=None):
        self.status_code, self.ok, self._lines, self._body, self.encoding = status, status < 400, lines or [], body, None

    def iter_lines(self, decode_unicode=True):
        yield from self._lines

    def json(self):
        return self._body


def _ctx():
    inp = types.SimpleNamespace(crop="Maize", area_ha=1.0, method="Drip", head_m=10, months=["Jun"])
    return {"area": "test", "inputs": inp, "pump": {"needed": False}, "risk": []}


def test_stream_cache_and_fallback(monkeypatch):
    farm_ai._answers.clear()
    calls = []

    def ok(url, **kw):
        calls.append(kw["json"].get("stream"))
        return _Resp(200, ["data: " + json.dumps({"choices": [{"delta": {"content": p}}]}) for p in ("A ", "B")]
                     + ["data: [DONE]"])
    monkeypatch.setattr(farm_ai.requests, "post", ok)
    cfg = {"key": "k" * 39}
    assert "".join(farm_ai.ask_stream("Q one", _ctx(), [], cfg)) == "A B"
    calls.clear()
    assert "".join(farm_ai.ask_stream("q  ONE", _ctx(), [], cfg)) == "A B" and calls == []

    def fail_stream(url, **kw):
        return _Resp(503) if kw["json"].get("stream") else _Resp(200, body={"choices": [{"message": {"content": "Backup"}}]})
    monkeypatch.setattr(farm_ai.requests, "post", fail_stream)
    assert "".join(farm_ai.ask_stream("Q two", _ctx(), [], cfg)) == "Backup"
