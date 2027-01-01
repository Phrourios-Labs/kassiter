import type {
  CircuitResult,
  LedColor,
  LedReading,
  Part,
  ProjectDoc,
} from './types';
import { BOARDS, projectBoard, resolveModuleAnchor } from './scene/layout';
import { getModule } from './modules/catalog';
import {
  formatBuzzerValue,
  formatCapacitanceNf,
  formatElectrolyticValue,
  partPinKeys,
} from './state/docOps';

export const SCHEMATIC = {
  pad: 14,
  terminalWidth: 46,
  partPitch: 78,
  laneHeight: 132,
  topPad: 16,
  bottomPad: 14,
  minWidth: 280,
  laneOffset: 64,
} as const;

export const LED_COLOR_HEX: Record<LedColor, string> = {
  red: '#df6b5f',
  yellow: '#e0b33a',
  green: '#6fc49a',
  blue: '#6aa0e0',
  white: '#efe9da',
};

export type TerminalKind = 'ground' | 'supply' | 'signal' | 'net' | 'open';
export type TerminalSide = 'left' | 'right';
export type LaneKind = 'chain' | 'loose' | 'net';
export type PartPin = 'a' | 'b' | 'anode' | 'cathode' | 'plus' | 'minus';

export interface TerminalPort {
  netId: string | null;
  kind: TerminalKind;
  label: string;
  sublabel?: string;
  x: number;
  y: number;
  side: TerminalSide;
  junction: boolean;
  dimmed: boolean;
}

export interface PlacedPart {
  partId: string;
  ref: string;
  kind: Part['kind'];
  x: number;
  y: number;
  cellWidth: number;
  leftNet: string | null;
  rightNet: string | null;
  mirrored: boolean;
  valueLabel?: string;
  ledColor?: LedColor;
  ledColorHex?: string;
  lit: boolean;
  currentLabel: string | null;
  pressed?: boolean;
}

export interface AnchorMark {
  x: number;
  y: number;
  label: string;
  overflow: boolean;
}

export interface SchematicLane {
  key: string;
  kind: LaneKind;
  left: TerminalPort | null;
  right: TerminalPort | null;
  parts: PlacedPart[];
  anchors: AnchorMark[];
  cy: number;
  wireEndX: number | null;
}

export interface SchematicModulePin {
  name: string;
  label: string;
  use: string;
  role: string;
  netId: string | null;
  netLabel: string;
  netKind: TerminalKind;
  connected: boolean;
}

export interface SchematicModule {
  moduleId: string;
  template: string;
  name: string;
  category: string;
  interface: string;
  pcbColor: string;
  powered: boolean | null;
  x: number;
  y: number;
  width: number;
  height: number;
  pins: SchematicModulePin[];
}

export interface SchematicLayout {
  width: number;
  height: number;
  lanes: SchematicLane[];
  modules: SchematicModule[];
  isEmpty: boolean;
  partCount: number;
  moduleCount: number;
  activeNetCount: number;
  extraNetCount: number;
}

interface NetInfo {
  id: string;
  label: string;
  kind: TerminalKind;
  anchors: string[];
  boardPins: Array<{ boardId: string; pin: string }>;
  sublabel?: string;
  active: boolean;
  partTerminals: number;
  wireAttached: boolean;
  junction: boolean;
}

interface ResolvedPart {
  part: Part;
  pinA: PartPin;
  pinB: PartPin;
  netA: string | null;
  netB: string | null;
}

interface PartEdge {
  resolved: ResolvedPart;
  pinHere: PartPin;
  pinOther: PartPin;
  netHere: string;
  netOther: string;
}

interface RawPartPlacement {
  resolved: ResolvedPart;
  leftNet: string | null;
  rightNet: string | null;
  leftPin: PartPin;
  rightPin: PartPin;
}

interface RawLane {
  kind: LaneKind;
  leftNet: string | null;
  rightNet: string | null;
  parts: RawPartPlacement[];
  netId: string | null;
  anchors: string[];
}

interface NetLaneOutline {
  labels: string[];
  overflow: boolean;
  overflowCount: number;
  unitCount: number;
}

const KIND_ORDER: Record<TerminalKind, number> = {
  signal: 0,
  supply: 1,
  ground: 2,
  net: 3,
  open: 4,
};

const MAX_ANCHOR_MARKS = 3;
const MAX_LANE_PARTS = 3;

