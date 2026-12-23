"""The map of the dashboard and of the page "Insight maps": every layer, a large legend, and all results of a place in the panel beside it.

layer() gives class, colour and text of every sector or area for one map. page() makes the whole map as one small web page: touch a place and
the panel says what is happening there, why it matters, what to do next, and all its numbers. INFO says for every layer what kind of number
it is (observed, forecast, estimate), its dates, source and limits.
"""
from __future__ import annotations

import datetime as dt
import json

import streamlit as st

import areas
import farm_map
import hazards
import i18n
import insight as ins
import ndvi
import risk_maps as rm

FIRST = "Where to look first"
NDVI = "Vegetation health (NDVI)"
GREEN = "Greenness against normal"
WET = "Water in the plants"
CROP_MAP = "Crop suitability"
RAIN3 = "Rain of the last 3 months"
FC_RAIN = "Rain forecast, next 7 days"
FC_HEAT = "Heat forecast, next 7 days"
FLOOD = "Land under water at times"
RAIN = "Rain in a normal year"
TEMP = "Average temperature"
RISK = [v[0] for v in rm.RISKS.values()]
GROUPS = {"🛰️ Agricultural monitoring": [FIRST, NDVI, GREEN, WET, CROP_MAP], "🌦️ Climate risk": [RAIN3, FC_RAIN, FC_HEAT, FLOOD, *RISK, RAIN, TEMP]}
ALL = [x for g in GROUPS.values() for x in g]

RAIN_LIMITS, TEMP_LIMITS, WEEK_LIMITS, HOT_LIMITS = (900, 1100, 1300, 1500), (16, 18, 20, 22), (5, 25, 50, 100), (25, 29, 32, 35)
BLUES = [(222, 235, 247), (158, 202, 225), (107, 174, 214), (49, 130, 189), (8, 69, 148)]
HEATS = [(69, 117, 180), (145, 191, 219), (254, 224, 144), (252, 141, 89), (215, 48, 39)]
RISK_COLOURS = [(253, 232, 205), (247, 179, 106), (217, 107, 39), (150, 52, 8), (84, 20, 10)]    # light to dark = low to extreme
FIT_COLOURS = [(224, 224, 220), (209, 231, 196), (146, 201, 134), (65, 148, 82), (12, 84, 46)]
CHANGE = [(166, 97, 26), (223, 194, 125), (245, 245, 245), (128, 205, 143), (0, 122, 72)]          # brown = less, green = more
WETTER = [(166, 97, 26), (223, 194, 125), (245, 245, 245), (120, 180, 220), (20, 90, 160)]         # brown = less, blue = more
LOOK = [(70, 150, 100), (250, 214, 80), (244, 140, 40), (215, 40, 40)]
GREENNESS = ["Very little green", "Little green", "Some green", "Green", "Very green"]
GREY = (120, 130, 140)

OBS, FORE, EST, RULE = "Observed", "Forecast", "Estimate", "Reading by fixed rules"
S_NDVI = "MODIS (NASA), 250 m"
# layer: kind, source, what the map shows, limits
INFO = {
    FIRST: (RULE, "MODIS (NASA) and CHIRPS v3.0", "Plants and rain against their own normal, put together: red places need a visit first.", "It says where to look, not what the cause is."),
    NDVI: (OBS, S_NDVI, "How green the plants are.", "All green plants, not one crop. Grey = cloud or lake."),
    GREEN: (OBS, S_NDVI, "Greenness of the newest weeks against the same weeks of five years before.", "Late planting or cleared land also looks less green."),
    WET: (OBS, S_NDVI.replace("250", "500"), "Water in leaves and soil, from two infrared bands.", "Forest is always wetter than crops: compare places of the same kind."),
    CROP_MAP: (EST, "FAO Ecocrop, CHIRPS, NASA POWER, SoilGrids", "How well the climate and the soil fit this crop.", "Without markets, pests, soil depth or irrigation."),
    RAIN3: (OBS, "CHIRPS v3.0, about 5 km", "Rain of the three newest months against the same months of 2016–2025.", f"Grey = dry season here (normal rain under {ins.DRY_TIME} mm)."),
    FC_RAIN: (FORE, "Open-Meteo.com (CC BY 4.0)", "Rain expected in 7 days, one forecast for each district.", "A forecast can be wrong, most of all for thunderstorms."),
    FC_HEAT: (FORE, "Open-Meteo.com (CC BY 4.0)", "Hottest day in the next 7 days, one forecast for each district.", "Mountains and valleys of one district can differ by many degrees."),
    FLOOD: (OBS, "Global Surface Water 1984–2020, JRC / Copernicus, 30 m", "Share of the land that was under water at times (lakes and rivers not counted).", "Not a flood warning. Short floods and floods under trees or cloud are missing."),
    **{x: (EST if x in ("Soil erosion", "Heat") else OBS, "CHIRPS, NASA POWER, SoilGrids, SRTM, 2016–2025", rm.RISKS[k][1] + ".", "The usual climate, not the weather of today.")
       for k, x in zip(rm.RISKS, RISK)},
    RAIN: (OBS, "CHIRPS v3.0, 2016–2025", "Average rain of one year.", "The usual climate, not the weather of today."),
    TEMP: (EST, "NASA POWER 2016–2025, corrected for height", "Average temperature of the year.", "The usual climate, not the weather of today.")}


