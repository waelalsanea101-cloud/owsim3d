/* OWSIM 3D v3 — عارض المنظور ثلاثي الأبعاد للأساس الجغرافي المعاد بناؤه
 * أوفلاين 100%: three.js محلي + بلاطات owb3d-v1 (gzip JSON) + حدود مدمجة
 * الارتفاعات: من 02_VERTICAL (FGIC Roof_Height / Storey*3.2، Microsoft Height، OSM levels*3.0)
 * النمط البصري v3 (وفق ملاحظة صاحب التكليف: «البيج طاغٍ والملامح غير واضحة — عامل لونين وخلاص»):
 *   - أرض محايدة رمادية فاتحة (لا بيج) كمرجع 2GIS — المباني تنفصل عن الأرض فورًا
 *   - ست عائلات ألوان واضحة التمايز (كريمي فلل / أبيض سكني / أزرق زجاجي أبراج / أزرق-رمادي إداري
 *     / أخضر نعناعي إكسنت / رمادي صناعي) + أسقف طينية برتقالية ~20% كإكسنت المرجع
 *   - إضاءة نهارية قوية الاتجاه: وجوه مظللة أغمق بوضوح → الملامح الهندسية للمباني ظاهرة
 *   - تظليل تلامس أرضي (أسفل الجدار أغمق 14%) → كل مبنى «يجلس» على الأرض ويُقرأ شكله
 * المباني بلا ارتفاع موثق: تُعرض بارتفاع عرض افتراضي 3.4م — البيانات في البلاطات تبقى كما هي (h=0)
 *   والنسبة الحقيقية للتغطية معروضة في شريط المعلومات (تغطية الارتفاع).
 * لا شبكة خارجية، لا رسم يدوي — كل شيء من البيانات المسلّمة
 */
"use strict";

// ---------- الإسقاط المحلي بالمتر (أصل ثابت وسط الإمارات) ----------
const ORIGIN = { lon: 54.0, lat: 24.4 };
const M_PER_DEG_LON = 111320 * Math.cos(24.4 * Math.PI / 180); // ≈101374
const M_PER_DEG_LAT = 110540;
function toLocal(lon, lat) {
  return [ (lon - ORIGIN.lon) * M_PER_DEG_LON, (lat - ORIGIN.lat) * M_PER_DEG_LAT ];
}
function toLonLat(x, z) { // z هنا الشمال بالمتر
  return [ ORIGIN.lon + x / M_PER_DEG_LON, ORIGIN.lat + z / M_PER_DEG_LAT ];
}

// ---------- لوحة v3 — عائلات واضحة التمايز (لا بيج مهيمن) ----------
const CREAM  = ['#f1dfbc', '#ecdaae', '#f4e3c1', '#e9d4a8'];  // فلل/منخفض صغير — كريمي دافئ (عائلة واحدة فقط)
const RESID  = ['#f7f9fa', '#eef1f3', '#f4f7f8', '#e9edef'];  // سكني متوسط — أبيض نقي (كمرجع موسكو)
const GLASS  = ['#9cc4e7', '#8db9e0', '#a8cdee', '#95bfe4'];  // أبراج — أزرق زجاجي واضح
const COMMR  = ['#c3d3e3', '#b4c7db', '#cddbe8', '#bccfdf'];  // إداري/تجاري — أزرق-رمادي (مبنى إداري في المرجع)
const MINT   = ['#d3e3cf', '#c7dbc4', '#dcead8', '#cfe0c9'];  // إكسنت أخضر نعناعي (المبنى الأخضر في المرجع)
const WAREH  = ['#c1c5cb', '#b5bac1', '#caccd1', '#b8bdc4'];  // صناعي/مستودعات — رمادي محايد
const YARD   = ['#d7d3c7', '#d2cec2', '#dcd8cc'];             // ساحات مرصوفة ضخمة — رمادي دافئ كالرصيف
const ROOF_GLASS = ['#b5cdde', '#a8c1d5', '#bfd3e0'];        // أسقف الأبراج — أزرق مطفأ
const ROOF_PALE  = ['#dde4ea', '#d0d8de', '#e2e9ed', '#d6dee4']; // أسقف الأبيض/الإداري
const ROOF_MINT  = ['#bcd2b8', '#b1c9ad', '#c6dabf'];        // أسقف النعناعي
const ROOF_INDUS = ['#b0b5bc', '#a6abb3', '#babdc3', '#aeb2b9']; // أسقف صناعية — رمادي محايد (لا أزرق حتى لا تُقرأ مياهًا)
const ROOF_YARD  = ['#c8c4b4', '#c3bfb0', '#cdc9ba'];
const ROOF_SAND  = ['#e3d3b2', '#dcc9a6', '#e9dab9'];        // أسقف الكريمي العادية — أغمق من الجدار لقراءة الشكل
const ROOF_TERRA = ['#df8c48', '#d78440', '#e69956'];        // الإكسنت الطيني البرتقالي — ~20% من المنخفض (المبنى البرتقالي في المرجع)
const DEFAULT_H = 3.4;          // ارتفاع العرض للمباني بلا ارتفاع موثق (عرض فقط)

