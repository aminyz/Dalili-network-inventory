import * as THREE from "three";
import { CELL, CORRIDOR } from "./layout.js";
import { fa } from "./palette.js";

const box = (w, h, d, mat, x = 0, y = 0, z = 0) => {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
  m.position.set(x, y, z);
  return m;
};
const cyl = (rt, rb, h, mat, x = 0, y = 0, z = 0, seg = 20) => {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(rt, rb, h, seg), mat);
  m.position.set(x, y, z);
  return m;
};
const outline = (mesh, mat) => {
  mesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(mesh.geometry), mat));
  return mesh;
};
const groupOf = (...parts) => { const g = new THREE.Group(); g.add(...parts); return g; };

// ═════════════ دستگاه‌ها ═════════════
function deviceBody(engine, type) {
  const body = engine.material("deviceBody");
  const dark = engine.material("deviceDark");
  const accent = engine.material("deviceAccent", { kind: "basic" });
  switch (type) {
    case "desktop":
      return groupOf(
        box(0.34, 0.82, 0.7, dark, -0.5, 0.41, 0),
        box(0.92, 0.58, 0.06, body, 0.2, 0.85, 0), box(0.82, 0.46, 0.02, accent, 0.2, 0.85, 0.04),
        cyl(0.07, 0.1, 0.3, body, 0.2, 0.55, 0), cyl(0.3, 0.3, 0.04, body, 0.2, 0.42, 0));
    case "laptop": {
      const screen = groupOf(box(1.0, 0.64, 0.05, body, 0, 0.32, 0), box(0.9, 0.54, 0.02, accent, 0, 0.32, 0.03));
      screen.position.set(0, 0.06, -0.3); screen.rotation.x = -0.28;
      return groupOf(box(1.0, 0.07, 0.7, body, 0, 0.04, 0), screen);
    }
    case "server":
      return groupOf(box(0.72, 1.3, 0.95, dark, 0, 0.65, 0),
        ...[0.35, 0.6, 0.85, 1.1].map((y) => box(0.6, 0.06, 0.02, accent, 0, y, 0.49)));
    case "router": {
      const a1 = cyl(0.03, 0.03, 0.75, dark, -0.4, 0.5, -0.2); a1.rotation.z = 0.25;
      const a2 = cyl(0.03, 0.03, 0.75, dark, 0.4, 0.5, -0.2); a2.rotation.z = -0.25;
      return groupOf(box(1.15, 0.2, 0.7, body, 0, 0.1, 0), box(1.0, 0.05, 0.02, accent, 0, 0.1, 0.36), a1, a2);
    }
    case "switch":
      return groupOf(box(1.5, 0.18, 0.62, dark, 0, 0.09, 0),
        ...Array.from({ length: 8 }, (_, i) => box(0.1, 0.07, 0.02, accent, -0.56 + i * 0.16, 0.09, 0.32)));
    case "firewall": {
      const shield = new THREE.Mesh(new THREE.OctahedronGeometry(0.26), accent);
      shield.position.y = 0.78; shield.name = "spin";
      return groupOf(box(1.05, 0.34, 0.72, dark, 0, 0.17, 0), box(0.9, 0.06, 0.02, accent, 0, 0.17, 0.37), shield);
    }
    case "access_point":
      return groupOf(cyl(0.025, 0.025, 0.85, dark, 0, 0.42, 0), cyl(0.38, 0.38, 0.12, body, 0, 0.9, 0),
        new THREE.Mesh(new THREE.TorusGeometry(0.38, 0.025, 8, 28), accent).rotateX(Math.PI / 2).translateZ(-0.9));
    case "printer":
      return groupOf(box(1.05, 0.5, 0.8, body, 0, 0.25, 0), box(0.7, 0.03, 0.5, engine.material("deviceBody"), 0, 0.52, -0.05),
        box(0.8, 0.05, 0.3, dark, 0, 0.18, 0.5), box(0.5, 0.04, 0.02, accent, 0.2, 0.42, 0.41));
    case "dvr_nvr": {
      const dome = new THREE.Mesh(new THREE.SphereGeometry(0.22, 18, 12, 0, Math.PI * 2, 0, Math.PI / 2), accent);
      dome.position.set(0.55, 0.3, 0);
      return groupOf(box(1.1, 0.16, 0.7, dark, 0, 0.08, 0), cyl(0.05, 0.05, 0.2, dark, 0.55, 0.15, 0), dome);
    }
    case "ip_phone": {
      const handset = box(0.55, 0.1, 0.16, dark, 0, 0.32, -0.12); handset.rotation.z = 0.1;
      return groupOf(box(0.7, 0.14, 0.5, body, 0, 0.07, 0), box(0.3, 0.02, 0.2, accent, 0.1, 0.16, 0.05), handset);
    }
    case "modem":
      return groupOf(box(0.62, 0.4, 0.26, body, 0, 0.2, 0), box(0.5, 0.04, 0.02, accent, 0, 0.18, 0.14),
        cyl(0.025, 0.025, 0.6, dark, 0.25, 0.6, -0.05));
    default: {
      const gem = new THREE.Mesh(new THREE.OctahedronGeometry(0.42), body);
      gem.position.y = 0.55; gem.name = "spin";
      return groupOf(gem, outline(box(0.9, 0.06, 0.9, dark, 0, 0.03, 0), engine.material("deviceAccent", { kind: "line" })));
    }
  }
}

