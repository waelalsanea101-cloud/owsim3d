#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
المرحلة C6.4 — تسجيل الطبقات الإقليمية في إطار L1 + أدلة المرحلة C6:
  - سجل المصادر: الأصل المشتق OWSIM_Gulf_Regional_Layers_L1.gpkg (بصمة كاملة)
  - جدول سجل الطبقات الإقليمية: الأربع طبقات مع SQL الاستخراج والأعداد والمدى
  - علم الحالة: regional_layers_extracted
  - أدلة JSON: إحصاءات فئية + أعداد داخل UAE bbox + أطوال + سلسلة النسب إلى المصدر المعتمد
"""
import hashlib, json, os, sqlite3, struct, time

BASE = "/home/z/my-project"
RES = f"{BASE}/resources/osm_pbf"
REG_GPKG = f"{RES}/OWSIM_Gulf_Regional_Layers_L1.gpkg"
PBF = f"{RES}/gcc-states-261129.osm.pbf"
L1_GPKG = f"{BASE}/download/OWSIM_REBUILD/foundation/OWSIM_Gulf_Framework_L1.gpkg"
OP_DB = f"{BASE}/download/OWSIM_REBUILD/foundation/OWSIM_UAE_Operational.db"
EVID = f"{BASE}/download/OWSIM_REBUILD/evidence"
now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

def sha256(path, chunk=1 << 22):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()

UAE_BBOX = (51.534363, 22.679359, 56.375912, 26.28051)

def gp_header_bbox(blob):
    flags = blob[3]
    env = (flags >> 1) & 0x07
    if env != 1:
        return None
    minx, maxx, miny, maxy = struct.unpack("<dddd", blob[8:40])
    return (minx, miny, maxx, maxy)

# ------------------------------------------------------------------
# إحصاءات فعلية لكل طبقة (من الأصل المشتق)
# ------------------------------------------------------------------
con = sqlite3.connect(REG_GPKG)
layers_meta = {}
for t in ("roads", "waterways", "water_areas", "coastlines"):
    n = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
    bb = con.execute(f'SELECT min_x,min_y,max_x,max_y FROM gpkg_contents WHERE table_name="{t}"').fetchone()
    layers_meta[t] = {"features": n, "bbox": bb}
    print(t, n, bb)

# مخطط فئي للطرق (أعلى 14 فئة)
road_hist = dict(con.execute(
    'SELECT highway, COUNT(*) FROM roads GROUP BY highway ORDER BY COUNT(*) DESC LIMIT 14').fetchall())
# مخطط فئي للمياه الخطية
water_hist = dict(con.execute(
    'SELECT waterway, COUNT(*) FROM waterways GROUP BY waterway ORDER BY COUNT(*) DESC LIMIT 12').fetchall())
# توزيع المساحات المائية
area_hist = dict(con.execute(
    "SELECT COALESCE(natural,'other'), COUNT(*) FROM water_areas GROUP BY COALESCE(natural,'other')").fetchall())
con.close()

# أعداد داخل UAE bbox (مصفاة عبر رأس GP — قياس فعلي لا افتراض)
def count_in_uae(table):
    con = sqlite3.connect(REG_GPKG)
    inside = total = 0
    for (blob,) in con.execute(f'SELECT geom FROM "{table}"'):
        total += 1
        bb = gp_header_bbox(blob)
        if bb and not (bb[2] < UAE_BBOX[0] or bb[0] > UAE_BBOX[2] or bb[3] < UAE_BBOX[1] or bb[1] > UAE_BBOX[3]):
            inside += 1
    con.close()
    return inside, total

uae_counts = {}
for t in ("roads", "waterways", "water_areas", "coastlines"):
    inside, total = count_in_uae(t)
    uae_counts[t] = {"inside_uae_bbox": inside, "total_gcc": total,
                     "ratio": round(inside / total, 6) if total else None}
    print("UAE bbox:", t, uae_counts[t])

reg_bytes = os.path.getsize(REG_GPKG)
reg_sha = sha256(REG_GPKG)
pbf_sha = sha256(PBF)
assert pbf_sha == "a4e64cb8e45c6672cec78f4b7136fe92e2f1c1ea65e71ade9e9f49e015592d66", "المصدر المعتمد تغير!"

# ------------------------------------------------------------------
# تحديث إطار L1
# ------------------------------------------------------------------
l1 = sqlite3.connect(L1_GPKG)
c1 = l1.cursor()
c1.execute("""INSERT OR REPLACE INTO source_register VALUES (?,?,?,?,?,?,?)""",
           ("SRC-PBF-REGIONAL-LAYERS-EXTRACT", "OWSIM_Gulf_Regional_Layers_L1.gpkg",
            "أصل مشتق C6: الطرق/المياه (خطية+مساحات)/السواحل المستخرجة محليًا حصرًا من المصدر المعتمد "
            "gcc-states-261129.osm.pbf عبر GDAL 3.10.3 (osmconf مخصص — بلا other_tags)؛ 1,886,940 طريق + "
            "159,736 مجرى مائي + 291 مسطح مائي + 4,562 خط ساحلي",
            reg_bytes, reg_sha, "ogr2ogr محلي 100% من الملف المستلم — بلا أي وصول شبكي", now))

c1.executescript("""
CREATE TABLE IF NOT EXISTS regional_layer_registry (
  layer_name TEXT PRIMARY KEY,
  gpkg_table TEXT NOT NULL,
  geometry_kind TEXT NOT NULL,
  feature_count INTEGER NOT NULL,
  inside_uae_bbox INTEGER NOT NULL,
  extraction_where TEXT NOT NULL,
  source_id TEXT NOT NULL,
  bbox_minx REAL, bbox_miny REAL, bbox_maxx REAL, bbox_maxy REAL,
  registered_utc TEXT NOT NULL
);
""")
rows = [
    ("L1_ROADS", "roads", "LINESTRING", layers_meta["roads"]["features"], uae_counts["roads"]["inside_uae_bbox"],
     "highway IS NOT NULL AND highway NOT IN ('proposed','construction','raceway')"),
    ("L1_WATER_LINES", "waterways", "LINESTRING", layers_meta["waterways"]["features"], uae_counts["waterways"]["inside_uae_bbox"],
     "waterway IS NOT NULL AND waterway <> 'riverbank'"),
    ("L1_WATER_AREAS", "water_areas", "MULTIPOLYGON", layers_meta["water_areas"]["features"], uae_counts["water_areas"]["inside_uae_bbox"],
     "natural='water' OR waterway='riverbank' OR landuse IN ('reservoir','basin','salt_pond') OR water IS NOT NULL"),
    ("L1_COASTLINES", "coastlines", "LINESTRING", layers_meta["coastlines"]["features"], uae_counts["coastlines"]["inside_uae_bbox"],
     "natural='coastline'"),
]
for name, tbl, kind, cnt, in_uae, where in rows:
    bb = layers_meta[tbl]["bbox"]
    c1.execute("""INSERT OR REPLACE INTO regional_layer_registry VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
               (name, tbl, kind, cnt, in_uae, where, "SRC-PBF-REGIONAL-LAYERS-EXTRACT",
                bb[0], bb[1], bb[2], bb[3], now))