def day(x: str) -> str:
    return i18n.tr(f"{dt.date.fromisoformat(x):%d %b %Y}")


def dates(country: str, what: str) -> str:
    """The time that a layer is about."""
    if what == NDVI:
        x = ndvi.load(country)
        return f"{day(x['from'])} – {day(x['to'])}"
    w = ins.watch(country)
    months = " – ".join(i18n.tr(f"{dt.date.fromisoformat(m + '-01'):%b %Y}") for m in (w["months"][0], w["months"][-1]))
    if what in (GREEN, WET):
        return f"{day(w['from'])} – {day(w['to'])}"
    if what == FIRST:
        return f"{day(w['from'])} – {day(w['to'])} · {i18n.tr('rain')}: {months}"
    if what == RAIN3:
        return months
    if what in (FC_RAIN, FC_HEAT):
        return f"{day(str(dt.date.today()))} – {day(str(dt.date.today() + dt.timedelta(6)))}"
    return "1984–2020" if what == FLOOD else "2016–2025"


# ---------------- forecast for every district ----------------
@st.cache_data(ttl=6 * 3600, show_spinner=False, max_entries=22)
def _forecast(country: str) -> dict[str, dict]:
    import places
    names = [d for d, at in places.COUNTRIES[country].items() if at]
    got = hazards.forecast_many([places.COUNTRIES[country][d] for d in names])
    return {d: {"rain": round(sum(x["rain"] for x in g[:7]), 1), "hot": round(max(x["tmax"] for x in g[:7]), 1), "top": round(max(x["rain"] for x in g[:7]), 1)}
            for d, g in zip(names, got) if len(g) >= 7}


def forecast(country: str) -> dict[str, dict]:
    """{district: rain of 7 days, hottest day, wettest day}; {} when the service does not answer (asked again after five minutes)."""
    s = st.session_state
    now = dt.datetime.now().timestamp()
    if now - s.get("mv_down", 0) < 300:
        return {}
    try:
        return _forecast(country)
    except Exception as e:
        print("district forecast:", repr(e))
        s.mv_down = now
        return {}


# ---------------- layers ----------------
def _ranges(limits: tuple, unit: str) -> list[str]:
    return [f"< {limits[0]} {unit}", *(f"{a}–{b} {unit}" for a, b in zip(limits, limits[1:])), f"≥ {limits[-1]} {unit}"]


def risk_limits(risk: str) -> list[str]:
    _, _, unit, x, low = rm.RISKS[risk]
    u = f" {unit}" if unit else ""
    if low:
        return [f"≥ {x[0]}{u}", *(f"{b}–{a}{u}" for a, b in zip(x, x[1:])), f"< {x[-1]}{u}"]
    return [f"< {x[0]}{u}", *(f"{a}–{b}{u}" for a, b in zip(x, x[1:])), f"≥ {x[-1]}{u}"]


def _signed(v: int) -> str:
    return f"{v:+d} %".replace("-", "−")