export function buildDevice(engine, device) {
  const group = new THREE.Group();
  group.add(deviceBody(engine, device.type));
  // حلقه وضعیت زیر دستگاه (رنگ = وضعیت)
  const ring = new THREE.Mesh(new THREE.RingGeometry(0.56, 0.7, 40), engine.material(device.state, { kind: "basic", side: THREE.DoubleSide }));
  ring.rotation.x = -Math.PI / 2; ring.position.y = 0.07;
  const disc = new THREE.Mesh(new THREE.CircleGeometry(0.56, 32), engine.material(device.state, { kind: "basic", opacity: 0.16, side: THREE.DoubleSide }));
  disc.rotation.x = -Math.PI / 2; disc.position.y = 0.06;
  group.add(ring, disc);
  group.scale.setScalar(1.25);
  group.userData = { pick: "device", device, ring, hover: 0, baseScale: 1.25 };
  return group;
}

// ═════════════ آدمک‌ها (تزئینی) ═════════════
const SKIN = [0xf1c9a5, 0xd9a47a, 0xb5835a, 0x8d5a3b];
export function buildPerson(engine, index) {
  const colors = engine.palette.people;
  const shirt = new THREE.MeshStandardMaterial({ color: colors[index % colors.length], roughness: 0.7 });
  const skin = new THREE.MeshStandardMaterial({ color: SKIN[index % SKIN.length], roughness: 0.8 });
  const pants = new THREE.MeshStandardMaterial({ color: 0x1f2937, roughness: 0.8 });
  const g = new THREE.Group();
  const torso = new THREE.Mesh(new THREE.CapsuleGeometry(0.17, 0.34, 4, 10), shirt); torso.position.y = 0.82;
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.15, 14, 12), skin); head.position.y = 1.3;
  const limb = (mat, r, h, x, y) => {
    const pivot = new THREE.Group(); pivot.position.set(x, y, 0);
    const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, h, 8), mat); m.position.y = -h / 2;
    pivot.add(m); return pivot;
  };
  const legL = limb(pants, 0.06, 0.5, -0.08, 0.52), legR = limb(pants, 0.06, 0.5, 0.08, 0.52);
  const armL = limb(shirt, 0.045, 0.42, -0.23, 1.02), armR = limb(shirt, 0.045, 0.42, 0.23, 1.02);
  g.add(torso, head, legL, legR, armL, armR);
  g.scale.setScalar(0.95);
  g.userData = { legL, legR, armL, armR, mats: [shirt, skin, pants] };
  return g;
}

/** حرکت تزئینی: هر آدمک بین درها (اتاق‌ها و دو سر راهرو) رفت‌وآمد می‌کند. */
export class Crowd {
  constructor(engine, layout, count) {
    this.engine = engine; this.layout = layout;
    this.group = new THREE.Group();
    this.people = [];
    for (let i = 0; i < count; i++) {
      const mesh = buildPerson(engine, i);
      mesh.visible = false;
      this.group.add(mesh);
      this.people.push({ mesh, route: [], idx: 0, wait: Math.random() * 3, speed: 1.0 + Math.random() * 0.5, phase: Math.random() * 6, appear: 0 });
    }
  }

