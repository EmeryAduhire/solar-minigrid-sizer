"""PDF (A4): farm management report – business plan, season plan, budget, tasks, stock, harvest, climate-risk plan."""
import datetime as dt
import io

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

import areas as rg
import farm_mgmt as fm
import farm_records
import i18n
from minigrid_pdf import A4, BLUE, GREEN, ORANGE, _clean, _foot, _head, _rows, _table, _wrap


def _cut(s, n):
    s = i18n.tr(str(s or ""))
    return s if len(s) <= n else s[:n - 1] + "…"


def _short(status: str) -> str:
    for key, word in (("Negative", "CHECK"), ("Buy now", "BUY NOW"), ("minimum", "Low"), ("later", "Buy later")):
        if key in status:
            return word
    return "OK"


class _Doc:
    def __init__(self, title_sub):
        self.pages, self.sub = [], title_sub
        self.fig, self.y = None, 0

    def page(self, title):
        self.fig = Figure(figsize=A4)
        _head(self.fig, title, self.sub)
        self.pages.append(self.fig)
        self.y = .9
        return self.fig

    def need(self, h, title):
        if self.y - h < .08:
            self.page(title + " (continued)")

    def heading(self, text, title):
        self.need(.06, title)
        self.y -= .025
        self.fig.text(.08, self.y, text, fontsize=12.5, fontweight="bold", color=GREEN)
        self.y -= .012

    def table(self, cols, rows, xs, title, step=.019, size=8.2):
        i = 0
        while i < len(rows):
            room = max(int((self.y - .1) / step) - 1, 1)
            chunk = rows[i:i + room]
            self.y = _table(self.fig, self.y - .012, cols, chunk, xs, step=step, size=size) - .01
            i += len(chunk)
            if i < len(rows):
                self.page(title + " (continued)")

    def text(self, t, title, size=8.8, width=112):
        self.need(.03, title)
        self.y = _wrap(self.fig, .08, self.y - .006, t, width, size=size, step=.0148)


