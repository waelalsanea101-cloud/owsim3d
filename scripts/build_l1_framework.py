#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
المرحلة C — البناء الفعلي للإطار الجغرافي المعاد بناؤه (من الصفر، دون أي إعادة استخدام لكود المحاكي القديم).

المخرجات:
  1) download/OWSIM_REBUILD/foundation/OWSIM_Gulf_Framework_L1.gpkg
     - إطار الخليج L1: المدى الإقليمي الرسمي (من فهرس Geofabrik الموثق) + أعضاء المنطقة
     - سجل الإمارات السبع L3 (بناءً على الصورة المعتمدة + أكواد التسليم) + جدول حدود فارغ موثق
     - سجل مناطق المشاهد L4 (آلية فقط، فارغة — المشاهد غير مرتبطة بمحتوى)
     - سجل المصادر الكامل بالبصمات
  2) evidence JSON بالأرقام الفعلية
"""
import json, os, sqlite3, hashlib, sys
from shapely.geometry import Polygon

BASE = "/home/z/my-project"
UP = f"{BASE}/upload/OWSIM_UAE_FINAL_ORGANIZED_DELIVERY"
OUT = f"{BASE}/download/OWSIM_REBUILD/foundation"
EVID = f"{BASE}/download/OWSIM_REBUILD/evidence"
os.makedirs(OUT, exist_ok=True)
os.makedirs(EVID, exist_ok=True)

def sha256(path, chunk=1 << 22):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()

# ------------------------------------------------------------------
# 0) سجل المصادر — كل أصل يُقيّد ببصمته قبل أي توظيف
# ------------------------------------------------------------------
geofabrik_idx_path = f"{BASE}/resources/references/geofabrik_index-v2.json"
idx_meta = json.load(open(f"{BASE}/resources/references/_geofabrik_reference.json"))
img_ref = f"{BASE}/upload/pasted_image_1796233233081.png"   # الصورة المعتمدة للتقسيم الإداري
img_ref2 = f"{BASE}/upload/pasted_image_1796233099994.png"  # نسخة سابقة لنفس الخريطة
img_sha = sha256(img_ref)
img_sha2 = sha256(img_ref2)
delivery_zip = f"{BASE}/upload/OWSIM_UAE_FINAL_ORGANIZED_DELIVERY.zip"
deliv_sha = sha256(delivery_zip)

sources = [
    {"source_id": "SRC-DELIVERY-UAE-PREMATCH", "asset": "OWSIM_UAE_FINAL_ORGANIZED_DELIVERY.zip",
     "role": "L2 — البيانات الوطنية للإمارات (المرجع الحالي، حالة PREMATCH)",
     "bytes": os.path.getsize(delivery_zip), "sha256": deliv_sha,
     "channel": "Dropbox — رفع صاحب التكليف (مستلم ومُتحقق 2026-12-02)"},
    {"source_id": "SRC-GEOFRAME-INDEX", "asset": "geofabrik_index-v2.json",
     "role": "L1 — المدى الإقليمي الرسمي لمنطقة GCC States (إطار الإحداثيات الإقليمي)",
     "bytes": os.path.getsize(geofabrik_idx_path), "sha256": idx_meta["sha256"],
     "channel": "download.geofabrik.de/index-v2.json (مُسحل بالبصمة 2026-12-02)"},
    {"source_id": "SRC-ADMINREF-IMG", "asset": "pasted_image_1796233233081.png",
     "role": "L3 — المرجع المعتمد للتقسيم الإداري للإمارات السبع (خريطة مرقمة 1-7)",
     "bytes": os.path.getsize(img_ref), "sha256": img_sha,
     "channel": "رفع مباشر من صاحب التكليف (2026-12-02/03)"},
    {"source_id": "SRC-REGIONAL-PBF", "asset": "gcc-states-261129.osm.pbf",
     "role": "L1/L3 — المصدر الإقليمي المعتمد (حدود الدول والإمارات، الطرق، المياه، السواحل)",
     "bytes": None, "sha256": None,
     "channel": "GoFile tfHDbCP9 — قناة رفع صاحب التكليف (محجوبة حاليًا من بيئة العمل: انظر بروتوكول إعادة المحاولة)"},
]

# ------------------------------------------------------------------
# 1) المدى الإقليمي الرسمي من فهرس Geofabrik
# ------------------------------------------------------------------
idx = json.load(open(geofabrik_idx_path))
gcc = None
for f in idx["features"]:
    if f["properties"].get("id") == "gcc-states":
        gcc = f
if gcc is None:
    sys.exit("gcc-states not in index")

def bbox_of(feat):
    xs, ys = [], []
    def walk(c):
        if isinstance(c[0], (int, float)):
            xs.append(c[0]); ys.append(c[1])
        else:
            for cc in c:
                walk(cc)
    walk(feat["geometry"]["coordinates"])
    return (min(xs), min(ys), max(xs), max(ys))

gcc_bbox = bbox_of(gcc)
gcc_iso = gcc["properties"]["iso3166-1:alpha2"]  # QA, AE, OM, BH, KW
print("GCC regional extent (Geofabrik index):", gcc_bbox)
print("GCC members (index iso list):", gcc_iso)

# ------------------------------------------------------------------
# 2) أعداد الإمارات الحقيقية من سجل التسليم (28 صفًا) + المدى المقاس من القاعدة الهندسية
# ------------------------------------------------------------------
import csv
counts_csv = f"{UP}/04_REPORTS/NATIONAL_EMIRATE_SOURCE_COUNTS.csv"
with open(counts_csv, newline="", encoding="utf-8") as f:
    rows = list(csv.DictReader(f))
print("emirate count rows:", len(rows), "| columns:", list(rows[0].keys()))

emirate_names_en = {}
for r in rows:
    code = r.get("emirate_code")
    emirate_names_en[code] = r.get("emirate_name")
# الأسماء العربية الرسمية المعروفة للإمارات السبع (ثابتة لا تُخترع)
EMIRATE_AR = {"AE01": "أبوظبي", "AE02": "دبي", "AE03": "الشارقة", "AE04": "عجمان",
              "AE05": "أم القيوين", "AE06": "رأس الخيمة", "AE07": "الفجيرة"}

# المدى المقاس فعليًا لطبقات القاعدة الهندسية (قراءة خواص القاعدة دون تحميل الهندسات)
gpkg_path = f"{UP}/01_GEOMETRY/OWSIM_UAE_Geometry_National_PREMATCH.gpkg"
con = sqlite3.connect(gpkg_path)
cur = con.cursor()
layer_bounds = {}
for lyr in ["fgic_geometry", "osm_geometry", "osm_points_geometry", "microsoft_geometry"]:
    n = cur.execute(f'SELECT COUNT(*) FROM "{lyr}"').fetchone()[0]
    layer_bounds[lyr] = {"count": n}
has_rtree = cur.execute("SELECT COUNT(*) FROM sqlite_master WHERE name LIKE 'rtree_%_geom'").fetchone()[0]
measured = {}
if has_rtree:
    for lyr in ["fgic_geometry", "osm_geometry", "osm_points_geometry", "microsoft_geometry"]:
        try:
            cur.execute(f'SELECT MIN(minx), MIN(miny), MAX(maxx), MAX(maxy) FROM "rtree_{lyr}_geom"')
            mnx, mny, mxx, mxy = cur.fetchone()
            measured[lyr] = {"minx": mnx, "miny": mny, "maxx": mxx, "maxy": mxy}
        except sqlite3.Error as e:
            measured[lyr] = {"error": str(e)}
con.close()
print("rtree in delivery gpkg:", bool(has_rtree))
for k, v in measured.items():
    print(" ", k, v)

uae_measured = {
    "minx": min(v["minx"] for v in measured.values() if "minx" in v),
    "miny": min(v["miny"] for v in measured.values() if "miny" in v),
    "maxx": max(v["maxx"] for v in measured.values() if "maxx" in v),
    "maxy": max(v["maxy"] for v in measured.values() if "maxy" in v),
}
print("UAE measured extent (real data):", uae_measured)

# ------------------------------------------------------------------
# 3) بناء GeoPackage الإطار (L1 + سجلات L3/L4)
# ------------------------------------------------------------------
out_gpkg = f"{OUT}/OWSIM_Gulf_Framework_L1.gpkg"
if os.path.exists(out_gpkg):
    os.remove(out_gpkg)
con = sqlite3.connect(out_gpkg)
cur = con.cursor()
cur.executescript("""
PRAGMA application_id = 1196437808;  -- GPKG
PRAGMA user_version = 0;