const COL_SKY = 0xe4edf3;       // سماء نهارية شاحبة
const COL_LAND = 0xeff1f4;      // أرض محايدة رمادية فاتحة شبه بيضاء — المباني تنفصل عنها فورًا
const COL_FOG = 0xe9eef3;
const COL_BND_EMIR = '#7d94ab'; // حد إمارة — أزرق هادئ
const COL_BND_CTRY = '#64748b'; // حد دولة

// اختيار حتمي (نفس البذرة → نفس اللون دائمًا لكل مبنى)
function strHash(s) {
  let h = 2166136261 >>> 0;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
  return h >>> 0;
}
function pick(arr, seed) { return arr[seed % arr.length]; }

// استنتاج النمط البصري من الارتفاع والمساحة (بدون أي بيانات خارجية)
//   >=60م برج زجاجي | >=25م سكني أبيض | >=13م إداري أزرق-رمادي (وإكسنت نعناعي ~14%)
//   مساحة>=900م² صناعي رمادي | غير ذلك فلل كريمية — ست عائلات متمايزة بلا أي تشابه
function paletteFor(h, areaM2, seed) {
  if (h <= 8 && areaM2 >= 20000) return YARD;   // ساحة ضخمة منخفضة — لا تُقرأ كمياه
  if (h >= 60) return GLASS;
  if (h >= 25) return RESID;
  if (h >= 13) return (seed % 7 === 0) ? MINT : COMMR;
  if (areaM2 >= 900) return WAREH;
  return CREAM;
}
function roofHexFor(pal, seed) {
  if (pal === GLASS) return pick(ROOF_GLASS, seed);
  if (pal === MINT) return pick(ROOF_MINT, seed);
  if (pal === WAREH) return pick(ROOF_INDUS, seed);
  if (pal === YARD) return pick(ROOF_YARD, seed);
  if (pal === CREAM) {
    if (seed % 5 === 0) return pick(ROOF_TERRA, seed >> 2);    // إكسنت برتقالي ~20% كما في المرجع
    return pick(ROOF_SAND, seed >> 3);
  }
  return pick(ROOF_PALE, seed >> 3);
}

// ---------- المشهد ----------
const canvas = document.getElementById("c3d");
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
const scene = new THREE.Scene();
scene.background = new THREE.Color(COL_SKY);
scene.fog = new THREE.Fog(COL_FOG, 18000, 110000);
const camera = new THREE.PerspectiveCamera(55, 1, 1, 400000);

// تظليل مسطح كرتوني محسوم مسبقًا (كالمرجع الإيزومتري): سطوع كل جدار من اتجاهه الثابت
// — بلا اعتماد على إضاءة WebGL: الألوان تظهر حرفيًا كما في اللوحة + وجه مظلل واضح للشكل الهندسي
const SUN_LX = -0.80, SUN_LZ = -0.25;   // الشمس من الغرب-الجنوب الغربي: الوجه الغربي مضيء، الشمالي مظلل
function wallShade(nx, nz) {
  const d = Math.max(0, nx * SUN_LX + nz * SUN_LZ);
  return 0.63 + 0.37 * d;               // 0.63 الوجه المظلل ← 1.0 المضيء بالكامل
}