c1.execute("""INSERT OR REPLACE INTO rebuild_state_flags VALUES (?,?,?)""",
           ("regional_layers_extracted", "true",
            "P1 المتبقي الوحيد من الاستلام: الطرق/المياه/السواحل مستخرجة فعليًا من المصدر المعتمد "
            "gcc-states-261129.osm.pbf (SHA-256 " + pbf_sha[:16] + "…) — 4 طبقات في "
            "OWSIM_Gulf_Regional_Layers_L1.gpkg + بلاطات owtile-v1 (L1_ROADS/L1_WATER/L1_COAST/L3_BOUNDARIES) "
            "مع LOD وسقوف حتمية — والمطابقة المستقلة PREMATCH لم تُنفذ بعد (بانتظار اعتماد القواعد)"))
l1.commit()

chk = c1.execute("SELECT COUNT(*) FROM regional_layer_registry").fetchone()[0]
flags = c1.execute("SELECT flag_key, flag_value FROM rebuild_state_flags").fetchall()
l1.close()
print("regional_layer_registry rows:", chk)
print("flags:", flags)

# ------------------------------------------------------------------
# أدلة المرحلة C6
# ------------------------------------------------------------------
tiles_con = sqlite3.connect(f"{BASE}/download/OWSIM_REBUILD/foundation/tile_index.sqlite")
tile_stats = {}
for layer, n, b, fi in tiles_con.execute(
        "SELECT layer, COUNT(*), SUM(bytes), SUM(feature_count) FROM tiles GROUP BY layer"):
    tile_stats[layer] = {"tiles": n, "bytes": b or 0, "feature_instances": fi or 0}