  newRoute(p) {
    const { doors } = this.layout;
    const a = doors[Math.floor(Math.random() * doors.length)];
    let b = a; while (doors.length > 1 && b === a) b = doors[Math.floor(Math.random() * doors.length)];
    const lane = (Math.random() - 0.5) * (CORRIDOR - 1.2);
    const pts = [];
    if (a.sign) pts.push([a.x, a.z + a.sign * 1.6]);
    pts.push([a.x, a.z === 0 ? 0 : a.z + a.sign * 0.2]);
    pts.push([a.x, lane]); pts.push([b.x, lane]);
    pts.push([b.x, b.z === 0 ? 0 : b.z + b.sign * 0.2]);
    if (b.sign) pts.push([b.x, b.z + b.sign * 1.6]);
    p.route = pts; p.idx = 1; p.appear = 0;
    p.mesh.position.set(pts[0][0], 0, pts[0][1]);
    p.mesh.visible = true;
    p.mesh.scale.setScalar(0.001);
  }

  update(dt, time) {
    for (const p of this.people) {
      if (!p.route.length) {
        p.wait -= dt;
        if (p.wait <= 0) this.newRoute(p);
        continue;
      }
      const target = p.route[p.idx];
      const pos = p.mesh.position;
      const dx = target[0] - pos.x, dz = target[1] - pos.z, dist = Math.hypot(dx, dz);
      const step = p.speed * dt;
      if (dist <= step) {
        pos.x = target[0]; pos.z = target[1];
        p.idx++;
        if (p.idx >= p.route.length) { p.route = []; p.wait = 1.5 + Math.random() * 4; p.mesh.visible = false; continue; }
      } else {
        pos.x += (dx / dist) * step; pos.z += (dz / dist) * step;
        p.mesh.rotation.y = Math.atan2(dx, dz);
      }
      const near = p.idx === 1 ? Math.min(1, p.appear += dt * 3) : 1;
      const end = p.route.length - p.idx <= 1 ? Math.min(1, dist / 1.4) : 1;
      p.mesh.scale.setScalar(0.95 * Math.max(0.001, Math.min(near, end)));
      const swing = Math.sin(time * 7 * p.speed + p.phase) * 0.7;
      const u = p.mesh.userData;
      u.legL.rotation.x = swing; u.legR.rotation.x = -swing;
      u.armL.rotation.x = -swing * 0.8; u.armR.rotation.x = swing * 0.8;
      p.mesh.position.y = Math.abs(Math.sin(time * 7 * p.speed + p.phase)) * 0.04;
    }
  }

  dispose() {
    for (const p of this.people) for (const m of p.mesh.userData.mats) m.dispose();
    this.engine.dispose(this.group);
  }
}

// ═════════════ شرکت: برج شعبه‌ها و مرکز شبکه ═════════════
export function branchState(branch) {
  if (!branch.active) return "inactive";
  return branch.problem > 0 ? "problem" : branch.review > 0 ? "review" : "ok";
}

export function buildTower(engine, branch) {
  const g = new THREE.Group();
  const W = 7, D = 5.2, H = 1.0, GAP = 0.2;
  const floors = Math.max(1, branch.floors);
  const body = engine.material("building"), edge = engine.material("buildingEdge", { kind: "line", opacity: 0.85 });
  const glass = engine.material("windows", { kind: "basic", opacity: 0.5 });
  const state = branchState(branch);

  g.add(outline(cyl(W * 0.82, W * 0.86, 0.16, engine.material("plate"), 0, 0.08, 0, 6).rotateY(Math.PI / 6), engine.material("plateEdge", { kind: "line" })));
  for (let i = 0; i < floors; i++) {
    const y = 0.16 + H / 2 + i * (H + GAP);
    const slab = outline(box(W, H, D, body, 0, y, 0), edge);
    g.add(slab);
    for (const s of [1, -1]) g.add(box(W * 0.82, 0.3, 0.03, glass, 0, y + 0.08, s * (D / 2 + 0.016)));
    g.add(box(0.03, 0.3, D * 0.7, glass, W / 2 + 0.016, y + 0.08, 0), box(0.03, 0.3, D * 0.7, glass, -W / 2 - 0.016, y + 0.08, 0));
  }
  const top = 0.16 + floors * (H + GAP);
  g.add(outline(box(W * 0.5, 0.5, D * 0.5, body, 0, top + 0.25, 0), edge));
  g.add(cyl(0.05, 0.05, 1.6, engine.material("deviceDark"), 0, top + 1.2, 0));
  const beacon = new THREE.Mesh(new THREE.SphereGeometry(0.16, 12, 10), engine.material(state, { kind: "basic" }));
  beacon.position.y = top + 2.05; g.add(beacon);
  const ring = new THREE.Mesh(new THREE.RingGeometry(W * 0.8, W * 0.8 + 0.3, 56), engine.material(state, { kind: "basic", opacity: 0.85, side: THREE.DoubleSide }));
  ring.rotation.x = -Math.PI / 2; ring.position.y = 0.03; g.add(ring);
  g.userData = { pick: "branch", branch, ring, beacon, height: top + 2.2, hover: 0 };
  return g;
}

