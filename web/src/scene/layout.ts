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
  railCount: 50,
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
  rails: {
    TR: -2.16,
    TB: -2.36,
    BR: 2.16,
    BN: 2.36,
  },
} as const;

export type BbRow = keyof typeof BB.rows;
export type RailId = keyof typeof BB.rails;

export const BB_ROWS = Object.keys(BB.rows) as BbRow[];
export const BB_RAILS = Object.keys(BB.rails) as RailId[];
export const BB_TOP_ROWS: BbRow[] = ['a', 'b', 'c', 'd', 'e'];
export const BB_BOTTOM_ROWS: BbRow[] = ['f', 'g', 'h', 'i', 'j'];

export function holeColumnX(col: number): number {
  return (col - (BB.cols + 1) / 2) * BB.pitch;
}

export function railHoleX(index: number): number {
  return (index - (BB.railCount + 1) / 2) * BB.pitch;
}

export function bbLocal(col: number, row: BbRow, y: number = BB.height): Vec3 {
  return [holeColumnX(col), y, BB.rows[row]];
}

export function bbWorld(col: number, row: BbRow, y: number = BB.height): Vec3 {
  return localBreadboardToWorld(bbLocal(col, row, y));
}

export function localBreadboardToWorld([x, y, z]: Vec3): Vec3 {
  const c = Math.cos(BREADBOARD.rotationY);
  const s = Math.sin(BREADBOARD.rotationY);
  return [
    BREADBOARD.position[0] + x * c + z * s,
    BREADBOARD.position[1] + y,
    BREADBOARD.position[2] - x * s + z * c,
  ];
}

export function unoLocalToWorld([x, y, z]: Vec3): Vec3 {
  const c = Math.cos(UNO.rotationY);
  const s = Math.sin(UNO.rotationY);
  return [
    UNO.position[0] + x * c + z * s,
    UNO.position[1] + y,
    UNO.position[2] - x * s + z * c,
  ];
}

export function unoWorld([x, y, z]: Vec3): Vec3 {
  return unoLocalToWorld([x, y, z]);
}

const TERMINAL_RE = /^([a-j])([1-9]|[1-5][0-9]|60)$/;
const RAIL_RE = /^(TR|TB|BR|BN)([1-9]|[1-4][0-9]|50)$/;

export function holeLocal(id: string): Vec3 | null {
  const terminal = parseTerminalHole(id);
  if (terminal) {
    return [holeColumnX(terminal.col), BB.height, BB.rows[terminal.row]];
  }
  return railLocal(id);
}

export function parseTerminalHole(id: string): { row: BbRow; col: number } | null {
  const match = TERMINAL_RE.exec(id);
  if (!match) return null;
  return { row: match[1] as BbRow, col: Number(match[2]) };
}

export function isRailHole(id: string): boolean {
  return RAIL_RE.test(id);
}

function railLocal(id: string): Vec3 | null {
  const rail = RAIL_RE.exec(id);
  if (!rail) return null;
  const name = rail[1] as RailId;
  const index = Number(rail[2]);
  return [railHoleX(index), BB.height, BB.rails[name]];
}

export function holeWorld(id: string): Vec3 | null {
  const local = holeLocal(id);
  return local ? localBreadboardToWorld(local) : null;
}

/** All breadboard holes in local breadboard space: [x, z]. */
export function breadboardHolePositions(): Array<[number, number]> {
  const out: Array<[number, number]> = [];
  for (let col = 1; col <= BB.cols; col += 1) {
    const x = holeColumnX(col);
    for (const row of BB_ROWS) out.push([x, BB.rows[row]]);
  }
  for (const rail of BB_RAILS) {
    const z = BB.rails[rail];
    for (let n = 1; n <= BB.railCount; n += 1) out.push([railHoleX(n), z]);
  }
  return out;
}

export type SnapResult = { id: string; local: Vec3 };

