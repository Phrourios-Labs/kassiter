import type {
  PcbDesign,
  PcbDesignModule,
  PcbMountingHoleDesign,
  PcbPartPlacement,
  PcbRotation,
} from './types';
import type {
  PcbHeader,
  PcbHeaderPin,
  PcbModule,
  PcbNetNode,
  PcbPart,
  PcbSpec,
} from './pcb';

export const BOARD_MIN_MM = 15;
export const BOARD_MAX_MM = 300;
export const THICKNESS_MIN_MM = 0.4;
export const THICKNESS_MAX_MM = 3.2;
export const HOLE_DIAMETER_MIN_MM = 0.5;
export const HOLE_DIAMETER_MAX_MM = 8;
export const MIN_COORD_MM = -1000;
export const MAX_COORD_MM = 1000;
export const MAX_MOUNTING_HOLES = 16;
export const DRAG_SNAP_MM = 0.5;
export const MIN_HIT_PX = 28;

export type Point = { x: number; y: number };

export function round3(value: number): number {
  const rounded = Math.round(value * 1000) / 1000;
  return rounded === 0 ? 0 : rounded;
}

export function formatMm(value: number): string {
  return String(round3(value));
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function snapMm(value: number, step = DRAG_SNAP_MM): number {
  return round3(Math.round(value / step) * step);
}

export function normalizeRotation(rotation: number): PcbRotation {
  const snapped = Math.round(rotation / 90) * 90;
  const wrapped = ((snapped % 360) + 360) % 360;
  return wrapped as PcbRotation;
}

export function nextRotation(rotation: number): PcbRotation {
  return normalizeRotation(rotation + 90);
}

/** Rotate a board-space point counter-clockwise about the origin. */
export function rotatePoint(x: number, y: number, rotation: number): [number, number] {
  switch (normalizeRotation(rotation)) {
    case 90:
      return [-y, x];
    case 180:
      return [-x, -y];
    case 270:
      return [y, -x];
    default:
      return [x, y];
  }
}

function formatCapValueNf(nf: number): string {
  if (!Number.isFinite(nf)) return '';
  if (nf >= 1000) return `${round3(nf / 1000)} µF`;
  return `${round3(nf)} nF`;
}

function partValueString(part: PcbPart): string {
  return typeof part.value === 'string' ? part.value.trim() : '';
}

export function partValueText(part: PcbPart): string {
  if (part.kind === 'resistor') {
    const value = typeof part.value === 'number' ? part.value : Number(part.value);
    return Number.isFinite(value) ? `${round3(value)} ohm` : 'resistor';
  }
  if (part.kind === 'led') {
    const color =
      part.color ?? (typeof part.value === 'string' && part.value ? part.value : null);
    return color ? `${color} LED` : 'LED';
  }
  if (part.kind === 'button') return 'pushbutton';
  if (part.kind === 'capacitor') {
    const label = partValueString(part);
    if (label) return `capacitor, ${label}`;
    const nf = part.capacitance_nf ?? (typeof part.value === 'number' ? part.value : null);
    if (nf !== null) return `capacitor, ${formatCapValueNf(nf)}`;
    return 'capacitor';
  }
  if (part.kind === 'electrolytic') {
    const label = partValueString(part);
    if (label) return `capacitor, ${label}`;
    const capacitance =
      typeof part.capacitance_uf === 'number'
        ? part.capacitance_uf
        : typeof part.value === 'number'
          ? part.value
          : null;
    if (capacitance !== null) {
      const voltage = typeof part.voltage === 'number' ? ` ${round3(part.voltage)} V` : '';
      return `capacitor, ${round3(capacitance)} µF${voltage}`;
    }
    return 'electrolytic capacitor';
  }
  if (part.kind === 'diode') {
    const model = part.model ?? partValueString(part);
    return model ? `diode, ${model}` : 'diode';
  }
  if (part.kind === 'buzzer') {
    const label = partValueString(part);
    if (label) return `buzzer, ${label}`;
    const rated =
      typeof part.rated_v === 'number'
        ? part.rated_v
        : typeof part.value === 'number'
          ? part.value
          : null;
    if (rated !== null) return `buzzer, ${round3(rated)} V`;
    return 'buzzer';
  }
  const value = part.value === null || part.value === '' ? '' : ` ${String(part.value)}`;
  return `${part.kind}${value}`;
}

export function cloneDesign(design: PcbDesign): PcbDesign {
  const width = clamp(round3(design.width_mm), BOARD_MIN_MM, BOARD_MAX_MM);
  const height = clamp(round3(design.height_mm), BOARD_MIN_MM, BOARD_MAX_MM);
  const maxRadius = round3(Math.min(width, height) / 2);
  const parts: Record<string, PcbPartPlacement> = {};
  for (const [id, placement] of Object.entries(design.parts ?? {})) {
    parts[id] = {
      x_mm: clamp(round3(placement.x_mm), MIN_COORD_MM, MAX_COORD_MM),
      y_mm: clamp(round3(placement.y_mm), MIN_COORD_MM, MAX_COORD_MM),
      rotation_deg: normalizeRotation(placement.rotation_deg),
    };
  }
  return {
    version: 1,
    width_mm: width,
    height_mm: height,
    thickness_mm: clamp(round3(design.thickness_mm), THICKNESS_MIN_MM, THICKNESS_MAX_MM),
    corner_radius_mm: clamp(round3(design.corner_radius_mm), 0, maxRadius),
    mounting_holes: (design.mounting_holes ?? []).map((hole) => ({
      id: hole.id,
      x_mm: clamp(round3(hole.x_mm), MIN_COORD_MM, MAX_COORD_MM),
      y_mm: clamp(round3(hole.y_mm), MIN_COORD_MM, MAX_COORD_MM),
      diameter_mm: clamp(
        round3(hole.diameter_mm),
        HOLE_DIAMETER_MIN_MM,
        HOLE_DIAMETER_MAX_MM,
      ),
    })),
    module: {
      x_mm: clamp(round3(design.module.x_mm), MIN_COORD_MM, MAX_COORD_MM),
      y_mm: clamp(round3(design.module.y_mm), MIN_COORD_MM, MAX_COORD_MM),
      rotation_deg: normalizeRotation(design.module.rotation_deg),
    },
    parts,
  };
}

export function designSignature(design: PcbDesign): string {
  const normalized = cloneDesign(design);
  const partIds = Object.keys(normalized.parts).sort();
  return JSON.stringify({
    ...normalized,
    parts: partIds.map((id) => [id, normalized.parts[id]]),
  });
}

export function designsEqual(a: PcbDesign, b: PcbDesign): boolean {
  return designSignature(a) === designSignature(b);
}

export function placementForPart(design: PcbDesign, part: PcbPart): PcbPartPlacement {
  const stored = design.parts[part.id];
  if (stored) return stored;
  return {
    x_mm: part.x_mm,
    y_mm: part.y_mm,
    rotation_deg: normalizeRotation(part.rotation_deg),
  };
}

export function partCourtyardHalf(kind: string): { hx: number; hy: number } {
  if (kind === 'resistor') return { hx: 3.6, hy: 1.4 };
  if (kind === 'led') return { hx: 2.6, hy: 2.6 };
  if (kind === 'button') return { hx: 3.3, hy: 3.3 };
  if (kind === 'capacitor') return { hx: 3.2, hy: 1.7 };
  if (kind === 'electrolytic') return { hx: 3.3, hy: 3.3 };
  if (kind === 'diode') return { hx: 6.0, hy: 1.6 };
  if (kind === 'buzzer') return { hx: 6.2, hy: 6.2 };
  return { hx: 3.0, hy: 2.0 };
}

export function partCourtyardPoints(
  part: PcbPart,
  placement: PcbPartPlacement,
  expand = 0,
): Point[] {
  const size = partCourtyardHalf(part.kind);
  const hx = size.hx + expand;
  const hy = size.hy + expand;
  const corners: [number, number][] = [
    [-hx, -hy],
    [hx, -hy],
    [hx, hy],
    [-hx, hy],
  ];
  return corners.map(([lx, ly]) => {
    const [rx, ry] = rotatePoint(lx, ly, placement.rotation_deg);
    return {
      x: round3(placement.x_mm + rx),
      y: round3(placement.y_mm + ry),
    };
  });
}

export function padLocalOffset(
  kind: string,
  pin: string,
  part?: PcbPart,
): [number, number] | null {
  if (kind === 'resistor') {
    if (pin === 'a') return [-1.27, 0];
    if (pin === 'b') return [1.27, 0];
    return null;
  }
  if (kind === 'led') {
    if (pin === 'anode') return [-1.27, 0];
    if (pin === 'cathode') return [1.27, 0];
    return null;
  }
  if (kind === 'button') {
    if (pin === 'a') return [-2.25, 0];
    if (pin === 'b') return [2.25, 0];
    return null;
  }
  if (kind === 'capacitor') {
    if (pin === 'a') return [-2.54, 0];
    if (pin === 'b') return [2.54, 0];
    return null;
  }
  if (kind === 'electrolytic') {
    if (pin === 'plus') return [-1.25, 0];
    if (pin === 'minus') return [1.25, 0];
    return null;
  }
  if (kind === 'diode') {
    const model = `${part?.model ?? ''} ${part?.value ?? ''}`;
    const pitch = /1N4148/i.test(model) ? 7.62 : 10.16;
    if (pin === 'anode') return [-pitch / 2, 0];
    if (pin === 'cathode') return [pitch / 2, 0];
    return null;
  }
  if (kind === 'buzzer') {
    if (pin === 'plus') return [-3.81, 0];
    if (pin === 'minus') return [3.81, 0];
    return null;
  }
  return null;
}

export function partPadPoints(
  part: PcbPart,
  placement: PcbPartPlacement,
): Record<string, Point> {
  const result: Record<string, Point> = {};
  const pinKeys = new Set<string>([
    ...Object.keys(part.pins ?? {}),
    ...Object.keys(part.pin_anchors ?? {}),
    ...Object.keys(part.pads ?? {}),
  ]);
  for (const pin of pinKeys) {
    const specPad = part.pads?.[pin];
    if (specPad) {
      const dx = specPad.x_mm - part.x_mm;
      const dy = specPad.y_mm - part.y_mm;
      const inverse = normalizeRotation(360 - normalizeRotation(part.rotation_deg));
      const [lx, ly] = rotatePoint(dx, dy, inverse);
      const [rx, ry] = rotatePoint(lx, ly, placement.rotation_deg);
      result[pin] = {
        x: round3(placement.x_mm + rx),
        y: round3(placement.y_mm + ry),
      };
      continue;
    }
    const offset = padLocalOffset(part.kind, pin, part);
    if (!offset) continue;
    const [rx, ry] = rotatePoint(offset[0], offset[1], placement.rotation_deg);
    result[pin] = {
      x: round3(placement.x_mm + rx),
      y: round3(placement.y_mm + ry),
    };
  }
  return result;
}

export function moduleRectPoints(
  specModule: PcbModule,
  placement: PcbDesignModule,
): Point[] {
  const hx = specModule.width_mm / 2;
  const hy = specModule.height_mm / 2;
  const corners: [number, number][] = [
    [-hx, -hy],
    [hx, -hy],
    [hx, hy],
    [-hx, hy],
  ];
  return corners.map(([lx, ly]) => {
    const [rx, ry] = rotatePoint(lx, ly, placement.rotation_deg);
    return {
      x: round3(placement.x_mm + rx),
      y: round3(placement.y_mm + ry),
    };
  });
}

export type ModuleHeaderPinLayout = {
  pin: PcbHeaderPin;
  x: number;
  y: number;
};

export type ModuleHeaderLayout = {
  header: PcbHeader;
  strip: Point[];
  center: Point;
  pins: ModuleHeaderPinLayout[];
};

export function layoutModuleHeaders(
  headers: PcbHeader[],
  specModule: PcbModule,
  placement: PcbDesignModule,
): ModuleHeaderLayout[] {
  const headerIds = specModule.headers?.length ? new Set(specModule.headers) : null;
  const rows = headers.filter((header) => {
    if (header.role === 'module') return true;
    if (headerIds) return headerIds.has(header.id) || headerIds.has(header.name);
    return true;
  });
  const inverse = normalizeRotation(360 - normalizeRotation(specModule.rotation_deg));
  const layouts: ModuleHeaderLayout[] = [];
  for (const header of rows) {
    const locals = header.pins.map((pin) => {
      const dx = pin.x_mm - specModule.x_mm;
      const dy = pin.y_mm - specModule.y_mm;
      const [lx, ly] = rotatePoint(dx, dy, inverse);
      return { pin, lx, ly };
    });
    if (locals.length === 0) continue;
    const xs = locals.map((item) => item.lx);
    const ys = locals.map((item) => item.ly);
    const minX = Math.min(...xs) - 1.27;
    const maxX = Math.max(...xs) + 1.27;
    const minY = Math.min(...ys) - 1.27;
    const maxY = Math.max(...ys) + 1.27;
    const corners: [number, number][] = [
      [minX, minY],
      [maxX, minY],
      [maxX, maxY],
      [minX, maxY],
    ];
    const strip = corners.map(([lx, ly]) => {
      const [rx, ry] = rotatePoint(lx, ly, placement.rotation_deg);
      return {
        x: round3(placement.x_mm + rx),
        y: round3(placement.y_mm + ry),
      };
    });
    const [cx, cy] = rotatePoint(
      (minX + maxX) / 2,
      (minY + maxY) / 2,
      placement.rotation_deg,
    );
    const pins = locals.map(({ pin, lx, ly }) => {
      const [rx, ry] = rotatePoint(lx, ly, placement.rotation_deg);
      return {
        pin,
        x: round3(placement.x_mm + rx),
        y: round3(placement.y_mm + ry),
      };
    });
    layouts.push({
      header,
      strip,
      center: {
        x: round3(placement.x_mm + cx),
        y: round3(placement.y_mm + cy),
      },
      pins,
    });
  }
  return layouts;
}

export function anchorPointMap(spec: PcbSpec, design: PcbDesign): Map<string, Point> {
  const map = new Map<string, Point>();
  const specModule = spec.module;
  if (specModule) {
    const rows = layoutModuleHeaders(spec.headers ?? [], specModule, design.module);
    for (const row of rows) {
      for (const pin of row.pins) {
        if (pin.pin.anchor) map.set(pin.pin.anchor, { x: pin.x, y: pin.y });
      }
    }
  } else {
    for (const header of spec.headers ?? []) {
      for (const pin of header.pins ?? []) {
        if (pin.anchor) map.set(pin.anchor, { x: pin.x_mm, y: pin.y_mm });
      }
    }
  }
  for (const part of spec.parts ?? []) {
    const placement = placementForPart(design, part);
    const pads = partPadPoints(part, placement);
    for (const [pin, anchor] of Object.entries(part.pin_anchors ?? {})) {
      const point = pads[pin];
      if (anchor && point) map.set(anchor, point);
    }
  }
  return map;
}

function resolvePartPoint(
  node: PcbNetNode,
  spec: PcbSpec,
  design: PcbDesign,
): Point | null {
  const part = (spec.parts ?? []).find(
    (item) =>
      item.id === node.part_id || item.id === node.ref || item.ref === node.ref,
  );
  if (!part) return null;
  const placement = placementForPart(design, part);
  const pads = partPadPoints(part, placement);
  const pad = pads[node.pin];
  if (pad) return pad;
  const specPad = part.pads?.[node.pin];
  if (specPad) {
    const dx = specPad.x_mm - part.x_mm;
    const dy = specPad.y_mm - part.y_mm;
    const inverse = normalizeRotation(360 - normalizeRotation(part.rotation_deg));
    const [lx, ly] = rotatePoint(dx, dy, inverse);
    const [rx, ry] = rotatePoint(lx, ly, placement.rotation_deg);
    return {
      x: round3(placement.x_mm + rx),
      y: round3(placement.y_mm + ry),
    };
  }
  return null;
}

function resolveHeaderPoint(
  node: PcbNetNode,
  spec: PcbSpec,
  rows: ModuleHeaderLayout[],
  headerAnchors: Map<string, Point>,
): Point | null {
  if (rows.length > 0) {
    for (const row of rows) {
      if (row.header.id !== node.ref && row.header.name !== node.ref) continue;
      const match =
        (node.anchor
          ? row.pins.find((pin) => pin.pin.anchor === node.anchor)
          : undefined) ??
        row.pins.find(
          (pin) =>
            pin.pin.name === node.pin ||
            String(pin.pin.pin) === node.pin ||
            pin.pin.anchor === node.pin,
        );
      if (match) return { x: match.x, y: match.y };
    }
    if (node.anchor) {
      const direct = headerAnchors.get(node.anchor);
      if (direct) return direct;
    }
    return null;
  }
  const header = spec.headers.find(
    (item) => item.id === node.ref || item.name === node.ref,
  );
  const pin = header?.pins.find(
    (item) => item.name === node.pin || item.anchor === node.pin,
  );
  if (pin) return { x: pin.x_mm, y: pin.y_mm };
  if (node.anchor) {
    const direct = headerAnchors.get(node.anchor);
    if (direct) return direct;
  }
  return null;
}

export type NetLine = {
  netId: string;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
};

export function netSegments(spec: PcbSpec, design: PcbDesign): NetLine[] {
  const rows = spec.module
    ? layoutModuleHeaders(spec.headers, spec.module, design.module)
    : [];
  const headerAnchors = new Map<string, Point>();
  if (rows.length > 0) {
    for (const row of rows) {
      for (const pin of row.pins) {
        if (pin.pin.anchor) {
          headerAnchors.set(pin.pin.anchor, { x: pin.x, y: pin.y });
        }
      }
    }
  } else {
    for (const header of spec.headers) {
      for (const pin of header.pins) {
        if (pin.anchor) {
          headerAnchors.set(pin.anchor, { x: pin.x_mm, y: pin.y_mm });
        }
      }
    }
  }
  const anchors = anchorPointMap(spec, design);
  const lines: NetLine[] = [];
  for (const net of spec.nets ?? []) {
    if (!net.traceable) continue;
    const points = net.nodes.map((node) => {
      if (node.kind === 'header') {
        return resolveHeaderPoint(node, spec, rows, headerAnchors);
      }
      if (node.kind === 'part') {
        return resolvePartPoint(node, spec, design);
      }
      if (node.anchor) {
        const direct = anchors.get(node.anchor);
        if (direct) return direct;
      }
      return null;
    });
    for (let index = 0; index < points.length - 1; index += 1) {
      const from = points[index];
      const to = points[index + 1];
      if (!from || !to) continue;
      if (Math.abs(from.x - to.x) < 1e-9 && Math.abs(from.y - to.y) < 1e-9) {
        continue;
      }
      lines.push({
        netId: net.id,
        x1: from.x,
        y1: from.y,
        x2: to.x,
        y2: to.y,
      });
    }
  }
  return lines;
}

export function nextHoleId(design: PcbDesign): string {
  const used = new Set(design.mounting_holes.map((hole) => hole.id));
  for (let number = 1; number <= 99; number += 1) {
    const id = `H${number}`;
    if (!used.has(id)) return id;
  }
  return 'H1';
}

export function addMountingHole(
  design: PcbDesign,
  specModule: PcbModule | null,
): PcbDesign | null {
  if (design.mounting_holes.length >= MAX_MOUNTING_HOLES) return null;
  const diameter = 3.2;
  const radius = diameter / 2;
  const inset = radius + 0.5;
  const minX = -design.width_mm / 2 + inset;
  const maxX = design.width_mm / 2 - inset;
  const minY = -design.height_mm / 2 + inset;
  const maxY = design.height_mm / 2 - inset;
  const modulePlacement = specModule ? design.module : null;
  const moduleHx = specModule ? specModule.width_mm / 2 : 0;
  const moduleHy = specModule ? specModule.height_mm / 2 : 0;
  const inverseModule = modulePlacement
    ? normalizeRotation(360 - modulePlacement.rotation_deg)
    : 0;

  const clearOfHoles = (x: number, y: number): boolean =>
    design.mounting_holes.every((hole) => {
      const dx = x - hole.x_mm;
      const dy = y - hole.y_mm;
      const minDist = radius + hole.diameter_mm / 2 + 0.5;
      return dx * dx + dy * dy >= minDist * minDist - 1e-9;
    });

  const clearOfModule = (x: number, y: number): boolean => {
    if (!specModule || !modulePlacement) return true;
    const dx = x - modulePlacement.x_mm;
    const dy = y - modulePlacement.y_mm;
    const [lx, ly] = rotatePoint(dx, dy, inverseModule);
    return (
      Math.abs(lx) >= moduleHx + radius + 0.5 ||
      Math.abs(ly) >= moduleHy + radius + 0.5
    );
  };

  const candidates: { x: number; y: number; distance: number }[] = [];
  if (minX <= maxX && minY <= maxY) {
    const startX = Math.ceil(minX);
    const startY = Math.ceil(minY);
    for (let x = startX; x <= maxX + 1e-9; x += 1) {
      for (let y = startY; y <= maxY + 1e-9; y += 1) {
        candidates.push({ x, y, distance: x * x + y * y });
      }
    }
  }
  candidates.sort(
    (a, b) => a.distance - b.distance || a.y - b.y || a.x - b.x,
  );

  let chosen: { x: number; y: number } | null = null;
  for (const candidate of candidates) {
    if (clearOfHoles(candidate.x, candidate.y) && clearOfModule(candidate.x, candidate.y)) {
      chosen = { x: candidate.x, y: candidate.y };
      break;
    }
  }
  if (!chosen) {
    for (const candidate of candidates) {
      if (clearOfHoles(candidate.x, candidate.y)) {
        chosen = { x: candidate.x, y: candidate.y };
        break;
      }
    }
  }
  if (!chosen) chosen = { x: 0, y: 0 };

  const next = cloneDesign(design);
  next.mounting_holes.push({
    id: nextHoleId(next),
    x_mm: round3(chosen.x),
    y_mm: round3(chosen.y),
    diameter_mm: diameter,
  });
  return next;
}

export function updatePartPlacement(
  design: PcbDesign,
  partId: string,
  patch: Partial<PcbPartPlacement>,
  fallback?: PcbPartPlacement,
): PcbDesign {
  const current = design.parts[partId] ??
    fallback ?? { x_mm: 0, y_mm: 0, rotation_deg: 0 };
  const next = cloneDesign(design);
  next.parts = {
    ...next.parts,
    [partId]: {
      x_mm: clamp(round3(patch.x_mm ?? current.x_mm), MIN_COORD_MM, MAX_COORD_MM),
      y_mm: clamp(round3(patch.y_mm ?? current.y_mm), MIN_COORD_MM, MAX_COORD_MM),
      rotation_deg: normalizeRotation(patch.rotation_deg ?? current.rotation_deg),
    },
  };
  return next;
}

export function updateModulePlacement(
  design: PcbDesign,
  patch: Partial<PcbDesignModule>,
): PcbDesign {
  const next = cloneDesign(design);
  next.module = {
    x_mm: clamp(round3(patch.x_mm ?? next.module.x_mm), MIN_COORD_MM, MAX_COORD_MM),
    y_mm: clamp(round3(patch.y_mm ?? next.module.y_mm), MIN_COORD_MM, MAX_COORD_MM),
    rotation_deg: normalizeRotation(patch.rotation_deg ?? next.module.rotation_deg),
  };
  return next;
}

export function updateHole(
  design: PcbDesign,
  holeId: string,
  patch: Partial<PcbMountingHoleDesign>,
): PcbDesign {
  const next = cloneDesign(design);
  next.mounting_holes = next.mounting_holes.map((hole) =>
    hole.id === holeId
      ? {
          ...hole,
          x_mm: clamp(round3(patch.x_mm ?? hole.x_mm), MIN_COORD_MM, MAX_COORD_MM),
          y_mm: clamp(round3(patch.y_mm ?? hole.y_mm), MIN_COORD_MM, MAX_COORD_MM),
          diameter_mm: clamp(
            round3(patch.diameter_mm ?? hole.diameter_mm),
            HOLE_DIAMETER_MIN_MM,
            HOLE_DIAMETER_MAX_MM,
          ),
        }
      : hole,
  );
  return next;
}

export function removeHole(design: PcbDesign, holeId: string): PcbDesign {
  const next = cloneDesign(design);
  next.mounting_holes = next.mounting_holes.filter((hole) => hole.id !== holeId);
  return next;
}

export function updateBoardDimensions(
  design: PcbDesign,
  patch: Partial<
    Pick<PcbDesign, 'width_mm' | 'height_mm' | 'thickness_mm' | 'corner_radius_mm'>
  >,
): PcbDesign {
  const next = cloneDesign(design);
  next.width_mm = clamp(round3(patch.width_mm ?? next.width_mm), BOARD_MIN_MM, BOARD_MAX_MM);
  next.height_mm = clamp(round3(patch.height_mm ?? next.height_mm), BOARD_MIN_MM, BOARD_MAX_MM);
  next.thickness_mm = clamp(
    round3(patch.thickness_mm ?? next.thickness_mm),
    THICKNESS_MIN_MM,
    THICKNESS_MAX_MM,
  );
  const maxRadius = round3(Math.min(next.width_mm, next.height_mm) / 2);
  next.corner_radius_mm = clamp(
    round3(patch.corner_radius_mm ?? next.corner_radius_mm),
    0,
    maxRadius,
  );
  return next;
}