def build(book: dict, boqs: dict, fc_days: list, today: dt.date) -> bytes:
    f = book["farm"]
    cur = f.get("currency", "USD")
    m = lambda v: f"{cur} {fm.num(v):,.0f}"   # noqa: E731
    at = rg.info(f.get("sector_code"))
    place = f"{at['sector']}{' sector' if at['country'] == 'Rwanda' else ''}, {at['district']}" if at else f.get("district") or ""
    doc = _Doc(f"{f.get('name')}  ·  {place}  ·  {today:%d %b %Y}")
    t = fm.totals(book, boqs)
    perf = fm.performance(book, boqs)

    # ---- 1 business plan ----
    T = "Farm business plan"
    fig = doc.page(T)
    if f.get("name", "").startswith("DEMO"):
        fig.text(.08, doc.y, "DEMO farm: example data, not records of a real farm.", fontsize=10, color=ORANGE,
                 fontweight="bold")
        doc.y -= .022
    if f.get("owner"):
        fig.text(.08, doc.y, _clean(f"Owner: {f['owner']}"), fontsize=10)
        doc.y -= .01
    doc.y = _rows(fig, doc.y, [("Farm land", f"{fm.plots_area(book) / 10000:,.2f} ha in {len(book['plots'])} plots"),
                               ("Planned production cost", m(t["planned_cost"])),
                               ("Expected harvest / income", f"{t['planned_kg']:,.0f} kg / {m(t['planned_income'])}"),
                               ("Expected profit (before whole-farm costs)", m(t["planned_income"] - t["planned_cost"])),
                               ("Spent so far / income so far", f"{m(t['actual_cost'])} / {m(t['income'])}"),
                               ("Net profit so far", m(t["net_profit"]))], step=.023, size=9.8)
    goals = fm.goal_progress(book, boqs)
    if goals:
        doc.heading("Goals", T)
        doc.table(["Goal", "Target", "Achieved", "Progress", "By"],
                  [(_cut(g["Goal"], 50), f"{g['Target']:,.0f}", f"{g['Achieved']:,.0f}",
                    f"{g['Progress %']}%" if g["Progress %"] is not None else "-", g["By"] or "") for g in goals],
                  [(.08, "left"), (.6, "right"), (.72, "right"), (.82, "right"), (.92, "right")], T)
    if perf:
        doc.heading("Season production plan", T)
        doc.table(["Crop plan", "ha", "Harvest kg", f"Cost", "Income", "Profit"],
                  [(_cut(r["Crop plan"], 52), f"{r['Area (ha)']:.2f}", f"{r['Planned harvest (kg)']:,}", f"{r['Planned cost']:,.0f}",
                    f"{r['Planned income']:,.0f}", f"{r['Planned income'] - r['Planned cost']:,.0f}") for r in perf],
                  [(.08, "left"), (.56, "right"), (.66, "right"), (.76, "right"), (.85, "right"), (.92, "right")], T)
        doc.text(f"Money in {cur}. Costs from the crop BOQ (typical quantities; prices typical or entered by the farm).", T, 8)

    mark = farm_records.score(book, boqs, today)
    if mark["total"] is not None:
        doc.need(.26, T)
        doc.heading(f"{i18n.tr('Farm score')}: {mark['total']} / 100", T)
        doc.table(["Part", "Points", "What the records say"],
                  [(i18n.tr(p["name"]), "-" if p["points"] is None else p["points"], _cut(p["fact"], 78)) for p in mark["parts"]],
                  [(.08, "left"), (.36, "right"), (.4, "left")], T)
        doc.text("The score is only as good as the records, and nobody has checked them. It is not a certificate and not a credit rating.", T, 8)

    # ---- 2 budget and performance ----
    T = "Budget and performance"
    doc.page(T)
    bud = fm.budget(book, boqs)
    if bud:
        ax = doc.fig.add_axes([.12, .66, .8, .2])
        x = range(len(bud))
        ax.bar([i - .2 for i in x], [b["Planned"] for b in bud], .4, color=BLUE, label="Planned")
        ax.bar([i + .2 for i in x], [b["Actual"] for b in bud], .4, color=ORANGE, label="Actual")
        ax.set_xticks(list(x), [_cut(b["Category"], 14) for b in bud], fontsize=7.5, rotation=20)
        ax.tick_params(labelsize=7.5)
        ax.legend(fontsize=8, frameon=False)
        ax.set_ylabel(cur, fontsize=8)
        doc.y = .6
        doc.table(["Category", "Planned", "Actual", "Difference", "Used"],
                  [(b["Category"], f"{b['Planned']:,.0f}", f"{b['Actual']:,.0f}", f"{b['Difference']:,.0f}",
                    f"{b['Used %']}%" if b["Used %"] is not None else "-") for b in bud],
                  [(.08, "left"), (.5, "right"), (.64, "right"), (.8, "right"), (.92, "right")], T)
    if perf:
        doc.heading("Planned and actual by crop plan", T)
        doc.table(["Crop plan", "Plan kg", "Real kg", "Loss", "Cost", "Income", "Gross"],
                  [(_cut(r["Crop plan"], 44), f"{r['Planned harvest (kg)']:,}", f"{r['Actual harvest (kg)']:,}",
                    f"{r['Post-harvest loss %']}%" if r["Post-harvest loss %"] is not None else "-",
                    f"{r['Actual cost']:,.0f}", f"{r['Actual income']:,.0f}", f"{r['Gross profit']:,.0f}") for r in perf],
                  [(.08, "left"), (.52, "right"), (.61, "right"), (.68, "right"), (.77, "right"), (.85, "right"), (.92, "right")], T)
    ws = fm.worker_stats(book)
    if ws:
        doc.heading("Workers", T)
        doc.table(["Worker", "Tasks", "Done", "On time", "Person-days"],
                  [(_cut(w["Worker"], 40), w["Tasks given"], w["Tasks done"], f"{w['On time %']}%", w["Person-days done"]) for w in ws],
                  [(.08, "left"), (.55, "right"), (.67, "right"), (.8, "right"), (.92, "right")], T)

    # ---- 3 tasks next 60 days + stock ----
    T = "Activity schedule (next 60 days)"
    doc.page(T)
    names = {p["id"]: fm.plan_label(p) for p in book["crop_plans"]}
    up = sorted([x for x in book["tasks"] if x.get("status") not in ("Done", "Cancelled") and fm.d(x.get("due"))
                 and fm.d(x["due"]) <= today + dt.timedelta(days=60)], key=lambda x: x["due"])
    if up:
        doc.table(["Due", "Task", "Crop plan", "Worker", "Status"],
                  [(f"{fm.d(x['due']):%d %b}" + (" LATE" if fm.d(x["due"]) < today else ""), _cut(x["task"], 44),
                    _cut(names.get(x.get("plan_id"), ""), 34), _cut(x.get("worker"), 14), x.get("status")) for x in up],
                  [(.08, "left"), (.19, "left"), (.55, "left"), (.8, "left"), (.92, "right")], T, size=7.8)
    else:
        doc.text("No open tasks in the next 60 days.", T)
    T = "Stock"
    doc.heading("Stock", T)
    rep = fm.stock_report(book, today)
    if rep:
        doc.table(["Item", "In stock", "Next 30 d", "Buy now", "Status"],
                  [(_cut(r["Item"], 46), f"{r['In stock']:,g} {r['Unit'][:6]}", f"{r['Needed next 30 days']:,g}",
                    f"{r['To buy now']:,g}", _short(r["Status"])) for r in rep],
                  [(.08, "left"), (.58, "right"), (.68, "right"), (.78, "right"), (.92, "right")], T, size=7.6)

    # ---- 4 harvest + climate risk ----
    T = "Harvest and climate-risk plan"
    doc.page(T)
    if perf:
        hv = [(_cut(fm.plan_label(p), 50), f"{boqs[p['id']]['harvest']:%d %b %Y}", f"{boqs[p['id']]['harvest_kg']:,}",
               next((f"{r['Actual harvest (kg)']:,}" for r in perf if r["id"] == p["id"]), "0"))
              for p in book["crop_plans"] if boqs.get(p["id"])]
        doc.table(["Crop plan", "Harvest from", "Expected kg", "Harvested kg"], hv,
                  [(.08, "left"), (.62, "right"), (.77, "right"), (.92, "right")], T)
    rp = fm.risk_plan(book, boqs, None)
    for a in fm.weather_task_risks(book, fc_days, today)[:8]:
        doc.text(f"Forecast check {a['Due']}: {a['Task']} – {a['Weather risk']}", T)
    for head, lines in (("Drought preparedness", rp["dry_months"] + rp["drought"]),
                        ("Flood preparedness", rp["wet_months"] + rp["flood"]),
                        ("Soil erosion", rp["erosion"]), ("Save water", rp["water_saving"]),
                        ("Agroforestry", rp["trees"])):
        doc.heading(head, T)
        for ln in lines:
            doc.text("• " + ln, T)
    sat = sorted(book.get("satellite", []), key=lambda x: (x.get("field", ""), x.get("date", "")))
    if sat:
        doc.heading("Satellite monitoring record (Sentinel-2)", T)
        doc.table(["Field", "Date", "NDVI", "Usual", "NDMI", "Clear"],
                  [(_cut(x.get("field"), 40), x.get("date"), f"{x['ndvi']:.2f}",
                    f"{x['usual_ndvi']:.2f}" if x.get("usual_ndvi") is not None else "-", f"{x['ndmi']:.2f}",
                    f"{x.get('clear_pct')}%") for x in sat],
                  [(.08, "left"), (.5, "left"), (.64, "right"), (.73, "right"), (.82, "right"), (.92, "right")], T)
        for x in sat:
            if x.get("level") == "watch":
                doc.text(f"• {x['field']} {x['date']}: {x['interpretation']}", T)
        doc.text("NDVI and NDMI are observations of reflected light (Sentinel-2 L2A, cloud-masked); the notes are "
                 "interpretations to check in the field, not yield measurements.", T, 7.8)
    reps = sorted(book.get("disease_reports", []), key=lambda x: x.get("date", ""))
    if reps:
        doc.heading("Plant health records", T)
        doc.table(["Date", "Plot", "Crop", "Possible problem", "How", "Status"],
                  [(x.get("date"), _cut(x.get("plot") or "-", 8), _cut(x.get("crop"), 16), _cut(x.get("problem"), 34),
                    "photo AI" if "Photo" in x.get("method", "") else "symptoms", x.get("status")) for x in reps],
                  [(.08, "left"), (.2, "left"), (.28, "left"), (.45, "left"), (.74, "left"), (.92, "right")], T, size=7.8)
        doc.text("Possible causes from a photo (AI) or from symptoms: not a confirmed diagnosis unless the status says "
                 "'Confirmed by expert'.", T, 7.8)
    rot = fm.rotation_check(book)
    if rot:
        doc.heading("Crop rotation", T)
        for r in rot:
            doc.text(f"• Plot {r['Plot']}: {r['Finding']} {r['Advice']}", T)
    doc.text("Climate: NASA POWER average year; forecast: Open-Meteo model (not an observation). Check the official "
             "seasonal forecast (Meteo Rwanda, ICPAC) and the local agronomist.", T, 7.8)

    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        for i, fg in enumerate(doc.pages, 1):
            _foot(fg, i)
            pdf.savefig(fg)
    return buf.getvalue()
