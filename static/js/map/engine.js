import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { CSS2DRenderer, CSS2DObject } from "three/addons/renderers/CSS2DRenderer.js";
import { PALETTES } from "./palette.js";

export const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
export const easeOut = (t) => 1 - Math.pow(1 - t, 3);

export function currentTheme() {
  return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
}

/** هسته رندر: صحنه، دوربین، کنترل، انیمیشن، تم و انتخاب با ماوس/لمس. */
export class Engine {
  constructor(canvasHost, labelHost) {
    this.host = canvasHost;
    this.theme = currentTheme();
    this.palette = PALETTES[this.theme];
    this.isMobile = matchMedia("(pointer: coarse)").matches || innerWidth < 768;

    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    this.renderer.setPixelRatio(Math.min(devicePixelRatio || 1, this.isMobile ? 1.5 : 2));
    this.renderer.setClearColor(0x000000, 0);
    canvasHost.appendChild(this.renderer.domElement);

    this.labels = new CSS2DRenderer();
    this.labels.domElement.style.cssText = "position:absolute;inset:0;pointer-events:none;overflow:hidden;direction:ltr";
    labelHost.appendChild(this.labels.domElement);

    this.scene = new THREE.Scene();
    this.scene.fog = new THREE.Fog(this.palette.fog, 70, 210);
    this.camera = new THREE.PerspectiveCamera(40, 1, 0.1, 400);
    this.camera.position.set(0, 30, 50);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.maxPolarAngle = Math.PI * 0.48;
    this.controls.screenSpacePanning = false;

    this.hemi = new THREE.HemisphereLight(this.palette.hemiSky, this.palette.hemiGround, this.palette.hemi);
    this.sun = new THREE.DirectionalLight(this.palette.dirColor, this.palette.dir);
    this.sun.position.set(-20, 38, 26);
    this.scene.add(this.hemi, this.sun);

    this.registry = new Map();      // material -> {role, opacity}
    this.tweens = new Set();
    this.ticks = new Set();
    this.raycaster = new THREE.Raycaster();
    this.last = performance.now();
    this.time = 0;

    this.resize();
    new ResizeObserver(() => this.resize()).observe(canvasHost);
    document.addEventListener("themechange", (e) => this.setTheme(e.detail));
    document.addEventListener("visibilitychange", () => (document.hidden ? this.stop() : this.start()));
  }

  // ───── چرخه رندر ─────
  start() {
    this.last = performance.now();
    this.renderer.setAnimationLoop(() => this.frame());
  }
  stop() { this.renderer.setAnimationLoop(null); }

  frame() {
    const now = performance.now();
    const dt = Math.min((now - this.last) / 1000, 0.05);
    this.last = now;
    this.time += dt;
    for (const tw of [...this.tweens]) {
      const t = Math.min((now - tw.start) / tw.duration, 1);
      tw.fn(tw.ease(t), t);
      if (t >= 1) { this.tweens.delete(tw); tw.done(); }
    }
    for (const tick of this.ticks) tick(dt, this.time);
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
    this.labels.render(this.scene, this.camera);
  }

  resize() {
    const w = this.host.clientWidth || 800, h = this.host.clientHeight || 500;
    this.renderer.setSize(w, h);
    this.labels.setSize(w, h);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
  }

  /** انیمیشن زمان‌دار؛ Promise برمی‌گرداند. */
  tween(duration, fn, ease = easeInOut) {
    return new Promise((done) => {
      this.tweens.add({ start: performance.now(), duration: Math.max(duration, 1), fn, ease, done });
    });
  }
  cancelTweens() {
    for (const tw of this.tweens) tw.done();
    this.tweens.clear();
  }

  flyTo(position, target, duration = 1100) {
    const p0 = this.camera.position.clone(), t0 = this.controls.target.clone();
    const p1 = new THREE.Vector3(...position), t1 = new THREE.Vector3(...target);
    this.controls.enabled = false;
    return this.tween(duration, (k) => {
      this.camera.position.lerpVectors(p0, p1, k);
      this.controls.target.lerpVectors(t0, t1, k);
    }).then(() => { this.controls.enabled = true; });
  }

  // ───── مواد و تم ─────
  material(role, { kind = "standard", opacity = 1, ...rest } = {}) {
    const color = this.palette[role] ?? 0xffffff;
    const params = { color, transparent: opacity < 1, opacity, ...rest };
    let m;
    if (kind === "basic") m = new THREE.MeshBasicMaterial(params);
    else if (kind === "line") m = new THREE.LineBasicMaterial({ color, transparent: true, opacity });
    else m = new THREE.MeshStandardMaterial({ roughness: 0.55, metalness: 0.1, ...params });
    this.registry.set(m, { role, opacity });
    return m;
  }

  setTheme(name) {
    this.theme = name === "dark" ? "dark" : "light";
    this.palette = PALETTES[this.theme];
    this.recolor();
    this.hemi.color.setHex(this.palette.hemiSky);
    this.hemi.groundColor.setHex(this.palette.hemiGround);
    this.hemi.intensity = this.palette.hemi;
    this.sun.color.setHex(this.palette.dirColor);
    this.sun.intensity = this.palette.dir;
    this.scene.fog.color.setHex(this.palette.fog);
  }

  recolor() {
    for (const [material, info] of this.registry) {
      const hex = this.palette[info.role];
      if (hex !== undefined) material.color.setHex(hex);
    }
  }

  // ───── برچسب‌های HTML (فارسی و راست‌به‌چپ درست نمایش داده می‌شوند) ─────
  label(element, anchor = [0, 0, 0]) {
    element.style.left = "0"; element.style.top = "0";
    const object = new CSS2DObject(element);
    object.position.set(...anchor);
    return object;
  }

  // ───── انتخاب با ماوس/لمس ─────
  pick(event, objects) {
    const rect = this.renderer.domElement.getBoundingClientRect();
    const ndc = new THREE.Vector2(((event.clientX - rect.left) / rect.width) * 2 - 1,
                                  -((event.clientY - rect.top) / rect.height) * 2 + 1);
    this.raycaster.setFromCamera(ndc, this.camera);
    const hit = this.raycaster.intersectObjects(objects, true)[0];
    if (!hit) return null;
    let node = hit.object;
    while (node && !node.userData.pick) node = node.parent;
    return node || null;
  }

  // ───── آزادسازی حافظه ─────
  dispose(root) {
    root.traverse((o) => {
      if (o.geometry) o.geometry.dispose();
      if (o.material) {
        for (const m of [].concat(o.material)) { this.registry.delete(m); m.dispose(); }
      }
      if (o.isCSS2DObject && o.element) o.element.remove();
    });
    root.removeFromParent();
  }

  fadeGroup(group, from, to, duration = 450) {
    const mats = [];
    group.traverse((o) => { if (o.material) for (const m of [].concat(o.material)) mats.push(m); });
    for (const m of mats) { m.userData.baseOpacity ??= m.opacity; m.transparent = true; }
    group.visible = true;
    return this.tween(duration, (k) => {
      const v = from + (to - from) * k;
      for (const m of mats) m.opacity = m.userData.baseOpacity * v;
    }, easeOut).then(() => { if (to === 0) group.visible = false; });
  }
}