const buildingsGroup = new THREE.Group();  // scale.y = مضاعف الارتفاع
scene.add(buildingsGroup);
const bndGroup = new THREE.Group();
scene.add(bndGroup);

// أرض رملية فاتحة (بدل اللوحة الليلية القديمة)
// 900كم × 900كم: الأصل (54°E,24.4N) والفجيرة شرقاً على ~236كم ورأس الخيمة شمالاً —
// مستوي 400كم كان ينتهي قبل الفجيرة فتظهر سماء زرقاء «كالمياه» بين المباني
let grid = null;
{
  const plane = new THREE.Mesh(
    new THREE.PlaneGeometry(900000, 900000),
    new THREE.MeshBasicMaterial({ color: COL_LAND })
  );
  plane.rotation.x = -Math.PI / 2;
  plane.position.y = -0.5;
  scene.add(plane);
}

// ---------- حالة الكاميرا ----------
const target = { lon: 55.2744, lat: 25.1972, y: 0 }; // بور خليفة — البداية
let dist = 1400, yaw = -35 * Math.PI / 180, pitch = 33 * Math.PI / 180;
let mode3d = true;
let exaggeration = 1;

function applyCamera() {
  const [tx, tz] = toLocal(target.lon, target.lat);
  if (!mode3d) { pitch = 89.4 * Math.PI / 180; yaw = 0; }
  const cp = Math.cos(pitch), sp = Math.sin(pitch);
  camera.position.set(
    tx + dist * Math.sin(yaw) * cp,
    Math.max(dist * sp, 2),
    tz + dist * Math.cos(yaw) * cp
  );
  camera.lookAt(tx, 0, tz);
}
function resize() {
  const w = window.innerWidth, h = window.innerHeight;
  renderer.setSize(w, h, false);
  camera.aspect = w / h; camera.updateProjectionMatrix();
}
window.addEventListener("resize", resize); resize();

