"""GIS files without a GIS library: Shapefile (zip), GeoPackage and GeoTIFF, reading and writing. No screen code.

Shapes are written in longitude and latitude (WGS 84, EPSG:4326). Files in UTM or another transverse Mercator system (also the national grid of Rwanda) are turned into it when they are read.
"""
from __future__ import annotations

import datetime as dt
import io
import math
import re
import sqlite3
import struct
import zipfile

WGS84 = 'GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
A, F = 6378137.0, 1 / 298.257223563
MOST = 60_000_000                                           # bytes one file may unpack to


# ---------------- transverse Mercator (Krueger series, better than 1 mm inside a zone) ----------------
class TM:
    def __init__(self, lon0: float, lat0: float = 0.0, k: float = .9996, fe: float = 500000.0, fn: float = 0.0):
        self.lon0, self.k, self.fe = lon0, k, fe
        n = F / (2 - F)
        self.r = A / (1 + n) * (1 + n ** 2 / 4 + n ** 4 / 64)
        self.al = (n / 2 - 2 * n ** 2 / 3 + 5 * n ** 3 / 16, 13 * n ** 2 / 48 - 3 * n ** 3 / 5, 61 * n ** 3 / 240)
        self.be = (n / 2 - 2 * n ** 2 / 3 + 37 * n ** 3 / 96, n ** 2 / 48 + n ** 3 / 15, 17 * n ** 3 / 480)
        self.e = 2 * math.sqrt(n) / (1 + n)
        self.fn = 0.0
        self.fn = fn - (self.xy(lon0, lat0)[1] if lat0 else 0.0)

    def xy(self, lon: float, lat: float) -> tuple[float, float]:
        s, d = math.sin(math.radians(lat)), math.radians(lon - self.lon0)
        t = math.sinh(math.atanh(s) - self.e * math.atanh(self.e * s))
        xi, eta = math.atan2(t, math.cos(d)), math.atanh(math.sin(d) / math.hypot(1, t))
        x = eta + sum(a * math.cos(2 * j * xi) * math.sinh(2 * j * eta) for j, a in enumerate(self.al, 1))
        y = xi + sum(a * math.sin(2 * j * xi) * math.cosh(2 * j * eta) for j, a in enumerate(self.al, 1))
        return self.fe + self.k * self.r * x, self.fn + self.k * self.r * y

    def lonlat(self, x: float, y: float) -> tuple[float, float]:
        xi, eta = (y - self.fn) / (self.k * self.r), (x - self.fe) / (self.k * self.r)
        a = xi - sum(b * math.sin(2 * j * xi) * math.cosh(2 * j * eta) for j, b in enumerate(self.be, 1))
        b_ = eta - sum(b * math.cos(2 * j * xi) * math.sinh(2 * j * eta) for j, b in enumerate(self.be, 1))
        chi = math.asin(math.sin(a) / math.cosh(b_))
        q = math.asinh(math.tan(chi))
        lat = chi
        for _ in range(6):
            lat = math.asin(math.tanh(q + self.e * math.atanh(self.e * math.sin(lat))))
        return self.lon0 + math.degrees(math.atan2(math.sinh(b_), math.cos(a))), math.degrees(lat)


def utm(epsg: int) -> TM | None:
    if 32601 <= epsg <= 32660 or 32701 <= epsg <= 32760:
        return TM((epsg % 100) * 6 - 183, fn=0.0 if epsg < 32700 else 1e7)
    return None


def from_wkt(wkt: str) -> TM | None:
    """None = longitude and latitude. A system that is not transverse Mercator is refused."""
    if not re.search(r"PROJCS|PROJCRS|PROJECTEDCRS", wkt, re.I):
        return None
    if not re.search(r"transverse[_ ]mercator|gauss[_ ]kruger", wkt, re.I):
        raise ValueError("This map system is not supported. Save the file in WGS 84 (EPSG:4326) or UTM.")

    def p(name, usual):
        m = re.search(rf'PARAMETER\["(?:{name})"\s*,\s*([-+\d.eE]+)', wkt, re.I)
        return float(m.group(1)) if m else usual
    return TM(p("central_meridian|longitude of natural origin", 0), p("latitude_of_origin|latitude of natural origin", 0), p("scale_factor|scale factor at natural origin", .9996),
              p("false_easting", 500000), p("false_northing", 0))


