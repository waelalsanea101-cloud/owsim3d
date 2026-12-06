#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
اختبار الأوفلاين الصارم — إثبات بمراقبة الشبكة:
  1) إطلاق خادم محلي فقط على 127.0.0.1 (python http.server)
  2) متصفح بلا واجهة (playwright chromium) يفتح العارض ويتفاعل (تحريك + تكبير حتى z11)
  3) تسجيل كل طلب شبكي يصدره الصفحة — النجاح: كل الطلبات إلى 127.0.0.1 حصرًا
  4) لقطات شاشة موثقة لكل حالة عرض
المخرجات: evidence/offline_test_result.json + 3 لقطات PNG + سجل الطلبات الكامل
"""
import json, os, subprocess, time, sys, socket

BASE = "/home/z/my-project"
VIEWER = f"{BASE}/download/OWSIM_REBUILD/foundation"
EVID = f"{BASE}/download/OWSIM_REBUILD/evidence"
os.makedirs(EVID, exist_ok=True)

PORT = 8791

def wait_port(port, timeout=20):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return True
        except OSError:
            time.sleep(0.3)
    return False

server = subprocess.Popen(
    ["python3", "-m", "http.server", str(PORT), "--bind", "127.0.0.1", "--directory", VIEWER],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
if not wait_port(PORT):
    server.terminate()
    sys.exit("local server failed to start")

from playwright.sync_api import sync_playwright

requests_log = []
result = {"started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "port": PORT}

try:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("request", lambda r: requests_log.append(
            {"url": r.url, "method": r.method, "resource_type": r.resource_type,
             "ts": time.strftime("%H:%M:%S", time.gmtime())}))
        page.on("requestfailed", lambda r: requests_log.append(
            {"url": r.url, "method": r.method, "resource_type": r.resource_type,
             "failed": True, "ts": time.strftime("%H:%M:%S", time.gmtime())}))

        page.goto(f"http://127.0.0.1:{PORT}/viewer/index.html", wait_until="load", timeout=30000)
        page.wait_for_timeout(4000)  # تحميل الإطارات الإقليمية
        page.screenshot(path=f"{EVID}/shot1_regional_frames_z2.png")

        # z6 إقليمي: الطرق + المياه + السواحل + الحدود الرسمية (طبقات C6 الجديدة)
        page.evaluate("""() => {
          center.lon = 47.6; center.lat = 25.0; zoom = 6;
          draw(); scheduleLoads();
        }""")
        page.wait_for_timeout(4500)
        page.screenshot(path=f"{EVID}/shot4_regional_roads_water_coast_z6.png")

        # تكبير تدريجي حتى دبي z10 (مبانٍ حقيقية + طرق + حدود رسمية)
        page.evaluate("""() => {
          // مركز دبي تقريبًا (55.27E, 25.20N) — من مدى البيانات المقاس، ليس إحداثيات مفبركة
          center.lon = 55.27; center.lat = 25.20; zoom = 8;
          draw(); scheduleLoads();
        }""")
        page.wait_for_timeout(3500)
        page.evaluate("""() => { zoom = 10; draw(); scheduleLoads(); }""")
        page.wait_for_timeout(4000)
        page.screenshot(path=f"{EVID}/shot2_dubai_buildings_roads_z10.png")

        # z11 دقة كاملة + تحريك لإثبات التحميل التدريجي والإلغاء
        page.evaluate("""() => { zoom = 11; draw(); scheduleLoads(); }""")
        page.wait_for_timeout(4000)
        page.evaluate("""() => {
          // تحريك أفقي: يفرض طلبات جديدة وإلغاء ما خرج عن العرض
          center.lon += 0.15; draw(); scheduleLoads();
        }""")
        page.wait_for_timeout(2500)
        page.screenshot(path=f"{EVID}/shot3_pan_progressive_z11.png")

        hud = page.evaluate("""() => ({
          zoom: zoom,
          center: {lon: center.lon, lat: center.lat},
          requested: stats.req, loaded: stats.load, aborted: stats.abort,
          cache: cache.size, bytes: stats.bytes, lastTileMs: stats.lastMs,
          visibleFeatures: countVisibleFeatures()
        })""")
        result["hud_final"] = hud

        browser.close()

    # تحليل الطلبات: كلها محلية؟ + تحقق فعلي من تحميل بلاطات حقيقية
    local = [r for r in requests_log if r["url"].startswith(f"http://127.0.0.1:{PORT}")]
    external = [r for r in requests_log if not r["url"].startswith(f"http://127.0.0.1:{PORT}")]
    tile_reqs = [r for r in requests_log if ".owt.gz" in r["url"]]
    # تحليل بلاطات لكل طبقة — إثبات تحميل الطبقات الجديدة فعليًا
    result["tile_requests_per_layer"] = {}
    for r in tile_reqs:
        fn = r["url"].rsplit("/", 1)[-1]          # مثال: 1338.870.L2_BUILDINGS.owt.gz لا — 870.L2_BUILDINGS.owt.gz
        lyr = fn.split(".", 1)[1].rsplit(".", 2)[0]
        result["tile_requests_per_layer"][lyr] = result["tile_requests_per_layer"].get(lyr, 0) + 1
    result["total_requests"] = len(requests_log)
    result["local_requests"] = len(local)
    result["external_requests"] = len(external)
    result["tile_requests"] = len(tile_reqs)
    result["external_list"] = [r["url"] for r in external[:20]]
    result["requests"] = requests_log
    hud_ok = result.get("hud_final", {}) and result["hud_final"].get("loaded", 0) > 0 \
             and result["hud_final"].get("visibleFeatures", 0) > 0
    result["tiles_actually_loaded"] = bool(hud_ok)
    result["verdict"] = ("PASS — كل الطلبات محلية حصرًا وبلاطات حقيقية محملة ومتعرضة"
                         if len(external) == 0 and len(local) > 0 and hud_ok else "FAIL")
    result["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    ok = len(external) == 0 and len(local) > 0 and hud_ok
finally:
    server.terminate()

with open(f"{EVID}/offline_test_result.json", "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, indent=2)

print("verdict:", result["verdict"])
print("requests:", result["total_requests"], "| local:", result.get("local_requests"),
      "| external:", result.get("external_requests"))
print("hud:", result.get("hud_final"))
sys.exit(0 if ok else 3)
