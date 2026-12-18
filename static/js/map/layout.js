// چیدمان پلان یک طبقه: دو ردیف اتاق در دو طرف راهرو؛ دستگاه‌ها داخل اتاق‌ها روی شبکه.
export const CELL = 1.95;
export const CORRIDOR = 3.2;

export function layoutFloor(floor) {
  const rooms = floor.rooms.map((r) => ({ id: r.id, name: r.name, devices: r.devices, open: false }));
  if (floor.loose.length) {
    rooms.push({ id: null, name: floor.virtual ? "بدون اتاق" : "فضای باز", devices: floor.loose, open: true });
  }
  for (const room of rooms) {
    const n = room.devices.length;
    room.cols = Math.max(2, Math.ceil(Math.sqrt(Math.max(n, 1))));
    room.rows = Math.max(1, Math.ceil(n / room.cols));
    room.w = Math.max(5.6, room.cols * CELL + 1.8);
    room.d = Math.max(4.8, room.rows * CELL + 2.4);
  }
  // توزیع متعادل: هر اتاق به ردیفی می‌رود که فعلاً کوتاه‌تر است
  const rows = { top: [], bottom: [] }, widths = { top: 0, bottom: 0 };
  for (const room of rooms) {
    const side = widths.top <= widths.bottom ? "top" : "bottom";
    rows[side].push(room);
    widths[side] += room.w + 0.6;
    room.side = side;
  }
  const depth = { top: Math.max(0, ...rows.top.map((r) => r.d)), bottom: Math.max(0, ...rows.bottom.map((r) => r.d)) };
  const length = Math.max(widths.top, widths.bottom, 10);

  for (const side of ["top", "bottom"]) {
    let x = -widths[side] / 2 + 0.3;
    for (const room of rows[side]) {
      room.cx = x + room.w / 2;
      x += room.w + 0.6;
      const sign = side === "top" ? -1 : 1;
      room.cz = sign * (CORRIDOR / 2 + room.d / 2);
      room.door = { x: room.cx, z: sign * (CORRIDOR / 2) };
      room.sign = sign;
      // دستگاه‌ها از انتهای اتاق به سمت در چیده می‌شوند
      const gridW = room.cols * CELL;
      room.placed = room.devices.map((device, i) => {
        const col = i % room.cols, row = Math.floor(i / room.cols);
        const px = room.cx - gridW / 2 + CELL * (col + 0.5);
        const back = room.cz + sign * (room.d / 2 - 1.1 - CELL * 0.5);
        const pz = back - sign * CELL * row;
        return { device, x: px, z: pz };
      });
    }
  }
  const zMin = -(CORRIDOR / 2 + depth.top), zMax = CORRIDOR / 2 + depth.bottom;
  return {
    rooms, length, plate: { w: length + 4, d: zMax - zMin + 3.2, cz: (zMin + zMax) / 2 },
    corridor: { length: length + 2 },
    doors: [
      ...rooms.map((r) => ({ x: r.door.x, z: r.door.z, sign: r.sign })),
      { x: -(length / 2 + 1), z: 0, sign: 0 }, { x: length / 2 + 1, z: 0, sign: 0 },
    ],
  };
}