// ---------- أدوات البلاطات ----------
function slippy(lon, lat, z) {
  const n = 1 << z;
  const x = Math.max(0, Math.min(n - 1, Math.floor((lon + 180) / 360 * n)));
  const la = Math.max(Math.min(lat, 85.05112878), -85.05112878);
  const s = Math.sin(la * Math.PI / 180);
  const y = Math.max(0, Math.min(n - 1, Math.floor((0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * n)));
  return [x, y];
}
const loaded = new Map();        // key -> {mesh, count, withH, ts}
const inflight = new Map();      // key -> AbortController
const MAX_LOADED = 60;
const MAX_CONC = 6;

function lodZoom() {
  const r = viewRadius();
  if (r > 9500) return 10;
  if (r > 2300) return 11;
  return 12;
}
function viewRadius() { return Math.min(Math.max(dist * 1.6, 900), 22000); }

function tileCenter(z, x, y) {
  const n = 1 << z;
  const lon = (x + 0.5) / n * 360 - 180;
  const latRad = Math.atan(Math.sinh(Math.PI * (1 - 2 * (y + 0.5) / n)));
  return [lon, latRad * 180 / Math.PI];
}
function tileRadiusM(z) { // نصف قطر البلاطة بالمتر تقريبًا
  const n = 1 << z;
  const dLon = 360 / n;
  return (dLon * M_PER_DEG_LON) / 2;
}

function neededKeys() {
  const z = lodZoom();
  const [cx, cy] = slippy(target.lon, target.lat, z);
  const n = 1 << z;
  const rTiles = Math.max(1, Math.ceil(viewRadius() / tileRadiusM(z))) + 1;
  const keys = [];
  for (let dx = -rTiles; dx <= rTiles; dx++) {
    for (let dy = -rTiles; dy <= rTiles; dy++) {
      const x = cx + dx, y = cy + dy;
      if (x < 0 || y < 0 || x >= n || y >= n) continue;
      const [clon, clat] = tileCenter(z, x, y);
      const [lx, lz] = toLocal(clon, clat);
      const [tx, tz] = toLocal(target.lon, target.lat);
      const dd = Math.hypot(lx - tx, lz - tz);
      // لا استبعاد بالمسافة: نصف قطر البلاطة نفسه قد يتجاوز عتبة الفلتر — الفرز بالمسافة + السقف كافيان
      keys.push({ key: `${z}/${x}/${y}`, z, x, y, dd });
    }
  }
  keys.sort((a, b) => a.dd - b.dd);
  return keys.slice(0, 22);
}

async function gunzipText(resp) {
  const ds = new DecompressionStream("gzip");
  const stream = resp.body.pipeThrough(ds);
  const buf = await new Response(stream).arrayBuffer();
  return new TextDecoder().decode(buf);
}

// ---------- وضع فتح الملف مباشرة (file:// بالنقر المزدوج): المتصفحات تحجب fetch المحلي،
// لذا تُحمّل البلاطات بوسم <script> من tiles_js — بيانات نفسها لم تُلمس (أُنتجت من نفس البلاطات gzip)
const IS_FILE = location.protocol === "file:";
function loadScriptSrc(src, onok, onfail) {
  const s = document.createElement("script");
  s.onload = () => { s.remove(); onok(); };
  s.onerror = () => { s.remove(); onfail(); };
  s.src = src;
  document.head.appendChild(s);
}
function tileFromScript(key) {
  const doc = window.OW3D_T && window.OW3D_T[key];
  if (window.OW3D_T && window.OW3D_T[key]) delete window.OW3D_T[key]; // حرر الذاكرة بعد بناء الشبكة
  return doc;
}

function disposeTile(key) {
  const t = loaded.get(key);
  if (!t) return;
  if (t.mesh) { buildingsGroup.remove(t.mesh); t.mesh.geometry.dispose(); }
  loaded.delete(key);
}

function buildTileMesh(doc) {
  const feats = doc.features || [];
  const showFlat = document.getElementById("l-flat").checked;
  const showBld = document.getElementById("l-bld").checked;
  const pos = [], col = [];
  let withH = 0;
  const c = new THREE.Color();
  for (const f of feats) {
    const ring = f.c; if (!ring || ring.length < 4) continue;
    const hasH = f.h > 0;
    if (hasH) withH++;
    if (hasH ? !showBld : !showFlat) continue;
    const pts = ring.map(p => toLocal(p[0], p[1]));
    // إزالة النقطة الأخيرة إن تساوت مع الأولى
    if (pts.length > 3 && Math.abs(pts[0][0] - pts[pts.length-1][0]) < 1e-9 && Math.abs(pts[0][1] - pts[pts.length-1][1]) < 1e-9) pts.pop();
    if (pts.length < 3) continue;
    // توحيد الاتجاه: عكس عقارب الساعة في مستوى (شرق، شمال) لثبات اتجاه الأعمدة الجانبية
    let area2 = 0;
    for (let i = 0; i < pts.length; i++) { const j = (i + 1) % pts.length; area2 += pts[i][0] * pts[j][1] - pts[j][0] * pts[i][1]; }
    if (area2 < 0) pts.reverse();
    const areaM2 = area2 / 2;
    const hRender = hasH ? f.h : DEFAULT_H;
    // بذرة حتمية من أول إحداثية → نفس المبنى بنفس اللون في كل زيارة
    const seed = strHash(ring[0][0].toFixed(6) + "," + ring[0][1].toFixed(6));
    const pal = paletteFor(hRender, areaM2, seed);
    c.set(pick(pal, seed));
    const wr = c.r, wg = c.g, wb = c.b;             // جدار أساس (sRGB محوّل لخطي — يظهر حرفيًا مع Basic)
    if (hasH) {
      c.set(roofHexFor(pal, seed)).multiplyScalar(0.96);
    } else {
      // مبنى بلا ارتفاع موثق: كتلة موحدة أغمق قليلًا حتى لا تنصهر آلاف الكتل المنخفضة
      c.set(pick(pal, seed)).multiplyScalar(0.82);
    }
    const rr = c.r, rg = c.g, rb = c.b;             // سقف
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i], b = pts[(i + 1) % pts.length];
      const dx = b[0] - a[0], dz = b[1] - a[1];
      const nl = Math.hypot(dx, dz) || 1;
      const nx = dz / nl, nz2 = -dx / nl;           // العمود الخارجي للجدار
      const sh = wallShade(nx, nz2);
      const wrS = wr * sh, wgS = wg * sh, wbS = wb * sh;      // جدار بحسب الاتجاه
      const brS = wrS * 0.80, bgS = wgS * 0.80, bbS = wbS * 0.80; // تظليل التلامس الأرضي
      // جداران لكل حافة (مثلثان) — إحداثيات: x=شرق، y=ارتفاع، z=شمال
      pos.push(a[0], 0, a[1],  b[0], 0, b[1],  b[0], hRender, b[1]);
      col.push(brS, bgS, bbS,  brS, bgS, bbS,  wrS, wgS, wbS);
      pos.push(a[0], 0, a[1],  b[0], hRender, b[1],  a[0], hRender, a[1]);
      col.push(brS, bgS, bbS,  wrS, wgS, wbS,  wrS, wgS, wbS);
    }
    const tris = earClip(pts);
    for (const t of tris) {
      for (const idx of t) { pos.push(pts[idx][0], hRender, pts[idx][1]); col.push(rr, rg, rb); }
    }
  }
  const out = { mesh: null, count: feats.length, withH };
  if (pos.length) {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
    out.mesh = new THREE.Mesh(g, matBuildings);
    out.mesh.userData.count = feats.length;
  }
  return out;
}

