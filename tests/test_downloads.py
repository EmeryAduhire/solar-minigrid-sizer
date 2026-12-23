"""Every page with results gives an Excel file beside them, with the same numbers as the page."""
import io

import openpyxl
import pandas as pd
import pytest

import downloads
import farm_map
from test_areas import APP, AppTest


def _open(monkeypatch, page, lang="en", **more):
    got = {}
    real = downloads.buttons

    def spy(key, name, xls=None, pdf=None, **k):
        got[key] = (xls, pdf)
        return real(key, name, xls, pdf, **k)
    monkeypatch.setattr(downloads, "buttons", spy)
    at = AppTest.from_file(APP, default_timeout=60)
    for k, v in {"for": page, "place": "Musanze", "lang": lang, **more}.items():
        at.query_params[k] = v
    at.run()
    assert not at.exception, at.exception
    return at, got


def _book(xls):
    return openpyxl.load_workbook(io.BytesIO(xls))


@pytest.mark.parametrize("page,keys,pdf", [("boq", ["boq"], True), ("farm", ["farm", "farm_top"], True), ("greenhouse", ["gh", "gh_top"], True),
                                           ("power", ["power", "power_top"], True), ("plan", ["plan", "plan_top"], False), ("risk", ["risk"], False),
                                           ("water", ["formula", "gauges"], False)])
def test_excel_beside_the_results(monkeypatch, page, keys, pdf):
    _, got = _open(monkeypatch, page)
    for k in keys:
        xls, p = got[k]
        for ws in _book(xls).worksheets:
            assert ws.max_row > 1 and ws["A1"].font.bold and ws.freeze_panes == "A2"
        assert not pdf or p().startswith(b"%PDF")            # the PDF is made on the click


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_boq_file_has_the_total_of_the_page(monkeypatch, lang):
    at, got = _open(monkeypatch, "boq", lang)
    wb = _book(got["boq"][0])
    rows = list(wb.worksheets[0].iter_rows(values_only=True))
    shown = int("".join(ch for ch in at.metric[0].value if ch.isdigit()))
    col = rows[0].index(next(h for h in rows[0] if h and "(USD)" in h and h.split()[0] in ("Amount", "Montant")))
    assert "TOTAL" in rows[-1] and rows[-1][col] == shown and abs(sum(r[col] for r in rows[1:-1]) - shown) <= len(rows)
    assert len(wb.sheetnames) == 4


def test_measured_shapes(monkeypatch):
    def ring(d):
        return {"geometry": {"type": "Polygon", "coordinates": [[[29.6, -1.5], [29.6 + d, -1.5], [29.6 + d, -1.5 + d], [29.6, -1.5 + d], [29.6, -1.5]]]}}
    monkeypatch.setattr(farm_map, "st_folium", lambda m, **k: {"all_drawings": [ring(.001), ring(.002)]})
    at, got = _open(monkeypatch, "measure")
    ws = _book(got["measure"][0]).worksheets[0]
    last = [c.value for c in ws[ws.max_row]]
    assert last[0] == "TOTAL" and abs(last[1] - float(at.metric[0].value.split(" ")[0].replace(",", ""))) <= 1


def test_water_problem(monkeypatch):
    at, got = _open(monkeypatch, "water")
    at.button(key="wt_ex_Canal").click().run()
    assert not at.exception and _book(got["water"][0]).sheetnames == ["Solution", "Given", "Problem"]


def test_typed_formula_stays_text():
    ws = _book(downloads.excel({"A": pd.DataFrame({"x": ["=1+1", "ok"], "Year": [2026, 2027]}), "Empty": pd.DataFrame()})).worksheets
    assert len(ws) == 1 and ws[0]["A2"].data_type == "s" and ws[0]["B2"].number_format == "General"


def test_a_file_made_after_the_click_keeps_the_language(monkeypatch):
    """Streamlit makes it in another thread, where the page and its language are not known."""
    from concurrent.futures import ThreadPoolExecutor

    import downloads
    import i18n
    monkeypatch.setattr(downloads, "AT_ONCE", False)
    made = []

    def build(x):
        made.append(x)
        return i18n.tr(x).encode()
    with i18n.fixed("fr"):
        work = downloads.later(build, "Quotation")
    english = downloads.later(build, "Quotation")
    assert not made                                         # nothing is made before the click
    with ThreadPoolExecutor(1) as pool:
        assert pool.submit(work).result() == b"Devis" and pool.submit(english).result() == b"Quotation"
    assert i18n.lang() == "en"