export function formatResistance(ohms: number): string {
  if (!Number.isFinite(ohms)) return 'resistor';
  if (ohms >= 1_000_000) return `${trimNumber(ohms / 1_000_000)} MΩ`;
  if (ohms >= 1000) return `${trimNumber(ohms / 1000)} kΩ`;
  return `${trimNumber(ohms)} Ω`;
}

export function formatCurrentMa(value: number): string {
  if (!Number.isFinite(value) || Math.abs(value) < 0.005) return '0 mA';
  return `${value.toFixed(2)} mA`;
}

export function truncateLabel(text: string, maxChars: number): string {
  if (text.length <= maxChars) return text;
  return `${text.slice(0, Math.max(1, maxChars - 1))}…`;
}

export function anchorDisplayLabel(anchor: string, project?: ProjectDoc | null): string {
  const boardPin = splitBoardPin(anchor);
  if (boardPin) return boardPin.pin;
  const modulePin = project ? resolveModuleAnchor(anchor, project) : null;
  if (modulePin) return `${modulePin.def.short_name} ${modulePin.label}`;
  return anchor;
}

export function buildSchematicLayout(
  project: ProjectDoc,
  circuit: CircuitResult,
): SchematicLayout {
  const powered = circuit.powered;
  const wiredAnchors = new Set<string>();
  for (const wire of project.wires) {
    wiredAnchors.add(wire.from);
    wiredAnchors.add(wire.to);
  }

  const netAnchors = new Map<string, string[]>();
  const orderedIds: string[] = [];
  for (const net of circuit.nets) {
    if (!netAnchors.has(net.id)) {
      netAnchors.set(net.id, []);
      orderedIds.push(net.id);
    }
    const list = netAnchors.get(net.id) as string[];
    for (const anchor of net.anchors) {
      if (!list.includes(anchor)) list.push(anchor);
    }
  }
  for (const [anchor, netId] of Object.entries(circuit.net_of)) {
    if (!netAnchors.has(netId)) {
      netAnchors.set(netId, []);
      orderedIds.push(netId);
    }
    const list = netAnchors.get(netId) as string[];
    if (!list.includes(anchor)) list.push(anchor);
  }

  const anchorToNet = new Map<string, string>();
  const netMap = new Map<string, NetInfo>();
  for (const id of orderedIds) {
    const anchors = netAnchors.get(id) ?? [];
    for (const anchor of anchors) anchorToNet.set(anchor, id);
    netMap.set(
      id,
      buildNetInfo(
        id,
        anchors,
        project,
        anchors.some((anchor) => wiredAnchors.has(anchor)),
      ),
    );
  }

  const resolved: ResolvedPart[] = project.parts.map((part) => {
    const { pinA, pinB, anchors } = partPins(part);
    return {
      part,
      pinA,
      pinB,
      netA: anchorToNet.get(anchors[0]) ?? null,
      netB: anchorToNet.get(anchors[1]) ?? null,
    };
  });

  for (const item of resolved) {
    if (item.netA) bumpPartTerminal(netMap, item.netA);
    if (item.netB) bumpPartTerminal(netMap, item.netB);
  }
  for (const info of netMap.values()) {
    info.active = info.partTerminals > 0 || info.wireAttached;
  }

  const adjacency = new Map<string, PartEdge[]>();
  for (const item of resolved) {
    if (!item.netA || !item.netB || item.netA === item.netB) continue;
    pushEdge(adjacency, item.netA, {
      resolved: item,
      pinHere: item.pinA,
      pinOther: item.pinB,
      netHere: item.netA,
      netOther: item.netB,
    });
    pushEdge(adjacency, item.netB, {
      resolved: item,
      pinHere: item.pinB,
      pinOther: item.pinA,
      netHere: item.netB,
      netOther: item.netA,
    });
  }

  const isTerminalNet = (netId: string): boolean => (netMap.get(netId)?.boardPins.length ?? 0) > 0;
  const usedParts = new Set<string>();
  let rawLanes: RawLane[] = [];

  const traceChain = (startNet: string, firstEdge: PartEdge): RawLane => {
    const parts: RawPartPlacement[] = [];
    const seenNets = new Set<string>([startNet]);
    let edge: PartEdge | null = firstEdge;
    let endNet = startNet;
    let guard = 0;
    while (edge && !usedParts.has(edge.resolved.part.id) && guard <= resolved.length) {
      guard += 1;
      usedParts.add(edge.resolved.part.id);
      parts.push({
        resolved: edge.resolved,
        leftNet: edge.netHere,
        rightNet: edge.netOther,
        leftPin: edge.pinHere,
        rightPin: edge.pinOther,
      });
      endNet = edge.netOther;
      if (isTerminalNet(endNet) || seenNets.has(endNet)) break;
      seenNets.add(endNet);
      const nextEdges = (adjacency.get(endNet) ?? []).filter(
        (candidate) => !usedParts.has(candidate.resolved.part.id),
      );
      if (nextEdges.length !== 1) break;
      edge = nextEdges[0];
    }
    return { kind: 'chain', leftNet: startNet, rightNet: endNet, parts, netId: null, anchors: [] };
  };

  const sourceNets = [...netMap.values()]
    .filter(
      (net) =>
        net.active && (net.kind === 'signal' || net.kind === 'supply'),
    )
    .sort(compareNets);
  for (const net of sourceNets) {
    const edges = [...(adjacency.get(net.id) ?? [])];
    for (const edge of edges) {
      if (usedParts.has(edge.resolved.part.id)) continue;
      rawLanes.push(traceChain(net.id, edge));
    }
  }

  for (const item of resolved) {
    if (usedParts.has(item.part.id)) continue;
    if (item.netA && item.netB && item.netA !== item.netB) {
      const edge = (adjacency.get(item.netA) ?? []).find(
        (candidate) => candidate.resolved.part.id === item.part.id,
      );
      if (edge) {
        rawLanes.push(traceChain(item.netA, edge));
        continue;
      }
    }
    usedParts.add(item.part.id);
    rawLanes.push({
      kind: 'loose',
      leftNet: item.netA,
      rightNet: item.netB,
      parts: [
        {
          resolved: item,
          leftNet: item.netA,
          rightNet: item.netB,
          leftPin: item.pinA,
          rightPin: item.pinB,
        },
      ],
      netId: null,
      anchors: [],
    });
  }

  const represented = new Set<string>();
  for (const lane of rawLanes) {
    if (lane.leftNet) represented.add(lane.leftNet);
    if (lane.rightNet) represented.add(lane.rightNet);
    for (const part of lane.parts) {
      if (part.leftNet) represented.add(part.leftNet);
      if (part.rightNet) represented.add(part.rightNet);
    }
  }
  const extraNets = [...netMap.values()]
    .filter((net) => net.active && !represented.has(net.id))
    .sort(compareNets);
  for (const net of extraNets) {
    rawLanes.push({
      kind: 'net',
      leftNet: net.id,
      rightNet: null,
      parts: [],
      netId: net.id,
      anchors: net.anchors,
    });
  }

  if (rawLanes.some((lane) => lane.kind === 'chain' && lane.parts.length > MAX_LANE_PARTS)) {
    const splitLanes: RawLane[] = [];
    for (const lane of rawLanes) {
      if (lane.kind !== 'chain' || lane.parts.length <= MAX_LANE_PARTS) {
        splitLanes.push(lane);
        continue;
      }
      for (let start = 0; start < lane.parts.length; start += MAX_LANE_PARTS) {
        const chunk = lane.parts.slice(start, start + MAX_LANE_PARTS);
        splitLanes.push({
          kind: 'chain',
          leftNet: chunk[0].leftNet,
          rightNet: chunk[chunk.length - 1].rightNet,
          parts: chunk,
          netId: null,
          anchors: [],
        });
      }
    }
    rawLanes = splitLanes;
  }

  const endpointCount = new Map<string, number>();
  const bumpEndpoint = (netId: string | null) => {
    if (!netId) return;
    endpointCount.set(netId, (endpointCount.get(netId) ?? 0) + 1);
  };
  for (const lane of rawLanes) {
    if (lane.kind === 'net') {
      bumpEndpoint(lane.netId);
    } else {
      bumpEndpoint(lane.leftNet);
      bumpEndpoint(lane.rightNet);
    }
  }
  for (const info of netMap.values()) {
    info.junction = (endpointCount.get(info.id) ?? 0) > 1 || info.partTerminals > 2;
  }

  const outlines = rawLanes.map((lane) =>
    lane.kind === 'net'
      ? planNetLane(
          lane.anchors,
          lane.netId ? (netMap.get(lane.netId)?.label ?? '') : '',
          project,
        )
      : null,
  );
  let maxUnits = 1;
  rawLanes.forEach((lane, index) => {
    const outline = outlines[index];
    const units =
      lane.kind === 'net'
        ? (outline?.unitCount ?? 1)
        : Math.max(1, lane.parts.length);
    if (units > maxUnits) maxUnits = units;
  });

  let width = Math.max(
    SCHEMATIC.minWidth,
    SCHEMATIC.pad * 2 + SCHEMATIC.terminalWidth * 2 + maxUnits * SCHEMATIC.partPitch,
  );
  let height =
    SCHEMATIC.topPad + rawLanes.length * SCHEMATIC.laneHeight + SCHEMATIC.bottomPad;
  const leftPortX = SCHEMATIC.pad + SCHEMATIC.terminalWidth;
  const rightPortX = width - SCHEMATIC.pad - SCHEMATIC.terminalWidth;
  const span = rightPortX - leftPortX;

  const ledReadings = new Map((circuit.leds ?? []).map((led) => [led.part_id, led]));
  const buttonReadings = new Map(
    (circuit.buttons ?? []).map((button) => [button.part_id, button.pressed]),
  );

  const makePort = (
    netId: string | null,
    side: TerminalSide,
    x: number,
    y: number,
  ): TerminalPort => {
    if (!netId) {
      return {
        netId: null,
        kind: 'open',
        label: 'open',
        x,
        y,
        side,
        junction: false,
        dimmed: false,
      };
    }
    const info = netMap.get(netId);
    if (!info) {
      return {
        netId,
        kind: 'net',
        label: truncateLabel(netId.toUpperCase(), 8),
        x,
        y,
        side,
        junction: false,
        dimmed: false,
      };
    }
    return {
      netId,
      kind: info.kind,
      label: info.label,
      sublabel: info.sublabel,
      x,
      y,
      side,
      junction: info.junction,
      dimmed: info.kind === 'supply' && !powered,
    };
  };

  const lanes: SchematicLane[] = rawLanes.map((raw, laneIndex) => {
    const cy = SCHEMATIC.topPad + laneIndex * SCHEMATIC.laneHeight + SCHEMATIC.laneOffset;
    const outline = outlines[laneIndex];
    if (raw.kind === 'net' && outline) {
      const netId = raw.netId ?? raw.leftNet;
      const marks: AnchorMark[] = [];
      const totalMarks = outline.labels.length + (outline.overflow ? 1 : 0);
      let wireEndX = leftPortX;
      outline.labels.forEach((label, index) => {
        const x = leftPortX + (span * (index + 1)) / (totalMarks + 1);
        marks.push({ x, y: cy + 22, label: truncateLabel(label, 9), overflow: false });
        wireEndX = x;
      });
      if (outline.overflow) {
        const index = outline.labels.length;
        const x = leftPortX + (span * (index + 1)) / (totalMarks + 1);
        marks.push({
          x,
          y: cy + 22,
          label: `+${outline.overflowCount} more`,
          overflow: true,
        });
      }
      return {
        key: `net-${netId ?? laneIndex}`,
        kind: 'net',
        left: makePort(netId, 'left', leftPortX, cy),
        right: null,
        parts: [],
        anchors: marks,
        cy,
        wireEndX,
      };
    }

    const count = raw.parts.length;
    const cellWidth = count > 0 ? span / count : span;
    const parts = raw.parts.map((rawPart, index) =>
      placePart(
        rawPart,
        leftPortX + (index + 0.5) * cellWidth,
        cy,
        cellWidth,
        powered,
        ledReadings,
        buttonReadings,
      ),
    );
    return {
      key: raw.parts[0]
        ? `part-${raw.parts[0].resolved.part.id}`
        : `lane-${laneIndex}`,
      kind: raw.kind,
      left: makePort(raw.leftNet, 'left', leftPortX, cy),
      right: makePort(raw.rightNet, 'right', rightPortX, cy),
      parts,
      anchors: [],
      cy,
      wireEndX: null,
    };
  });

  const moduleEntries = project.modules
    .map((instance) => {
      const def = getModule(instance.template);
      if (!def) return null;
      const pins: SchematicModulePin[] = def.pins.map((pin) => {
        const anchor = `${instance.id}:${pin.name}`;
        const netId = anchorToNet.get(anchor) ?? null;
        const info = netId ? netMap.get(netId) : undefined;
        const connected =
          Boolean(netId) && (info?.active ?? false);
        return {
          name: pin.name,
          label: pin.label || pin.name,
          use: pin.use,
          role: pin.role,
          netId,
          netLabel: info?.label ?? (netId ? netId.toUpperCase() : 'open'),
          netKind: info?.kind ?? 'net',
          connected,
        };
      });
      const circuitModule = circuit.modules?.find((item) => item.module_id === instance.id);
      return {
        instance,
        def,
        pins,
        powered: circuitModule ? circuitModule.powered : null,
      };
    })
    .filter((item): item is NonNullable<typeof item> => item !== null);

  const modules: SchematicModule[] = [];
  if (moduleEntries.length > 0) {
    const gap = 16;
    const columns = moduleEntries.length > 1 && width >= 560 ? 2 : 1;
    const blockWidth =
      columns === 2
        ? Math.floor((width - SCHEMATIC.pad * 2 - gap) / 2)
        : Math.max(240, width - SCHEMATIC.pad * 2);
    const pinnedWidth = Math.max(width, blockWidth + SCHEMATIC.pad * 2);
    width = pinnedWidth;
    let cursorY = rawLanes.length > 0 ? height + 8 : SCHEMATIC.topPad;
    for (let start = 0; start < moduleEntries.length; start += columns) {
      const row = moduleEntries.slice(start, start + columns);
      const heights = row.map((entry) => 48 + entry.pins.length * 17 + 8);
      const rowHeight = Math.max(...heights);
      row.forEach((entry, index) => {
        modules.push({
          moduleId: entry.instance.id,
          template: entry.def.id,
          name: entry.def.name,
          category: entry.def.category,
          interface: entry.def.interface,
          pcbColor: entry.def.pcb_color,
          powered: entry.powered,
          x: SCHEMATIC.pad + index * (blockWidth + gap),
          y: cursorY,
          width: blockWidth,
          height: heights[index],
          pins: entry.pins,
        });
      });
      cursorY += rowHeight + gap;
    }
    height = Math.max(height, cursorY - gap + SCHEMATIC.bottomPad);
  }

  return {
    width,
    height,
    lanes,
    modules,
    isEmpty: lanes.length === 0 && modules.length === 0,
    partCount: resolved.length,
    moduleCount: modules.length,
    activeNetCount: [...netMap.values()].filter((net) => net.active).length,
    extraNetCount: extraNets.length,
  };
}

