import arduinoNano from '../../../server/kassiter_server/arduino_nano.json';
import esp32S3N16R8 from '../../../server/kassiter_server/esp32_s3_n16r8.json';
import lilygoTDisplayS3Amoled from '../../../server/kassiter_server/lilygo_t_display_s3_amoled.json';
import xiaoEsp32S3 from '../../../server/kassiter_server/xiao_esp32s3.json';
import esp32DevkitcV4 from '../../../server/kassiter_server/esp32_devkitc_v4.json';
import esp32DevkitV1 from '../../../server/kassiter_server/esp32_devkit_v1.json';
import raspberryPiPico from '../../../server/kassiter_server/raspberry_pi_pico.json';
import unoR3 from '../../../server/kassiter_server/uno_r3.json';
import type { BoardTemplateId, ProjectDoc } from '../types';

export type Vec3 = [number, number, number];

/** One scene unit is 10 mm. Board y points up on paper; scene z points down. */
const MM = 0.1;
const toScene = (x: number, y: number): [number, number] => [x * MM, -y * MM];

/**
 * Physical Uno R3 geometry. The server uses the same JSON file for the PCB and
 * the casing, so the bench cannot show a different board from the one you order.
 */
export const UNO_BOARD = {
  width: unoR3.width_mm * MM,
  depth: unoR3.height_mm * MM,
  top: unoR3.thickness_mm * MM,
  outline: unoR3.outline.map(([x, y]) => toScene(x, y)),
  holes: unoR3.mounting_holes.map((hole) => toScene(hole.x_mm, hole.y_mm)),
  holeRadius: (unoR3.mounting_holes[0].diameter_mm / 2) * MM,
  usb: unoR3.connectors.usb,
  power: unoR3.connectors.power,
  mm: MM,
};

