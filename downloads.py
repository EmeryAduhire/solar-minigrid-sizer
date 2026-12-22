"""Excel files that are ready to read or print, and the PDF / Excel buttons shown beside the results."""
from __future__ import annotations

import io

import pandas as pd
import streamlit as st
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
HEAD, TOTAL = PatternFill("solid", fgColor="2E7D32"), PatternFill("solid", fgColor="E8F5E9")
WIDEST = 60


def polish(xw) -> None:
    """Coloured titles, readable widths and numbers, on every sheet of an open ExcelWriter. Call it last."""
    for ws in xw.book.worksheets:
        ws.freeze_panes = "A2"
        wide: dict[int, int] = {}
        for row in ws.iter_rows():
            total = any(c.value == "TOTAL" for c in row)
            for c in row:
                v = c.value
                if c.data_type == "f":                      # a typed text such as "=1+1" stays a text
                    c.data_type = "s"
                if c.row == 1:
                    c.fill, c.font = HEAD, Font(bold=True, color="FFFFFF")
                elif isinstance(v, float) and v != int(v):
                    c.number_format = "#,##0.00" if abs(v) >= 1 else "0.####"
                elif isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) >= 10000:      # years stay 2026, not 2,026
                    c.number_format = "#,##0"
                if total:
                    c.fill, c.font = TOTAL, Font(bold=True)
                n = len(f"{v:,.2f}" if isinstance(v, float) else str(v)) if v is not None else 0
                wide[c.column] = max(wide.get(c.column, 8), n + 2)
                c.alignment = Alignment(wrap_text=n > WIDEST, vertical="top")
        for i, n in wide.items():
            ws.column_dimensions[get_column_letter(i)].width = min(n, WIDEST)
        ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True


def excel(sheets: dict[str, pd.DataFrame]) -> bytes:
    """One sheet for each table; empty tables are left out."""
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for name, df in sheets.items():
            if not df.empty:
                df.to_excel(xw, sheet_name=name[:31], index=False)
        polish(xw)
    return buf.getvalue()


def with_total(df: pd.DataFrame, label: str, columns: list[str]) -> pd.DataFrame:
    """The table with a last line TOTAL, added up over these columns."""
    last = {**dict.fromkeys(df.columns), label: "TOTAL", **{c: df[c].sum() for c in columns}}
    return pd.DataFrame([*df.astype(object).to_dict("records"), last], columns=df.columns, dtype=object)


def pairs(items: dict) -> pd.DataFrame:
    return pd.DataFrame({"Item": list(items), "Value": pd.Series(list(items.values()), dtype=object)})


def buttons(key: str, name: str, xls: bytes | None = None, pdf: bytes | None = None, disabled: bool = False, columns=None) -> None:
    """The two download buttons. name = file name without its ending."""
    a, b = columns or st.columns(2)
    if xls:
        a.download_button("📊 Download Excel", xls, f"{name}.xlsx", XLSX, key=f"dl_x_{key}", type="primary", use_container_width=True, disabled=disabled)
    if pdf:
        b.download_button("📄 Download PDF", pdf, f"{name}.pdf", "application/pdf", key=f"dl_p_{key}", use_container_width=True, disabled=disabled)
