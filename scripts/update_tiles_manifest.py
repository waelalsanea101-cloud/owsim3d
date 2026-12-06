#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
المرحلة C6.3 — تحديث بيان البلاطات (tiles_manifest.json):
  استبدال مدخلَي PENDING (L1_ROADS_WATER و L3_BOUNDARIES) بطبقات حقيقية مقاسة من المصدر المعتمد،
  تحديث الإحصاءات والمدى والتحقق من تطابق ملفات البلاطات على القرص مع الفهرس.
"""
import json, sqlite3, os, glob, hashlib

BASE = "/home/z/my-project"
FOUNDATION = f"{BASE}/download/OWSIM_REBUILD/foundation"
MANIFEST = f"{FOUNDATION}/tiles_manifest.json"

m = json.load(open(MANIFEST, encoding="utf-8"))

# إزالة المدخل المؤجل القديم
m["layers"].pop("L1_ROADS_WATER", None)
m["layers"].pop("L3_BOUNDARIES", None)

m["layers"]["L1_ROADS"] = {
    "minz": 5, "maxz": 11, "extent": "GCC_Z5_7__UAE_Z8_11",
    "kind": "خطوط الطرق الحقيقية من المصدر الإقليمي المعتمد gcc-states-261129.osm.pbf",
    "lod": {
        "z5-z7": "الفئات الكبرى فقط (motorway/trunk/primary/secondary وروابطها)، تبسيط 5 منازل عشرية، سقف 600/بلاطة",
        "z8-z9": "+ tertiary/residential/unclassified/living_street، دقة 6 منازل، سقف 900/بلاطة",
        "z10-z11": "كل الفئات، دقة 6 منازل، سقف 1500/بلاطة، أولوية فئية حتمية ROAD_PRIORITY",
        "names": "أسماء الطرق للفئات motorway/trunk/primary من z8 فصاعدًا",
    },
}
m["layers"]["L1_WATER"] = {
    "minz": 5, "maxz": 11, "extent": "GCC_Z5_7__UAE_Z8_11",
    "kind": "المياه: خطوط مائية (waterway) + مساحات مائية (natural=water/riverbank/reservoir/basin/salt_pond) من المصدر المعتمد",
    "lod": {
        "z5-z7": "خطوط الفئات river/canal + مساحات أكبر من عتبة المساحة (1e-4 درجة مربعة)",
        "z8-z11": "كل فئات الخطوط المائية + مساحات بعتبات متناقصة حتى صفر في z11",
        "cap": "سقف موحد 700 عنصر/بلاطة بأولوية: مساحات ثم river/canal ثم البقية",
    },
}
m["layers"]["L1_COAST"] = {
    "minz": 4, "maxz": 11, "extent": "GCC_Z4_7__UAE_Z8_11",
    "kind": "خطوط السواحل (natural=coastline) من المصدر المعتمد — 4,562 خطًا",
}
m["layers"]["L3_BOUNDARIES"] = {
    "minz": 4, "maxz": 11, "extent": "GCC_Z4_7__UAE_Z8_11",
    "kind": "الحدود الرسمية: دول المنطقة الست (z4+) والإمارات السبع (z5+) — مستخرجة من admin_level=2/4 في المصدر المعتمد",
    "note": "الحدود نفسها المسجلة في OWSIM_Gulf_Framework_L1.gpkg (emirate_boundaries/gcc_country_boundaries) — بلاطات عرض لا نسخة بديلة",
}

# الإحصاءات من الفهرس
con = sqlite3.connect(f"{FOUNDATION}/tile_index.sqlite")
stats = {}
for layer, z, n, b, fi in con.execute(
        "SELECT layer, z, COUNT(*), SUM(bytes), SUM(feature_count) FROM tiles GROUP BY layer, z ORDER BY layer, z"):
    s = stats.setdefault(layer, {"tiles": 0, "bytes": 0, "feature_instances": 0, "per_zoom": {}})
    s["tiles"] += n; s["bytes"] += b or 0; s["feature_instances"] += fi or 0
    s["per_zoom"][f"z{z}"] = {"tiles": n, "bytes": b or 0, "feature_instances": fi or 0}
m["stats"] = stats
m["total_tiles"] = con.execute("SELECT COUNT(*) FROM tiles").fetchone()[0]
con.close()

# مدى خدمة الطبقات الجديدة
m["extents"]["GCC_Z5_7__UAE_Z8_11"] = list(m["extents"]["GCC_REGIONAL"]) + []
m["extents"]["GCC_Z4_7__UAE_Z8_11"] = list(m["extents"]["GCC_REGIONAL"])
m["extents"]["UAE_Z8_11"] = list(m["extents"]["UAE_DATA"])
m["layers"]["L1_ROADS"]["service_rule"] = "GCC كامل z5-7 — UAE bbox فقط z8-11 (مطابق لمدى خدمة L2_BUILDINGS)"
m["layers"]["L1_WATER"]["service_rule"] = m["layers"]["L1_ROADS"]["service_rule"]
m["layers"]["L1_COAST"]["service_rule"] = "GCC كامل z4-7 — UAE bbox فقط z8-11"
m["layers"]["L3_BOUNDARIES"]["service_rule"] = "دول الخليج z4-7 — الإمارات داخل UAE bbox z8-11"

# التحقق: ملفات القرص مقابل الفهرس
on_disk = {}
for p in glob.glob(f"{FOUNDATION}/tiles/**/*.owt.gz", recursive=True):
    fn = os.path.basename(p)
    z_dir, x_dir = p.split("/tiles/")[1].split("/")[:2]
    z, x = int(z_dir[1:]), int(x_dir)
    layer = fn.split(".", 1)[1].rsplit(".", 2)[0]
    on_disk[(z, x, int(fn.split(".")[0]), layer)] = p
disk_count = {}
for (z, x, y, layer) in on_disk:
    disk_count[layer] = disk_count.get(layer, 0) + 1

con = sqlite3.connect(f"{FOUNDATION}/tile_index.sqlite")
idx_count = dict(con.execute("SELECT layer, COUNT(*) FROM tiles GROUP BY layer").fetchall())
con.close()

m["generated_utc"] = __import__("time").strftime("%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime())
m["data_origin"] = ("OWSIM_UAE_Operational.db (L2 مباني — PREMATCH) + المصدر الإقليمي المعتمد "
                    "gcc-states-261129.osm.pbf (L1 الطرق/المياه/السواحل + L3 الحدود الرسمية) — بلا أي بيانات مرسومة يدويًا")

json.dump(m, open(MANIFEST, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

print("manifest updated | total_tiles:", m["total_tiles"])
print("index vs disk:", {k: f"idx={idx_count.get(k,0)} disk={disk_count.get(k,0)}" for k in sorted(set(idx_count) | set(disk_count))})