export function buildHub(engine) {
  const g = new THREE.Group();
  g.add(outline(cyl(2.6, 2.8, 0.3, engine.material("plate"), 0, 0.15, 0, 40), engine.material("plateEdge", { kind: "line" })));
  g.add(cyl(0.7, 0.9, 3.2, engine.material("building"), 0, 1.9, 0));
  const rings = [];
  for (const y of [1.2, 2.0, 2.8]) {
    const r = new THREE.Mesh(new THREE.TorusGeometry(1.15, 0.045, 8, 40), engine.material("hub", { kind: "basic" }));
    r.rotation.x = Math.PI / 2; r.position.y = y; g.add(r); rings.push(r);
  }
  const core = new THREE.Mesh(new THREE.OctahedronGeometry(0.55), engine.material("hub", { kind: "basic" }));
  core.position.y = 4.2; g.add(core);
  g.userData = { rings, core };
  return g;
}

export function buildLinks(engine, hubPos, towers) {
  const g = new THREE.Group(), pulses = [];
  for (const tower of towers) {
    const a = new THREE.Vector3(hubPos.x, 0.4, hubPos.z), b = new THREE.Vector3(tower.position.x, 0.4, tower.position.z);
    const mid = a.clone().lerp(b, 0.5); mid.y = 4.5;
    const curve = new THREE.QuadraticBezierCurve3(a, mid, b);
    const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(curve.getPoints(48)), engine.material("link", { kind: "line", opacity: 0.55 }));
    g.add(line);
    for (let i = 0; i < 2; i++) {
      const dot = new THREE.Mesh(new THREE.SphereGeometry(0.17, 10, 8), engine.material("pulse", { kind: "basic" }));
      g.add(dot);
      pulses.push({ dot, curve, t: Math.random(), speed: 0.12 + Math.random() * 0.08 });
    }
  }
  g.userData.pulses = pulses;
  return g;
}

export function buildGround(engine) {
  const g = new THREE.Group();
  const disc = new THREE.Mesh(new THREE.CircleGeometry(150, 72), engine.material("ground"));
  disc.rotation.x = -Math.PI / 2; disc.position.y = -0.02;
  const pts = [], size = 126, step = 7, seg = 14;
  for (let i = -size; i <= size; i += step) {
    for (let j = -size; j < size; j += seg) {
      pts.push(new THREE.Vector3(i, 0, j), new THREE.Vector3(i, 0, j + seg), new THREE.Vector3(j, 0, i), new THREE.Vector3(j + seg, 0, i));
    }
  }
  const grid = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(pts), engine.material("grid", { kind: "line", opacity: engine.palette.gridOpacity }));
  g.add(disc, grid);
  return g;
}

// ═════════════ شعبه: طبقه‌های جداشده از هم ═════════════
const PREVIEW_W = 13, PREVIEW_D = 8.5;