export const UNO = {
  position: [-8.6, 0, 1.3] as Vec3,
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

/** What a pin can do besides plain digital or analog use. Shown on hover. */
const PIN_ROLES: Partial<Record<UnoPinName, string>> = {
  D0: 'serial RX',
  D1: 'serial TX',
  D2: 'interrupt',
  D3: 'PWM, interrupt',
  D5: 'PWM',
  D6: 'PWM',
  D9: 'PWM',
  D10: 'PWM, SPI SS',
  D11: 'PWM, SPI MOSI',
  D12: 'SPI MISO',
  D13: 'SPI SCK, onboard LED',
  A4: 'analog in, same as SDA',
  A5: 'analog in, same as SCL',
  SDA: 'I2C data, same as A4',
  SCL: 'I2C clock, same as A5',
  AREF: 'analog reference',
  IOREF: 'board logic voltage, 5 V',
  RESET: 'pull low to restart',
  VIN: 'raw supply input',
  '3V3': '3.3 V out, 50 mA max',
  '5V': '5 V supply',
  NC: 'not connected',
};

export const UNO_PWM_PINS: ReadonlySet<string> = new Set(['D3', 'D5', 'D6', 'D9', 'D10', 'D11']);

function buildUnoPins(): UnoPinDef[] {
  const out: UnoPinDef[] = [];
  for (const header of unoR3.headers) {
    const side = header.y_mm > 0 ? 'top' : 'bottom';
    const row: readonly UnoPinName[] = side === 'top' ? UNO_TOP_PINS : UNO_BOTTOM_PINS;
    const start = row.indexOf(header.first_pin as UnoPinName);
    row.slice(start, start + header.pin_count).forEach((name, index) => {
      const [x, z] = toScene(header.x_mm + index * header.step_mm, header.y_mm);
      const role = PIN_ROLES[name];
      out.push({ name, label: role ? `${name} · ${role}` : name, x, z, side });
    });
  }
  return out;
}

/** Header sockets as [centre x, centre z, pin count]. */
export const UNO_HEADERS: Array<[number, number, number]> = unoR3.headers.map((header) => {
  const [x, z] = toScene(header.x_mm + ((header.pin_count - 1) * header.step_mm) / 2, header.y_mm);
  return [x, z, header.pin_count];
});

export const UNO_SOCKET_HEIGHT = 0.85;

/** Low pin strips, so the names and parts of a small board stay in view. */
export const MODULE_SOCKET_HEIGHT = 0.18;

export const UNO_PINS: UnoPinDef[] = buildUnoPins();

export const UNO_PIN_MAP: Record<string, UnoPinDef> = Object.fromEntries(
  UNO_PINS.map((pin) => [pin.name, pin]),
);

/** Wires plug into the top face of the header sockets. */
export const UNO_PIN_WIRE_Y = UNO_BOARD.top + UNO_SOCKET_HEIGHT;

export type PinUse = 'gpio' | 'input' | 'gnd' | 'supply' | 'reserved' | 'other';

export type BoardPin = {
  name: string;
  label: string;
  x: number;
  z: number;
  side: 'top' | 'bottom';
  use: PinUse;
};

export type BoardDef = {
  template: BoardTemplateId;
  /** Board id in a project. Anchors read `<instance>:<pin>`. */
  instance: string;
  name: string;
  shortName: string;
  logicV: number;
  defaultOutput: string;
  pins: BoardPin[];
  pinMap: Record<string, BoardPin>;
  /** Pins a sketch can drive. */
  outputs: string[];
  supplies: Array<{ name: string; voltage: number }>;
  wireY: number;
  width: number;
  depth: number;
  top: number;
  holes: Array<{ x: number; z: number; radius: number }>;
};

const UNO_SUPPLIES = [
  { name: '5V', voltage: 5 },
  { name: '3V3', voltage: 3.3 },
];

function unoPinUse(name: string): PinUse {
  if (name.startsWith('GND')) return 'gnd';
  if (UNO_SUPPLIES.some((supply) => supply.name === name)) return 'supply';
  return /^D([2-9]|1[0-3])$/.test(name) ? 'gpio' : 'other';
}

const UNO_DEF: BoardDef = (() => {
  const pins = UNO_PINS.map((pin) => ({ ...pin, use: unoPinUse(pin.name) }));
  return {
    template: 'arduino-uno-r3',
    instance: 'uno-1',
    name: 'Arduino Uno R3',
    shortName: 'Uno',
    logicV: 5,
    defaultOutput: 'D13',
    pins,
    pinMap: Object.fromEntries(pins.map((pin) => [pin.name, pin])),
    outputs: pins.filter((pin) => pin.use === 'gpio').map((pin) => pin.name),
    supplies: UNO_SUPPLIES,
    wireY: UNO_PIN_WIRE_Y,
    width: UNO_BOARD.width,
    depth: UNO_BOARD.depth,
    top: UNO_BOARD.top,
    holes: UNO_BOARD.holes.map(([x, z]) => ({ x, z, radius: UNO_BOARD.holeRadius })),
  };
})();

type BoardFile =
  | typeof arduinoNano
  | typeof xiaoEsp32S3
  | typeof lilygoTDisplayS3Amoled
  | typeof esp32S3N16R8
  | typeof raspberryPiPico
  | typeof esp32DevkitcV4
  | typeof esp32DevkitV1;
type PinFile = { name: string; use: string; role?: string; voltage?: number };

/** Two-row boards come from the JSON file the server uses for the circuit check. */
function loadBoard(file: BoardFile): BoardDef {
  const top = file.thickness_mm * MM;
  const pins: BoardPin[] = [];
  const supplies: BoardDef['supplies'] = [];
  for (const row of file.rows) {
    (row.pins as PinFile[]).forEach((pin, index) => {
      const [x, z] = toScene(row.x_mm + index * row.step_mm, row.y_mm);
      pins.push({
        name: pin.name,
        label: pin.role ? `${pin.name} · ${pin.role}` : pin.name,
        x,
        z,
        side: row.side as 'top' | 'bottom',
        use: pin.use as PinUse,
      });
      if (pin.voltage !== undefined) supplies.push({ name: pin.name, voltage: pin.voltage });
    });
  }
  const holes = file.mounting_holes as Array<{ x_mm: number; y_mm: number; diameter_mm: number }>;
  return {
    template: file.id as BoardTemplateId,
    instance: file.instance,
    name: file.name,
    shortName: file.short_name,
    logicV: file.logic_v,
    defaultOutput: file.default_output,
    pins,
    pinMap: Object.fromEntries(pins.map((pin) => [pin.name, pin])),
    outputs: pins.filter((pin) => pin.use === 'gpio').map((pin) => pin.name),
    supplies,
    wireY: top + MODULE_SOCKET_HEIGHT,
    width: file.width_mm * MM,
    depth: file.height_mm * MM,
    top,
    holes: holes.map((hole) => {
      const [x, z] = toScene(hole.x_mm, hole.y_mm);
      return { x, z, radius: (hole.diameter_mm / 2) * MM };
    }),
  };
}

export const BOARDS: BoardDef[] = [
  UNO_DEF,
  loadBoard(arduinoNano),
  loadBoard(xiaoEsp32S3),
  loadBoard(lilygoTDisplayS3Amoled),
  loadBoard(esp32S3N16R8),
  loadBoard(raspberryPiPico),
  loadBoard(esp32DevkitcV4),
  loadBoard(esp32DevkitV1),
];

/** The Arduino Nano has a blue PCB, unlike the green Pico. */
export function isNanoBoard(template: BoardTemplateId): boolean {
  return template === 'arduino-nano';
}

/** Both ESP32 boards share the dark PCB and radio module look. */
export function isEsp32Board(template: BoardTemplateId): boolean {
  return template === 'esp32-devkitc-v4' || template === 'esp32-devkit-v1';
}

/** The three ESP32-S3 boards use a dark PCB too. */
export function isS3Board(template: BoardTemplateId): boolean {
  return (
    template === 'xiao-esp32s3' ||
    template === 'lilygo-t-display-s3-amoled' ||
    template === 'esp32-s3-n16r8'
  );
}

/** The board on the bench. One project holds one board. */
export function projectBoard(project: Pick<ProjectDoc, 'boards'> | null | undefined): BoardDef {
  const template = project?.boards?.[0]?.template;
  return BOARDS.find((board) => board.template === template) ?? UNO_DEF;
}

export function boardPinWorld(anchor: string): Vec3 | null {
  const parts = anchor.split(':');
  if (parts.length !== 2) return null;
  const board = BOARDS.find((item) => item.instance === parts[0]);
  const pin = board?.pinMap[parts[1]];
  if (!board || !pin) return null;
  return unoLocalToWorld([pin.x, board.wireY, pin.z]);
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