// مادة مسطفية بلا إضاءة: الألوان كما كُتبت حرفيًا + ضباب المسافة — تحكم كامل بالمظهر
const matBuildings = new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide });

// قص الأذن للنتوفير الثنائي الأبعاد (حلقة بسيطة غير ذاتية التقاطع غالبًا)
function earClip(pts) {
  const n = pts.length;
  if (n < 3) return [];
  const idx = Array.from({ length: n }, (_, i) => i);
  let area = 0;
  for (let i = 0; i < n; i++) { const j = (i + 1) % n; area += pts[i][0] * pts[j][1] - pts[j][0] * pts[i][1]; }
  if (area < 0) idx.reverse();
  const tris = [];
  let guard = 0;
  while (idx.length > 3 && guard++ < 3000) {
    let clipped = false;
    for (let i = 0; i < idx.length; i++) {
      const i0 = idx[(i + idx.length - 1) % idx.length], i1 = idx[i], i2 = idx[(i + 1) % idx.length];
      const a = pts[i0], b = pts[i1], c = pts[i2];
      const cross = (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0]);
      if (cross <= 0) continue;
      let inside = false;
      for (const j of idx) {
        if (j === i0 || j === i1 || j === i2) continue;
        const p = pts[j];
        if (pointInTri(p, a, b, c)) { inside = true; break; }
      }
      if (inside) continue;
      tris.push([i0, i1, i2]);
      idx.splice(i, 1); clipped = true; break;
    }
    if (!clipped) break;
  }
  if (idx.length === 3) tris.push([idx[0], idx[1], idx[2]]);
  return tris;
}
function pointInTri(p, a, b, c) {
  const d1 = (b[0]-a[0])*(p[1]-a[1]) - (b[1]-a[1])*(p[0]-a[0]);
  const d2 = (c[0]-b[0])*(p[1]-b[1]) - (c[1]-b[1])*(p[0]-b[0]);
  const d3 = (a[0]-c[0])*(p[1]-c[1]) - (a[1]-c[1])*(p[0]-c[0]);
  const hasNeg = (d1 < 0) || (d2 < 0) || (d3 < 0);
  const hasPos = (d1 > 0) || (d2 > 0) || (d3 > 0);
  return !(hasNeg && hasPos);
}

