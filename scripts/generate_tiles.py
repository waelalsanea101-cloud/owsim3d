#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
المرحلة C-4 — نظام البلاطات: توليد حقيقي + فهرس + بيان وصف (وليس مجرد أسماء مجلدات).

المخطط: XYZ القياسي (Web Mercator tile scheme) — البلاطة (z,x,y).
الطبقات:
  L1_FRAMES   z0-z7  : إطارات المدى (الإقليمي/الوطني/إماراتية المقاسة) + شبكة تظليل البلاطات
  L2_BUILDINGS z8-z11: مساكن حقيقية من القاعدة التشغيلية عبر R*Tree
قواعد LOD الموثقة:
  z8-z9  : مغلّف كل مبنى (Envelope) — حد 2500 عنصر/بلاطة
  z10-z11: البصمة الكاملة بدقة 6 كسور — حد 6000 عنصر/بلاطة
  الأولوية عند التجاوز: الأكبر مساحة أولًا (حتمية قابلة للتكرار)
الصيغة: owtile-v1 = JSON مضغوط gzip
الفهرس: tile_index.sqlite + manifest.json
"""
import json, gzip, hashlib, os, sqlite3, math, time, sys
from shapely.geometry import box

BASE = "/home/z/my-project"
FO = f"{BASE}/download/OWSIM_REBUILD/foundation"
DB = f"{FO}/OWSIM_UAE_Operational.db"
TILES = f"{FO}/tiles"
EVID = f"{BASE}/download/OWSIM_REBUILD/evidence"
os.makedirs(TILES, exist_ok=True)
os.makedirs(EVID, exist_ok=True)

GCC_BBOX = (34.43489, 15.24752, 60.94748, 32.19653)  # من فهرس Geofabrik المعتمد
UAE_BBOX = (51.534363, 22.679359, 56.375912, 26.280510)  # مقاس من rtree القاعدة المستلمة

MAXZ_BUILDINGS = 11
MINZ_BUILDINGS = 8
CAP_ENV = 2500
CAP_FULL = 6000

def lon2tilex(lon, z):
    return (lon + 180.0) / 360.0 * (2 ** z)

def lat2tiley(lat, z):
    la = math.radians(lat)
    return (1.0 - math.log(math.tan(la) + 1 / math.cos(la)) / math.pi) / 2.0 * (2 ** z)

def tilex2lon(x, z):
    return x / (2 ** z) * 360.0 - 180.0

def tiley2lat(y, z):
    n = math.pi - 2.0 * math.pi * y / (2 ** z)
    return math.degrees(math.atan(math.sinh(n)))

def tile_bbox(z, x, y):
    west = tilex2lon(x, z); east = tilex2lon(x + 1, z)
    north = tiley2lat(y, z); south = tiley2lat(y + 1, z)
    return (west, south, east, north)

def tiles_for_bbox(bbox, z):
    """أرقام البلاطات التي تتقاطع مع المدى (XYZ، الأصل أعلى اليسار)."""
    w, s, e, n = bbox
    x0 = int(math.floor(lon2tilex(w, z))); x1 = int(math.floor(lon2tilex(e, z)))
    y0 = int(math.floor(lat2tiley(n, z))); y1 = int(math.floor(lat2tiley(s, z)))
    out = []
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            out.append((z, x, y))
    return out

# ---------------- فتح القاعدة التشغيلية ----------------
con = sqlite3.connect(DB)
con.execute("PRAGMA journal_mode = MEMORY")
cur = con.cursor()
# أعداد سريعة
n_total = cur.execute("SELECT COUNT(*) FROM buildings").fetchone()[0]
print("buildings in operational db:", n_total)

# مدى إماراتية مقاسة (حقيقية) من rtree
emirate_extents = {}
em_codes = [r[0] for r in cur.execute(
    "SELECT DISTINCT emirate_code FROM buildings ORDER BY emirate_code").fetchall()]
for em in em_codes:
    q = cur.execute(
        """SELECT MIN(rt.minx), MIN(rt.miny), MAX(rt.maxx), MAX(rt.maxy), COUNT(*)
           FROM rtree_buildings rt JOIN buildings b ON b.id=rt.id WHERE b.emirate_code=?""", (em,)).fetchone()
    emirate_extents[em] = {"minx": q[0], "miny": q[1], "maxx": q[2], "maxy": q[3], "count": q[4]}
print("emirate extents measured:", {k: v["count"] for k, v in emirate_extents.items()})

# ---------------- فهرس البلاطات ----------------
IDX = f"{FO}/tile_index.sqlite"
if os.path.exists(IDX):
    os.remove(IDX)
icon = sqlite3.connect(IDX)
icur = icon.cursor()
icur.executescript("""
CREATE TABLE tiles (
  tile_id INTEGER PRIMARY KEY,
  z INTEGER NOT NULL, x INTEGER NOT NULL, y INTEGER NOT NULL,
  layer TEXT NOT NULL,
  bbox_minx REAL, bbox_miny REAL, bbox_maxx REAL, bbox_maxy REAL,
  feature_count INTEGER NOT NULL,
  cap_applied INTEGER NOT NULL DEFAULT 0,
  bytes INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  generated_utc TEXT NOT NULL,
  UNIQUE(z, x, y, layer)
);
CREATE INDEX idx_tiles_zxy ON tiles(z, x, y);
CREATE TABLE index_stats (key TEXT PRIMARY KEY, value TEXT NOT NULL);
""")

now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
t0 = time.time()

def write_tile(z, x, y, layer, payload_obj, feat_count, cap_applied):
    raw = json.dumps(payload_obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    gz = gzip.compress(raw, 6)
    tx = f"{TILES}/z{z}"
    os.makedirs(f"{tx}/{x}", exist_ok=True)
    path = f"{tx}/{x}/{y}.{layer}.owt.gz"
    with open(path, "wb") as f:
        f.write(gz)
    sha = hashlib.sha256(gz).hexdigest()
    w, s, e, n = tile_bbox(z, x, y)
    icur.execute(
        "INSERT INTO tiles (z,x,y,layer,bbox_minx,bbox_miny,bbox_maxx,bbox_maxy,feature_count,cap_applied,bytes,sha256,generated_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (z, x, y, layer, w, s, e, n, feat_count, cap_applied, len(gz), sha, now))
    return len(gz)

# ---------------- L1_FRAMES: z0-z7 ----------------
def frame_features(z, x, y):
    """إطارات المدى الظاهرة حسب مستوى الزوم + شبكة البلاطات للإطار الحاوي."""
    w, s, e, n = tile_bbox(z, x, y)
    feats = []
    show_gcc = z <= 7
    show_uae = 3 <= z <= 7
    show_em = z == 7
    if show_gcc:
        feats.append({"t": "frame", "id": "GCC-REGIONAL-FRAME", "c": [[GCC_BBOX[0], GCC_BBOX[1]], [GCC_BBOX[2], GCC_BBOX[1]], [GCC_BBOX[2], GCC_BBOX[3]], [GCC_BBOX[0], GCC_BBOX[3]], [GCC_BBOX[0], GCC_BBOX[1]]], "label": "GCC Regional Framework", "label_ar": "الإطار الإقليمي — GCC States"})
    if show_uae:
        feats.append({"t": "frame", "id": "UAE-DATA-FRAME", "c": [[UAE_BBOX[0], UAE_BBOX[1]], [UAE_BBOX[2], UAE_BBOX[1]], [UAE_BBOX[2], UAE_BBOX[3]], [UAE_BBOX[0], UAE_BBOX[3]], [UAE_BBOX[0], UAE_BBOX[1]]], "label": "UAE — first completed country", "label_ar": "الإمارات — أول دولة مكتملة (PREMATCH)"})
    if show_em:
        for em, ext in emirate_extents.items():
            feats.append({"t": "frame", "id": f"EM-{em}", "c": [[ext["minx"], ext["miny"]], [ext["maxx"], ext["miny"]], [ext["maxx"], ext["maxy"]], [ext["minx"], ext["maxy"]], [ext["minx"], ext["miny"]]], "label": em, "label_ar": em, "count": ext["count"]})
    return feats

frames_count = 0
for z in range(0, 8):
    ztiles = tiles_for_bbox(GCC_BBOX, z)
    for (z_, x_, y_) in ztiles:
        w, s, e, n = tile_bbox(z_, x_, y_)
        feats = frame_features(z_, x_, y_)
        obj = {"v": "owtile-v1", "z": z_, "x": x_, "y": y_, "layer": "L1_FRAMES",
               "bbox": [w, s, e, n], "count": len(feats), "features": feats}
        write_tile(z_, x_, y_, "L1_FRAMES", obj, len(feats), 0)
        frames_count += 1
print(f"L1_FRAMES tiles: {frames_count} — {time.time()-t0:.0f}s")

# ---------------- L2_BUILDINGS: z8-z11 ----------------
build_tiles = 0
cap_hits = 0
total_feat_in_tiles = 0
for z in range(MINZ_BUILDINGS, MAXZ_BUILDINGS + 1):
    ztiles = tiles_for_bbox(UAE_BBOX, z)
    cap = CAP_ENV if z <= 9 else CAP_FULL
    use_env = z <= 9
    done_z = 0
    for (z_, x_, y_) in ztiles:
        w, s, e, n = tile_bbox(z_, x_, y_)
        # استعلام مجمع واحد: المعرّفات + المساحة (بدون IN — يتفادى حد المتغيرات)
        rows = cur.execute(
            """SELECT rt.id, b.area_deg2 FROM rtree_buildings rt
               JOIN buildings b ON b.id=rt.id
               WHERE rt.minx <= ? AND rt.maxx >= ? AND rt.miny <= ? AND rt.maxy >= ?""",
            (e, w, n, s)).fetchall()
        ids = [r[0] for r in rows]
        feats = []
        cap_applied = 0
        if ids:
            if len(ids) > cap:
                amap = {r[0]: r[1] for r in rows}
                ids.sort(key=lambda i: amap.get(i, 0), reverse=True)  # الأكبر مساحة أولًا — حتمية
                cap_applied = len(ids) - cap
                ids = ids[:cap]
            # جلب الأعمدة على دفعات (900 معرّف لكل دفعة)
            def chunked(seq, c=900):
                for i in range(0, len(seq), c):
                    yield seq[i:i + c]
            for ch in chunked(ids):
                ph = ",".join("?" * len(ch))
                if use_env:
                    rws = cur.execute(
                        f"""SELECT b.id, b.source, b.emirate_code, b.area_deg2,
                                  rt.minx, rt.miny, rt.maxx, rt.maxy
                            FROM buildings b JOIN rtree_buildings rt ON rt.id=b.id
                            WHERE b.id IN ({ph})""", ch).fetchall()
                else:
                    rws = cur.execute(
                        f"""SELECT b.id, b.source, b.emirate_code, b.geom_type, b.area_deg2, b.geom_wkb
                            FROM buildings b WHERE b.id IN ({ph})""", ch).fetchall()
                for row in rws:
                    if use_env:
                        _, src, em, area, minx, miny, maxx, maxy = row
                        coords = [[round(minx, 6), round(miny, 6)], [round(maxx, 6), round(miny, 6)],
                                  [round(maxx, 6), round(maxy, 6)], [round(minx, 6), round(maxy, 6)],
                                  [round(minx, 6), round(miny, 6)]]
                        feats.append({"t": "env", "c": coords, "src": src, "em": em, "a": area})
                    else:
                        from shapely import wkb as _wkb2
                        _, src, em, gtype, area, wkb = row
                        g = _wkb2.loads(bytes(wkb))
                        if g.geom_type == "Polygon":
                            rings = [list(g.exterior.coords)] + [list(r.coords) for r in g.interiors]
                        elif g.geom_type == "MultiPolygon":
                            rings = []
                            for p in g.geoms:
                                rings += [list(p.exterior.coords)] + [list(r.coords) for r in p.interiors]
                        elif g.geom_type == "Point":
                            rings = [list(g.coords)]
                        else:
                            continue
                        feats.append({"t": "poly" if g.geom_type != "Point" else "pt",
                                      "c": [[round(cx, 6), round(cy, 6)] for cx, cy in rings[0]] if g.geom_type == "Point" else [[[round(cx, 6), round(cy, 6)] for cx, cy in r] for r in rings],
                                      "src": src, "em": em, "a": area})
        obj = {"v": "owtile-v1", "z": z_, "x": x_, "y": y_, "layer": "L2_BUILDINGS",
               "bbox": [w, s, e, n], "count": len(feats), "cap_applied": cap_applied, "features": feats}
        write_tile(z_, x_, y_, "L2_BUILDINGS", obj, len(feats), cap_applied)
        build_tiles += 1
        total_feat_in_tiles += len(feats)
        if cap_applied:
            cap_hits += 1
        done_z += 1
    print(f"z{z}: {done_z} tiles — {time.time()-t0:.0f}s elapsed", flush=True)

icon.commit()

# إحصاءات الفهرس
sum_tiles = icur.execute("SELECT COUNT(*), SUM(bytes), SUM(feature_count), SUM(cap_applied) FROM tiles").fetchone()
by_layer = {}
for lyr, cnt, bts, fc in icur.execute("SELECT layer, COUNT(*), SUM(bytes), SUM(feature_count) FROM tiles GROUP BY layer"):
    by_layer[lyr] = {"tiles": cnt, "bytes": bts, "feature_instances": fc}
icur.executescript(f"""
INSERT INTO index_stats VALUES ('generated_utc', '{now}');
INSERT INTO index_stats VALUES ('scheme', 'XYZ slippy (Web Mercator), origin top-left');
INSERT INTO index_stats VALUES ('total_tiles', '{sum_tiles[0]}');
INSERT INTO index_stats VALUES ('total_bytes', '{sum_tiles[1]}');
INSERT INTO index_stats VALUES ('total_feature_instances', '{sum_tiles[2]}');
INSERT INTO index_stats VALUES ('tiles_cap_limited', '{sum_tiles[3]}');
INSERT INTO index_stats VALUES ('operational_db_source', 'OWSIM_UAE_Operational.db (PREMATCH)');
""")
icon.commit(); icon.close()

manifest = {
    "v": "owtile-v1",
    "generated_utc": now,
    "scheme": "XYZ slippy (Web Mercator), origin top-left",
    "format": "gzip JSON, one file per tile: tiles/z{z}/{x}/{y}.{layer}.owt.gz",
    "extents": {
        "GCC_REGIONAL": list(GCC_BBOX),
        "UAE_DATA": list(UAE_BBOX),
        "emirate_measured": {k: [v["minx"], v["miny"], v["maxx"], v["maxy"]] for k, v in emirate_extents.items()},
    },
    "layers": {
        "L1_FRAMES": {"minz": 0, "maxz": 7, "kind": "extent frames + labels (not official boundaries)"},
        "L2_BUILDINGS": {"minz": MINZ_BUILDINGS, "maxz": MAXZ_BUILDINGS,
                          "kind": "real building footprints from operational DB (PREMATCH)",
                          "lod": {"z8-z9": "building envelope, cap %d/tile" % CAP_ENV,
                                   "z10-z11": "full footprint 6dp, cap %d/tile" % CAP_FULL,
                                   "priority": "larger area first (deterministic)"}},
        "L3_BOUNDARIES": {"status": "PENDING_REGIONAL_SOURCE_PBF", "minz": None, "maxz": None},
        "L4_SCENES": {"status": "EMPTY_SLOTS_MECHANISM_ONLY"},
        "L1_ROADS_WATER": {"status": "PENDING_REGIONAL_SOURCE_PBF"},
    },
    "stats": by_layer,
    "total_tiles": sum_tiles[0],
    "data_origin": "OWSIM_UAE_Operational.db — مستمدة من OWSIM_UAE_FINAL_ORGANIZED_DELIVERY (PREMATCH) — بلا أي بيانات مرسومة يدويًا",
}
with open(f"{FO}/tiles_manifest.json", "w", encoding="utf-8") as f:
    json.dump(manifest, f, ensure_ascii=False, indent=2)

ev = {
    "generated_utc": now, "duration_seconds": round(time.time() - t0, 1),
    "total_tiles": sum_tiles[0], "total_bytes": sum_tiles[1],
    "total_feature_instances": sum_tiles[2], "tiles_cap_limited": sum_tiles[3],
    "cap_hits": cap_hits, "by_layer": by_layer,
    "lod_rules": {"z8-z9": "envelope cap %d" % CAP_ENV, "z10-z11": "full footprint cap %d" % CAP_FULL},
}
with open(f"{EVID}/stage_c4_tiles_evidence.json", "w", encoding="utf-8") as f:
    json.dump(ev, f, ensure_ascii=False, indent=2)
print("TILES DONE:", sum_tiles[0], "tiles,", sum_tiles[1], "bytes —", round(time.time() - t0, 1), "s")
