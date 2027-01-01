import type {
  Annotation,
  BreadboardSize,
  ButtonPart,
  BuzzerPart,
  BuzzerRatedV,
  CapacitorPart,
  DiodeModel,
  DiodePart,
  ElectrolyticPart,
  LedColor,
  LedPart,
  ModuleInstance,
  ModuleRotation,
  Part,
  PartKind,
  PatchOp,
  PlaceDraft,
  ProjectDoc,
  ResistorPart,
  Vec3,
  Wire,
} from '../types';
import { breadboardSpec, parseTerminalHole, projectBoard } from '../scene/layout';
import { getModule } from '../modules/catalog';

export const LED_VF: Record<LedColor, number> = {
  red: 1.8,
  yellow: 2.0,
  green: 2.2,
  blue: 3.0,
  white: 3.1,
};

export const LED_COLORS = Object.keys(LED_VF) as LedColor[];

export const RESISTOR_VALUES = [
  { value: 220, label: '220 Ω' },
  { value: 1000, label: '1 kΩ' },
] as const;

export const CAPACITOR_NF_MIN = 0.1;
export const CAPACITOR_NF_MAX = 10_000_000;
export const ELECTROLYTIC_UF_MIN = 0.1;
export const ELECTROLYTIC_UF_MAX = 100_000;
export const ELECTROLYTIC_VOLTAGE_MIN = 1;
export const ELECTROLYTIC_VOLTAGE_MAX = 100;
export const DIODE_MODELS: DiodeModel[] = ['1N4148', '1N4007'];
export const BUZZER_RATED_VALUES: BuzzerRatedV[] = [3.3, 5, 12];
export const PART_KINDS: PartKind[] = [
  'resistor',
  'led',
  'button',
  'capacitor',
  'electrolytic',
  'diode',
  'buzzer',
];

function clampFinite(value: unknown, min: number, max: number, fallback: number): number {
  const number = Number(value);
  if (!Number.isFinite(number)) return fallback;
  return Math.min(max, Math.max(min, number));
}

export function clampCapacitanceNf(value: unknown): number {
  return clampFinite(value, CAPACITOR_NF_MIN, CAPACITOR_NF_MAX, 100);
}

export function clampElectrolyticUf(value: unknown): number {
  return clampFinite(value, ELECTROLYTIC_UF_MIN, ELECTROLYTIC_UF_MAX, 10);
}

export function clampElectrolyticVoltage(value: unknown): number {
  return clampFinite(
    value,
    ELECTROLYTIC_VOLTAGE_MIN,
    ELECTROLYTIC_VOLTAGE_MAX,
    25,
  );
}

export function normalizeDiodeModel(value: unknown): DiodeModel {
  return value === '1N4148' ? '1N4148' : '1N4007';
}

export function normalizeBuzzerRatedV(value: unknown): BuzzerRatedV {
  const number = Number(value);
  if (number === 3.3 || number === 5 || number === 12) return number;
  return 5;
}

function trimNumber(value: number, significant = 3): string {
  if (!Number.isFinite(value)) return '0';
  const rounded = Number(value.toPrecision(significant));
  return String(rounded);
}

export function formatCapacitanceNf(nf: number): string {
  if (!Number.isFinite(nf)) return 'capacitor';
  if (nf < 1000) return `${trimNumber(nf)} nF`;
  return `${trimNumber(nf / 1000)} µF`;
}

export function formatCapacitanceUf(uf: number): string {
  if (!Number.isFinite(uf)) return 'capacitor';
  return `${trimNumber(uf)} µF`;
}

export function formatElectrolyticValue(capacitance_uf: number, voltage: number): string {
  return `${formatCapacitanceUf(capacitance_uf)} ${trimNumber(voltage)} V`;
}

export function formatBuzzerValue(rated_v: number): string {
  return `${trimNumber(rated_v)} V`;
}

export function partPinKeys(kind: PartKind): [string, string] {
  if (kind === 'led' || kind === 'diode') return ['anode', 'cathode'];
  if (kind === 'electrolytic' || kind === 'buzzer') return ['plus', 'minus'];
  return ['a', 'b'];
}

export function swapPartPinAnchors(part: Part): void {
  const [first, second] = partPinKeys(part.kind);
  const pins = part.pins as unknown as Record<string, string>;
  const held = pins[first];
  pins[first] = pins[second];
  pins[second] = held;
}

