import arduinoNano from '../../../server/kassiter_server/arduino_nano.json';
import esp32S3N16R8 from '../../../server/kassiter_server/esp32_s3_n16r8.json';
import lilygoTDisplayS3Amoled from '../../../server/kassiter_server/lilygo_t_display_s3_amoled.json';
import xiaoEsp32S3 from '../../../server/kassiter_server/xiao_esp32s3.json';
import esp32DevkitcV4 from '../../../server/kassiter_server/esp32_devkitc_v4.json';
import esp32DevkitV1 from '../../../server/kassiter_server/esp32_devkit_v1.json';
import raspberryPiPico from '../../../server/kassiter_server/raspberry_pi_pico.json';
import unoR3 from '../../../server/kassiter_server/uno_r3.json';
import { getModule, modulePin } from '../modules/catalog';
import type {
  BoardTemplateId,
  BreadboardSize,
  ModuleDef,
  ModuleInstance,
  ModuleRotation,
  ProjectDoc,
} from '../types';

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

export type BreadboardSpec = {
  size: BreadboardSize;
  cols: number;
  railCount: number;
  width: number;
  depth: number;
};

export const BREADBOARD_SPECS: Record<BreadboardSize, BreadboardSpec> = {
  '600': { size: '600', cols: 60, railCount: 50, width: 16.5, depth: 5.5 },
  '400': { size: '400', cols: 30, railCount: 25, width: 8.4, depth: 5.45 },
};

export function normalizeBreadboardSize(value: unknown): BreadboardSize {
  return value === '400' ? '400' : '600';
}

export function projectBreadboardSize(
  project: Pick<ProjectDoc, 'breadboard'> | { breadboard?: unknown } | null | undefined,
): BreadboardSize {
  return normalizeBreadboardSize(project?.breadboard);
}

let activeSize: BreadboardSize = '600';

export function setActiveBreadboardSize(size: BreadboardSize): void {
  activeSize = normalizeBreadboardSize(size);
}

export function activeBreadboardSize(): BreadboardSize {
  return activeSize;
}

export function breadboardSpec(size: BreadboardSize = activeSize): BreadboardSpec {
  return BREADBOARD_SPECS[normalizeBreadboardSize(size)];
}

export const BB = {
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
  rails: {
    TR: -2.16,
    TB: -2.36,
    BR: 2.16,
    BN: 2.36,
  },
  get cols(): number {
    return breadboardSpec().cols;
  },
  get railCount(): number {
    return breadboardSpec().railCount;
  },
  get width(): number {
    return breadboardSpec().width;
  },
  get depth(): number {
    return breadboardSpec().depth;
  },
} as const;

export type BbRow = keyof typeof BB.rows;
export type RailId = keyof typeof BB.rails;

export const BB_ROWS = Object.keys(BB.rows) as BbRow[];
export const BB_RAILS = Object.keys(BB.rails) as RailId[];
export const BB_TOP_ROWS: BbRow[] = ['a', 'b', 'c', 'd', 'e'];
export const BB_BOTTOM_ROWS: BbRow[] = ['f', 'g', 'h', 'i', 'j'];

export function holeColumnX(col: number, size: BreadboardSize = activeSize): number {
  const spec = breadboardSpec(size);
  return (col - (spec.cols + 1) / 2) * BB.pitch;
}

export function railHoleX(index: number, size: BreadboardSize = activeSize): number {
  const spec = breadboardSpec(size);
  return (index - (spec.railCount + 1) / 2) * BB.pitch;
}

export function bbLocal(
  col: number,
  row: BbRow,
  y: number = BB.height,
  size: BreadboardSize = activeSize,
): Vec3 {
  return [holeColumnX(col, size), y, BB.rows[row]];
}