async function fetchTile(keyObj) {
  if (IS_FILE) return fetchTileFile(keyObj);   // النقر المزدوج دون خادم
  const key = keyObj.key;
  if (loaded.has(key) || inflight.has(key)) return;
  if (loaded.size + inflight.size >= MAX_LOADED) {
    // أخلِ الأبعد
    let farK = null, farD = -1;
    const [tx, tz] = toLocal(target.lon, target.lat);
    for (const k of loaded.keys()) {
      const [z, x, y] = k.split("/").map(Number);
      const [clon, clat] = tileCenter(z, x, y);
      const [lx, lz] = toLocal(clon, clat);
      const dd = Math.hypot(lx - tx, lz - tz);
      if (dd > farD) { farD = dd; farK = k; }
    }
    if (farK) disposeTile(farK);
  }
  const ac = new AbortController();
  inflight.set(key, ac);
  try {
    const resp = await fetch(`../tiles/z${keyObj.z}/${keyObj.x}/${keyObj.y}.b3d.gz`, { signal: ac.signal });
    if (!resp.ok) {
      if (keyObj.z === 12) { // احتياط: البلاطة الأب z11
        try {
          const r2 = await fetch(`../tiles/z11/${keyObj.x >> 1}/${keyObj.y >> 1}.b3d.gz`, { signal: ac.signal });
          if (!r2.ok) return;
          const doc2 = JSON.parse(await gunzipText(r2));
          const t2 = buildTileMesh(doc2);
          if (t2.mesh) buildingsGroup.add(t2.mesh);
          loaded.set(key, t2);
        } catch (e2) {}
      }
      return;
    }
    const doc = JSON.parse(await gunzipText(resp));
    const t = buildTileMesh(doc);
    if (t.mesh) buildingsGroup.add(t.mesh);
    loaded.set(key, t);
  } catch (e) {
    /* إلغاء أو فقد بلاطة — لا بأس */
  } finally {
    inflight.delete(key);
  }
}

// وضع file://: نفس منطق الجلب/الإخلاء/الرجوع للأب z11 لكن عبر وسم <script>
function fetchTileFile(keyObj) {
  const key = keyObj.key;
  if (loaded.has(key) || inflight.has(key)) return;
  if (loaded.size + inflight.size >= MAX_LOADED) {
    let farK = null, farD = -1;
    const [tx, tz] = toLocal(target.lon, target.lat);
    for (const k of loaded.keys()) {
      const [z, x, y] = k.split("/").map(Number);
      const [clon, clat] = tileCenter(z, x, y);
      const [lx, lz] = toLocal(clon, clat);
      const dd = Math.hypot(lx - tx, lz - tz);
      if (dd > farD) { farD = dd; farK = k; }
    }
    if (farK) disposeTile(farK);
  }
  inflight.set(key, true);
  const ingest = doc => {
    const t = buildTileMesh(doc);
    if (t.mesh) buildingsGroup.add(t.mesh);
    loaded.set(key, t);
  };
  loadScriptSrc(`../tiles_js/${key}.js`, () => {
    const doc = tileFromScript(key);
    if (doc) ingest(doc);
    inflight.delete(key);
  }, () => {
    // احتياط: البلاطة الأب z11 (كما في وضع http)
    if (keyObj.z === 12) {
      const pk = `z11/${keyObj.x >> 1}/${keyObj.y >> 1}`;
      loadScriptSrc(`../tiles_js/${pk}.js`, () => {
        const doc = tileFromScript(pk);
        if (doc) ingest(doc);
        inflight.delete(key);
      }, () => inflight.delete(key));
    } else inflight.delete(key);
  });
}