# ---------------- writing shapes ----------------
def _ccw(ring) -> float:
    return sum((b[0] - a[0]) * (b[1] + a[1]) for a, b in zip(ring, ring[1:]))          # > 0: clockwise


def _closed(ring):
    r = [(float(x), float(y)) for x, y in ring]
    return r if r[0] == r[-1] else [*r, r[0]]


def _fields(rows: list[dict]) -> list[tuple[str, str, int, int]]:
    out, seen = [], set()
    for k in dict.fromkeys(k for r in rows for k in r["props"]):
        vals = [r["props"].get(k) for r in rows]
        num = all(isinstance(v, (int, float)) and not isinstance(v, bool) or v is None for v in vals)
        name = re.sub(r"\W", "_", k)[:10].upper()
        while name in seen:
            name = name[:8] + str(len(seen))
        seen.add(name)
        out.append((k, name, "N", 18) if num else (k, name, "C", min(max([len(str(v).encode("utf-8")) for v in vals if v is not None] + [1]), 200)))
    return out


def shapefile(layers: dict[str, list[dict]]) -> bytes:
    """zip with one Shapefile for each layer. layers = {name: [{'type': 'Polygon' | 'LineString' | 'Point', 'xy': [(lon, lat)], 'props': {...}}]}"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, rows in layers.items():
            if not rows:
                continue
            code = {"Polygon": 5, "LineString": 3, "Point": 1}[rows[0]["type"]]
            shp, shx, pos = [], [], 50
            for i, r in enumerate(rows, 1):
                pts = _closed(r["xy"]) if code == 5 else [(float(x), float(y)) for x, y in r["xy"]]
                if code == 5 and _ccw(pts) < 0:
                    pts = pts[::-1]                          # outer rings go clockwise in a Shapefile
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                body = struct.pack("<i2d", 1, *pts[0]) if code == 1 else (struct.pack("<i4d3i", code, min(xs), min(ys), max(xs), max(ys), 1, len(pts), 0) + b"".join(struct.pack("<2d", *p) for p in pts))
                shp.append(struct.pack(">2i", i, len(body) // 2) + body)
                shx.append(struct.pack(">2i", pos, len(body) // 2))
                pos += 4 + len(body) // 2
            al = [p for r in rows for p in r["xy"]]
            box = (min(p[0] for p in al), min(p[1] for p in al), max(p[0] for p in al), max(p[1] for p in al))
            top = lambda words: struct.pack(">7i", 9994, 0, 0, 0, 0, 0, words) + struct.pack("<2i8d", 1000, code, *box, 0, 0, 0, 0)          # noqa: E731
            z.writestr(f"{name}.shp", top(pos) + b"".join(shp))
            z.writestr(f"{name}.shx", top(50 + 4 * len(rows)) + b"".join(shx))
            fl = _fields(rows) or [("id", "ID", "N", 18)]
            d = dt.date.today()
            head = struct.pack("<4BIHH20x", 3, d.year - 1900, d.month, d.day, len(rows), 33 + 32 * len(fl), 1 + sum(f[3] for f in fl))
            head += b"".join(struct.pack("<11sc4xBB14x", f[1].encode(), f[2].encode(), f[3], 3 if f[2] == "N" else 0) for f in fl) + b"\r"
            recs = b""
            for r in rows:
                recs += b" "
                for k, _, typ, size in fl:
                    v = r["props"].get(k)
                    recs += (b"" if v is None else f"{v:.3f}".encode()).rjust(size)[:size] if typ == "N" else _cut(str("" if v is None else v), size).ljust(size)
            z.writestr(f"{name}.dbf", head + recs + b"\x1a")
            z.writestr(f"{name}.prj", WGS84)
            z.writestr(f"{name}.cpg", "UTF-8")
    return buf.getvalue()


def _cut(text: str, size: int) -> bytes:
    return text.encode("utf-8")[:size].decode("utf-8", "ignore").encode("utf-8")


def geopackage(layers: dict[str, list[dict]]) -> bytes:
    """One GeoPackage 1.3 with a table for each layer (same input as shapefile)."""
    con = sqlite3.connect(":memory:")
    con.executescript('''PRAGMA application_id = 0x47504B47; PRAGMA user_version = 10300;
CREATE TABLE gpkg_spatial_ref_sys (srs_name TEXT NOT NULL, srs_id INTEGER NOT NULL PRIMARY KEY, organization TEXT NOT NULL, organization_coordsys_id INTEGER NOT NULL, definition TEXT NOT NULL, description TEXT);
CREATE TABLE gpkg_contents (table_name TEXT NOT NULL PRIMARY KEY, data_type TEXT NOT NULL, identifier TEXT UNIQUE, description TEXT DEFAULT '', last_change DATETIME NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 min_x DOUBLE, min_y DOUBLE, max_x DOUBLE, max_y DOUBLE, srs_id INTEGER, CONSTRAINT fk_gc_r_srs_id FOREIGN KEY (srs_id) REFERENCES gpkg_spatial_ref_sys(srs_id));
CREATE TABLE gpkg_geometry_columns (table_name TEXT NOT NULL, column_name TEXT NOT NULL, geometry_type_name TEXT NOT NULL, srs_id INTEGER NOT NULL, z TINYINT NOT NULL, m TINYINT NOT NULL,
 CONSTRAINT pk_geom_cols PRIMARY KEY (table_name, column_name), CONSTRAINT uk_gc_table_name UNIQUE (table_name), CONSTRAINT fk_gc_tn FOREIGN KEY (table_name) REFERENCES gpkg_contents(table_name),
 CONSTRAINT fk_gc_srs FOREIGN KEY (srs_id) REFERENCES gpkg_spatial_ref_sys (srs_id));''')
    con.executemany("INSERT INTO gpkg_spatial_ref_sys VALUES (?,?,?,?,?,?)", [
        ("Undefined cartesian SRS", -1, "NONE", -1, "undefined", ""), ("Undefined geographic SRS", 0, "NONE", 0, "undefined", ""),
        ("WGS 84 geodetic", 4326, "EPSG", 4326, 'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563,AUTHORITY["EPSG","7030"]],AUTHORITY["EPSG","6326"]],PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433],AUTHORITY["EPSG","4326"]]', "")])
    for name, rows in layers.items():
        if not rows:
            continue
        table, kind = re.sub(r"\W", "_", name), rows[0]["type"].upper()
        keys = list(dict.fromkeys(k for r in rows for k in r["props"]))
        cols = [re.sub(r"\W", "_", k) for k in keys]
        typ = ["DOUBLE" if all(isinstance(r["props"].get(k), (int, float, type(None))) for r in rows) else "TEXT" for k in keys]
        con.execute(f'CREATE TABLE "{table}" (fid INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, geom {kind}' + "".join(f', "{c}" {t}' for c, t in zip(cols, typ)) + ")")
        for r in rows:
            pts = _closed(r["xy"]) if kind == "POLYGON" else [(float(x), float(y)) for x, y in r["xy"]]
            if kind == "POLYGON" and _ccw(pts) > 0:
                pts = pts[::-1]
            raw = b"".join(struct.pack("<2d", *p) for p in pts)
            wkb = {"POLYGON": struct.pack("<BIII", 1, 3, 1, len(pts)), "LINESTRING": struct.pack("<BII", 1, 2, len(pts)), "POINT": struct.pack("<BI", 1, 1)}[kind] + raw
            con.execute(f'INSERT INTO "{table}" (geom{"".join(f", {chr(34)}{c}{chr(34)}" for c in cols)}) VALUES (?{",?" * len(cols)})',
                        [struct.pack("<2sBBi", b"GP", 0, 1, 4326) + wkb, *(r["props"].get(k) for k in keys)])
        al = [p for r in rows for p in r["xy"]]
        con.execute("INSERT INTO gpkg_contents (table_name, data_type, identifier, min_x, min_y, max_x, max_y, srs_id) VALUES (?, 'features', ?, ?, ?, ?, ?, 4326)",
                    (table, table, min(p[0] for p in al), min(p[1] for p in al), max(p[0] for p in al), max(p[1] for p in al)))
        con.execute("INSERT INTO gpkg_geometry_columns VALUES (?, 'geom', ?, 4326, 0, 0)", (table, kind))
    con.commit()
    out = con.serialize()
    con.close()
    return bytes(out)


# ---------------- reading shapes ----------------
def read_shapes(name: str, data: bytes) -> list[dict]:
    """Areas and lines of a zipped Shapefile or a GeoPackage, in longitude and latitude: [{'name', 'ring', 'type'}] (outer borders only)."""
    out = _read_gpkg(data) if name.lower().endswith(".gpkg") else _read_zip(data)
    if not out:
        raise ValueError("No parcel shapes were found in this file.")
    return out


def _label(props: dict) -> str:
    return next((str(v).strip() for k, v in props.items() if k.lower() in ("name", "nom", "upi", "parcel", "parcel_id", "id") and v not in (None, "")), "")


def _read_zip(data: bytes) -> list[dict]:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("Put the files .shp, .shx, .dbf and .prj together in one zip file.") from None
    if sum(i.file_size for i in z.infolist()) > MOST:
        raise ValueError("The file is too big when it is unpacked.")
    names = {n.lower(): n for n in z.namelist() if "__macosx" not in n.lower()}
    out = []
    for low, real in names.items():
        if not low.endswith(".shp"):
            continue
        stem = low[:-4]
        tm = from_wkt(z.read(names[stem + ".prj"]).decode("utf-8", "ignore")) if stem + ".prj" in names else None
        rows = _dbf(z.read(names[stem + ".dbf"])) if stem + ".dbf" in names else []
        b, i, k = z.read(real), 100, 0
        while i + 12 <= len(b):
            words = struct.unpack(">i", b[i + 4:i + 8])[0]
            rec = b[i + 8:i + 8 + 2 * words]
            code = struct.unpack("<i", rec[:4])[0]
            if code % 10 in (3, 5) and code < 30:
                parts, n = struct.unpack("<2i", rec[36:44])
                starts = [*struct.unpack(f"<{parts}i", rec[44:44 + 4 * parts]), n]
                o = 44 + 4 * parts
                for a, e in zip(starts, starts[1:]):
                    pts = [struct.unpack("<2d", rec[o + 16 * j:o + 16 * j + 16]) for j in range(a, e)]
                    if len(pts) > 1 and (code % 10 == 3 or _ccw(pts) > 0):                  # holes go the other way round
                        out.append({"name": _label(rows[k]) if k < len(rows) else "", "ring": _turn(pts, tm), "type": "area" if code % 10 == 5 else "line"})
            i += 8 + 2 * words
            k += 1
    return out


def _turn(pts, tm):
    return [tm.lonlat(*p) for p in pts] if tm else [(float(x), float(y)) for x, y in pts]


def _dbf(b: bytes) -> list[dict]:
    n, head, size = struct.unpack("<IHH", b[4:12])
    fl, i = [], 32
    while i + 32 <= head and b[i] != 13:
        fl.append((b[i:i + 11].split(b"\0")[0].decode("latin-1"), b[i + 16]))
        i += 32
    out = []
    for r in range(n):
        o, row = head + r * size + 1, {}
        for name, ln in fl:
            raw = b[o:o + ln]
            try:
                row[name] = raw.decode("utf-8").strip(" \0")
            except UnicodeDecodeError:
                row[name] = raw.decode("latin-1").strip(" \0")
            o += ln
        out.append(row)
    return out


def _read_gpkg(data: bytes) -> list[dict]:
    if data[:15] != b"SQLite format 3":
        raise ValueError("This file is not a GeoPackage.")
    con = sqlite3.connect(":memory:")
    con.deserialize(data)
    con.row_factory = sqlite3.Row
    out = []
    try:
        for t in con.execute("SELECT table_name, column_name, srs_id FROM gpkg_geometry_columns").fetchall():
            srs = con.execute("SELECT organization_coordsys_id AS c, definition AS d FROM gpkg_spatial_ref_sys WHERE srs_id = ?", (t["srs_id"],)).fetchone()
            tm = utm(int(srs["c"])) if srs else None
            if tm is None and srs:
                tm = from_wkt(srs["d"])
            for row in con.execute('SELECT * FROM "' + t["table_name"].replace('"', '""') + '" LIMIT 2000'):
                g, r = row[t["column_name"]], dict(row)
                if g and g[:2] == b"GP":
                    r.pop(t["column_name"])
                    skip = 8 + {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}.get(g[3] >> 1 & 7, 0)
                    for kind, pts in _wkb(g, skip)[0]:
                        out.append({"name": _label(r), "ring": _turn(pts, tm), "type": kind})
    except sqlite3.DatabaseError as e:
        raise ValueError("This GeoPackage could not be read.") from e
    finally:
        con.close()
    return out


def _wkb(b: bytes, i: int) -> tuple[list, int]:
    e = "<" if b[i] else ">"
    code = struct.unpack(e + "I", b[i + 1:i + 5])[0]
    dims = 2 + bool(code & 0x80000000) + bool(code & 0x40000000)
    code &= 0x0FFFFFFF
    dims += {0: 0, 1: 1, 2: 1, 3: 2}[code // 1000 % 4]
    code, i = code % 1000, i + 5

    def points(i):
        n = struct.unpack(e + "I", b[i:i + 4])[0]
        v = struct.unpack(f"{e}{n * dims}d", b[i + 4:i + 4 + 8 * n * dims])
        return [(v[k], v[k + 1]) for k in range(0, len(v), dims)], i + 4 + 8 * n * dims
    if code == 1:
        return [], i + 8 * dims
    if code == 2:
        p, i = points(i)
        return [("line", p)], i
    n = struct.unpack(e + "I", b[i:i + 4])[0]
    i += 4
    out = []
    if code == 3:
        for k in range(n):
            p, i = points(i)
            if k == 0:
                out.append(("area", p))
        return out, i
    for _ in range(n):
        got, i = _wkb(b, i)
        out += got
    return out, i


# ---------------- GeoTIFF ----------------
def geotiff(z, x0: float, y0: float, step: float, epsg: int = 3857, nodata: float = -9999.0) -> bytes:
    """Heights as a 32-bit GeoTIFF. (x0, y0) = upper left corner, step = side of a cell in the units of the system."""
    import numpy as np
    from PIL import Image, TiffImagePlugin
    a = np.where(np.isfinite(z), z, nodata).astype("float32")
    t = TiffImagePlugin.ImageFileDirectory_v2()
    t[33550], t.tagtype[33550] = (step, step, 0.0), 12
    t[33922], t.tagtype[33922] = (0.0, 0.0, 0.0, x0, y0, 0.0), 12
    flat = epsg != 4326
    t[34735], t.tagtype[34735] = (1, 1, 0, 3, 1024, 0, 1, 1 if flat else 2, 1025, 0, 1, 1, 3072 if flat else 2048, 0, 1, epsg), 3
    t[42113], t.tagtype[42113] = f"{nodata:g}", 2
    buf = io.BytesIO()
    Image.fromarray(a).save(buf, "TIFF", tiffinfo=t, compression="tiff_deflate")
    return buf.getvalue()


def read_geotiff(data: bytes) -> dict:
    """{'z', 'x0', 'y0', 'dx', 'dy', 'tm'}: tm = None for longitude and latitude, 'web' for the web map, or a TM. Missing heights are nan."""
    import numpy as np
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 40_000_000
    try:
        im = Image.open(io.BytesIO(data))
        tags = im.tag_v2
    except Exception:
        raise ValueError("This file is not a GeoTIFF that I can read.") from None
    if im.size[0] * im.size[1] > 40_000_000:
        raise ValueError("The height file is too big. Cut it to your area, or use larger cells (at most 40 million cells).")
    if 33550 not in tags or 33922 not in tags:
        raise ValueError("This picture has no position on the map. Save it as a GeoTIFF with its coordinate system.")
    if im.mode in ("RGB", "RGBA", "P", "CMYK"):
        raise ValueError("This is a coloured picture, not heights. Export the raw elevation values (one band).")
    z = np.asarray(im, dtype="float64").copy()
    sx, sy = tags[33550][:2]
    i, j, _, x, y, _ = tags[33922][:6]
    keys = list(tags.get(34735, ()))
    k = {keys[n]: keys[n + 3] for n in range(4, len(keys) - 3, 4)}
    if k.get(1025) == 2:                                    # the point is the middle of the cell
        i, j = i + .5, j + .5
    epsg = k.get(3072) or k.get(2048) or 4326
    if k.get(1024) == 2 or epsg in (4326, 4210, 4258):
        tm = None
    elif epsg in (3857, 900913):
        tm = "web"
    else:
        tm = utm(epsg)
        if tm is None:
            words = str(tags.get(34737, ""))
            if "ransverse" in words and "Rwanda" in words or epsg == 32767 and "TM_Rwanda" in words:
                tm = TM(30, 0, .9999, 500000, 5000000)
            else:
                raise ValueError("This map system is not supported. Save the file in WGS 84 (EPSG:4326) or UTM.")
    try:
        nod = float(str(tags.get(42113, "nan")).strip("\0 "))
    except ValueError:
        nod = math.nan
    z[(z == nod) | (z < -1000) | (z > 9000)] = np.nan
    return {"z": z, "x0": x - i * sx, "y0": y + j * sy, "dx": float(sx), "dy": float(sy), "tm": tm}