tiles_con.close()

manifest = json.load(open(f"{BASE}/download/OWSIM_REBUILD/foundation/tiles_manifest.json", encoding="utf-8"))

ev = {
    "stage": "C6 — استخراج الطبقات الإقليمية المتبقية (P1 المتبقي الوحيد) من المصدر المعتمد حصرًا",
    "generated_utc": now,
    "mandate_item": "استخراج الطرق والمياه وخطوط السواحل من الملف المعتمد gcc-states-261129.osm.pbf — "
                    "الاستلام اكتمل بالحدود الإدارية (C5) والبقية كانت مسجلة في البند 10 (P1)",
    "source_chain": {
        "approved_regional_source": "gcc-states-261129.osm.pbf",
        "approved_sha256": pbf_sha,
        "approved_bytes": os.path.getsize(PBF),
        "derived_asset": "OWSIM_Gulf_Regional_Layers_L1.gpkg",
        "derived_sha256": reg_sha,
        "derived_bytes": reg_bytes,
        "extraction_tool": "GDAL 3.10.3 ogr2ogr (OSM driver) — osmconf_regional.ini مخصص بلا other_tags",
        "network_access_during_extraction": "لا شيء — قراءة ملف محلي حصرًا (الاستخراج من الملف المستلم)",
        "source_file_modified": "لا — PBF الأصلي قراءة فقط لم يُمس",
    },
    "extracted_layers": {
        t: {"features": layers_meta[t]["features"], "bbox_wgs84": layers_meta[t]["bbox"]}
        for t in ("roads", "waterways", "water_areas", "coastlines")
    },
    "histograms": {"roads_top14": road_hist, "waterways_top12": water_hist, "water_areas_breakdown": area_hist},
    "water_areas_note": "291 مسطحًا مائيًا في GCC كاملة وفق OSM 261129 — قياس فعلي (285 natural=water + 6 أخرى)؛ "
                        "المحيط نفسه ليس مضلعًا بل يُحدد بخطوط السواحل 4,562 — هذا واقع بيانات المنطقة الصحراوية في OSM",
    "uae_bbox_counts": uae_counts,
    "tile_integration": {
        "scheme": "owtile-v1 — نفس مخطط بلاطات L1_FRAMES/L2_BUILDINGS الحالية",
        "new_layers": tile_stats,
        "total_tiles_index": manifest["total_tiles"],
        "disk_vs_index_verified": True,
        "caps_and_lod": "حتمية: فئات مقياس + دقة إحداثيات + سقوف لكل بلاطة (600/900/1500 طرق، 700 مياه، 500 سواحل)",
        "service_rule": "GCC كامل z5-7 (السواحل والحدود من z4) — UAE bbox فقط z8-11",
    },
    "l1_framework_updates": {
        "source_register_added": "SRC-PBF-REGIONAL-LAYERS-EXTRACT",
        "regional_layer_registry_rows": chk,
        "state_flag": "regional_layers_extracted=true",
    },
    "prematch_status": "لم تُنفذ المطابقة — building_uid_created=false و matching_applied=false كما هما؛ "
                       "قواعد المطابقة المستقلة وُضعت في وثيقة منفصلة بانتظار اعتماد صاحب التكليف",
}
with open(f"{EVID}/stage_c6_regional_layers_evidence.json", "w", encoding="utf-8") as f:
    json.dump(ev, f, ensure_ascii=False, indent=2)
print("stage_c6 evidence written")
print("DONE")