export function describeSchematic(layout: SchematicLayout, powered: boolean): string {
  const prefix = powered ? 'Bench powered.' : 'Power off.';
  if (layout.isEmpty) return `${prefix} No parts or wires on the bench yet.`;
  const moduleTexts = layout.modules.map(
    (module) =>
      `${module.name} (${module.pins.filter((pin) => pin.connected).length} of ${module.pins.length} pins wired)`,
  );
  const laneTexts: string[] = [];
  for (const lane of layout.lanes) {
    if (lane.kind === 'net') {
      const labels = lane.anchors.filter((mark) => !mark.overflow).map((mark) => mark.label);
      const more = lane.anchors.find((mark) => mark.overflow)?.label;
      laneTexts.push(
        `${lane.left?.label ?? 'Net'} joins ${labels.join(', ')}${more ? `, ${more}` : ''}`,
      );
      continue;
    }
    const left = lane.left?.label ?? 'open';
    const right = lane.right?.label ?? 'open';
    const partsText = lane.parts.map(describePart).join(', then ');
    laneTexts.push(`${left} through ${partsText} to ${right}`);
  }
  const laneText = laneTexts.length > 0 ? laneTexts.join('; ') : 'No routed parts';
  const moduleText = moduleTexts.length > 0 ? ` Modules: ${moduleTexts.join(', ')}.` : '';
  return `${prefix} ${laneText}.${moduleText}`;
}

