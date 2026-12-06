#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
استخراج أمثلة اختبار حقيقية لقواعد المطابقة PREMATCH (T-1..T-5) من القاعدة التشغيلية:
  تُبنى الأمثلة من أزواج حقيقية بين مكونات التسليم (FGIC/OSM/Microsoft) في كتلة شبكية واحدة
  محددة داخل دبي — قياس فعلي (IoU/نسبة الاحتواء/إزاحة المركز) لا أرقام افتراضية.
الكتلة: شبكة 0.01×0.01 درجة داخل دبي (AE02) — أول كتلة بها العناصر الثلاثة معًا.
"""
import json, sqlite3, struct
from shapely import wkb as sh_wkb
from shapely.geometry import box

OP_DB = "/home/z/my-project/download/OWSIM_REBUILD/foundation/OWSIM_UAE_Operational.db"
OUT = "/home/z/my-project/scripts/prematch_test_examples.json"

# ابحث عن كتلة 0.01° غنية بالمكونات الثلاثة داخل دبي — تمريرة واحدة
con = sqlite3.connect(OP_DB)
from collections import defaultdict
block_counts = defaultdict(lambda: defaultdict(int))
for (cx, cy, src) in con.execute(
        "SELECT centroid_x, centroid_y, source FROM buildings WHERE emirate_code='AE02' AND source IN ('FGIC','OSM','MICROSOFT')"):
    block_counts[(int(cx * 100), int(cy * 100))][src] += 1
# كتلة متوازنة: المصادر الثلاثة موجودة وأصغرها ≥ 15 وأكبرها ≤ 150 (أمثلة غنية وبحساب زوجي ممكن)
best = None
for (gx, gy), d in block_counts.items():
    if len(d) == 3 and 5500 <= gx < 5640 and 2450 <= gy < 2530:
        lo, hi = min(d.values()), max(d.values())
        if lo >= 15 and hi <= 150:
            bal = lo - (hi - lo)
            if best is None or bal > best[0]:
                best = (bal, gx, gy, dict(d))
if best is None:
    raise SystemExit("no balanced block found")

score, gx, gy, comp = best
X0, X1, Y0, Y1 = gx / 100, gx / 100 + 0.01, gy / 100, gy / 100 + 0.01
print(f"selected block: [{X0},{Y0} - {X1},{Y1}] components: {comp}")

# اجلب هندسات الكتلة لكل مصدر
feats = {}
for src in ("FGIC", "OSM", "MICROSOFT"):
    rows = con.execute("""
        SELECT id, source_feature_uid, area_deg2, centroid_x, centroid_y, geom_wkb
        FROM buildings
        WHERE emirate_code='AE02' AND source=?
          AND centroid_x >= ? AND centroid_x < ? AND centroid_y >= ? AND centroid_y < ?""",
        (src, X0, X1, Y0, Y1)).fetchall()
    feats[src] = []
    for bid, uid, area, cx, cy, wkb in rows:
        g = sh_wkb.loads(wkb)
        if g.geom_type == "Polygon":
            from shapely.geometry import MultiPolygon
            g = MultiPolygon([g])
        feats[src].append({"id": bid, "uid": uid, "geom": g, "area": area, "cx": cx, "cy": cy})
    print(src, len(feats[src]))
con.close()

def best_pair(a_list, b_list, key):
    """أفضل زوج وفق المفتاح: iou | containment_a_in_b | containment_b_in_a | centroid"""
    results = []
    for a in a_list:
        for b in b_list:
            inter = a["geom"].intersection(b["geom"]).area
            union = a["geom"].union(b["geom"]).area
            iou = inter / union if union else 0.0
            ca = inter / a["geom"].area if a["geom"].area else 0.0
            cb = inter / b["geom"].area if b["geom"].area else 0.0
            dc = ((a["cx"] - b["cx"]) ** 2 + (a["cy"] - b["cy"]) ** 2) ** 0.5
            results.append({"a": a, "b": b, "iou": iou, "ca": ca, "cb": cb, "dc": dc,
                            "score": key(iou, ca, cb, dc)})
    results.sort(key=lambda r: -r["score"])
    return results[0] if results else None

def ser(r, kind):
    if r is None:
        return None
    return {
        "example": kind,
        "block": [X0, Y0, X1, Y1],
        "fgic": {"uid": r["a"]["uid"], "area_deg2": round(r["a"]["area"], 12),
                 "centroid": [round(r["a"]["cx"], 8), round(r["a"]["cy"], 8)]},
        "other_source": r["b"]["uid"],
        "metrics": {"iou": round(r["iou"], 6),
                    "containment_fgic_in_other": round(r["ca"], 6),
                    "containment_other_in_fgic": round(r["cb"], 6),
                    "centroid_distance_deg": round(r["dc"], 9)},
    }

osm, ms = feats["OSM"], feats["MICROSOFT"]
fg = feats["FGIC"]

examples = {}
# T-1 تطابق تام: أعلى IoU بين FGIC وOSM
r = best_pair(fg, osm, lambda iou, ca, cb, dc: iou)
examples["T1_exact_match"] = ser(r, "T-1 — تطابق تام (مرشح الاعتماد المباشر وفق R-4a)")
# T-2 احتواء سائد: أعلى احتواء OSM داخل FGIC مع IoU متوسط
r = best_pair(fg, osm, lambda iou, ca, cb, dc: cb if iou < 0.8 else 0)
examples["T2_dominant_containment"] = ser(r, "T-2 — احتواء سائد (OSM داخل FGIC) — قرار وفق R-4b")
# T-3 إزاحة مركزية: أعلى إزاحة مركز بين الأزواج التي ما زالت متطابقة هندسيًا (IoU ≥ 0.30) — «نفس المبنى بتمثيلين مختلفين»
offset_pairs = []
for a in fg:
    for b in osm:
        inter = a["geom"].intersection(b["geom"]).area
        union = a["geom"].union(b["geom"]).area
        iou = inter / union if union else 0
        if iou >= 0.30:
            dc = ((a["cx"] - b["cx"]) ** 2 + (a["cy"] - b["cy"]) ** 2) ** 0.5
            offset_pairs.append((a, b, iou, dc))
for a in fg:
    for b in ms:
        inter = a["geom"].intersection(b["geom"]).area
        union = a["geom"].union(b["geom"]).area
        iou = inter / union if union else 0
        if iou >= 0.30:
            dc = ((a["cx"] - b["cx"]) ** 2 + (a["cy"] - b["cy"]) ** 2) ** 0.5
            offset_pairs.append((a, b, iou, dc))
if offset_pairs:
    offset_pairs.sort(key=lambda p: -p[3])
    a, b, iou, dc = offset_pairs[0]
    inter = a["geom"].intersection(b["geom"]).area
    union = a["geom"].union(b["geom"]).area
    src_name = b["uid"].split(":")[0]
    examples["T3_centroid_offset"] = {
        "example": "T-3 — إزاحة مركزية بين المصدرين لنفس المبنى (أعلى إزاحة بين الأزواج ذات IoU ≥ 0.30) — قرار وفق R-4c",
        "block": [X0, Y0, X1, Y1],
        "fgic": {"uid": a["uid"], "area_deg2": round(a["area"], 12),
                 "centroid": [round(a["cx"], 8), round(a["cy"], 8)]},
        "other_source": b["uid"],
        "metrics": {"iou": round(iou, 6),
                    "containment_fgic_in_other": round(inter / a["geom"].area, 6) if a["geom"].area else 0,
                    "containment_other_in_fgic": round(inter / b["geom"].area, 6) if b["geom"].area else 0,
                    "centroid_distance_deg": round(dc, 9),
                    "centroid_distance_meters_approx": round(dc * 111320 * 0.9075, 2)},
        "decision_rule": "الإزاحة ضمن حد R-4c ⇒ مطابقة مع تسجيل قيمة الإزاحة في سجل القرار"}
else:
    examples["T3_centroid_offset"] = None
# T-4 تعدد المرشحين: عنصر من مصدر يتقاطع مع ≥2 من مصدر آخر — قاعدة كسر التعادل R-4d
multi = None
for src_a, src_b, name_a, name_b in ((osm, fg, "OSM", "FGIC"), (ms, fg, "MICROSOFT", "FGIC"),
                                     (fg, osm, "FGIC", "OSM"), (fg, ms, "FGIC", "MICROSOFT"),
                                     (ms, osm, "MICROSOFT", "OSM"), (osm, ms, "OSM", "MICROSOFT")):
    for b in src_b:
        cand = []
        for a in src_a:
            inter = a["geom"].intersection(b["geom"]).area
            if inter > 0:
                union = a["geom"].union(b["geom"]).area
                cand.append((a, inter / union if union else 0))
        if len(cand) >= 2:
            cand.sort(key=lambda p: (-p[1], -p[0]["area"]))
            multi = {"example": "T-4 — تعدد المرشحين (عنصر " + name_b + " يتقاطع مع " + str(len(cand)) + " عناصر " + name_a + ") — كسر التعادل وفق R-4d",
                     "block": [X0, Y0, X1, Y1],
                     "target": {"uid": b["uid"], "area_deg2": round(b["area"], 12)},
                     "candidates": [
                         {"uid": a["uid"], "iou": round(i, 6),
                          "area_deg2": round(a["area"], 12)} for a, i in cand[:4]],
                     "winner_rule": "أعلى IoU؛ عند تعادل ضمن 1e-9: أكبر مساحة؛ ثم أصغر معرّف مصدر (حتمي كامل)"}
            break
    if multi:
        break
examples["T4_multiple_candidates"] = multi
# T-5 لا مرشح: عنصر FGIC لا يتقاطع مع أي عنصر من المصدرين — يبقى بمعرّف مصدره
lonely = None
for a in fg:
    touches = 0
    for src_list in (osm, ms):
        for b in src_list:
            if a["geom"].intersects(b["geom"]):
                touches += 1
                break
    if touches == 0:
        lonely = a
        break
if lonely is None and fg:
    # إن لم يوجد معزول في الكتلة، خذ أقل عنصر تقاطعًا
    def touch_count(a):
        t = 0
        for src_list in (osm, ms):
            for b in src_list:
                if a["geom"].intersects(b["geom"]):
                    t += 1
        return t
    fg_sorted = sorted(fg, key=touch_count)
    lonely = fg_sorted[0]
    examples["T5_no_candidate"] = {
        "example": "T-5 — لا مرشح (أقل عنصر FGIC تقاطعًا في الكتلة؛ التقاطعات=0 إن أمكن)",
        "block": [X0, Y0, X1, Y1],
        "fgic": {"uid": lonely["uid"], "area_deg2": round(lonely["area"], 12),
                 "centroid": [round(lonely["cx"], 8), round(lonely["cy"], 8)]},
        "intersections_in_block": touch_count(lonely),
        "decision": "يبقى غير مطابق — يحتفظ بمعرّف المصدر ولا يُنشأ له building_uid قبل اعتماد القواعد"}
else:
    examples["T5_no_candidate"] = {
        "example": "T-5 — لا مرشح (عنصر FGIC معزول تمامًا في الكتلة)",
        "block": [X0, Y0, X1, Y1],
        "fgic": {"uid": lonely["uid"], "area_deg2": round(lonely["area"], 12),
                 "centroid": [round(lonely["cx"], 8), round(lonely["cy"], 8)]},
        "intersections_in_block": 0,
        "decision": "يبقى غير مطابق — يحتفظ بمعرّف المصدر ولا يُنشأ له building_uid قبل اعتماد القواعد"}

with open(OUT, "w", encoding="utf-8") as f:
    json.dump({"block": [X0, Y0, X1, Y1], "component_counts": comp,
               "examples": examples}, f, ensure_ascii=False, indent=2)
print(json.dumps(examples, ensure_ascii=False, indent=1)[:3000])
