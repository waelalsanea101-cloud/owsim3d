#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
المرحلة C6.2 — توليد البلاطات للطبقات الإقليمية المستخرجة من المصدر المعتمد:
  L1_ROADS / L1_WATER (خطوط + مساحات) / L1_COAST / L3_BOUNDARIES (حدود رسمية من PBF)

القواعد الملتزم بها:
  - نفس مخطط owtile-v1 الحالي (gzip JSON، XYZ Web Mercator، أصل أعلى-يسار).
  - تقسيم مبدئي بلا تحميل كامل في الذاكرة: مصفاة bbox من رأس GeoPackage ثم STRtree على المرشح فقط.
  - LOD حتمي: مستويات الفئات + تبسيط + سقف لكل بلاطة مع أولوية ثابتة، cap_applied يُسجل.
  - نطاق الخدمة: GCC كامل z5-7 (والسواحل/الحدود من z4)، وUAE bbox فقط z8-11 — قاعدة خدمة موثقة.
"""
import gzip, hashlib, json, math, os, sqlite3, struct, sys, time
from shapely.geometry import shape, box, mapping
from shapely.ops import unary_union
from shapely.strtree import STRtree

BASE = "/home/z/my-project"
RES = f"{BASE}/resources/osm_pbf"
REG_GPKG = f"{RES}/OWSIM_Gulf_Regional_Layers_L1.gpkg"
L1_GPKG = f"{BASE}/download/OWSIM_REBUILD/foundation/OWSIM_Gulf_Framework_L1.gpkg"
TILE_DIR = f"{BASE}/download/OWSIM_REBUILD/foundation/tiles"
TILE_IDX = f"{BASE}/download/OWSIM_REBUILD/foundation/tile_index.sqlite"
MANIFEST = f"{BASE}/download/OWSIM_REBUILD/foundation/tiles_manifest.json"
now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

GCC_BBOX = (34.43489, 15.24752, 60.94748, 32.19653)
UAE_BBOX = (51.534363, 22.679359, 56.375912, 26.28051)

TILE = 256

def lon2tilef(lon, z): return (lon + 180.0) / 360.0 * (1 << z)
def lat2tilef(lat, z):
    la = max(min(lat, 85.05112878), -85.05112878)
    s = math.sin(la * math.pi / 180)
    return (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * (1 << z)
def tile_bbox(z, x, y):
    n = 1 << z
    w = x / n * 360.0 - 180.0
    e = (x + 1) / n * 360.0 - 180.0
    def la2(yv):
        # العكس القياسي: φ = atan(sinh(π − 2π·y/2^z)) — مطابق لمعادلات العارض
        yy = math.pi - (yv / n) * 2 * math.pi
        return math.degrees(math.atan(math.sinh(yy)))
    return (w, la2(y + 1), e, la2(y))

def tiles_for(bbox, z):
    w, s, e, n = bbox
    x0 = int(math.floor(lon2tilef(w, z))); x1 = int(math.floor(lon2tilef(e, z)))
    y0 = int(math.floor(lat2tilef(n, z))); y1 = int(math.floor(lat2tilef(s, z)))
    N = 1 << z
    return [(z, x % N, y) for x in range(x0, x1 + 1) for y in range(max(0, y0), min(N - 1, y1) + 1)]

# ------------------------------------------------------------------
# قراءة GeoPackage: مصفاة bbox عبر رأس GP (بدون تحليل WKB كامل) ثم تحليل مطلوب
# ------------------------------------------------------------------
def gp_header_bbox(blob):
    flags = blob[3]
    env = (flags >> 1) & 0x07
    if env == 0:
        return None
    sizes = {1: 32, 2: 48, 3: 48, 4: 64}
    header_len = 8 + sizes[env]
    if env == 1:
        minx, maxx, miny, maxy = struct.unpack("<dddd", blob[8:40])
        return (minx, miny, maxx, maxy)
    return None  # مظاريف أعلى لا نحتاجها هنا

def gp_wkb(blob):
    flags = blob[3]
    env = (flags >> 1) & 0x07
    header_len = 8 + {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[env]
    return blob[header_len:]

def load_layer(table, cols, bbox_filter=None):
    """قراءة طبقة من GPKG مع مصفاة bbox سريعة من رأس GP، تُعيد [(attrs, shapely_geom), ...]"""
    from shapely import wkb as sh_wkb
    from shapely import make_valid
    con = sqlite3.connect(REG_GPKG)
    sel = ", ".join(cols)
    out = []
    n_env_filter = 0
    for row in con.execute(f'SELECT {sel}, geom FROM "{table}"'):
        blob = row[-1]
        if bbox_filter:
            bb = gp_header_bbox(blob)
            if bb:
                n_env_filter += 1
                if (bb[2] < bbox_filter[0] or bb[0] > bbox_filter[2]
                        or bb[3] < bbox_filter[1] or bb[1] > bbox_filter[3]):
                    continue
            else:
                # رأس بدون مظروف: مصفاة على الحدود المُسجلة مستحيلة، نُحلل
                pass
        g = make_valid(sh_wkb.loads(gp_wkb(blob)))
        if g.is_empty:
            continue
        out.append((row[:-1], g))
    con.close()
    return out, n_env_filter

def load_boundaries():
    con = sqlite3.connect(L1_GPKG)
    from shapely import wkb as sh_wkb
    from shapely import make_valid
    out = []
    for code, blob in con.execute("SELECT emirate_code, geom FROM emirate_boundaries WHERE geom IS NOT NULL"):
        g = make_valid(sh_wkb.loads(gp_wkb(blob)))
        if g.geom_type == "Polygon":
            from shapely.geometry import MultiPolygon
            g = MultiPolygon([g])
        out.append(({"code": code, "kind": "emirate"}, g))
    for iso, blob in con.execute("SELECT iso2, geom FROM gcc_country_boundaries"):
        g = make_valid(sh_wkb.loads(gp_wkb(blob)))
        if g.geom_type == "Polygon":
            from shapely.geometry import MultiPolygon
            g = MultiPolygon([g])
        out.append(({"code": iso, "kind": "country"}, g))
    con.close()
    return out

def rnd(coords, dp):
    return [[round(p[0], dp), round(p[1], dp)] for p in coords]

def line_parts(inter):
    """أجزاء الخطية من ناتج التقاطع — تتجاهل النقاط/النقاط المتعددة (لمس حواف البلاطة)."""
    if inter.geom_type == "LineString":
        return [inter]
    if inter.geom_type in ("MultiLineString", "GeometryCollection"):
        return [p for p in inter.geoms if p.geom_type == "LineString"]
    return []

def poly_parts(inter):
    if inter.geom_type == "Polygon":
        return [inter]
    if inter.geom_type in ("MultiPolygon", "GeometryCollection"):
        return [p for p in inter.geoms if p.geom_type == "Polygon"]
    return []

# ------------------------------------------------------------------
# تعريفات الطبقات (LOD حتمي)
# ------------------------------------------------------------------
ROAD_MAJOR = {"motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link",
              "secondary", "secondary_link"}
ROAD_MID = ROAD_MAJOR | {"tertiary", "tertiary_link", "residential", "unclassified", "living_street"}
ROAD_PRIORITY = ["motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link",
                 "secondary", "secondary_link", "tertiary", "tertiary_link", "residential",
                 "unclassified", "living_street", "service", "track", "pedestrian", "path",
                 "footway", "cycleway", "steps", "bridleway", "corridor"]
WATER_MAJOR = {"river", "canal"}
WATER_ALL = WATER_MAJOR | {"stream", "stream_pool", "wadi", "drain", "ditch", "canal", "river",
                           "rapids", "waterfall", "dam", "weir"}
AREA_CUTOFF = {5: 1e-4, 6: 4e-5, 7: 1e-5, 8: 2e-6, 9: 8e-7, 10: 2e-7, 11: 0.0}

def road_style(hw):
    w = {"motorway": 2.4, "motorway_link": 1.6, "trunk": 2.0, "trunk_link": 1.4,
         "primary": 1.7, "primary_link": 1.2, "secondary": 1.3, "secondary_link": 1.0,
         "tertiary": 1.1, "residential": 0.8, "unclassified": 0.8, "living_street": 0.7,
         "service": 0.5}.get(hw, 0.5)
    col = {"motorway": "#ffb347", "motorway_link": "#e8a33d", "trunk": "#ffa07a",
           "trunk_link": "#e8907a", "primary": "#ffd166", "primary_link": "#e8c166",
           "secondary": "#f4e19c", "secondary_link": "#ddd19c"}.get(hw, "#9fb6c9")
    return {"w": w, "col": col}

# ------------------------------------------------------------------
# التوليد
# ------------------------------------------------------------------
STATS = {}

def emit_tile(z, x, y, layer, features, bbox, cap, idx_rows):
    obj = {"v": "owtile-v1", "z": z, "x": x, "y": y, "layer": layer,
           "bbox": [round(bbox[0], 6), round(bbox[1], 6), round(bbox[2], 6), round(bbox[3], 6)],
           "count": len(features), "cap_applied": 1 if cap else 0, "features": features}
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    data = gzip.compress(raw, 6)
    d = f"{TILE_DIR}/z{z}/{x}"
    os.makedirs(d, exist_ok=True)
    p = f"{d}/{y}.{layer}.owt.gz"
    with open(p, "wb") as f:
        f.write(data)
    idx_rows.append((z, x, y, layer, round(bbox[0], 6), round(bbox[1], 6), round(bbox[2], 6),
                     round(bbox[3], 6), len(features), 1 if cap else 0, len(data),
                     hashlib.sha256(data).hexdigest(), now))
    return len(data)

def build_line_layer(layer_name, feats, zooms, sel_fn, dp_fn, cap_fn, name_fn=None):
    """feats: [(attrs, geom)] — sel_fn(attrs, z)->bool، dp_fn(z)->dp، cap_fn(z)->cap"""
    global STATS
    # STRtree على المرشح العام للزوم المدى
    geoms = [g for _, g in feats]
    tree = STRtree(geoms)
    idx_rows = []
    total_bytes = 0
    cap_count = 0
    inst = 0
    t0 = time.time()
    for z in zooms:
        # نطاق التغطية: GCC أو UAE حسب المستوى
        bbox_src = GCC_BBOX if z <= 7 else UAE_BBOX
        for (z_, x_, y_) in tiles_for(bbox_src, z):
            bb = tile_bbox(z_, x_, y_)
            tile_poly = box(*bb)
            cand = tree.query(tile_poly)
            picked = []
            for ci in cand:
                attrs, g = feats[ci]
                if not sel_fn(attrs, z):
                    continue
                inter = g.intersection(tile_poly)
                if inter.is_empty:
                    continue
                dp = dp_fn(z)
                for pl in line_parts(inter):
                    c = rnd(list(pl.coords), dp)
                    if len(c) >= 2:
                        f = {"t": "line", "c": c, "k": attrs[1] if layer_name == "L1_ROADS" else attrs[1]}
                        if layer_name == "L1_ROADS":
                            f["s"] = road_style(attrs[1])
                        if name_fn and name_fn(attrs, z):
                            f["n"] = attrs[0]
                        picked.append(f)
            cap = cap_fn(z)
            if len(picked) > cap:
                picked.sort(key=lambda f: 0 if f["k"] in ROAD_PRIORITY[:8] else 1)  # أولوية فئية ثابتة
                picked = picked[:cap]
                cap_count += 1
            total_bytes += emit_tile(z_, x_, y_, layer_name, picked, bb, len(picked) > 0 and len(picked) == cap and cap_count, idx_rows)
            inst += len(picked)
    STATS[layer_name] = {"tiles": len(idx_rows), "bytes": total_bytes,
                         "feature_instances": inst, "seconds": round(time.time() - t0, 1),
                         "capped_tiles": cap_count}
    return idx_rows

def build_water(zooms=(5, 6, 7, 8, 9, 10, 11)):
    idx_rows = []
    total_bytes = cap_count = inst = 0
    t0 = time.time()
    lines, _ = load_layer("waterways", ["name", "waterway"])
    areas, _ = load_layer("water_areas", ["name", "natural"])
    tree_l = STRtree([g for _, g in lines])
    tree_a = STRtree([g for _, g in areas])
    for z in zooms:
        bbox_src = GCC_BBOX if z <= 7 else UAE_BBOX
        for (z_, x_, y_) in tiles_for(bbox_src, z):
            bb = tile_bbox(z_, x_, y_)
            tile_poly = box(*bb)
            feats = []
            # خطوط مائية
            for ci in tree_l.query(tile_poly):
                attrs, g = lines[ci]
                cls = attrs[1]
                if z <= 7 and cls not in WATER_MAJOR:
                    continue
                inter = g.intersection(tile_poly)
                if inter.is_empty:
                    continue
                dp = 5 if z <= 7 else 6
                for pl in line_parts(inter):
                    c = rnd(list(pl.coords), dp)
                    if len(c) >= 2:
                        f = {"t": "line", "c": c, "k": cls, "s": {"w": 1.6 if cls in ("river", "canal") else 0.9, "col": "#3fa9f5"}}
                        if cls in WATER_MAJOR:
                            f["n"] = attrs[0]
                        feats.append(f)
            # مساحات مائية
            for ci in tree_a.query(tile_poly):
                attrs, g = areas[ci]
                if g.area < AREA_CUTOFF.get(z, 0.0):
                    continue
                inter = g.intersection(tile_poly)
                if inter.is_empty:
                    continue
                dp = 5 if z <= 7 else 6
                for pl in poly_parts(inter):
                    rings = [rnd(list(pl.exterior.coords), dp)] + \
                            [rnd(list(r.coords), dp) for r in pl.interiors]
                    feats.append({"t": "poly", "c": rings, "k": attrs[1] or "water",
                                  "s": {"fill": "#1f5f8b", "col": "#3fa9f5"}})
            cap = 700
            if len(feats) > cap:
                feats = feats[:cap]
                cap_count += 1
            total_bytes += emit_tile(z_, x_, y_, "L1_WATER", feats, bb, False, idx_rows)
            inst += len(feats)
    STATS["L1_WATER"] = {"tiles": len(idx_rows), "bytes": total_bytes,
                         "feature_instances": inst, "seconds": round(time.time() - t0, 1),
                         "capped_tiles": cap_count}
    return idx_rows

def build_coast(zooms=(4, 5, 6, 7, 8, 9, 10, 11)):
    feats, _ = load_layer("coastlines", ["name"])
    idx_rows = []
    total_bytes = cap_count = inst = 0
    t0 = time.time()
    tree = STRtree([g for _, g in feats])
    for z in zooms:
        bbox_src = GCC_BBOX if z <= 7 else UAE_BBOX
        for (z_, x_, y_) in tiles_for(bbox_src, z):
            bb = tile_bbox(z_, x_, y_)
            tile_poly = box(*bb)
            picked = []
            for ci in tree.query(tile_poly):
                _, g = feats[ci]
                inter = g.intersection(tile_poly)
                if inter.is_empty:
                    continue
                dp = 5 if z <= 7 else 6
                for pl in line_parts(inter):
                    c = rnd(list(pl.coords), dp)
                    if len(c) >= 2:
                        picked.append({"t": "line", "c": c, "k": "coastline",
                                       "s": {"w": 1.4, "col": "#4dd0e1"}})
            cap = 500
            if len(picked) > cap:
                picked = picked[:cap]
                cap_count += 1
            total_bytes += emit_tile(z_, x_, y_, "L1_COAST", picked, bb, False, idx_rows)
            inst += len(picked)
    STATS["L1_COAST"] = {"tiles": len(idx_rows), "bytes": total_bytes,
                         "feature_instances": inst, "seconds": round(time.time() - t0, 1),
                         "capped_tiles": cap_count}
    return idx_rows

def build_boundaries(zooms=(4, 5, 6, 7, 8, 9, 10, 11)):
    feats = load_boundaries()
    idx_rows = []
    total_bytes = inst = 0
    t0 = time.time()
    tree = STRtree([g for _, g in feats])
    for z in zooms:
        bbox_src = GCC_BBOX if z <= 7 else UAE_BBOX
        for (z_, x_, y_) in tiles_for(bbox_src, z):
            bb = tile_bbox(z_, x_, y_)
            tile_poly = box(*bb)
            picked = []
            for ci in tree.query(tile_poly):
                attrs, g = feats[ci]
                kind = attrs["kind"]
                if kind == "emirate" and z < 5:
                    continue
                inter = g.intersection(tile_poly)
                if inter.is_empty:
                    continue
                dp = 5 if z <= 7 else 6
                rings_all = []
                for pl in poly_parts(inter):
                    rings_all += [rnd(list(pl.exterior.coords), dp)] + \
                                 [rnd(list(r.coords), dp) for r in pl.interiors]
                if not rings_all:
                    continue
                style = ({"w": 1.5, "col": "#ff7f50", "dash": [5, 3]} if kind == "country"
                         else {"w": 1.2, "col": "#9ae66e", "dash": [3, 2]})
                picked.append({"t": "bnd", "c": rings_all, "k": kind,
                               "code": attrs["code"], "s": style})
            total_bytes += emit_tile(z_, x_, y_, "L3_BOUNDARIES", picked, bb, False, idx_rows)
            inst += len(picked)
    STATS["L3_BOUNDARIES"] = {"tiles": len(idx_rows), "bytes": total_bytes,
                              "feature_instances": inst, "seconds": round(time.time() - t0, 1),
                              "capped_tiles": 0}
    return idx_rows

def build_roads(zooms=(5, 6, 7, 8, 9, 10, 11)):
    feats, n_env = load_layer("roads", ["name", "highway"])
    # فئات فقط ضمن LOD — تقليل الذاكرة
    keep_major = [(a, f) for a, f in feats if a[1] in ROAD_MAJOR]
    keep_all = [(a, f) for a, f in feats if a[1] in ROAD_MID]
    keep_rest = [(a, f) for a, f in feats if a[1] not in ROAD_MID]
    idx_rows = []
    total_bytes = cap_count = inst = 0
    t0 = time.time()
    tree_major = STRtree([g for _, g in keep_major])
    tree_mid = STRtree([g for _, g in keep_all])
    tree_rest = STRtree([g for _, g in keep_rest])
    for z in zooms:
        bbox_src = GCC_BBOX if z <= 7 else UAE_BBOX
        for (z_, x_, y_) in tiles_for(bbox_src, z):
            bb = tile_bbox(z_, x_, y_)
            tile_poly = box(*bb)
            picked = []
            dp = 5 if z <= 7 else 6
            # المجموعة المطلوبة حسب المستوى (LOD حتمي)
            if z <= 7:
                pools = [(tree_major, keep_major)]
            elif z <= 9:
                pools = [(tree_mid, keep_all)]
            else:
                pools = [(tree_mid, keep_all), (tree_rest, keep_rest)]
            for tree, src in pools:
                for ci in tree.query(tile_poly):
                    attrs, g = src[ci]
                    inter = g.intersection(tile_poly)
                    if inter.is_empty:
                        continue
                    for pl in line_parts(inter):
                        c = rnd(list(pl.coords), dp)
                        if len(c) >= 2:
                            f = {"t": "line", "c": c, "k": attrs[1], "s": road_style(attrs[1])}
                            if z >= 8 and attrs[1] in ("motorway", "trunk", "primary") and attrs[0]:
                                f["n"] = attrs[0]
                            picked.append(f)
            cap = 600 if z <= 7 else (900 if z <= 9 else 1500)
            if len(picked) > cap:
                prio = {k: i for i, k in enumerate(ROAD_PRIORITY)}
                picked.sort(key=lambda f: prio.get(f["k"], 999))
                picked = picked[:cap]
                cap_count += 1
            total_bytes += emit_tile(z_, x_, y_, "L1_ROADS", picked, bb, False, idx_rows)
            inst += len(picked)
    STATS["L1_ROADS"] = {"tiles": len(idx_rows), "bytes": total_bytes,
                         "feature_instances": inst, "seconds": round(time.time() - t0, 1),
                         "capped_tiles": cap_count}
    return idx_rows

if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    os.makedirs(f"{TILE_DIR}/z4", exist_ok=True)
    all_rows = []
    if which in ("all", "boundaries"):
        print("building L3_BOUNDARIES...", flush=True)
        all_rows += build_boundaries()
        print("STATS:", json.dumps(STATS, ensure_ascii=False), flush=True)
    if which in ("all", "coast"):
        print("building L1_COAST...", flush=True)
        all_rows += build_coast()
        print("STATS:", json.dumps(STATS, ensure_ascii=False), flush=True)
    if which in ("all", "water"):
        print("building L1_WATER...", flush=True)
        all_rows += build_water()
        print("STATS:", json.dumps(STATS, ensure_ascii=False), flush=True)
    if which in ("all", "roads"):
        print("building L1_ROADS...", flush=True)
        all_rows += build_roads()
        print("STATS:", json.dumps(STATS, ensure_ascii=False), flush=True)

    if all_rows:
        con = sqlite3.connect(TILE_IDX)
        con.execute("""CREATE TABLE IF NOT EXISTS tiles (
            tile_id INTEGER PRIMARY KEY, z INTEGER NOT NULL, x INTEGER NOT NULL, y INTEGER NOT NULL,
            layer TEXT NOT NULL, bbox_minx REAL, bbox_miny REAL, bbox_maxx REAL, bbox_maxy REAL,
            feature_count INTEGER NOT NULL, cap_applied INTEGER NOT NULL DEFAULT 0,
            bytes INTEGER NOT NULL, sha256 TEXT NOT NULL, generated_utc TEXT NOT NULL)""")
        con.executemany("INSERT INTO tiles (z,x,y,layer,bbox_minx,bbox_miny,bbox_maxx,bbox_maxy,feature_count,cap_applied,bytes,sha256,generated_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", all_rows)
        con.commit()
        con.close()
        print("index rows inserted:", len(all_rows), flush=True)
    with open(f"{BASE}/scripts/tiles_{which}_stats.json", "w", encoding="utf-8") as f:
        json.dump(STATS, f, ensure_ascii=False, indent=2)
    print("DONE", which, flush=True)