function describePart(part: PlacedPart): string {
  if (part.kind === 'resistor') return `${part.ref} ${part.valueLabel ?? 'resistor'}`;
  if (part.kind === 'led') {
    const color = part.ledColor ?? 'led';
    if (part.lit && part.currentLabel) return `${part.ref} ${color} lit at ${part.currentLabel}`;
    if (part.currentLabel === 'off') return `${part.ref} ${color} off`;
    return `${part.ref} ${color}`;
  }
  if (part.kind === 'button') {
    return `${part.ref} ${part.pressed ? 'pressed' : 'open'}`;
  }
  return `${part.ref} ${part.valueLabel ?? part.kind}`;
}

function trimNumber(value: number): string {
  const rounded = Math.round(value * 100) / 100;
  return String(rounded);
}

function splitBoardPin(anchor: string): { boardId: string; pin: string } | null {
  const index = anchor.indexOf(':');
  if (index <= 0 || index === anchor.length - 1) return null;
  return { boardId: anchor.slice(0, index), pin: anchor.slice(index + 1) };
}

function boardLabel(project: ProjectDoc, boardId: string): string {
  const board = project.boards.find((item) => item.id === boardId);
  if (board) return projectBoard({ boards: [board] }).shortName;
  return truncateLabel(boardId, 10);
}

