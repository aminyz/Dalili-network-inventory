import * as THREE from "three";
import { Engine, easeOut } from "./engine.js";
import { layoutFloor } from "./layout.js";
import { buildGround, buildHub, buildTower, buildLinks, buildSlab, buildFloorDetail, Crowd, branchState } from "./models.js";
import { STATE_LABELS, fa } from "./palette.js";

const shell = document.getElementById("map-shell");
const $ = (id) => document.getElementById(id);
const S = { level: "company", branchId: null, floorKey: null, busy: false, selected: null, hovered: null, people: true, fast: false };
window.__mapState = S;

const el = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstChild; };
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ms = (v) => (S.fast ? 1 : v);
const getJSON = (url) => fetch(url, { credentials: "same-origin" }).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); });

function showFallback(overview) {
  $("map-loading").classList.add("done");
  const box = $("map-fallback");
  box.classList.add("show");
  if (overview) {
    $("map-fallback-list").innerHTML = overview.branches.map((b) =>
      `<a class="btn btn-outline-secondary btn-sm m-1" href="/branches/${b.id}/structure/">${esc(b.name)}</a>`).join("");
  }
}

async function main() {
  const initialHash = location.hash.slice(1);   // پیش از اینکه renderCrumbs آدرس را بازنویسی کند
  let overview;
  try { overview = await getJSON(shell.dataset.overview); }
  catch (e) { $("map-loading").innerHTML = '<div class="empty"><strong>داده‌های نقشه بارگذاری نشد</strong>صفحه را دوباره باز کنید.</div>'; return; }

  let engine;
  try { engine = new Engine($("map-canvas"), $("map-labels")); }
  catch (e) { showFallback(overview); return; }

  const { scene } = engine;
  const ground = buildGround(engine); scene.add(ground);
  const companyGroup = new THREE.Group(); scene.add(companyGroup);

  // ───────── شرکت ─────────
  const towers = [];
  const count = overview.branches.length;
  const ringRadius = Math.max(15, count * 3.3);
  const hub = buildHub(engine); companyGroup.add(hub);
  const hubLabel = el('<div class="map-label static">شبکه مرکزی</div>');
  hub.add(engine.label(hubLabel, [0, 5.4, 0]));

  overview.branches.forEach((branch, i) => {
    const tower = buildTower(engine, branch);
    const angle = (i / count) * Math.PI * 2 - Math.PI / 2;
    tower.position.set(count === 1 ? 14 : Math.cos(angle) * ringRadius, 0, count === 1 ? 0 : Math.sin(angle) * ringRadius);
    tower.rotation.y = -angle + Math.PI / 2;
    const state = branchState(branch);
    const tone = state === "problem" ? "danger" : state === "review" ? "warn" : "";
    const sub = branch.devices ? `${fa(branch.devices)} دستگاه${branch.review + branch.problem ? " · " + fa(branch.review + branch.problem) + " نیازمند توجه" : ""}` : "بدون دستگاه";
    const btn = el(`<button type="button" class="map-label ${tone}">${esc(branch.name)}<small>${sub}</small></button>`);
    btn.addEventListener("click", () => goBranch(branch.id));
    btn.addEventListener("mouseenter", () => (tower.userData.target = 1));
    btn.addEventListener("mouseleave", () => (tower.userData.target = 0));
    tower.add(engine.label(btn, [0, tower.userData.height + 1.4, 0]));
    tower.userData.target = 0;
    companyGroup.add(tower); towers.push(tower);
  });
  const links = buildLinks(engine, hub.position, towers); companyGroup.add(links);

  // ───────── قاب‌های دوربین ─────────
  // فاصله‌ی دوربین بر اساس اندازه‌ی صحنه و نسبت صفحه (موبایل عمودی هم کامل دیده شود)
  const fitDist = (halfW, halfH) => {
    const t = Math.tan(THREE.MathUtils.degToRad(engine.camera.fov / 2));
    return Math.max(halfH / t, halfW / (t * engine.camera.aspect)) * 1.08;
  };
  const orbit = (target, dist, elevDeg, azimDeg) => {
    const el = THREE.MathUtils.degToRad(elevDeg), az = THREE.MathUtils.degToRad(azimDeg);
    return [target[0] + dist * Math.cos(el) * Math.sin(az), target[1] + dist * Math.sin(el), target[2] + dist * Math.cos(el) * Math.cos(az)];
  };
  const frames = {
    company: () => { const t = [0, 2, 0]; return { pos: orbit(t, fitDist(ringRadius + 12, ringRadius * 0.7 + 7), 48, 0), target: t }; },
    building: (H) => { const t = [0, H * 0.42, 0]; return { pos: orbit(t, fitDist(15, H / 2 + 4), 26, 38), target: t }; },
    floor: (layout) => {
      const t = [0, 0, layout.plate.cz];
      return { pos: orbit(t, fitDist(layout.plate.w / 2 + 1.5, layout.plate.d / 2 + 1), 56, 12), target: t };
    },
  };
  const limits = (min, max) => { engine.controls.minDistance = min; engine.controls.maxDistance = max; };
  const place = (f) => { engine.camera.position.set(...f.pos); engine.controls.target.set(...f.target); };

  place(frames.company());
  limits(10, 150);

  // ───────── وضعیت صحنه‌های فعلی ─────────
  const cache = new Map();
  let exploded = null, floorGroup = null, crowd = null, selector = null, tip = null;
  const loadBranch = async (id) => {
    if (!cache.has(id)) {
      const data = await getJSON(`/api/map/branch/${id}/`);
      if (!data.floors.length) data.floors.push({ id: null, name: "بدون طبقه", level: -999, virtual: true, rooms: [], loose: [], counts: { devices: 0, review: 0, problem: 0 } });
      cache.set(id, data);
    }
    return cache.get(id);
  };
  const floorKeyOf = (f) => (f.id === null ? "none" : String(f.id));

  // ───────── UI ─────────
  const crumbs = $("map-crumbs");
  function renderCrumbs() {
    const parts = [];
    parts.push(`<button type="button" data-go="company" ${S.level === "company" ? "disabled" : ""}>شرکت</button>`);
    if (S.branchId !== null) {
      const b = cache.get(S.branchId)?.branch;
      parts.push('<span class="sep">‹</span>', `<button type="button" data-go="branch" ${S.level === "branch" ? "disabled" : ""}>${esc(b?.name ?? "شعبه")}</button>`);
    }
    if (S.level === "floor") {
      const f = cache.get(S.branchId).floors.find((x) => floorKeyOf(x) === S.floorKey);
      parts.push('<span class="sep">‹</span>', `<button type="button" disabled>${esc(f?.name ?? "")}</button>`);
    }
    crumbs.innerHTML = parts.join("");
    $("map-back").hidden = S.level === "company";
    history.replaceState(null, "", S.level === "company" ? location.pathname : `#b=${S.branchId}${S.floorKey ? "&f=" + S.floorKey : ""}${S.selected ? "&d=" + S.selected : ""}`);
  }
  crumbs.addEventListener("click", (e) => {
    const go = e.target.closest("[data-go]")?.dataset.go;
    if (go === "company") goCompany(); else if (go === "branch") goBack();
  });
  $("map-back").addEventListener("click", () => goBack());

  const panel = $("map-panel");
  function openPanel(device, context) {
    $("panel-title").textContent = device.name;
    $("panel-sub").innerHTML = `<span class="tag tag-accent plain">${esc(device.type_label)}</span> <span class="tag tag-${device.state === "ok" ? "ok" : device.state === "inactive" ? "" : device.state === "problem" ? "danger" : "warn"}">${STATE_LABELS[device.state]}</span>`;
    const rows = [["شعبه", context.branch], ["طبقه", context.floor], ["اتاق", context.room || "—"], ["آدرس IP", device.ip ? `<bdi dir="ltr">${esc(device.ip)}</bdi>` : "—"], ["Hostname", device.hostname ? `<bdi dir="ltr">${esc(device.hostname)}</bdi>` : "—"], ["آخرین بررسی", device.last_verified || "بررسی نشده"]];
    $("panel-rows").innerHTML = rows.map(([k, v]) => `<dt>${k}</dt><dd>${k === "آدرس IP" || k === "Hostname" ? v : esc(v)}</dd>`).join("");
    $("panel-link").href = device.url;
    panel.classList.add("open");
  }
  const closePanel = () => panel.classList.remove("open");
  $("panel-close").addEventListener("click", () => deselect());

  const peopleBtn = $("map-people");
  try { S.people = localStorage.getItem("map-people") !== "0"; } catch (e) {}
  const syncPeople = () => { peopleBtn.classList.toggle("active", S.people); peopleBtn.setAttribute("aria-pressed", S.people); if (crowd) crowd.group.visible = S.people; };
  peopleBtn.addEventListener("click", () => { S.people = !S.people; try { localStorage.setItem("map-people", S.people ? "1" : "0"); } catch (e) {} syncPeople(); });
  $("map-reset").addEventListener("click", () => resetView());
  $("map-full").addEventListener("click", () => { if (document.fullscreenElement) document.exitFullscreen(); else shell.requestFullscreen?.(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !document.fullscreenElement && !e.target.closest("input")) { if (S.selected) deselect(); else goBack(); } });

  // ───────── جست‌وجو ─────────
  const search = $("map-search-input"), results = $("map-results");
  let timer;
  search.addEventListener("input", () => {
    clearTimeout(timer);
    const q = search.value.trim();
    if (q.length < 2) { results.hidden = true; return; }
    timer = setTimeout(async () => {
      try {
        const { results: list } = await getJSON(`${shell.dataset.search}?q=${encodeURIComponent(q)}`);
        results.innerHTML = list.length ? list.map((r, i) => `<button type="button" data-i="${i}">${esc(r.name)}<small>${esc(r.branch)} · ${esc(r.floor)}${r.room ? " · " + esc(r.room) : ""}</small></button>`).join("") : '<div class="sub p-2">موردی پیدا نشد</div>';
        results.hidden = false; results._list = list;
      } catch (e) { results.hidden = true; }
    }, 220);
  });
  results.addEventListener("click", (e) => {
    const i = e.target.closest("button")?.dataset.i;
    if (i === undefined) return;
    const r = results._list[Number(i)];
    results.hidden = true; search.value = r.name;
    navigateTo({ branchId: r.branch_id, floorKey: r.floor_id === null ? "none" : String(r.floor_id), deviceId: r.id });
  });
  document.addEventListener("click", (e) => { if (!e.target.closest(".map-search")) results.hidden = true; });

  // ───────── انتخاب دستگاه ─────────
  function ensureSelector() {
    if (selector) return selector;
    selector = new THREE.Group();
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.8, 0.95, 48), engine.material("hub", { kind: "basic", side: THREE.DoubleSide }));
    ring.rotation.x = -Math.PI / 2; ring.position.y = 0.04;
    const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.5, 3.4, 24, 1, true), engine.material("hub", { kind: "basic", opacity: 0.22, side: THREE.DoubleSide, depthWrite: false }));
    beam.position.y = 1.7;
    selector.add(ring, beam); selector.userData = { ring, beam };
    return selector;
  }
  function selectDevice(group, { fly = true } = {}) {
    if (!group) return;
    const device = group.userData.device;
    S.selected = device.id;
    const data = cache.get(S.branchId);
    const floor = data.floors.find((f) => floorKeyOf(f) === S.floorKey);
    const room = floor.rooms.find((r) => r.devices.some((d) => d.id === device.id));
    const sel = ensureSelector();
    floorGroup.add(sel); sel.position.copy(group.position); sel.visible = true;
    openPanel(device, { branch: data.branch.name, floor: floor.name, room: room?.name });
    if (fly) {
      const t = group.position, dir = new THREE.Vector3().subVectors(engine.camera.position, engine.controls.target).normalize();
      const dist = Math.min(14, Math.max(8, engine.camera.position.distanceTo(engine.controls.target) * 0.6));
      engine.flyTo([t.x + dir.x * dist, Math.max(5, dir.y * dist + 2), t.z + dir.z * dist], [t.x, 0.6, t.z], ms(800));
    }
    renderCrumbs();
  }
  function deselect() {
    S.selected = null; closePanel();
    if (selector) selector.visible = false;
    renderCrumbs();
  }

  // ───────── ناوبری ─────────
  async function goCompany() {
    if (S.busy || S.level === "company") return;
    S.busy = true; deselect();
    const fromBranch = S.level === "branch";
    if (S.level === "floor") await leaveFloor(true);
    const f = frames.company();
    companyGroup.visible = true;
    await Promise.all([engine.fadeGroup(companyGroup, 0, 1, ms(600)), fromBranch && exploded ? engine.fadeGroup(exploded, 1, 0, ms(500)) : null, engine.flyTo(f.pos, f.target, ms(1000))]);
    if (exploded) { engine.dispose(exploded); exploded = null; }
    limits(10, 150);
    S.level = "company"; S.branchId = null; S.floorKey = null; S.busy = false;
    renderCrumbs();
  }

  async function goBranch(id) {
    if (S.busy) return;
    S.busy = true;
    try {
      const data = await loadBranch(id);
      const tower = towers.find((t) => t.userData.branch.id === id);
      deselect();
      if (S.level === "company" && tower) {
        const p = tower.position;
        await Promise.all([engine.flyTo([p.x + 8, 10, p.z + 13], [p.x, 4, p.z], ms(850)), engine.fadeGroup(companyGroup, 1, 0, ms(850))]);
      }
      if (exploded) engine.dispose(exploded);
      exploded = buildExploded(data);
      scene.add(exploded);
      const H = (data.floors.length - 1) * 3.15 + 2;
      const f = frames.building(H);
      place({ pos: f.pos.map((v, i) => (i === 1 ? v + 8 : v * 1.35)), target: f.target });
      S.level = "branch"; S.branchId = id; S.floorKey = null;
      limits(12, 90);
      await Promise.all([engine.fadeGroup(exploded, 0, 1, ms(600)), engine.flyTo(f.pos, f.target, ms(1000)), explode(exploded, 0, 1, ms(1100))]);
    } catch (e) { console.error(e); }
    S.busy = false;
    renderCrumbs();
  }

  function buildExploded(data) {
    const g = new THREE.Group();
    const slabs = [];
    data.floors.forEach((floor, i) => {
      const layout = layoutFloor(floor);
      const slab = buildSlab(engine, floor, layout);
      slab.userData.index = i; slab.userData.layout = layout;
      const c = floor.counts;
      const tone = c.problem ? "danger" : c.review ? "warn" : "";
      const sub = c.devices ? `${fa(c.devices)} دستگاه${c.review + c.problem ? " · " + fa(c.review + c.problem) + " نیازمند توجه" : ""}` : "بدون دستگاه";
      const btn = el(`<button type="button" class="map-label ${tone}">${esc(floor.name)}<small>${sub}</small></button>`);
      btn.addEventListener("click", () => goFloor(floorKeyOf(floor)));
      btn.addEventListener("mouseenter", () => (slab.userData.target = 1));
      btn.addEventListener("mouseleave", () => (slab.userData.target = 0));
      slab.add(engine.label(btn, [slab.userData.width / 2 + 2.2, 0.8, 0]));
      slab.userData.target = 0; slab.userData.hover = 0;
      g.add(slab); slabs.push(slab);
    });
    const pillars = [];
    for (const [x, z] of [[-6.8, -4.6], [6.8, -4.6], [-6.8, 4.6], [6.8, 4.6]]) {
      const p = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 1, 8), engine.material("buildingEdge", { kind: "basic", opacity: 0.55 }));
      p.position.set(x, 0, z); g.add(p); pillars.push(p);
    }
    g.userData = { slabs, pillars };
    return g;
  }
  function explode(group, from, to, duration) {
    const { slabs, pillars } = group.userData;
    return engine.tween(duration, (k) => {
      const e = from + (to - from) * k;
      slabs.forEach((s, i) => { s.position.y = i * (0.6 + 2.55 * e) + 0.2; s.userData.baseY = s.position.y; });
      const top = (slabs.length - 1) * (0.6 + 2.55 * e) + 0.4;
      pillars.forEach((p) => { p.scale.y = Math.max(top, 0.01); p.position.y = top / 2; });
    }, easeOut);
  }

  async function goFloor(key, { select = null } = {}) {
    if (S.busy || !exploded) return;
    const data = cache.get(S.branchId);
    const idx = data.floors.findIndex((f) => floorKeyOf(f) === key);
    if (idx < 0) return;
    S.busy = true; deselect();
    const slab = exploded.userData.slabs[idx], layout = slab.userData.layout, floor = data.floors[idx];
    const y0 = slab.position.y;
    // ۱) نزدیک شدن به طبقه، و کمرنگ شدن بقیه
    const others = exploded.userData.slabs.filter((s) => s !== slab);
    others.forEach((s) => s.traverse((o) => o.isCSS2DObject && o.element.classList.add("fade")));
    await Promise.all([
      engine.flyTo([slab.position.x + 7, y0 + 11, slab.position.z + 15], [0, y0, 0], ms(750)),
      engine.tween(ms(750), (k) => others.forEach((s) => (s.position.y = s.userData.baseY + (s.userData.index > idx ? 1 : -1) * k * 3)), easeOut),
    ]);
    // ۲) جابه‌جایی نامحسوس: طبقه به سطح صفر می‌آید و دوربین هم همراهش
    exploded.position.y = -y0; engine.camera.position.y -= y0; engine.controls.target.y -= y0;
    floorGroup = buildFloorDetail(engine, floor, layout, (room) => {
      const n = room.devices.length;
      return el(`<div class="map-label static">${esc(room.name)}${n ? ` · ${fa(n)}` : ""}</div>`);
    });
    scene.add(floorGroup);
    crowd = new Crowd(engine, layout, engine.isMobile ? 4 : Math.min(9, 3 + Math.floor(floor.counts.devices / 3)));
    floorGroup.add(crowd.group); syncPeople();
    S.level = "floor"; S.floorKey = key; S.layout = layout; S.floor = floor;
    limits(5, 80);
    const f = frames.floor(layout);
    // دستگاه‌ها یکی‌یکی «بالا می‌آیند»
    const devs = floorGroup.userData.devices;
    devs.forEach((d) => (d.userData.grow = 0.001));
    floorGroup.traverse((o) => o.isCSS2DObject && o.element.classList.add("fade"));
    await Promise.all([
      engine.fadeGroup(exploded, 1, 0, ms(500)),
      engine.flyTo(f.pos, f.target, ms(1100)),
      engine.tween(ms(900), (k) => devs.forEach((d, i) => { const v = Math.min(1, Math.max(0, k * 1.6 - (i / Math.max(devs.length, 1)) * 0.6)); d.userData.grow = Math.max(0.001, v); }), easeOut),
    ]);
    floorGroup.traverse((o) => o.isCSS2DObject && o.element.classList.remove("fade"));
    S.busy = false;
    renderCrumbs();
    if (select) { const g = devs.find((d) => d.userData.device.id === select); if (g) selectDevice(g); }
  }

  async function leaveFloor(toCompany = false) {
    // ورق: برگشت از پلان طبقه به نمای طبقه‌ها
    const y0 = exploded.userData.slabs[exploded.userData.slabs.findIndex((s) => floorKeyOf(s.userData.floor) === S.floorKey)]?.position.y ?? 0;
    deselect();
    const old = floorGroup, oldCrowd = crowd;
    floorGroup = null; crowd = null; selector = null;
    exploded.position.y = 0; engine.camera.position.y += y0; engine.controls.target.y += y0;
    exploded.traverse((o) => o.isCSS2DObject && o.element.classList.remove("fade"));
    exploded.userData.slabs.forEach((s) => (s.position.y = s.userData.baseY));
    if (!toCompany) {
      const H = (cache.get(S.branchId).floors.length - 1) * 3.15 + 2;
      const f = frames.building(H);
      limits(12, 90);
      await Promise.all([engine.fadeGroup(exploded, 0, 1, ms(550)), engine.fadeGroup(old, 1, 0, ms(450)), engine.flyTo(f.pos, f.target, ms(1000))]);
    }
    oldCrowd?.dispose(); engine.dispose(old);
  }

  async function goBack() {
    if (S.busy) return;
    if (S.selected) return deselect();
    if (S.level === "floor") { S.busy = true; await leaveFloor(); S.level = "branch"; S.floorKey = null; S.busy = false; renderCrumbs(); }
    else if (S.level === "branch") await goCompany();
  }

  function resetView() {
    if (S.busy) return;
    let f;
    if (S.level === "company") f = frames.company();
    else if (S.level === "branch") f = frames.building((cache.get(S.branchId).floors.length - 1) * 3.15 + 2);
    else f = frames.floor(S.layout);
    engine.flyTo(f.pos, f.target, ms(900));
  }

  async function navigateTo({ branchId, floorKey, deviceId }) {
    while (S.busy) await new Promise((r) => setTimeout(r, 60));
    const was = S.fast;
    if (S.level === "floor" && S.branchId === branchId && S.floorKey === floorKey) {
      const g = floorGroup.userData.devices.find((d) => d.userData.device.id === deviceId); if (g) selectDevice(g);
      return;
    }
    if (S.level !== "company") await goCompany();
    S.fast = true;
    await goBranch(branchId);
    if (floorKey) { S.fast = was; await goFloor(floorKey, { select: deviceId }); }
    S.fast = was;
  }

  // ───────── تعامل با ماوس و لمس ─────────
  const canvas = engine.renderer.domElement;
  let down = null;
  const targets = () => (S.level === "company" ? towers : S.level === "branch" ? exploded?.userData.slabs ?? [] : floorGroup?.userData.pickables ?? []);
  canvas.addEventListener("pointerdown", (e) => { down = { x: e.clientX, y: e.clientY, t: performance.now() }; });
  canvas.addEventListener("pointerup", (e) => {
    if (!down || S.busy) { down = null; return; }
    const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y), quick = performance.now() - down.t < 450;
    down = null;
    if (moved > 6 || !quick) return;
    const hit = engine.pick(e, targets());
    if (!hit) { if (S.level === "floor" && S.selected) deselect(); return; }
    if (hit.userData.pick === "branch") goBranch(hit.userData.branch.id);
    else if (hit.userData.pick === "floor") goFloor(floorKeyOf(hit.userData.floor));
    else if (hit.userData.pick === "device") selectDevice(hit);
  });
  let moveQueued = false;
  canvas.addEventListener("pointermove", (e) => {
    if (moveQueued || e.buttons || S.busy) return;
    moveQueued = true;
    requestAnimationFrame(() => {
      moveQueued = false;
      const hit = engine.pick(e, targets());
      if (hit !== S.hovered) {
        if (S.hovered?.userData) S.hovered.userData.target = 0;
        S.hovered = hit;
        if (hit?.userData && "target" in hit.userData) hit.userData.target = 1;
        canvas.style.cursor = hit ? "pointer" : "";
        if (tip) { tip.element.remove(); tip.removeFromParent(); tip = null; }
        if (hit?.userData.pick === "device") {
          const d = hit.userData.device;
          tip = engine.label(el(`<div class="map-tip">${esc(d.name)} · ${esc(d.type_label)}</div>`), [0, 1.9, 0]);
          hit.add(tip);
        }
      }
    });
  });
  canvas.addEventListener("pointerleave", () => { if (S.hovered?.userData) S.hovered.userData.target = 0; S.hovered = null; });

  // ───────── انیمیشن پیوسته ─────────
  const lerp = (a, b, t) => a + (b - a) * t;
  engine.ticks.add((dt, time) => {
    hub.userData.rings.forEach((r, i) => (r.rotation.z += dt * (0.5 + i * 0.3)));
    hub.userData.core.rotation.y += dt; hub.userData.core.position.y = 4.2 + Math.sin(time * 1.5) * 0.15;
    for (const p of links.userData.pulses) { p.t = (p.t + p.speed * dt) % 1; p.dot.position.copy(p.curve.getPoint(p.t)); }
    for (const t of towers) {
      const u = t.userData; u.hover = lerp(u.hover, u.target, 0.14);
      t.scale.setScalar(1 + 0.05 * u.hover); u.ring.scale.setScalar(1 + 0.05 * Math.sin(time * 2.2 + t.position.x) * (u.branch.problem + u.branch.review > 0 ? 1 : 0.3) + 0.04 * u.hover);
      u.beacon.visible = Math.sin(time * 3 + t.position.z) > -0.2;
    }
    if (exploded?.visible) for (const s of exploded.userData.slabs) { s.userData.hover = lerp(s.userData.hover, s.userData.target, 0.16); s.scale.setScalar(1 + 0.025 * s.userData.hover); }
    if (floorGroup) {
      for (const d of floorGroup.userData.devices) {
        const u = d.userData; u.hover = lerp(u.hover, u === S.hovered?.userData ? 1 : 0, 0.18);
        if (u.device.state === "review" || u.device.state === "problem") u.ring.scale.setScalar(1 + 0.12 * Math.sin(time * 3 + d.position.x));
        d.traverse((o) => { if (o.name === "spin") o.rotation.y += dt * 1.4; });
        d.position.y = u.hover * 0.12; d.scale.setScalar(u.baseScale * (1 + 0.08 * u.hover) * (d.userData.grow ?? 1));
      }
      if (selector?.visible) { selector.userData.ring.scale.setScalar(1 + 0.08 * Math.sin(time * 4)); selector.userData.beam.rotation.y += dt; }
    }
    crowd?.update(dt, time);
  });

  // ───────── شروع ─────────
  renderCrumbs();
  engine.start();
  syncPeople();
  engine.setTheme(document.documentElement.dataset.theme);
  await engine.fadeGroup(companyGroup, 0, 1, 900);
  $("map-loading").classList.add("done");
  window.__mapReady = true;
  window.__map = { goBranch, goFloor, goBack, goCompany, navigateTo, selectDevice, engine, S };

  const restore = (hash) => {
    const h = new URLSearchParams(hash);
    if (h.get("b") && towers.some((t) => t.userData.branch.id === Number(h.get("b")))) {
      navigateTo({ branchId: Number(h.get("b")), floorKey: h.get("f") || null, deviceId: h.get("d") ? Number(h.get("d")) : null });
    }
  };
  restore(initialHash);
  window.addEventListener("hashchange", () => restore(location.hash.slice(1)));
}

main();
