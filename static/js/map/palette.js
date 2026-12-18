// رنگ‌های صحنه سه‌بعدی برای تم روشن و تیره
export const PALETTES = {
  light: {
    ground: 0xe8eff8, grid: 0x9fb4d0, gridOpacity: 0.55,
    building: 0xf8fbff, buildingEdge: 0x42526b, windows: 0x0ea5e9,
    plate: 0xf3f6fb, plateEdge: 0x7d90ad, wall: 0xaebdd2, roomFloor: 0xdfe8f3,
    hub: 0x0891b2, link: 0x0891b2, pulse: 0x0e7490,
    ok: 0x16a34a, review: 0xd97706, problem: 0xdc2626, inactive: 0x94a3b8,
    deviceBody: 0xf8fafc, deviceDark: 0x475569, deviceAccent: 0x0891b2,
    hemiSky: 0xffffff, hemiGround: 0x8aa0bd, hemi: 1.0, dir: 2.2, dirColor: 0xfff6e8,
    fog: 0xd3deec, people: [0x0891b2, 0x7c3aed, 0xea580c, 0x16a34a, 0xdb2777, 0x2563eb],
  },
  dark: {
    ground: 0x0b1733, grid: 0x24508f, gridOpacity: 0.8,
    building: 0x16264a, buildingEdge: 0x22d3ee, windows: 0x22d3ee,
    plate: 0x14284f, plateEdge: 0x3aa0e0, wall: 0x3b62a8, roomFloor: 0x112447,
    hub: 0x22d3ee, link: 0x22d3ee, pulse: 0x9cf1ff,
    ok: 0x4ade80, review: 0xfbbf24, problem: 0xf87171, inactive: 0x64748b,
    deviceBody: 0x7088b8, deviceDark: 0x1a2542, deviceAccent: 0x22d3ee,
    hemiSky: 0x86b2ff, hemiGround: 0x0a1226, hemi: 1.0, dir: 1.4, dirColor: 0xc4dcff,
    fog: 0x081230, people: [0x22d3ee, 0xa78bfa, 0xfb923c, 0x4ade80, 0xf472b6, 0x60a5fa],
  },
};

export const STATE_LABELS = { ok: "به‌روز", review: "نیازمند بررسی", problem: "مشکل یا مغایرت", inactive: "غیرفعال" };
export const fa = (n) => Number(n).toLocaleString("fa-IR");