export const WIRE_COLORS = [
  { name: 'amber', value: '#e0a33a' },
  { name: 'red', value: '#d65b4d' },
  { name: 'black', value: '#2f3633' },
  { name: 'green', value: '#57a77a' },
  { name: 'blue', value: '#5c8fd0' },
  { name: 'white', value: '#e7e2d4' },
] as const;

export function wireColorValue(color: string): string {
  const match = WIRE_COLORS.find((item) => item.name === color);
  return match ? match.value : color;
}

const PART_ID_PREFIX: Record<PartKind, { prefix: string; upper: string }> = {
  resistor: { prefix: 'r', upper: 'R' },
  led: { prefix: 'd', upper: 'D' },
  button: { prefix: 'sw', upper: 'SW' },
  capacitor: { prefix: 'c', upper: 'C' },
  electrolytic: { prefix: 'c', upper: 'C' },
  diode: { prefix: 'd', upper: 'D' },
  buzzer: { prefix: 'ls', upper: 'LS' },
};

export function nextPartId(parts: Part[], kind: PartKind): { id: string; name: string } {
  const { prefix, upper } = PART_ID_PREFIX[kind] ?? PART_ID_PREFIX.resistor;
  const used = new Set(parts.map((part) => part.id));
  for (let n = 1; n < 1000; n += 1) {
    const id = `${prefix}${n}`;
    if (!used.has(id)) return { id, name: `${upper}${n}` };
  }
  return { id: `${prefix}${Date.now()}`, name: `${upper}${parts.length + 1}` };
}

export function nextWireId(wires: Wire[]): string {
  const used = new Set(wires.map((wire) => wire.id));
  for (let n = 1; n < 1000; n += 1) {
    const id = `w${n}`;
    if (!used.has(id)) return id;
  }
  return `w${Date.now()}`;
}

const PLACEMENT_SPAN: Record<PartKind, number> = {
  resistor: 4,
  led: 2,
  button: 3,
  capacitor: 2,
  electrolytic: 2,
  diode: 4,
  buzzer: 3,
};

export function pinsAtHole(kind: PartKind, holeId: string): Record<string, string> | null {
  const terminal = parseTerminalHole(holeId);
  if (!terminal) return null;
  const span = PLACEMENT_SPAN[kind] ?? 3;
  const { row, col } = terminal;
  const cols = breadboardSpec().cols;
  const forward = col + span <= cols;
  const other = forward ? col + span : col - span;
  if (other < 1 || other > cols) return null;
  const second = `${row}${other}`;
  const [firstPin, secondPin] = partPinKeys(kind);
  return { [firstPin]: holeId, [secondPin]: second };
}

export function partPins(part: Part): string[] {
  return Object.values(part.pins);
}

export function occupiedHoles(parts: Part[], excludeId?: string): Set<string> {
  const holes = new Set<string>();
  for (const part of parts) {
    if (part.id === excludeId) continue;
    for (const hole of partPins(part)) holes.add(hole);
  }
  return holes;
}

export function pinHoleForPart(part: Part, pin: string): string | undefined {
  return (part.pins as Record<string, string>)[pin];
}

function buildPart(
  kind: PartKind,
  id: string,
  name: string,
  pins: Record<string, string>,
  fields: Record<string, unknown>,
): Part {
  switch (kind) {
    case 'resistor': {
      const part: ResistorPart = {
        id,
        kind: 'resistor',
        name,
        value: clampFinite(fields.value, 1, 10_000_000, 220),
        pins: { a: pins.a, b: pins.b },
      };
      return part;
    }
    case 'led': {
      const color = LED_COLORS.includes(fields.color as LedColor)
        ? (fields.color as LedColor)
        : 'red';
      const part: LedPart = {
        id,
        kind: 'led',
        name,
        color,
        pins: { anode: pins.anode, cathode: pins.cathode },
      };
      return part;
    }
    case 'button': {
      const part: ButtonPart = {
        id,
        kind: 'button',
        name,
        pins: { a: pins.a, b: pins.b },
        pressed: Boolean(fields.pressed),
      };
      return part;
    }
    case 'capacitor': {
      const part: CapacitorPart = {
        id,
        kind: 'capacitor',
        name,
        capacitance_nf: clampCapacitanceNf(fields.capacitance_nf ?? 100),
        pins: { a: pins.a, b: pins.b },
      };
      return part;
    }
    case 'electrolytic': {
      const part: ElectrolyticPart = {
        id,
        kind: 'electrolytic',
        name,
        capacitance_uf: clampElectrolyticUf(fields.capacitance_uf ?? 10),
        voltage: clampElectrolyticVoltage(fields.voltage ?? 25),
        pins: { plus: pins.plus, minus: pins.minus },
      };
      return part;
    }
    case 'diode': {
      const part: DiodePart = {
        id,
        kind: 'diode',
        name,
        model: normalizeDiodeModel(fields.model ?? '1N4007'),
        pins: { anode: pins.anode, cathode: pins.cathode },
      };
      return part;
    }
    default: {
      const part: BuzzerPart = {
        id,
        kind: 'buzzer',
        name,
        rated_v: normalizeBuzzerRatedV(fields.rated_v ?? 5),
        pins: { plus: pins.plus, minus: pins.minus },
      };
      return part;
    }
  }
}