def layer(country: str, what: str, crop: str = "") -> dict:
    """One map: class (None = no value), colours, names and limits of the classes, and the text of every sector or area."""
    codes, tr = rm.codes(country), i18n.tr

    def made(got: dict, colours, names, notes, none="No value"):
        return {"class": {c: g[0] if g else None for c, g in got.items()}, "text": {c: g[1] if g else tr(none) for c, g in got.items()},
                "colours": colours, "names": names, "notes": notes}
    if what == FIRST:
        got = {c: ins.reading(c) for c in codes}
        return made({c: (lv, f"{tr(ins.LEVELS[lv])} · {tr(ins.READINGS[k][0])}") if lv is not None else None for c, (k, lv) in got.items()}, LOOK, ins.LEVELS, [""] * 4, "Not enough data")
    if what == NDVI:
        x = ndvi.load(country)["sectors"]
        return made({c: (k := ndvi.level(x[c]), f"NDVI {x[c]:.2f} · {tr(GREENNESS[k])}") if c in x else None for c in codes}, ndvi.COLOURS, GREENNESS, ndvi.NAMES, "Not seen (cloud)")
    if what == GREEN:
        got = {c: ins.plants(c) for c in codes}
        return made({c: (p["class"], f"{_signed(p['pct'])} · NDVI {p['now']:.2f}, {tr('normal')} {p['normal']:.2f}") if p else None for c, p in got.items()}, CHANGE, ins.GREEN,
                    ["< −20 %", "−20 to −10 %", "−10 to +10 %", "+10 to +20 %", "> +20 %"], "Not seen (cloud)")
    if what == WET:
        got = {c: ins.wet(c) for c in codes}
        return made({c: (w["class"], f"{w['value']:.2f} · {tr(ins.WET[w['class']])}") if w else None for c, w in got.items()}, WETTER, ins.WET, _ranges(ins.WET_LIMITS, ""), "Not seen (cloud)")
    if what == RAIN3:
        got = {c: ins.rain(c) for c in codes}
        return made({c: (r["class"], f"{r['pct']} % {tr('of normal')} · {r['mm']} mm") if r["class"] is not None else None for c, r in got.items()}, WETTER, ins.RAIN, _ranges(ins.RAIN_LIMITS, "%"), "Dry season here")
    if what == FLOOD:
        got = {c: ins.flood(c) for c in codes}
        return made({c: (f["class"], f"{f['pct']:.1f} % · {tr(ins.FLOOD[f['class']])}") if f else None for c, f in got.items()}, BLUES, ins.FLOOD, _ranges(ins.FLOOD_LIMITS, "%"))
    if what in (FC_RAIN, FC_HEAT):
        fc, info = forecast(country), areas.index()
        limits, key, unit, colours = (WEEK_LIMITS, "rain", "mm", BLUES) if what == FC_RAIN else (HOT_LIMITS, "hot", "°C", HEATS)
        return made({c: (sum(v >= x for x in limits), f"{v:.0f} {unit}") if (v := fc.get(info[c]["district"], {}).get(key)) is not None else None for c in codes},
                    colours, _ranges(limits, unit), [""] * 5, "The forecast is not answering now")
    if what in (RAIN, TEMP):
        limits, colours, unit = (RAIN_LIMITS, BLUES, "mm") if what == RAIN else (TEMP_LIMITS, HEATS, "°C")
        value = {c: sum(rm.record(c)["rain"]) if what == RAIN else sum(rm.record(c)["temp"]) / 12 for c in codes}
        return made({c: (sum(v >= x for x in limits), f"{v:,.0f} {unit}") for c, v in value.items()}, colours, _ranges(limits, unit), [""] * 5)
    if what == CROP_MAP:
        fit = rm.crop_fit(crop, country)
        return made({c: (f["fit"], f"{tr(crop)}: {tr(rm.FIT[f['fit']])}" + (f" · {tr(f['why'])}" if f["why"] else "")) for c, f in fit.items()}, FIT_COLOURS, rm.FIT, [""] * 5)
    risk = next(k for k, v in rm.RISKS.items() if v[0] == what)
    n = len(rm.RISKS[risk][3]) + 1
    return made({c: (lv, f"{tr(rm.LEVELS[lv])} · {v:,} {rm.RISKS[risk][2]}".strip()) for c in codes for v, lv in [rm.risks(c)[risk]]}, RISK_COLOURS[:n], rm.LEVELS[:n], risk_limits(risk))