// ---------- حدود الإمارات ----------
function processBoundaries(d) {
  const byCol = new Map();
  for (const f of d.features || []) {
    // نمط خريطة هادئ: حدود إمارات زرقاء-رمادية، حد الدولة أغمق درجة
    const colHex = f.k === "emirate" ? COL_BND_EMIR : (f.k === "country" ? COL_BND_CTRY : null);
    if (!colHex) continue;
    const parts = Array.isArray(f.c[0]) && Array.isArray(f.c[0][0]) ? f.c : [f.c];
    for (const part of parts) {
      const pts = part.map(p => toLocal(p[0], p[1]));
      for (let i = 0; i < pts.length - 1; i++) {
        const arr = byCol.get(colHex) || [];
        arr.push(pts[i][0], 2.2, pts[i][1], pts[i+1][0], 2.2, pts[i+1][1]);
        byCol.set(colHex, arr);
      }
    }
  }
  for (const [colHex, arr] of byCol) {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(arr, 3));
    const line = new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: new THREE.Color(colHex) }));
    line.name = colHex;
    bndGroup.add(line);
  }
  document.getElementById("sb").textContent = "جاهز — البيانات محلية بالكامل";
}
async function loadBoundaries() {
  if (IS_FILE) {
    // النقر المزدوج: الحدود من boundaries.js بوسم <script>
    loadScriptSrc("../boundaries.js", () => {
      if (window.OW3D_BOUNDS) processBoundaries(window.OW3D_BOUNDS);
      else document.getElementById("sb").textContent = "تعذر تحميل الحدود — تفقد البلاطات تعمل";
    }, () => document.getElementById("sb").textContent = "تعذر تحميل الحدود — تفقد البلاطات تعمل");
    return;
  }
  try {
    const r = await fetch("../boundaries.json");
    processBoundaries(await r.json());
  } catch (e) {
    document.getElementById("sb").textContent = "تعذر تحميل الحدود — تفقد البلاطات تعمل";
  }
}

// ---------- التحكم ----------
let dragging = null;
canvas.addEventListener("mousedown", e => { dragging = { btn: e.button, x: e.clientX, y: e.clientY }; });
window.addEventListener("mouseup", () => dragging = null);
window.addEventListener("mousemove", e => {
  if (!dragging) return;
  const dx = e.clientX - dragging.x, dy = e.clientY - dragging.y;
  dragging.x = e.clientX; dragging.y = e.clientY;
  if (mode3d && dragging.btn === 0) {
    yaw += dx * 0.005;
    pitch = Math.max(5 * Math.PI / 180, Math.min(89.4 * Math.PI / 180, pitch + dy * 0.005));
  } else {
    panBy(dx, dy);
  }
});
function panBy(dx, dy) {
  const scale = dist / 900;
  const [tx, tz] = toLocal(target.lon, target.lat);
  // اتجاه الشاشة: يمين = شرق مدوّر بالـ yaw، أعلى = للأمام
  const sinY = Math.sin(yaw), cosY = Math.cos(yaw);
  const rx = cosY, rz = -sinY;           // يمين الشاشة
  const fx = sinY, fz = cosY;            // أمام الشاشة (اتجاه النظر الأفقي)
  const nx = tx + (-dx * rx + dy * fz) * scale;
  const nz = tz + (-dx * rz + dy * fz) * scale;
  const [nlon, nlat] = toLonLat(nx, nz);
  if (nlon > 50 && nlon < 58 && nlat > 21 && nlat < 28) { target.lon = nlon; target.lat = nlat; }
}
canvas.addEventListener("contextmenu", e => e.preventDefault());
canvas.addEventListener("wheel", e => {
  e.preventDefault();
  dist = Math.max(120, Math.min(60000, dist * (e.deltaY > 0 ? 1.16 : 0.86)));
}, { passive: false });
const keys = {};
window.addEventListener("keydown", e => keys[e.key.toLowerCase()] = true);
window.addEventListener("keyup", e => keys[e.key.toLowerCase()] = false);

