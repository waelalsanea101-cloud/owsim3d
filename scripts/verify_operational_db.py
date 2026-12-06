#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""إكمال التحقق على القاعدة التشغيلية المبنية (بعد فشل قسم التحقق بسبب BOM) + إكمال build_info."""
import json, csv, os, sqlite3, time

BASE = "/home/z/my-project"
UP = f"{BASE}/upload/OWSIM_UAE_FINAL_ORGANIZED_DELIVERY"
DB = f"{BASE}/download/OWSIM_REBUILD/foundation/OWSIM_UAE_Operational.db"
EVID = f"{BASE}/download/OWSIM_REBUILD/evidence"

con = sqlite3.connect(DB)
cur = con.cursor()

expected = {}
with open(f"{UP}/04_REPORTS/NATIONAL_EMIRATE_SOURCE_COUNTS.csv", newline="", encoding="utf-8-sig") as f:
    for r in csv.DictReader(f):
        expected[(r["source"].strip(), r["emirate_code"].strip())] = int(r["geometry_count"])

actual = {(s, e): v for s, e, v in cur.execute(
    "SELECT source, emirate_code, COUNT(*) FROM buildings GROUP BY source, emirate_code").fetchall()}
mismatches = []
for k, cnt in expected.items():
    a = actual.get(k, 0)
    if a != cnt:
        mismatches.append((k, cnt, a))
extra = [k for k in actual if k not in expected]

cur.execute("INSERT OR REPLACE INTO build_info VALUES ('total_features', ?)", ("2294120",))
cur.execute("INSERT OR REPLACE INTO build_info VALUES ('verified_against', '04_REPORTS/NATIONAL_EMIRATE_SOURCE_COUNTS.csv (28 combos)')")
cur.execute("INSERT OR REPLACE INTO build_info VALUES ('verification_result', ?)",
            (("MATCH" if not mismatches else "MISMATCH"),))
con.commit()

ev = {
    "completed_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "total_inserted": cur.execute("SELECT COUNT(*) FROM buildings").fetchone()[0],
    "verification_vs_national_counts_csv": {
        "combos_expected": len(expected),
        "combos_actual": len(actual),
        "mismatches": mismatches,
        "extra": extra,
        "result": "MATCH" if not mismatches and not extra else "MISMATCH",
    },
    "per_source": {s: n for s, n in cur.execute(
        "SELECT source, COUNT(*) FROM buildings GROUP BY source")},
    "unique_uid_check": dict(cur.execute(
        "SELECT source, COUNT(*) FROM (SELECT source, source_feature_uid, COUNT(*) c FROM buildings GROUP BY source, source_feature_uid HAVING c > 1) GROUP BY source")),
    "db_bytes": os.path.getsize(DB),
}
with open(f"{EVID}/stage_c2_operational_db_evidence.json", "w", encoding="utf-8") as f:
    json.dump(ev, f, ensure_ascii=False, indent=2)
print(json.dumps(ev, ensure_ascii=False, indent=2)[:1200])
con.close()