# ---------------- everything about one place ----------------
def facts(country: str) -> tuple[list[str], dict[str, list[str]]]:
    """(names of the numbers, {code: their values}) for the panel beside the map."""
    tr, fc, info = i18n.tr, forecast(country), areas.index()
    names = ["Plants now (NDVI)", "Plants against normal", "Water in the plants", "Rain of the last 3 months", "Forecast: rain in 7 days", "Forecast: hottest day", "Land under water at times",
             *RISK, "Rain in a normal year", "Best crops here"]
    out, best = {}, _best(country)
    for c in rm.codes(country):
        p, r, w, f, d = ins.plants(c), ins.rain(c), ins.wet(c), ins.flood(c), fc.get(info[c]["district"])
        none = "–"
        out[c] = [f"{p['now']:.2f}" if p else none, f"{_signed(p['pct'])} · {tr(ins.GREEN[p['class']])}" if p else none, tr(ins.WET[w["class"]]) if w else none,
                  f"{r['mm']} mm ({r['pct']} % {tr('of normal')})" if r["pct"] is not None else f"{r['mm']} mm · {tr('Dry season here')}",
                  f"{d['rain']:.0f} mm" if d else none, f"{d['hot']:.0f} °C" if d else none, f"{f['pct']:.1f} %" if f else none,
                  *(f"{tr(rm.LEVELS[lv])} ({v:,}{' ' + rm.RISKS[k][2] if rm.RISKS[k][2] else ''})" for k, (v, lv) in rm.risks(c).items()),
                  f"{sum(rm.record(c)['rain']):,.0f} mm", ", ".join(tr(x) for x in best[c])]
    return [tr(n) for n in names], out


@st.cache_data(show_spinner=False, max_entries=11)
def _best(country: str) -> dict[str, list[str]]:
    fits = {k: rm.crop_fit(k, country) for k in rm.CROPS}
    return {c: sorted(fits, key=lambda k: -fits[k][c]["score"])[:3] for c in rm.codes(country)}


