#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
المرحلة C6 — استخراج الطبقات الإقليمية المتبقية من المصدر المعتمد حصرًا (P1 المتبقي الوحيد):
  الطرق (roads) + المياه (waterways خطية + water_areas مساحات) + خطوط السواحل (coastlines)
من الملف المعتمد: gcc-states-261129.osm.pbf (SHA-256 a4e64cb8e45c6672cec78f4b7136fe92e2f1c1ea65e71ade9e9f49e015592d66)

القواعد:
  - الاستخراج محلي 100% من الملف المستلم حصرًا (ogr2ogr/GDAL 3.10.3 — بلا أي وصول شبكي).
  - لا مساس بالملف الأصلي PBF (قراءة فقط)؛ المخرجات في GeoPackage مشتق مُسجل بالبصمة.
  - osmconf.ini مخصص: لا other_tags (تخفيف)، الأعمدة المطلوبة فقط، osm_id محفوظ لسلسلة النسب.
"""
import json, os, subprocess, sys, time

BASE = "/home/z/my-project"
PBF = f"{BASE}/resources/osm_pbf/gcc-states-261129.osm.pbf"
OUT = f"{BASE}/resources/osm_pbf/OWSIM_Gulf_Regional_Layers_L1.gpkg"
CONF = f"{BASE}/resources/osm_pbf/osmconf_regional.ini"
LOG = f"{BASE}/scripts/extract_regional_layers.log"
now = lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

OSMCONF = """[points]
osm_id=yes
attributes=name
other_tags=no

[multilinestrings]
osm_id=yes
attributes=name
other_tags=no

[lines]
osm_id=yes
attributes=name,highway,waterway,natural,bridge,tunnel,oneway,lanes,maxspeed,surface,service,width,intermittent,layer
other_tags=no

[multipolygons]
osm_id=yes
osm_way_id=yes
attributes=name,natural,waterway,landuse,water
other_tags=no

[other_relations]
osm_id=yes
attributes=name
other_tags=no
"""

with open(CONF, "w", encoding="utf-8") as f:
    f.write(OSMCONF)

LAYERS = [
    # (target_layer, source_layer, where)
    ("roads", "lines",
     "highway IS NOT NULL AND highway NOT IN ('proposed','construction','raceway')"),
    ("waterways", "lines",
     "waterway IS NOT NULL AND waterway <> 'riverbank'"),
    ("water_areas", "multipolygons",
     "natural='water' OR waterway='riverbank' OR landuse IN ('reservoir','basin','salt_pond') OR water IS NOT NULL"),
    ("coastlines", "lines", "natural='coastline'"),
]

def run(cmd):
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True)
    dt = round(time.time() - t0, 1)
    return r.returncode, r.stdout[-800:], r.stderr[-2000:], dt

def log(msg):
    line = f"[{now()}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")

def gpkg_count(layer):
    import sqlite3
    con = sqlite3.connect(OUT)
    n = con.execute(f'SELECT COUNT(*) FROM "{layer}"').fetchone()[0]
    con.close()
    return n

if os.path.exists(OUT):
    os.remove(OUT)  # إعادة بناء نظيفة عند إعادة التشغيل — الأصل PBF لا يُمس

results = {}
fail = False
for i, (target, src, where) in enumerate(LAYERS):
    cmd = ["ogr2ogr", "-f", "GPKG", OUT, PBF, src,
           "-where", where, "-nln", target, "-nlt", "LINESTRING",
           "--config", "OSM_CONFIG_FILE", CONF,
           "--config", "OSM_MAX_TMPFILE_SIZE", "2048"]
    if target == "water_areas":
        cmd[cmd.index("-nlt") + 1] = "MULTIPOLYGON"
    if i > 0:
        cmd += ["-update", "-append"]
    log(f"START {target} <- {src} WHERE {where}")
    rc, so, se, dt = run(cmd)
    n = gpkg_count(target) if rc == 0 else -1
    results[target] = {"source_layer": src, "where": where, "returncode": rc,
                       "seconds": dt, "features": n, "stderr_tail": se[-500:]}
    log(f"DONE {target}: rc={rc} features={n} seconds={dt}")
    if rc != 0:
        fail = True
        break

log("ALL DONE fail=" + str(fail))
with open(f"{BASE}/scripts/extract_regional_layers_result.json", "w", encoding="utf-8") as f:
    json.dump({"results": results, "fail": fail, "out": OUT,
               "out_bytes": os.path.getsize(OUT) if os.path.exists(OUT) else 0,
               "finished_utc": now()}, f, ensure_ascii=False, indent=2)