export function buildSlab(engine, floor, layout) {
  const g = new THREE.Group();
  const plate = outline(box(PREVIEW_W, 0.4, PREVIEW_D, engine.material("plate"), 0, -0.2, 0), engine.material("plateEdge", { kind: "line" }));
  g.add(plate);
  const s = Math.min((PREVIEW_W - 0.8) / layout.plate.w, (PREVIEW_D - 0.8) / layout.plate.d);
  const mini = new THREE.Group(); mini.scale.setScalar(s); mini.position.z = -layout.plate.cz * s;
  for (const room of layout.rooms) {
    const area = new THREE.Mesh(new THREE.PlaneGeometry(room.w - 0.2, room.d - 0.2), engine.material("roomFloor"));
    area.rotation.x = -Math.PI / 2; area.position.set(room.cx, 0.02, room.cz); mini.add(area);
    const rim = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.PlaneGeometry(room.w - 0.2, room.d - 0.2)), engine.material("wall", { kind: "line" }));
    rim.rotation.x = -Math.PI / 2; rim.position.set(room.cx, 0.03, room.cz); mini.add(rim);
    for (const p of room.placed) {
      const dot = new THREE.Mesh(new THREE.CylinderGeometry(0.42, 0.42, 0.5, 14), engine.material(p.device.state, { kind: "basic" }));
      dot.position.set(p.x, 0.3, p.z); mini.add(dot);
    }
  }
  g.add(mini);
  g.userData = { pick: "floor", floor, width: PREVIEW_W };
  return g;
}

// ═════════════ طبقه: پلان کامل ═════════════
export function buildFloorDetail(engine, floor, layout, labelFactory) {
  const g = new THREE.Group();
  const { plate, corridor, rooms } = layout;
  g.add(outline(box(plate.w, 0.4, plate.d, engine.material("plate"), 0, -0.2, plate.cz), engine.material("plateEdge", { kind: "line" })));
  const lane = new THREE.Mesh(new THREE.PlaneGeometry(corridor.length, CORRIDOR - 0.2), engine.material("roomFloor", { opacity: 0.55 }));
  lane.rotation.x = -Math.PI / 2; lane.position.y = 0.006; g.add(lane);

  const gridPts = [];
  for (let x = -plate.w / 2 + 1; x <= plate.w / 2 - 0.9; x += CELL) gridPts.push(new THREE.Vector3(x, 0.02, plate.cz - plate.d / 2 + 0.8), new THREE.Vector3(x, 0.02, plate.cz + plate.d / 2 - 0.8));
  for (let z = plate.cz - plate.d / 2 + 1; z <= plate.cz + plate.d / 2 - 0.9; z += CELL) gridPts.push(new THREE.Vector3(-plate.w / 2 + 0.8, 0.02, z), new THREE.Vector3(plate.w / 2 - 0.8, 0.02, z));
  g.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(gridPts), engine.material("grid", { kind: "line", opacity: 0.35 })));

  const wallMat = engine.material("wall", { opacity: 0.55 });
  const wallEdge = engine.material("wall", { kind: "line", opacity: 0.9 });
  const WALL_H = 1.5, T = 0.12, DOOR = 1.8;
  const devices = [], pickables = [];

  for (const room of rooms) {
    const floorArea = new THREE.Mesh(new THREE.PlaneGeometry(room.w - 0.15, room.d - 0.15), engine.material("roomFloor"));
    floorArea.rotation.x = -Math.PI / 2; floorArea.position.set(room.cx, 0.012, room.cz); g.add(floorArea);

    const wall = (w, d, x, z) => { g.add(outline(box(w, WALL_H, d, wallMat, x, WALL_H / 2, z), wallEdge)); };
    const near = room.cz - room.sign * room.d / 2;   // لبه‌ی طرف راهرو (دارای در)
    const far = room.cz + room.sign * room.d / 2;    // لبه‌ی پشت
    const left = (room.w - DOOR) / 2;
    wall(room.w, T, room.cx, far);
    wall(left, T, room.cx - room.w / 2 + left / 2, near);
    wall(left, T, room.cx + room.w / 2 - left / 2, near);
    wall(T, room.d, room.cx - room.w / 2, room.cz);
    wall(T, room.d, room.cx + room.w / 2, room.cz);

    const el = labelFactory(room);
    const tag = engine.label(el, [room.cx, WALL_H + 0.45, far - room.sign * 0.2]);
    g.add(tag);

    for (const p of room.placed) {
      const d = buildDevice(engine, p.device);
      d.position.set(p.x, 0, p.z);
      d.rotation.y = room.sign < 0 ? 0 : Math.PI;
      d.userData.home = new THREE.Vector3(p.x, 0, p.z);
      g.add(d); devices.push(d); pickables.push(d);
    }
  }
  g.userData = { devices, pickables };
  return g;
}