# ---------------- the page ----------------
PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/leaflet@1.9.3/dist/leaflet.css"><script src="https://cdn.jsdelivr.net/npm/leaflet@1.9.3/dist/leaflet.js"></script>
<style>
*{box-sizing:border-box} html,body{margin:0;height:100%;background:#06182a;color:#eaf2f5;font:14px/1.4 "Source Sans Pro","Segoe UI",sans-serif}
#all{display:flex;height:100%;gap:0} #m{flex:1;min-width:0;background:#0b2236} #p{width:300px;overflow-y:auto;padding:12px 14px;border-left:1px solid #1d3b52}
h3{margin:0 0 2px;font-size:16px} h4{margin:12px 0 4px;font-size:12px;color:#7fd3a0;text-transform:uppercase;letter-spacing:.04em}
.s{color:#9db3c1;font-size:12.5px} .k{display:flex;align-items:center;gap:9px;margin:3px 0} .k i{width:26px;height:18px;border-radius:4px;flex:none;border:1px solid rgba(255,255,255,.35)}
.k b{font-weight:600} .k span{margin-left:auto;color:#9db3c1;font-size:12.5px;white-space:nowrap}
.tag{display:inline-block;border-radius:999px;padding:2px 10px;font-weight:700;font-size:12.5px;color:#06182a;margin:4px 0}
ul{margin:2px 0 0;padding-left:18px} table{width:100%;border-collapse:collapse;font-size:13px} td{padding:4px 0;border-bottom:1px solid #16334a;vertical-align:top} td:first-child{color:#9db3c1;padding-right:8px}
.leaflet-tooltip{background:#06182a;color:#fff;border:1px solid #2a5a45;border-radius:8px;font:600 13px "Segoe UI",sans-serif} .leaflet-tooltip:before{display:none}
.d{color:#fff;font:700 11.5px "Segoe UI",sans-serif;text-shadow:0 0 3px #000,0 0 3px #000,0 0 4px #000;white-space:nowrap;pointer-events:none;transform:translate(-50%,-50%);position:absolute}
button{background:#12344d;color:#eaf2f5;border:1px solid #2b536f;border-radius:8px;padding:5px 10px;font:600 12.5px inherit;cursor:pointer;margin:0 0 8px}
@media (max-width:640px){#all{flex-direction:column} #m{flex:0 0 56%} #p{width:auto;flex:1;border-left:0;border-top:1px solid #1d3b52}}
</style></head><body><div id="all"><div id="m"></div><div id="p"><div id="l"></div><div id="x"></div></div></div><script>
const D=__DATA__;
const esc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const map=L.map('m',{zoomSnap:.25,scrollWheelZoom:false,preferCanvas:true,attributionControl:true});
L.tileLayer(D.tiles,{maxZoom:17,attribution:'Imagery © Esri, Maxar, Earthstar Geographics'}).addTo(map);
map.createPane('over').style.zIndex=450; map.getPane('over').style.pointerEvents='none';
if(D.png) L.imageOverlay('data:image/png;base64,'+D.png.data,D.png.box,{opacity:.92}).addTo(map);
let chosen=null, mine=null;
const css=(c,me)=>({fillColor:D.png?'#000':(c===null?D.grey:D.colours[c]),fillOpacity:D.png?.01:.82,color:me?'#fff':'#0b2236',weight:me?3:.5,opacity:me?1:.55});
const by={};
D.places.forEach(p=>{const g=L.geoJSON(p.g,{style:css(p.c,p.id===D.me)});by[p.id]=g;g.p=p;
 g.bindTooltip(()=>'<b>'+esc(p.n)+'</b><br>'+esc(p.v),{sticky:true});
 g.on('click',()=>show(p.id)); g.addTo(map);});
const line=D.districts.map(d=>L.polyline(d.lines.map(r=>r.map(q=>[q[1],q[0]])),{color:'#fff',weight:1.3,opacity:.85,interactive:false,pane:'over'}).addTo(map));
if(D.me&&by[D.me]) by[D.me].bringToFront();
const names=L.layerGroup().addTo(map);
function label(){names.clearLayers();const used=[],size=map.getSize();
 D.districts.forEach(d=>{const q=map.latLngToContainerPoint(d.at),w=d.n.length*6.6+6,b=[q.x-w/2,q.y-9,q.x+w/2,q.y+9];
  if(b[0]<0||b[2]>size.x||b[1]<0||b[3]>size.y) return;
  if(used.some(u=>b[0]<u[2]&&b[2]>u[0]&&b[1]<u[3]&&b[3]>u[1])) return;
  used.push(b);L.marker(d.at,{interactive:false,pane:'over',icon:L.divIcon({className:'',iconSize:[0,0],html:'<div class="d">'+esc(d.n)+'</div>'})}).addTo(names);});}
map.on('zoomend moveend resize',label);
const legend=()=>'<h3>'+esc(D.title)+'</h3><div class="s">'+esc(D.about)+'</div><h4>'+esc(D.w.legend)+'</h4>'+
 D.names.map((n,i)=>'<div class="k"><i style="background:'+D.colours[i]+'"></i><div><b>'+esc(n)+'</b>'+(D.notes[i]?'<div class="s">'+esc(D.notes[i])+'</div>':'')+'</div><span>'+D.count[i]+' '+esc(D.w.places)+'</span></div>').reverse().join('')+
 (D.empty?'<div class="k"><i style="background:'+D.grey+'"></i><b>'+esc(D.none)+'</b><span>'+D.empty+' '+esc(D.w.places)+'</span></div>':'')+
 '<div class="s" style="margin-top:8px"><b>'+esc(D.kind)+'</b> · '+esc(D.dates)+'<br>'+esc(D.source)+'<br>'+esc(D.limits)+'</div>';
function show(id){const p=by[id].p,r=D.readings[p.r];
 if(chosen&&by[chosen]) by[chosen].setStyle(css(by[chosen].p.c,chosen===D.me));
 chosen=id;by[id].setStyle({color:'#ffd400',weight:3.5,opacity:1});by[id].bringToFront();
 document.getElementById('l').innerHTML='';
 document.getElementById('x').innerHTML='<button onclick="back()">← '+esc(D.w.back)+'</button><h3>📍 '+esc(p.n)+'</h3><div class="tag" style="background:'+(p.l===null?D.grey:D.look[p.l])+'">'+esc(!p.l?r[0]:D.levels[p.l]+' · '+r[0])+'</div>'+
 '<h4>'+esc(D.w.what)+'</h4>'+esc(r[1])+'<h4>'+esc(D.w.why)+'</h4>'+esc(r[2])+(p.e?' '+esc(p.e):'')+'<h4>'+esc(D.w.next)+'</h4><ul>'+r[3].map(t=>'<li>'+esc(t)+'</li>').join('')+'</ul>'+
 '<h4>'+esc(D.w.all)+'</h4><table>'+D.facts.map((f,i)=>'<tr><td>'+esc(f)+'</td><td>'+esc(p.f[i])+'</td></tr>').join('')+'</table>';
 document.getElementById('p').scrollTop=0;}
function back(){if(chosen) by[chosen].setStyle(css(by[chosen].p.c,chosen===D.me));chosen=null;document.getElementById('x').innerHTML='';
 document.getElementById('l').innerHTML='<div class="s" style="background:#12344d;border-radius:8px;padding:7px 10px;margin-bottom:10px">👆 '+esc(D.w.touch)+'</div>'+legend();}
back(); map.fitBounds(D.box,{padding:[6,6]}); label();
new ResizeObserver(()=>{map.invalidateSize();if(!mine){map.fitBounds(D.box,{padding:[6,6]});}}).observe(document.getElementById('m'));
map.on('dragstart zoomstart',e=>{if(e.type==='dragstart') mine=1;});
</script></body></html>"""


@st.cache_data(show_spinner=False, max_entries=80)
def page(country: str, what: str, crop: str, code: str | None, lang: str, stamp: str, district: str | None = None) -> str:
    """The whole map as one page. stamp = date of the data, so that newer data makes a new page. district: look closer at one district."""
    tr, x, shapes, info = i18n.tr, layer(country, what, crop), rm.light_shapes(), areas.index()
    names, values = facts(country)
    reads = {c: ins.reading(c) for c in x["class"]}
    green = ndvi.load(country) if what == NDVI else None
    inside = [c for c in x["class"] if info[c]["district"] == district] or list(x["class"])
    b = [f([info[c]["box"][i] for c in inside]) for i, f in enumerate((min, min, max, max))]
    kind, source, about, limits = INFO[what]
    css = lambda c: "#%02x%02x%02x" % tuple(c)                                       # noqa: E731
    outline = areas.unpack(areas.FOLDER / f"districts_{ins.CODE[country]}.json.gz")
    have = [c for c in x["class"].values() if c is not None]
    short = lambda d: d.split(" (")[0]                                                  # noqa: E731
    data = {
        "tiles": farm_map.ESRI.format("World_Imagery"), "grey": css(GREY), "colours": [css(c) for c in x["colours"]], "look": [css(c) for c in LOOK], "me": code,
        "levels": [tr(t) for t in ins.LEVELS], "names": [tr(n) for n in x["names"]], "notes": [tr(n) if n else "" for n in x["notes"]],
        "count": [have.count(i) for i in range(len(x["names"]))], "empty": len(x["class"]) - len(have), "none": next((x["text"][c] for c, v in x["class"].items() if v is None), ""),
        "title": tr(what) + (f": {tr(crop)}" if what == CROP_MAP else ""), "about": tr(about), "kind": tr(kind), "dates": dates(country, what), "source": f"{tr('Source')}: {tr(source)}", "limits": tr(limits),
        "png": {"data": green["png"], "box": [[green["box"][1], green["box"][0]], [green["box"][3], green["box"][2]]]} if green else None,
        "box": [[b[1], b[0]], [b[3], b[2]]], "facts": names, "readings": {k: [tr(r[0]), tr(r[1]), tr(r[2]), [tr(t) for t in r[3]]] for k, r in ins.READINGS.items()},
        "districts": sorted(({"n": short(d), **v} for d, v in outline.items()), key=lambda d: -sum(len(r) for r in d["lines"])),
        "w": {k: tr(v) for k, v in {"legend": "Legend", "places": "places", "back": "Back to the legend", "what": "What is happening", "why": "Why it matters", "next": "What to do next",
                                    "all": "All results for this place", "touch": "Touch a place on the map to see all its results."}.items()},
        "places": [{"id": c, "g": shapes[c], "n": f"{info[c]['sector']}, {short(info[c]['district'])}", "v": x["text"][c], "c": x["class"][c], "r": reads[c][0], "l": reads[c][1],
                    "e": tr(ins.extra(c)), "f": values[c]} for c in x["class"]]}
    return PAGE.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))


def show(country: str, what: str, crop: str, code: str | None, height: int, district: str | None = None) -> None:
    stamp = f"{ndvi.load(country)['to']} {ins.watch(country)['to']} {dt.date.today()} {bool(forecast(country))}"
    st.components.v1.html(page(country, what, crop if what == CROP_MAP else "", code, i18n.lang(), stamp, district), height=height)