/** Snap a breadboard-local point onto the nearest valid breadboard hole. */
export function snapHoleFromLocal(x: number, z: number): SnapResult | null {
  let bestRow: BbRow | null = null;
  let bestDz = 0.128;
  for (const row of BB_ROWS) {
    const dz = Math.abs(z - BB.rows[row]);
    if (dz < bestDz) {
      bestDz = dz;
      bestRow = row;
    }
  }
  if (bestRow) {
    const col = Math.round(x / BB.pitch + (BB.cols + 1) / 2);
    if (col >= 1 && col <= BB.cols) {
      const hx = holeColumnX(col);
      if (Math.abs(x - hx) <= 0.15) {
        return { id: `${bestRow}${col}`, local: [hx, BB.height, BB.rows[bestRow]] };
      }
    }
  }

  let bestRail: RailId | null = null;
  let bestRailDz = 0.105;
  for (const rail of BB_RAILS) {
    const dz = Math.abs(z - BB.rails[rail]);
    if (dz < bestRailDz) {
      bestRailDz = dz;
      bestRail = rail;
    }
  }
  if (bestRail) {
    const index = Math.round(x / BB.pitch + (BB.railCount + 1) / 2);
    if (index >= 1 && index <= BB.railCount) {
      const hx = railHoleX(index);
      if (Math.abs(x - hx) <= 0.15) {
        return { id: `${bestRail}${index}`, local: [hx, BB.height, BB.rails[bestRail]] };
      }
    }
  }
  return null;
}

export const UNO_TOP_PINS = [
  'D0',
  'D1',
  'D2',
  'D3',
  'D4',
  'D5',
  'D6',
  'D7',
  'D8',
  'D9',
  'D10',
  'D11',
  'D12',
  'D13',
  'GND3',
  'AREF',
  'SDA',
  'SCL',
] as const;

export const UNO_BOTTOM_PINS = [
  'NC',
  'IOREF',
  'RESET',
  '3V3',
  '5V',
  'GND1',
  'GND2',
  'VIN',
  'A0',
  'A1',
  'A2',
  'A3',
  'A4',
  'A5',
] as const;

export type UnoPinName = (typeof UNO_TOP_PINS)[number] | (typeof UNO_BOTTOM_PINS)[number];

export type UnoPinDef = {
  name: UnoPinName;
  label: string;
  x: number;
  z: number;
  side: 'top' | 'bottom';
};

function buildUnoPins(): UnoPinDef[] {
  const out: UnoPinDef[] = [];
  UNO_TOP_PINS.forEach((name, index) => {
    const x = index < 8 ? -1.3 + index * BB.pitch : 0.86 + (index - 8) * BB.pitch;
    out.push({ name, label: name, x, z: -2.22, side: 'top' });
  });
  UNO_BOTTOM_PINS.forEach((name, index) => {
    const x = index < 8 ? -1.3 + index * BB.pitch : 1.78 + (index - 8) * BB.pitch;
    out.push({ name, label: name, x, z: 2.22, side: 'bottom' });
  });
  return out;
}

export const UNO_PINS: UnoPinDef[] = buildUnoPins();

export const UNO_PIN_MAP: Record<string, UnoPinDef> = Object.fromEntries(
  UNO_PINS.map((pin) => [pin.name, pin]),
);

export const UNO_PIN_WIRE_Y = 0.74;

export function boardPinWorld(anchor: string, boardId = 'uno-1'): Vec3 | null {
  const parts = anchor.split(':');
  if (parts.length !== 2 || parts[0] !== boardId) return null;
  const pin = UNO_PIN_MAP[parts[1]];
  if (!pin) return null;
  return unoLocalToWorld([pin.x, UNO_PIN_WIRE_Y, pin.z]);
}

export function boardPinLocal(pinName: string): Vec3 | null {
  const pin = UNO_PIN_MAP[pinName];
  if (!pin) return null;
  return [pin.x, UNO_PIN_WIRE_Y, pin.z];
}

export function anchorWorld(anchor: string): Vec3 | null {
  if (anchor.includes(':')) return boardPinWorld(anchor);
  return holeWorld(anchor);
}

export function anchorExists(anchor: string): boolean {
  if (anchor.includes(':')) return boardPinWorld(anchor) !== null;
  return holeLocal(anchor) !== null;
}

export function anchorLabel(anchor: string): string {
  if (anchor.includes(':')) {
    const [boardId, pin] = anchor.split(':');
    return pin ? `${pin}` : boardId;
  }
  return anchor;
}

export function displayAnchor(anchor: string): string {
  return anchor.includes(':') ? anchor : anchor;
}

export function distance(a: Vec3, b: Vec3): number {
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
}

export function lerpVec3(a: Vec3, b: Vec3, t: number): Vec3 {
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
}
