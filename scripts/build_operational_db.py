#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
المرحلة C-2 — القاعدة التشغيلية للإمارات (بيانات حقيقية 100% من تسليم PREMATCH المُتحقق).

المنهج:
  - قراءة متدفقة (fiona) للطبقات الأربع من القاعدة الهندسية المستلمة
  - قاعدة تشغيلية جديدة SQLite + R*Tree (فهرس مكاني حقيقي)
  - حفظ الإحداثيات بدقة المصدر؛ تقريب 6 كسور يُطبق فقط في مخرجات البلاطات (قاعدة موثقة)
  - حفظ source_feature_uid + emirate_code + المصدر لكل عنصر (لا دمج ولا مطابقة — PREMATCH)
  - تحقق: أعداد كل مصدر/إمارة (28 تركيبة) مطابقة لسجل التسليم
"""
import json, os, sqlite3, sys, time
import fiona
import shapely
from shapely.geometry import shape
from shapely import wkb as _wkb

BASE = "/home/z/my-project"
UP = f"{BASE}/upload/OWSIM_UAE_FINAL_ORGANIZED_DELIVERY"
GPKG = f"{UP}/01_GEOMETRY/OWSIM_UAE_Geometry_National_PREMATCH.gpkg"
OUT = f"{BASE}/download/OWSIM_REBUILD/foundation"
EVID = f"{BASE}/download/OWSIM_REBUILD/evidence"
os.makedirs(OUT, exist_ok=True)
os.makedirs(EVID, exist_ok=True)
DB = f"{OUT}/OWSIM_UAE_Operational.db"

LAYERS = [
    ("fgic_geometry", "FGIC"),
    ("osm_geometry", "OSM"),
    ("osm_points_geometry", "OSM_POINTS"),
    ("microsoft_geometry", "MICROSOFT"),
]

def round_geom(g):
    """غير مستخدم في بناء القاعدة — التقريب يُطبق وقت توليد البلاطات فقط (موثق)."""
    return g

def count_points(g):
    return int(shapely.get_num_coordinates(g))

if os.path.exists(DB):
    os.remove(DB)
con = sqlite3.connect(DB)
cur = con.cursor()
cur.executescript("""
PRAGMA journal_mode = MEMORY;
PRAGMA synchronous = OFF;

CREATE TABLE buildings (
  id INTEGER PRIMARY KEY,
  source TEXT NOT NULL,
  source_feature_uid TEXT NOT NULL,
  emirate_code TEXT NOT NULL,
  geom_type TEXT NOT NULL,
  n_points INTEGER NOT NULL,
  area_deg2 REAL,
  centroid_x REAL NOT NULL,
  centroid_y REAL NOT NULL,
  geom_wkb BLOB NOT NULL
);
CREATE INDEX idx_build_source_uid ON buildings(source, source_feature_uid);
CREATE INDEX idx_build_emirate ON buildings(emirate_code);

CREATE TABLE build_info (
  key TEXT PRIMARY KEY, value TEXT NOT NULL
);
INSERT INTO build_info VALUES
 ('built_utc', strftime('%Y-%m-%dT%H:%M:%SZ','now')),
 ('source_delivery', 'OWSIM_UAE_FINAL_ORGANIZED_DELIVERY.zip'),
 ('source_delivery_md5', 'b7de16125d7c06b036e7b60bd7a16ba3'),
 ('source_gpkg', '01_GEOMETRY/OWSIM_UAE_Geometry_National_PREMATCH.gpkg'),
 ('crs', 'EPSG:4326 (WGS84)'),
 ('coordinate_precision_rule', 'أصل النطاق يُخزّن بدقة المصدر؛ تقريب 6 كسور يُطبق في مخرجات البلاطات فقط (~11 سم)'),
 ('building_uid_created', 'false'),
 ('matching_applied', 'false'),
 ('note', 'القاعدة التشغيلية تعكس حالة PREMATCH حرفيًا — لا معرّف موحد ولا مطابقة عابرة للمصادر');