export function makePart(draft: PlaceDraft, id: string, name: string, pins: Record<string, string>): Part {
  return buildPart(draft.kind, id, name, pins, draft as Record<string, unknown>);
}

export function makeLocalPreviewDoc(): ProjectDoc {
  const now = new Date().toISOString();
  return {
    version: 1,
    id: 'preview-blink',
    name: 'Blink on Uno (preview)',
    mode: 'learn',
    lesson: 'blink-uno',
    created_at: now,
    updated_at: now,
    revision: 0,
    boards: [
      {
        id: 'uno-1',
        template: 'arduino-uno-r3',
        position: [-7.2, 0, 1.8],
        rotation: [0, 0.28, 0],
      },
    ],
    modules: [],
    breadboard: '600',
    parts: [],
    wires: [],
    bench: { power: false, outputs: { D13: 'high' } },
    attachments: [],
    notes: [],
  };
}

const MODULE_ROTATIONS: ModuleRotation[] = [0, 90, 180, 270];

function normalizeModuleInstance(raw: unknown): ModuleInstance | null {
  if (!raw || typeof raw !== 'object') return null;
  const item = raw as Partial<ModuleInstance>;
  if (typeof item.id !== 'string' || !/^[a-z0-9-]+$/.test(item.id)) return null;
  if (typeof item.template !== 'string' || !item.template) return null;
  const position = Array.isArray(item.position) ? item.position : null;
  if (!position || position.length !== 3 || position.some((v) => !Number.isFinite(Number(v)))) {
    return null;
  }
  const rotation = Number(item.rotation) as ModuleRotation;
  if (!MODULE_ROTATIONS.includes(rotation)) return null;
  return {
    id: item.id,
    template: item.template,
    position: [Number(position[0]), Number(position[1]), Number(position[2])],
    rotation,
  };
}

/** Fill fields that older project documents do not have. */
export function normalizeProjectDoc(doc: ProjectDoc): ProjectDoc {
  const modules = Array.isArray(doc.modules)
    ? doc.modules
        .map(normalizeModuleInstance)
        .filter((item): item is ModuleInstance => item !== null)
    : [];
  const breadboard: BreadboardSize = doc.breadboard === '400' ? '400' : '600';
  return {
    ...doc,
    boards: Array.isArray(doc.boards) ? doc.boards : [],
    modules,
    breadboard,
    parts: Array.isArray(doc.parts) ? doc.parts : [],
    wires: Array.isArray(doc.wires) ? doc.wires : [],
    attachments: Array.isArray(doc.attachments) ? doc.attachments : [],
    notes: Array.isArray(doc.notes) ? doc.notes : [],
    bench: doc.bench ?? { power: false, outputs: {} },
  };
}