function pinCompare(first: string, second: string): number {
  const parse = (pin: string): [number, number, string] => {
    const match = /^([A-Za-z]+)(\d+)$/.exec(pin);
    if (!match) return [9, 0, pin];
    const prefix = match[1].toUpperCase();
    const rank = prefix === 'D' ? 0 : prefix === 'A' ? 1 : 2;
    return [rank, Number(match[2]), pin];
  };
  const [rankA, numberA, nameA] = parse(first);
  const [rankB, numberB, nameB] = parse(second);
  if (rankA !== rankB) return rankA - rankB;
  if (numberA !== numberB) return numberA - numberB;
  if (nameA === nameB) return 0;
  return nameA < nameB ? -1 : 1;
}

function compareNets(first: NetInfo, second: NetInfo): number {
  const orderA = KIND_ORDER[first.kind];
  const orderB = KIND_ORDER[second.kind];
  if (orderA !== orderB) return orderA - orderB;
  if (first.kind === 'signal' && second.kind === 'signal') {
    const diff = pinCompare(
      first.boardPins[0]?.pin ?? first.label,
      second.boardPins[0]?.pin ?? second.label,
    );
    if (diff !== 0) return diff;
  }
  if (first.kind === 'supply' && second.kind === 'supply') {
    const rank = (label: string) => (label === '5V' || label === 'VBUS' ? 0 : 1);
    const diff = rank(first.label) - rank(second.label);
    if (diff !== 0) return diff;
  }
  if (first.label !== second.label) return first.label < second.label ? -1 : 1;
  if (first.id === second.id) return 0;
  return first.id < second.id ? -1 : 1;
}