export function bbWorld(
  col: number,
  row: BbRow,
  y: number = BB.height,
  size: BreadboardSize = activeSize,
): Vec3 {
  return localBreadboardToWorld(bbLocal(col, row, y, size));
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

const TERMINAL_RE = /^([a-j])([1-9][0-9]*)$/;
const RAIL_RE = /^(TR|TB|BR|BN)([1-9][0-9]*)$/;

export function holeLocal(id: string, size: BreadboardSize = activeSize): Vec3 | null {
  const terminal = parseTerminalHole(id, size);
  if (terminal) {
    return [holeColumnX(terminal.col, size), BB.height, BB.rows[terminal.row]];
  }
  return railLocal(id, size);
}

export function parseTerminalHole(
  id: string,
  size: BreadboardSize = activeSize,
): { row: BbRow; col: number } | null {
  const match = TERMINAL_RE.exec(id);
  if (!match) return null;
  const col = Number(match[2]);
  if (col < 1 || col > breadboardSpec(size).cols) return null;
  return { row: match[1] as BbRow, col };
}

export function isRailHole(id: string, size: BreadboardSize = activeSize): boolean {
  const match = RAIL_RE.exec(id);
  if (!match) return false;
  const index = Number(match[2]);
  return index >= 1 && index <= breadboardSpec(size).railCount;
}

function railLocal(id: string, size: BreadboardSize = activeSize): Vec3 | null {
  const rail = RAIL_RE.exec(id);
  if (!rail) return null;
  const name = rail[1] as RailId;
  const index = Number(rail[2]);
  if (index < 1 || index > breadboardSpec(size).railCount) return null;
  return [railHoleX(index, size), BB.height, BB.rails[name]];
}

export function holeWorld(id: string, size: BreadboardSize = activeSize): Vec3 | null {
  const local = holeLocal(id, size);
  return local ? localBreadboardToWorld(local) : null;
}

/** All breadboard holes in local breadboard space: [x, z]. */
export function breadboardHolePositions(
  size: BreadboardSize = activeSize,
): Array<[number, number]> {
  const spec = breadboardSpec(size);
  const out: Array<[number, number]> = [];
  for (let col = 1; col <= spec.cols; col += 1) {
    const x = holeColumnX(col, size);
    for (const row of BB_ROWS) out.push([x, BB.rows[row]]);
  }
  for (const rail of BB_RAILS) {
    const z = BB.rails[rail];
    for (let n = 1; n <= spec.railCount; n += 1) out.push([railHoleX(n, size), z]);
  }
  return out;
}

export type SnapResult = { id: string; local: Vec3 };

/** Snap a breadboard-local point onto the nearest valid breadboard hole. */
export function snapHoleFromLocal(
  x: number,
  z: number,
  size: BreadboardSize = activeSize,
): SnapResult | null {
  const spec = breadboardSpec(size);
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
    const col = Math.round(x / BB.pitch + (spec.cols + 1) / 2);
    if (col >= 1 && col <= spec.cols) {
      const hx = holeColumnX(col, size);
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
    const index = Math.round(x / BB.pitch + (spec.railCount + 1) / 2);
    if (index >= 1 && index <= spec.railCount) {
      const hx = railHoleX(index, size);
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

/** Module PCB sits just above the mat; pin heads stand above the board. */
export const MODULE_PCB_BASE = 0.02;
export const MODULE_PIN_TOP = 0.16;
export const MODULE_HEADER_HEIGHT = 0.1;

let activeModules: ModuleInstance[] = [];

export function setActiveModules(modules: ModuleInstance[] | null | undefined): void {
  activeModules = modules ?? [];
}

export function activeProjectModules(): ModuleInstance[] {
  return activeModules;
}

/** Keep the non-React anchor helpers in step with the open project. */
export function setActiveScene(
  project: Pick<ProjectDoc, 'breadboard' | 'modules'> | null | undefined,
): void {
  setActiveBreadboardSize(projectBreadboardSize(project));
  setActiveModules(project?.modules ?? null);
}

export function moduleRotationRad(rotation: ModuleRotation | number): number {
  return -((Number(rotation) || 0) * Math.PI) / 180;
}

/** Local pin coordinates relative to the module PCB centre, in scene units. */
export function modulePinLocal(def: ModuleDef, pinName: string): [number, number] | null {
  const pin = modulePin(def, pinName);
  if (!pin) return null;
  return [(pin.x_mm - def.width_mm / 2) * MM, (pin.y_mm - def.height_mm / 2) * MM];
}

export function modulePinWorld(
  instance: ModuleInstance,
  def: ModuleDef,
  pinName: string,
): Vec3 | null {
  const local = modulePinLocal(def, pinName);
  if (!local) return null;
  const theta = (-moduleRotationRad(instance.rotation));
  const c = Math.cos(theta);
  const s = Math.sin(theta);
  const [lx, lz] = local;
  const x = instance.position[0] + lx * c - lz * s;
  const z = instance.position[2] + lx * s + lz * c;
  const y =
    instance.position[1] + MODULE_PCB_BASE + def.thickness_mm * MM + MODULE_PIN_TOP;
  return [x, y, z];
}

function splitAnchor(anchor: string): { id: string; pin: string } | null {
  const index = anchor.indexOf(':');
  if (index <= 0 || index === anchor.length - 1) return null;
  const pin = anchor.slice(index + 1);
  if (!/^[A-Za-z0-9_+-]+$/.test(pin)) return null;
  return { id: anchor.slice(0, index), pin };
}

export function modulePinWorldByAnchor(
  anchor: string,
  project?: Pick<ProjectDoc, 'modules'> | null,
): Vec3 | null {
  const parts = splitAnchor(anchor);
  if (!parts) return null;
  const modules = project ? project.modules ?? [] : activeModules;
  const instance = modules.find((item) => item.id === parts.id);
  if (!instance) return null;
  const def = getModule(instance.template);
  if (!def) return null;
  return modulePinWorld(instance, def, parts.pin);
}

export function resolveModuleAnchor(
  anchor: string,
  project?: Pick<ProjectDoc, 'modules'> | null,
): { instance: ModuleInstance; def: ModuleDef; pin: string; label: string } | null {
  const parts = splitAnchor(anchor);
  if (!parts) return null;
  const modules = project ? project.modules ?? [] : activeModules;
  const instance = modules.find((item) => item.id === parts.id);
  if (!instance) return null;
  const def = getModule(instance.template);
  if (!def) return null;
  const pin = modulePin(def, parts.pin);
  if (!pin) return null;
  return { instance, def, pin: parts.pin, label: pin.label || pin.name };
}

export function anchorWorld(
  anchor: string,
  project?: Pick<ProjectDoc, 'modules' | 'breadboard'> | null,
): Vec3 | null {
  if (anchor.includes(':')) {
    if (boardPinWorld(anchor)) return boardPinWorld(anchor);
    return modulePinWorldByAnchor(anchor, project);
  }
  return holeWorld(anchor, project ? projectBreadboardSize(project) : activeSize);
}

export function anchorExists(
  anchor: string,
  project?: Pick<ProjectDoc, 'modules' | 'breadboard'> | null,
): boolean {
  if (anchor.includes(':')) {
    if (boardPinWorld(anchor) !== null) return true;
    return modulePinWorldByAnchor(anchor, project) !== null;
  }
  return holeLocal(anchor, project ? projectBreadboardSize(project) : activeSize) !== null;
}

export function anchorLabel(
  anchor: string,
  project?: Pick<ProjectDoc, 'modules'> | null,
): string {
  if (anchor.includes(':')) {
    const parts = splitAnchor(anchor);
    if (!parts) return anchor;
    const board = BOARDS.find((item) => item.instance === parts.id);
    if (board) return parts.pin;
    const resolved = resolveModuleAnchor(anchor, project);
    if (resolved) return `${resolved.def.short_name} ${resolved.label}`;
    const modules = project ? project.modules ?? [] : activeModules;
    const instance = modules.find((item) => item.id === parts.id);
    if (instance) {
      const def = getModule(instance.template);
      const pin = def ? modulePin(def, parts.pin) : null;
      return `${def?.short_name ?? parts.id} ${pin?.label ?? pin?.name ?? parts.pin}`;
    }
    return parts.pin;
  }
  return anchor;
}

export function moduleAnchorLabel(def: ModuleDef, pinName: string): string {
  const pin = modulePin(def, pinName);
  return `${def.short_name} ${pin?.label ?? pin?.name ?? pinName}`;
}

export function moduleAnchors(
  modules: ModuleInstance[],
): Array<{ anchor: string; label: string; moduleId: string; pin: string }> {
  const out: Array<{ anchor: string; label: string; moduleId: string; pin: string }> = [];
  for (const instance of modules) {
    const def = getModule(instance.template);
    if (!def) continue;
    for (const pin of def.pins) {
      out.push({
        anchor: `${instance.id}:${pin.name}`,
        label: `${def.short_name} ${pin.label || pin.name}`,
        moduleId: instance.id,
        pin: pin.name,
      });
    }
  }
  return out;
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