CREATE TABLE gpkg_spatial_ref_sys (
  srs_name TEXT NOT NULL, srs_id INTEGER NOT NULL PRIMARY KEY,
  organization TEXT NOT NULL, organization_coordsys_id INTEGER NOT NULL,
  definition TEXT NOT NULL, description TEXT
);
CREATE TABLE gpkg_contents (
  table_name TEXT NOT NULL PRIMARY KEY, data_type TEXT NOT NULL,
  identifier TEXT UNIQUE, description TEXT DEFAULT '', last_change DATETIME NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  min_x DOUBLE, min_y DOUBLE, max_x DOUBLE, max_y DOUBLE, srs_id INTEGER
);
CREATE TABLE gpkg_geometry_columns (
  table_name TEXT NOT NULL, column_name TEXT NOT NULL, geometry_type_name TEXT NOT NULL,
  srs_id INTEGER NOT NULL, z INTEGER NOT NULL, m INTEGER NOT NULL,
  PRIMARY KEY (table_name, column_name),
  FOREIGN KEY (srs_id) REFERENCES gpkg_spatial_ref_sys(srs_id)
);
INSERT INTO gpkg_spatial_ref_sys VALUES
 ('Undefined cartesian SRS', -1, 'NONE', -1, '-1', 'undefined cartesian coordinate reference system'),
 ('Undefined geographic SRS', 0, 'NONE', 0, '0', 'undefined geographic coordinate reference system'),
 ('WGS 84 geodetic', 4326, 'EPSG', 4326,
  'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563,AUTHORITY["EPSG","7030"]],AUTHORITY["EPSG","6326"]],PRIMEM["Greenwich",0,AUTHORITY["EPSG","8901"]],UNIT["degree",0.0174532925199433,AUTHORITY["EPSG","9122"]],AUTHORITY["EPSG","4326"]]',
  'longitude/latitude coordinates in decimal degrees on the WGS 84 spheroid');