/** Choose a clear mat slot beside the breadboard for a new module. */
export function freeModulePosition(
  widthMm: number,
  heightMm: number,
  modules: ModuleInstance[],
  breadboard: BreadboardSize,
): Vec3 {
  const spec = breadboardSpec(breadboard);
  const halfW = widthMm / 20 + 0.35;
  const halfD = heightMm / 20 + 0.35;
  const obstacles: Array<{ x: number; z: number; halfW: number; halfD: number }> = [
    { x: -8.6, z: 1.3, halfW: 3.9, halfD: 3.4 },
    { x: 4.6, z: 3.2, halfW: spec.width / 2 + 0.5, halfD: spec.depth / 2 + 0.5 },
  ];
  for (const module of modules) {
    const def = getModule(module.template);
    const baseW = (def?.width_mm ?? 30) / 20 + 0.35;
    const baseD = (def?.height_mm ?? 20) / 20 + 0.35;
    const rotated = module.rotation === 90 || module.rotation === 270;
    obstacles.push({
      x: module.position[0],
      z: module.position[2],
      halfW: rotated ? baseD : baseW,
      halfD: rotated ? baseW : baseD,
    });
  }
  const overlaps = (x: number, z: number): boolean =>
    obstacles.some(
      (item) =>
        Math.abs(x - item.x) < halfW + item.halfW && Math.abs(z - item.z) < halfD + item.halfD,
    );
  for (let row = 0; row < 8; row += 1) {
    const z = 6.6 + row * 3.1;
    for (let col = 0; col < 8; col += 1) {
      const x = -10.6 + col * 4.7;
      if (!overlaps(x, z)) return [x, 0, z];
    }
  }
  return [-10.6 + modules.length * 2, 0, 6.6];
}

const MARK_COLORS = new Set(['amber', 'red', 'green', 'blue', 'teal', 'copper', 'good', 'bad', 'flux']);

function clamp01(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.min(1, Math.max(0, value));
}

export function normalizeAnnotations(
  raw: unknown,
  source: 'user' | 'agent',
  idPrefix = 'm',
): Annotation[] {
  if (!Array.isArray(raw)) return [];
  const out: Annotation[] = [];
  raw.forEach((item, index) => {
    if (!item || typeof item !== 'object') return;
    const mark = item as Record<string, unknown>;
    const kind = mark.kind;
    if (kind !== 'box' && kind !== 'pin' && kind !== 'arrow' && kind !== 'text') return;
    const x = clamp01(Number(mark.x));
    const y = clamp01(Number(mark.y));
    const label = typeof mark.label === 'string' ? mark.label.slice(0, 200) : undefined;
    if (kind === 'text' && !label) return;
    const color =
      typeof mark.color === 'string' && mark.color.length <= 32
        ? MARK_COLORS.has(mark.color) || /^#[0-9a-fA-F]{3,8}$/.test(mark.color)
          ? mark.color
          : undefined
        : undefined;
    const certainty =
      mark.certainty === 'observed' || mark.certainty === 'inferred' ? mark.certainty : 'unknown';
    const sourceValue = mark.source === 'user' || mark.source === 'agent' ? mark.source : source;
    const id =
      typeof mark.id === 'string' && mark.id.trim().length > 0
        ? mark.id.trim().slice(0, 64)
        : `${idPrefix}-${Date.now()}-${index}`;
    const annotation: Annotation = {
      id,
      kind,
      x,
      y,
      label,
      color,
      source: sourceValue,
      certainty,
    };
    if (kind === 'box') {
      annotation.w = clamp01(Number(mark.w ?? 0.1));
      annotation.h = clamp01(Number(mark.h ?? 0.1));
    }
    if (kind === 'pin') {
      const r = Number(mark.r ?? 0.04);
      annotation.r = Number.isFinite(r) ? Math.min(0.2, Math.max(0.005, r)) : 0.04;
    }
    if (kind === 'arrow') {
      annotation.x2 = clamp01(Number(mark.x2 ?? x));
      annotation.y2 = clamp01(Number(mark.y2 ?? y));
    }
    out.push(annotation);
  });
  return out;
}

