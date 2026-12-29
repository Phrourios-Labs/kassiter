export type Vec3 = [number, number, number];

export const UNO = {
  position: [-8.4, 0, -4.6] as Vec3,
  rotationY: 0.28,
};

export const BREADBOARD = {
  position: [4.6, 0, 3.2] as Vec3,
  rotationY: -0.22,
};

export const BB = {
  cols: 60,
  pitch: 0.254,
  height: 0.85,
  rows: {
    a: -1.78,
    b: -1.526,
    c: -1.272,
    d: -1.018,
    e: -0.764,
    f: 0.764,
    g: 1.018,
    h: 1.272,
    i: 1.526,
    j: 1.78,
  },
} as const;

export type BbRow = keyof typeof BB.rows;

export function bbLocal(col: number, row: BbRow, y: number = BB.height): Vec3 {
  return [(col - (BB.cols - 1) / 2) * BB.pitch, y, BB.rows[row]];
}

export function bbWorld(col: number, row: BbRow, y: number = BB.height): Vec3 {
  const [x, localY, z] = bbLocal(col, row, y);
  const c = Math.cos(BREADBOARD.rotationY);
  const s = Math.sin(BREADBOARD.rotationY);
  return [
    BREADBOARD.position[0] + x * c + z * s,
    BREADBOARD.position[1] + localY,
    BREADBOARD.position[2] - x * s + z * c,
  ];
}

export function unoWorld([x, y, z]: Vec3): Vec3 {
  const c = Math.cos(UNO.rotationY);
  const s = Math.sin(UNO.rotationY);
  return [
    UNO.position[0] + x * c + z * s,
    UNO.position[1] + y,
    UNO.position[2] - x * s + z * c,
  ];
}