document.getElementById("b-mode").addEventListener("click", function () {
  mode3d = !mode3d;
  this.textContent = mode3d ? "3D منظور" : "2D علوي";
  this.classList.toggle("on", mode3d);
  if (!mode3d) { pitch = 89.4 * Math.PI / 180; yaw = 0; }
});
document.getElementById("ex").addEventListener("input", function () {
  exaggeration = Number(this.value);
  document.getElementById("exv").textContent = "×" + exaggeration;
  buildingsGroup.scale.y = exaggeration;
});
// الإمارات السبع + العين + بور خليفة — كلها منظور 3D (لبطلُ نسيان أي إمارة)
// البعد 1400م = دائمًا z12 (أدق مستوى، بلاطات كثيفة كاملة) — لا ينزل إلى z11 المتناثر
const PRESETS = {
  burj:   { lon: 55.2744, lat: 25.1972, d: 1400, p: 33 },  // بور خليفة — دبي
  AE01:   { lon: 54.3665, lat: 24.4539, d: 1400, p: 33 },  // أبوظبي — الكورنيش والمدينة
  AE01b:  { lon: 55.7532, lat: 24.2075, d: 1400, p: 33 },  // العين (إمارة أبوظبي)
  AE02:   { lon: 55.2708, lat: 25.2048, d: 1400, p: 33 },  // دبي — وسط المدينة
  AE03:   { lon: 55.3861, lat: 25.3463, d: 1400, p: 33 },  // الشارقة
  AE04:   { lon: 55.4399, lat: 25.4034, d: 1400, p: 33 },  // عجمان
  AE05:   { lon: 55.5908, lat: 25.5226, d: 1400, p: 33 },  // أم القيوين — العنقود الحقيقي الأكثف (em=AE05: 27,549 مبنى)
  AE06:   { lon: 55.9432, lat: 25.7895, d: 1400, p: 33 },  // رأس الخيمة
  AE07:   { lon: 56.3325, lat: 25.1161, d: 1400, p: 33 },  // الفجيرة
};
document.getElementById("s-goto").addEventListener("change", function () {
  const p = PRESETS[this.value]; if (!p) return;
  target.lon = p.lon; target.lat = p.lat;
  dist = p.d; pitch = p.p * Math.PI / 180;
  if (!mode3d) { mode3d = true; const b = document.getElementById("b-mode"); b.textContent = "3D منظور"; b.classList.add("on"); }
});
["l-bld", "l-flat", "l-bnd", "l-grid"].forEach(id => {
  document.getElementById(id).addEventListener("change", () => { loaded.forEach((t, k) => disposeTile(k)); bndGroup.visible = document.getElementById("l-bnd").checked; if (grid) grid.visible = document.getElementById("l-grid").checked; });
});

// ---------- الحلقة ----------
let fps = 0, frames = 0, lastFpsT = performance.now();
let hudT = 0, lastTilesT = 0;
function tick(t) {
  requestAnimationFrame(tick);
  // WASD
  const pan = 8;
  if (keys["w"]) panBy(0, -pan); if (keys["s"]) panBy(0, pan);
  if (keys["a"]) panBy(-pan, 0); if (keys["d"]) panBy(pan, 0);

  applyCamera();
  // البلاطات: فحص دوري كل 500ms — يعيد الملاء بعد اكتمال كل بلاطة (وليس فقط عند تحرك الكاميرا)
  if (t - lastTilesT > 500) {
    lastTilesT = t;
    const nk = neededKeys();
    const want = new Set(nk.map(k => k.key));
    for (const k of [...loaded.keys()]) if (!want.has(k)) disposeTile(k);
    for (const k of nk) {
      if (inflight.size >= MAX_CONC) break;
      if (!loaded.has(k.key) && !inflight.has(k.key)) fetchTile(k);
    }
  }
  if (frames === 0) bndGroup.visible = document.getElementById("l-bnd").checked;
  // شبكة الأرض عند الطلب (افتراضيًا معطلة — نمط الخريطة لا يحتاجها)
  if (document.getElementById("l-grid").checked && !grid) {
    grid = new THREE.GridHelper(300000, 150, 0xcfc7b0, 0xc2baa4);
    grid.position.y = 0;
    scene.add(grid);
  }
  renderer.render(scene, camera);
  // HUD
  frames++;
  const now = performance.now();
  if (now - lastFpsT > 1000) { fps = frames; frames = 0; lastFpsT = now; }
  if (now - hudT > 500) {
    hudT = now;
    let b = 0, wh = 0;
    loaded.forEach(v => { b += v.count || 0; wh += v.withH || 0; });
    document.getElementById("h-c").textContent = target.lat.toFixed(4) + "N, " + target.lon.toFixed(4) + "E";
    document.getElementById("h-d").textContent = Math.round(dist);
    document.getElementById("h-t").textContent = loaded.size;
    document.getElementById("h-b").textContent = b.toLocaleString("ar-EG");
    document.getElementById("h-h").textContent = b ? Math.round(100 * wh / b) + "%" : "-";
    document.getElementById("h-f").textContent = fps;
  }
}

loadBoundaries();
requestAnimationFrame(tick);