function buildNetInfo(
  id: string,
  anchors: string[],
  project: ProjectDoc,
  wireAttached: boolean,
): NetInfo {
  const boardPins: Array<{ boardId: string; pin: string }> = [];
  const knownBoard = (boardId: string): boolean =>
    BOARDS.some((board) => board.instance === boardId) ||
    (project.boards ?? []).some((board) => board.id === boardId);
  for (const anchor of anchors) {
    const pin = splitBoardPin(anchor);
    if (!pin || !knownBoard(pin.boardId)) continue;
    if (!boardPins.some((item) => item.boardId === pin.boardId && item.pin === pin.pin)) {
      boardPins.push(pin);
    }
  }
  const use = (item: { boardId: string; pin: string }) =>
    BOARDS.find((board) => board.instance === item.boardId)?.pinMap[item.pin]?.use;
  const gndPin = boardPins.find((item) => use(item) === 'gnd');
  const supplyPin = boardPins.find((item) => use(item) === 'supply');
  const signalPins = boardPins
    .filter((item) => use(item) !== 'gnd' && use(item) !== 'supply')
    .sort((first, second) => pinCompare(first.pin, second.pin));

  let kind: TerminalKind = 'net';
  let label: string;
  let sublabel: string | undefined;
  if (gndPin) {
    kind = 'ground';
    label = 'GND';
    sublabel = boardLabel(project, gndPin.boardId);
  } else if (supplyPin) {
    kind = 'supply';
    label = supplyPin.pin;
    sublabel = boardLabel(project, supplyPin.boardId);
  } else if (signalPins.length > 0) {
    kind = 'signal';
    label = signalPins[0].pin;
    sublabel = boardLabel(project, signalPins[0].boardId);
  } else {
    const rail = anchors
      .map((anchor) => /^(TR|TB|BR|BN)\d+$/.exec(anchor)?.[1])
      .find((value): value is string => Boolean(value));
    if (rail) {
      label = rail;
    } else {
      const numbered = /^n(\d+)$/i.exec(id);
      label = numbered ? `N${numbered[1]}` : id.toUpperCase();
    }
  }

  return {
    id,
    label: truncateLabel(label, 8),
    kind,
    anchors,
    boardPins,
    sublabel: sublabel ? truncateLabel(sublabel, 10) : undefined,
    active: false,
    partTerminals: 0,
    wireAttached,
    junction: false,
  };
}