export function applyPatchOps(doc: ProjectDoc, ops: PatchOp[]): { applied: number; errors: string[] } {
  let applied = 0;
  const errors: string[] = [];
  for (const op of ops) {
    if (!op || typeof op !== 'object' || typeof op.op !== 'string') {
      errors.push('Skipped an op with no type.');
      continue;
    }
    if (op.op === 'add_part') {
      const draft = op.part;
      const kind = (draft as { kind?: unknown } | null)?.kind;
      if (
        !draft ||
        typeof draft !== 'object' ||
        typeof kind !== 'string' ||
        !PART_KINDS.includes(kind as PartKind)
      ) {
        errors.push('add_part: invalid part kind.');
        continue;
      }
      const partKind = kind as PartKind;
      const pins = (draft as { pins?: Record<string, string> }).pins;
      if (!pins || typeof pins !== 'object') {
        errors.push('add_part: missing pins.');
        continue;
      }
      const [firstPin, secondPin] = partPinKeys(partKind);
      const pinsOk =
        typeof pins[firstPin] === 'string' && typeof pins[secondPin] === 'string';
      if (!pinsOk) {
        errors.push('add_part: missing pins.');
        continue;
      }
      const normalizedPins = {
        [firstPin]: pins[firstPin],
        [secondPin]: pins[secondPin],
      };
      const idName = draft.id && !doc.parts.some((part) => part.id === draft.id)
        ? { id: draft.id, name: draft.name || draft.id.toUpperCase() }
        : nextPartId(doc.parts, partKind);
      const occupied = occupiedHoles(doc.parts);
      if (Object.values(normalizedPins).some((hole) => occupied.has(hole))) {
        errors.push(`add_part: ${idName.name} overlaps an existing part.`);
        continue;
      }
      const part = buildPart(
        partKind,
        idName.id,
        draft.name || idName.name,
        normalizedPins,
        draft as Record<string, unknown>,
      );
      doc.parts.push(part);
      applied += 1;
      continue;
    }
    if (op.op === 'move_part') {
      const part = doc.parts.find((item) => item.id === op.part_id);
      if (!part) {
        errors.push(`move_part: part ${op.part_id} not found.`);
        continue;
      }
      const pins = op.pins ?? {};
      const occupied = occupiedHoles(doc.parts, part.id);
      const expectedKeys = partPinKeys(part.kind);
      const values = expectedKeys.map((key) => pins[key]);
      if (values.some((hole) => typeof hole !== 'string' || !hole) || values.some((hole) => occupied.has(hole))) {
        errors.push(`move_part: invalid pins for ${part.name}.`);
        continue;
      }
      (part as unknown as { pins: Record<string, string> }).pins = {
        [expectedKeys[0]]: pins[expectedKeys[0]],
        [expectedKeys[1]]: pins[expectedKeys[1]],
      };
      applied += 1;
      continue;
    }
    if (op.op === 'remove_part') {
      const index = doc.parts.findIndex((part) => part.id === op.part_id);
      if (index < 0) {
        errors.push(`remove_part: part ${op.part_id} not found.`);
        continue;
      }
      doc.parts.splice(index, 1);
      applied += 1;
      continue;
    }
    if (op.op === 'add_wire') {
      const wire = op.wire;
      if (!wire || typeof wire.from !== 'string' || typeof wire.to !== 'string' || wire.from === wire.to) {
        errors.push('add_wire: invalid wire endpoints.');
        continue;
      }
      const id = wire.id && !doc.wires.some((item) => item.id === wire.id) ? wire.id : nextWireId(doc.wires);
      doc.wires.push({
        id,
        from: wire.from,
        to: wire.to,
        color: wire.color || 'amber',
      });
      applied += 1;
      continue;
    }
    if (op.op === 'remove_wire') {
      const index = doc.wires.findIndex((wire) => wire.id === op.wire_id);
      if (index < 0) {
        errors.push(`remove_wire: wire ${op.wire_id} not found.`);
        continue;
      }
      doc.wires.splice(index, 1);
      applied += 1;
      continue;
    }
    if (op.op === 'set_power') {
      doc.bench.power = Boolean(op.on);
      applied += 1;
      continue;
    }
    if (op.op === 'set_output') {
      if (!projectBoard(doc).outputs.includes(op.pin)) {
        errors.push(`set_output: unsupported pin ${String(op.pin)}.`);
        continue;
      }
      if (op.state === 'off') {
        delete doc.bench.outputs[op.pin];
      } else if (op.state === 'high' || op.state === 'low') {
        doc.bench.outputs[op.pin] = op.state;
      } else {
        errors.push(`set_output: invalid state for ${op.pin}.`);
        continue;
      }
      applied += 1;
      continue;
    }
    if (op.op === 'swap_led_pins') {
      const part = doc.parts.find((item) => item.id === op.part_id && item.kind === 'led');
      if (!part || part.kind !== 'led') {
        errors.push(`swap_led_pins: LED ${op.part_id} not found.`);
        continue;
      }
      swapPartPinAnchors(part);
      applied += 1;
      continue;
    }
    errors.push(`Unknown op: ${String((op as { op?: string }).op)}`);
  }
  return { applied, errors };
}