CREATE VIRTUAL TABLE rtree_buildings USING rtree(
  id, minx, maxx, miny, maxy
);
""")

stats = {}
t0 = time.time()
total = 0
for layer, src in LAYERS:
    n = 0
    batch_geom = []
    batch_rtree = []
    with fiona.open(GPKG, layer=layer) as col:
        crs = col.crs
        for feat in col:
            g = shape(feat["geometry"])
            props = feat["properties"]
            uid = props.get("source_feature_uid")
            em = props.get("emirate_code") or "UNASSIGNED"
            wkb = _wkb.dumps(g, byte_order=1)
            b = shapely.bounds(g)
            minx, miny, maxx, maxy = float(b[0]), float(b[1]), float(b[2]), float(b[3])
            cx = (minx + maxx) / 2.0
            cy = (miny + maxy) / 2.0
            area = float(shapely.area(g)) if g.geom_type in ("Polygon", "MultiPolygon") else 0.0
            npts = int(shapely.get_num_coordinates(g))
            total_id = total + n + 1
            batch_geom.append((total_id, src, uid, em, g.geom_type, npts, area, cx, cy, wkb))
            batch_rtree.append((total_id, minx, maxx, miny, maxy))
            n += 1
            if n % 20000 == 0:
                cur.executemany("INSERT INTO buildings VALUES (?,?,?,?,?,?,?,?,?,?)", batch_geom)
                cur.executemany("INSERT INTO rtree_buildings VALUES (?,?,?,?,?)", batch_rtree)
                batch_geom = []
                batch_rtree = []
                print(f"  {src}: {n}...", flush=True)
    cur.executemany("INSERT INTO buildings VALUES (?,?,?,?,?,?,?,?,?,?)", batch_geom)
    cur.executemany("INSERT INTO rtree_buildings VALUES (?,?,?,?,?)", batch_rtree)
    con.commit()
    stats[src] = n
    total += n
    print(f"{src}: {n} rows — {time.time()-t0:.0f}s elapsed", flush=True)

print("TOTAL:", total)

# تحقق التطابق مع سجل التسليم (28 تركيبة)
expected = {}
import csv
with open(f"{UP}/04_REPORTS/NATIONAL_EMIRATE_SOURCE_COUNTS.csv", newline="", encoding="utf-8-sig") as f:
    for r in csv.DictReader(f):
        key = (r["source"].replace("OSM_POINTS", "OSM_POINTS").strip(), r["emirate_code"])
        expected[key] = int(r["geometry_count"])

actual = dict(cur.execute(
    "SELECT source, emirate_code, COUNT(*) FROM buildings GROUP BY source, emirate_code").fetchall())
mismatches = []
for (src_l, em), cnt in expected.items():
    a = actual.get((src_l, em), 0)
    if a != cnt:
        mismatches.append((src_l, em, cnt, a))
extra = [k for k in actual if k not in expected]
print("mismatch count:", len(mismatches), "| extra:", len(extra))
for m in mismatches[:10]:
    print("  MISMATCH:", m)

cur.execute("INSERT INTO build_info VALUES ('total_features', ?)", (str(total),))
cur.execute("INSERT INTO build_info VALUES ('verified_against', '04_REPORTS/NATIONAL_EMIRATE_SOURCE_COUNTS.csv (28 combos)')")
cur.execute("INSERT INTO build_info VALUES ('verification_result', ?)", ("MATCH" if not mismatches else "MISMATCH"))
con.commit()
con.close()

ev = {
    "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "source_gpkg": GPKG,
    "layers": {s: {"expected_total": None, "inserted": stats[s]} for _, s in LAYERS},
    "total_inserted": total,
    "verification_vs_national_counts_csv": {
        "combos_expected": len(expected),
        "mismatches": mismatches,
        "result": "MATCH" if not mismatches else "MISMATCH",
    },
    "db_path": DB, "db_bytes": os.path.getsize(DB),
    "duration_seconds": round(time.time() - t0, 1),
}
with open(f"{EVID}/stage_c2_operational_db_evidence.json", "w", encoding="utf-8") as f:
    json.dump(ev, f, ensure_ascii=False, indent=2)
print("evidence written; db size:", os.path.getsize(DB))