""")

# 3.1 الإطار الإقليمي L1 (مضلع مستطيل = مدى رسمي موثق، وليس حدودًا رسمية)
wkt_gcc = f"POLYGON(({gcc_bbox[0]} {gcc_bbox[1]},{gcc_bbox[2]} {gcc_bbox[1]},{gcc_bbox[2]} {gcc_bbox[3]},{gcc_bbox[0]} {gcc_bbox[3]},{gcc_bbox[0]} {gcc_bbox[1]}))"
cur.executescript("""
CREATE TABLE regional_extent_frame (
  fid INTEGER PRIMARY KEY AUTOINCREMENT, frame_id TEXT NOT NULL UNIQUE,
  frame_kind TEXT NOT NULL, label TEXT NOT NULL,
  source_register_id TEXT NOT NULL, geometry_locked INTEGER NOT NULL DEFAULT 0,
  note TEXT
);
CREATE TABLE regional_extent_frame_geom (
  fid INTEGER PRIMARY KEY, geom BLOB NOT NULL,
  FOREIGN KEY (fid) REFERENCES regional_extent_frame(fid)
);
CREATE TABLE gcc_members (
  iso2 TEXT PRIMARY KEY, member_name TEXT NOT NULL,
  regional_status TEXT NOT NULL,  -- PENDING | FIRST_COMPLETED
  country_boundary_status TEXT NOT NULL DEFAULT 'PENDING_REGIONAL_SOURCE_PBF',
  note TEXT
);
""")
cur.execute("INSERT INTO regional_extent_frame (frame_id, frame_kind, label, source_register_id, geometry_locked, note) VALUES ('GCC-REGIONAL-FRAME','REGIONAL_EXTENT','المدى الإقليمي الرسمي لمنطقة GCC States — مستطيل الإطار الموثق من فهرس Geofabrik (ليس حدودًا رسمية)','SRC-GEOFRAME-INDEX',1,'مستطيل الإطار فقط؛ حدود الدول الرسمية تُستخرج حصريًا من المصدر الإقليمي PBF')")
con.commit()

def gpkg_blob(wkb_bytes, srs=4326):
    """GeoPackage binary header + WKB."""
    import struct
    magic = b"GP"
    version = b"\x00"
    flags = b"\x01"  # little endian envelope=0 (no envelope), empty=0
    srsid = struct.pack("<i", srs)
    return magic + version + flags + srsid + wkb_bytes

from shapely import wkb as _wkb
poly = Polygon([(gcc_bbox[0], gcc_bbox[1]), (gcc_bbox[2], gcc_bbox[1]),
                (gcc_bbox[2], gcc_bbox[3]), (gcc_bbox[0], gcc_bbox[3])])
cur.execute("INSERT INTO regional_extent_frame_geom VALUES (1, ?)",
            (gpkg_blob(_wkb.dumps(poly, byte_order=1)),))

# إطار الإمارات المقاس (بيانات حقيقية)
uae_wkt = f"POLYGON(({uae_measured['minx']} {uae_measured['miny']},{uae_measured['maxx']} {uae_measured['miny']},{uae_measured['maxx']} {uae_measured['maxy']},{uae_measured['minx']} {uae_measured['maxy']},{uae_measured['minx']} {uae_measured['miny']}))"
cur.execute("""INSERT INTO regional_extent_frame (frame_id, frame_kind, label, source_register_id, geometry_locked, note)
               VALUES ('UAE-DATA-FRAME','COUNTRY_DATA_EXTENT','المدى المقاس فعليًا لبيانات الإمارات (أقصى امتداد للهندسات المستلمة، وليس حدودًا رسمية)','SRC-DELIVERY-UAE-PREMATCH',1,'مقاس من rtree طبقات القاعدة الهندسية المستلمة')""")
cur.execute("INSERT INTO regional_extent_frame_geom VALUES (2, ?)",
            (gpkg_blob(_wkb.dumps(Polygon([(uae_measured['minx'], uae_measured['miny']),
                                           (uae_measured['maxx'], uae_measured['miny']),
                                           (uae_measured['maxx'], uae_measured['maxy']),
                                           (uae_measured['minx'], uae_measured['maxy'])]), byte_order=1)),))
cur.executescript("""
INSERT INTO gpkg_contents (table_name, data_type, identifier, description, min_x, min_y, max_x, max_y, srs_id)
VALUES ('regional_extent_frame_geom','features','regional_extent_frame_geom','إطارات المدى (إقليمي + بيانات وطنية مقاسة)',34.43489,15.24752,60.94748,32.19653,4326);
INSERT INTO gpkg_geometry_columns VALUES ('regional_extent_frame_geom','geom','POLYGON',4326,0,0);
""")

# 3.2 أعضاء المنطقة
members = [("AE","الإمارات العربية المتحدة","FIRST_COMPLETED"),
           ("QA","قطر","PENDING"),("OM","عُمان","PENDING"),
           ("BH","البحرين","PENDING"),("KW","الكويت","PENDING")]
for iso, nm, st in members:
    cur.execute("INSERT INTO gcc_members VALUES (?,?,?,?,?)",
                (iso, nm, st, "PENDING_REGIONAL_SOURCE_PBF" if st != "FIRST_COMPLETED" else "BOUNDARIES_FROM_PBF_PENDING",
                 "قائمة العضوية من خاصية iso3166-1:alpha2 في فهرس المنطقة الإقليمي المعتمد"))

# 3.3 سجل الإمارات L3 — أكواد التسليم + الأسماء من التسليم + مرجع الصورة المعتمدة
cur.executescript("""
CREATE TABLE emirate_registry (
  emirate_code TEXT PRIMARY KEY,
  emirate_name_ar TEXT NOT NULL,
  legend_number_in_approved_image INTEGER,
  boundary_status TEXT NOT NULL DEFAULT 'PENDING_REGIONAL_SOURCE_PBF',
  approved_reference_id TEXT NOT NULL DEFAULT 'SRC-ADMINREF-IMG',
  note TEXT
);
CREATE TABLE emirate_boundaries (
  emirate_code TEXT PRIMARY KEY,
  geom BLOB, boundary_source TEXT, osm_relation_id INTEGER,
  capture_status TEXT NOT NULL DEFAULT 'EMPTY_PENDING_PBF',
  FOREIGN KEY (emirate_code) REFERENCES emirate_registry(emirate_code)
);
""")
legend_order = ["AE01","AE02","AE03","AE04","AE05","AE06","AE07"]
legend_img = {  # ترقيم مفتاح الصورة المعتمدة (1..7)
 "AE01": ("Abu Dhabi", 1), "AE02": ("Dubai", 2), "AE03": ("Sharjah", 3),
 "AE04": ("Ajman", 4), "AE05": ("Ras Umm-al-Quwain (Umm al-Quwain)", 5),
 "AE06": ("Ras al-Khaimah", 6), "AE07": ("Fujairah", 7)}
for code in legend_order:
    ar = EMIRATE_AR.get(code, "")
    en = emirate_names_en.get(code, legend_img[code][0])
    cur.execute("INSERT INTO emirate_registry VALUES (?,?,?,?,?,?)",
                (code, ar, legend_img[code][1], "PENDING_REGIONAL_SOURCE_PBF", "SRC-ADMINREF-IMG",
                 f"الاسم العربي الرسمي؛ الاسم الإنجليزي من سجل التسليم ({en})؛ الترتيب وفق مفتاح الصورة المعتمدة ({legend_img[code][0]})"))
    cur.execute("INSERT INTO emirate_boundaries (emirate_code) VALUES (?)", (code,))

# 3.4 سجل مناطق المشاهد L4 — آلية فقط
cur.executescript("""
CREATE TABLE scene_registry (
  scene_id TEXT PRIMARY KEY, scene_name TEXT NOT NULL, bbox_minx REAL, bbox_miny REAL,
  bbox_maxx REAL, bbox_maxy REAL, status TEXT NOT NULL DEFAULT 'EMPTY_SLOT',
  created_utc TEXT, note TEXT
);
""")

# 3.5 سجل المصادر
cur.executescript("""
CREATE TABLE source_register (
  source_id TEXT PRIMARY KEY, asset TEXT NOT NULL, role TEXT NOT NULL,
  bytes INTEGER, sha256 TEXT, channel TEXT NOT NULL, registered_utc TEXT NOT NULL
);
""")
import time
now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
for s in sources:
    cur.execute("INSERT INTO source_register VALUES (?,?,?,?,?,?,?)",
                (s["source_id"], s["asset"], s["role"], s["bytes"], s["sha256"], s["channel"], now))

# 3.6 سجل حالة PREMATCH
cur.executescript("""
CREATE TABLE rebuild_state_flags (
  flag_key TEXT PRIMARY KEY, flag_value TEXT NOT NULL, note TEXT
);
INSERT INTO rebuild_state_flags VALUES
 ('building_uid_created','false','حالة التسليم الوطني PREMATCH — لا معرّف موحد عابر للمصادر قبل مرحلة المطابقة الموثقة'),
 ('matching_applied','false','لا مطابقة عابرة للمصادر منفذة — مرحلة المطابقة مستقلة ومسبقة التوثيق'),
 ('old_simulator_code_reused','false','إعادة بناء من الصفر — لا إعادة استخدام لكود المحاكي القديم أو بنيتها أو افتراضاتها'),
 ('legacy_geodata_revalidated','true','الأصول الجغرافية القديمة المعاد توظيفها = حزمة التسليم المُتحقق منها بالكامل فقط'),
 ('regional_pbf_received','false','المصدر الإقليمي gcc-states-261129.osm.pbf لم يُسحب بعد (قناة GoFile محجوبة من بيئة العمل لحظة الإعداد)؛ يُحدث هذا العلم عند الاستلام');