function partPins(part: Part): {
  pinA: PartPin;
  pinB: PartPin;
  anchors: [string, string];
} {
  const [first, second] = partPinKeys(part.kind);
  const pins = part.pins as unknown as Record<string, string>;
  const fallback = Object.values(pins);
  const firstAnchor = pins[first] ?? fallback[0] ?? '';
  const secondAnchor = pins[second] ?? fallback[1] ?? '';
  return {
    pinA: first as PartPin,
    pinB: second as PartPin,
    anchors: [firstAnchor, secondAnchor],
  };
}

function bumpPartTerminal(netMap: Map<string, NetInfo>, netId: string): void {
  const info = netMap.get(netId);
  if (info) info.partTerminals += 1;
}

function pushEdge(map: Map<string, PartEdge[]>, netId: string, edge: PartEdge): void {
  const list = map.get(netId);
  if (list) {
    list.push(edge);
  } else {
    map.set(netId, [edge]);
  }
}

function planNetLane(
  anchors: string[],
  netLabel: string,
  project?: ProjectDoc | null,
): NetLaneOutline {
  const allLabels = anchors.map((anchor) =>
    truncateLabel(anchorDisplayLabel(anchor, project), 9),
  );
  const deduped = allLabels.filter((label) => label !== netLabel);
  const labels = deduped.length > 0 ? deduped : allLabels;
  if (labels.length <= MAX_ANCHOR_MARKS) {
    return {
      labels,
      overflow: false,
      overflowCount: 0,
      unitCount: Math.max(1, labels.length),
    };
  }
  const shown = labels.slice(0, MAX_ANCHOR_MARKS - 1);
  return {
    labels: shown,
    overflow: true,
    overflowCount: labels.length - shown.length,
    unitCount: shown.length + 1,
  };
}

function placePart(
  raw: RawPartPlacement,
  x: number,
  y: number,
  cellWidth: number,
  powered: boolean,
  ledReadings: Map<string, LedReading>,
  buttonReadings: Map<string, boolean>,
): PlacedPart {
  const part = raw.resolved.part;
  const isReversible =
    part.kind === 'led' ||
    part.kind === 'diode' ||
    part.kind === 'electrolytic' ||
    part.kind === 'buzzer';
  const reversed = raw.leftPin === 'cathode' || raw.leftPin === 'minus';
  const placed: PlacedPart = {
    partId: part.id,
    ref: truncateLabel(part.name || part.id, 8),
    kind: part.kind,
    x,
    y,
    cellWidth,
    leftNet: raw.leftNet,
    rightNet: raw.rightNet,
    mirrored: isReversible && reversed,
    lit: false,
    currentLabel: null,
  };
  if (part.kind === 'resistor') {
    placed.valueLabel = formatResistance(part.value);
  } else if (part.kind === 'led') {
    placed.ledColor = part.color;
    placed.ledColorHex = LED_COLOR_HEX[part.color] ?? LED_COLOR_HEX.red;
    const reading = ledReadings.get(part.id);
    if (reading) {
      const lit = powered && reading.on;
      placed.lit = lit;
      placed.currentLabel = lit ? formatCurrentMa(reading.current_ma) : 'off';
    }
  } else if (part.kind === 'button') {
    placed.pressed = buttonReadings.get(part.id) ?? part.pressed;
  } else if (part.kind === 'capacitor') {
    placed.valueLabel = formatCapacitanceNf(part.capacitance_nf ?? 100);
  } else if (part.kind === 'electrolytic') {
    placed.valueLabel = formatElectrolyticValue(
      part.capacitance_uf ?? 10,
      part.voltage ?? 25,
    );
  } else if (part.kind === 'diode') {
    placed.valueLabel = part.model ?? '1N4007';
  } else if (part.kind === 'buzzer') {
    placed.valueLabel = formatBuzzerValue(part.rated_v ?? 5);
  }
  return placed;
}
