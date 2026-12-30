import type {
  Annotation,
  ButtonPart,
  LedColor,
  LedPart,
  Part,
  PartKind,
  PatchOp,
  PlaceDraft,
  ProjectDoc,
  ResistorPart,
  Wire,
} from '../types';
import { parseTerminalHole, projectBoard } from '../scene/layout';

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

export function nextPartId(parts: Part[], kind: PartKind): { id: string; name: string } {
  const prefix = kind === 'resistor' ? 'r' : kind === 'led' ? 'd' : 'sw';
  const upper = prefix === 'sw' ? 'SW' : prefix.toUpperCase();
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

export function pinsAtHole(kind: PartKind, holeId: string): Record<string, string> | null {
  const terminal = parseTerminalHole(holeId);
  if (!terminal) return null;
  const span = kind === 'resistor' ? 4 : kind === 'led' ? 2 : 3;
  const { row, col } = terminal;
  const forward = col + span <= 60;
  const other = forward ? col + span : col - span;
  if (other < 1 || other > 60) return null;
  const second = `${row}${other}`;
  if (kind === 'led') return { anode: holeId, cathode: second };
  return { a: holeId, b: second };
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

export function makePart(draft: PlaceDraft, id: string, name: string, pins: Record<string, string>): Part {
  if (draft.kind === 'resistor') {
    const part: ResistorPart = {
      id,
      kind: 'resistor',
      name,
      value: draft.value && draft.value > 0 ? draft.value : 220,
      pins: { a: pins.a, b: pins.b },
    };
    return part;
  }
  if (draft.kind === 'led') {
    const part: LedPart = {
      id,
      kind: 'led',
      name,
      color: draft.color ?? 'red',
      pins: { anode: pins.anode, cathode: pins.cathode },
    };
    return part;
  }
  const part: ButtonPart = {
    id,
    kind: 'button',
    name,
    pins: { a: pins.a, b: pins.b },
    pressed: false,
  };
  return part;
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
    parts: [],
    wires: [],
    bench: { power: false, outputs: { D13: 'high' } },
    attachments: [],
    notes: [],
  };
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
      if (!draft || typeof draft !== 'object' || (draft.kind !== 'resistor' && draft.kind !== 'led' && draft.kind !== 'button')) {
        errors.push('add_part: invalid part kind.');
        continue;
      }
      const pins = (draft as { pins?: Record<string, string> }).pins;
      if (!pins || typeof pins !== 'object') {
        errors.push('add_part: missing pins.');
        continue;
      }
      const idName = draft.id && !doc.parts.some((part) => part.id === draft.id)
        ? { id: draft.id, name: draft.name || draft.id.toUpperCase() }
        : nextPartId(doc.parts, draft.kind);
      const pinsOk =
        draft.kind === 'led'
          ? typeof pins.anode === 'string' && typeof pins.cathode === 'string'
          : typeof pins.a === 'string' && typeof pins.b === 'string';
      if (!pinsOk) {
        errors.push('add_part: missing pins.');
        continue;
      }
      const occupied = occupiedHoles(doc.parts);
      if (Object.values(pins).some((hole) => occupied.has(hole))) {
        errors.push(`add_part: ${idName.name} overlaps an existing part.`);
        continue;
      }
      const part: Part =
        draft.kind === 'resistor'
          ? {
              id: idName.id,
              kind: 'resistor',
              name: draft.name || idName.name,
              value: Math.min(10_000_000, Math.max(1, Number(draft.value ?? 220))),
              pins: { a: pins.a, b: pins.b },
            }
          : draft.kind === 'led'
            ? {
                id: idName.id,
                kind: 'led',
                name: draft.name || idName.name,
                color: LED_COLORS.includes(draft.color as LedColor) ? (draft.color as LedColor) : 'red',
                pins: { anode: pins.anode, cathode: pins.cathode },
              }
            : {
                id: idName.id,
                kind: 'button',
                name: draft.name || idName.name,
                pins: { a: pins.a, b: pins.b },
                pressed: Boolean((draft as { pressed?: boolean }).pressed),
              };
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
      const expectedKeys = part.kind === 'led' ? ['anode', 'cathode'] : ['a', 'b'];
      const values = expectedKeys.map((key) => pins[key]);
      if (values.some((hole) => typeof hole !== 'string' || !hole) || values.some((hole) => occupied.has(hole))) {
        errors.push(`move_part: invalid pins for ${part.name}.`);
        continue;
      }
      if (part.kind === 'led') {
        part.pins = { anode: pins.anode, cathode: pins.cathode };
      } else {
        part.pins = { a: pins.a, b: pins.b };
      }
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
      const anode = part.pins.anode;
      part.pins = { anode: part.pins.cathode, cathode: anode };
      applied += 1;
      continue;
    }
    errors.push(`Unknown op: ${String((op as { op?: string }).op)}`);
  }
  return { applied, errors };
}