""")

cur.executescript("""
INSERT INTO gpkg_contents (table_name, data_type, identifier, description) VALUES
 ('gcc_members','attributes','gcc_members','أعضاء المنطقة الإقليمية وفق الفهرس المعتمد'),
 ('emirate_registry','attributes','emirate_registry','سجل الإمارات السبع (L3) وفق الصورة المعتمدة وأكواد التسليم'),
 ('emirate_boundaries','features','emirate_boundaries','حدود الإمارات الرسمية — مخطط محفوظ، فارغ حتى استلام المصدر الإقليمي'),
 ('scene_registry','attributes','scene_registry','سجل مناطق المشاهد (L4) — آلية السلوتس الفارغة'),
 ('source_register','attributes','source_register','سجل المصادر بالبصمات'),
 ('rebuild_state_flags','attributes','rebuild_state_flags','أعلام حالة إعادة البناء');
""")
cur.execute("INSERT INTO gpkg_geometry_columns VALUES ('emirate_boundaries','geom','MULTIPOLYGON',4326,0,0)")
# مدى الجدول الفارغ يبقى NULL في gpkg_contents (مدرج مسبقًا في الكتلة أعلاه)
con.commit()
con.close()
print("L1 framework gpkg written:", out_gpkg, os.path.getsize(out_gpkg), "bytes")

# ------------------------------------------------------------------
# 4) أدلة JSON
# ------------------------------------------------------------------
ev = {
  "generated_utc": now,
  "gcc_regional_extent_from_index": {"bbox": list(gcc_bbox), "members_iso": gcc_iso,
      "source": "geofabrik_index-v2.json", "sha256": idx_meta["sha256"]},
  "uae_measured_extent": uae_measured,
  "layer_counts_measured": layer_bounds,
  "approved_admin_reference_image": {"file": "pasted_image_1796233233081.png",
      "bytes": os.path.getsize(img_ref), "sha256": img_sha,
      "legend": ["1 Abu Dhabi","2 Dubai","3 Sharjah","4 Ajman","5 Ras Umm-al-Quwain","6 Ras al-Khaimah","7 Fujairah"]},
  "approved_admin_reference_image_prev_copy": {"file": "pasted_image_1796233099994.png",
      "bytes": os.path.getsize(img_ref2), "sha256": img_sha2},
  "sources": sources,
  "outputs": {"l1_gpkg": out_gpkg, "l1_gpkg_bytes": os.path.getsize(out_gpkg)},
}
with open(f"{EVID}/stage_c1_l1_framework_evidence.json", "w", encoding="utf-8") as f:
    json.dump(ev, f, ensure_ascii=False, indent=2)
print("evidence written")
