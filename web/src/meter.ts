import type { CircuitResult, ProjectDoc } from './types';
import { BOARDS, anchorLabel, moduleAnchors } from './scene/layout';

export type MeterMode = 'voltage' | 'current' | 'resistance' | 'continuity';

export type MeterAnchorDetail = {
  anchor: string;
  label: string;
  net_id: string;
  net_label: string;
  kind?: string;
};

export type MeterPartDetail = {
  id: string;
  name: string;
  kind: string;
};

export type MeterResult = {
  mode: MeterMode | 'power';
  valid: boolean;
  value: number | boolean | null;
  unit: 'V' | 'mA' | 'Ω' | 'mW' | 'bool' | null;
  display: string;
  reason?: string;
  detail?: string;
  from?: MeterAnchorDetail;
  to?: MeterAnchorDetail;
  part?: MeterPartDetail;
  power_mw?: number | null;
};

export type MeterRequest = {
  project: ProjectDoc;
  mode: MeterMode;
  from?: string;
  to?: string;
  part_id?: string;
};

export type AnchorOption = {
  anchor: string;
  label: string;
  netLabel: string;
  rank: number;
  pin: string | null;
};

export type PartOption = {
  id: string;
  label: string;
};

const KIND_LABELS: Record<string, string> = {
  resistor: 'resistor',
  led: 'LED',
  button: 'button',
  capacitor: 'capacitor',
  electrolytic: 'electrolytic capacitor',
  diode: 'diode',
  buzzer: 'buzzer',
};

export class MeterRequestError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'MeterRequestError';
  }
}

export async function measureCircuit(
  payload: MeterRequest,
  signal?: AbortSignal,
): Promise<MeterResult> {
  const response = await fetch('/api/circuit/measure', {
    method: 'POST',
    headers: {
      Accept: 'application/json',
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
    signal,
  });
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`.trim();
    try {
      const data = (await response.json()) as { message?: string };
      if (typeof data.message === 'string' && data.message) message = data.message;
    } catch {
      // Keep the HTTP status message.
    }
    throw new MeterRequestError(message);
  }
  return (await response.json()) as MeterResult;
}

function splitAnchor(anchor: string): { boardId: string | null; pin: string | null } {
  const index = anchor.indexOf(':');
  if (index === -1) return { boardId: null, pin: null };
  return { boardId: anchor.slice(0, index), pin: anchor.slice(index + 1) };
}

function pinRank(pin: string): number {
  if (BOARDS.some((board) => board.defaultOutput === pin)) return 0;
  if (pin.startsWith('GND')) return 1;
  if (pin === '5V' || pin === 'VBUS') return 2;
  if (pin === '3V3') return 3;
  return 4;
}

function anchorRank(anchor: string): number {
  const { pin } = splitAnchor(anchor);
  return pin === null ? 5 : pinRank(pin);
}

export function buildAnchorOptions(
  project: ProjectDoc | null,
  circuit: CircuitResult | null,
): AnchorOption[] {
  const seen = new Map<string, AnchorOption>();
  if (circuit && circuit.probes.length > 0) {
    for (const probe of circuit.probes) {
      if (seen.has(probe.anchor)) continue;
      const { pin } = splitAnchor(probe.anchor);
      const anchorText = anchorLabel(probe.anchor, project);
      const label =
        probe.net_label === anchorText
          ? probe.net_label
          : `${probe.net_label} (${anchorText})`;
      seen.set(probe.anchor, {
        anchor: probe.anchor,
        label,
        netLabel: probe.net_label,
        rank: pin === null ? 5 : pinRank(pin),
        pin,
      });
    }
  } else if (project) {
    const addFallback = (anchor: string) => {
      if (!anchor || seen.has(anchor)) return;
      const { pin } = splitAnchor(anchor);
      const text = anchorLabel(anchor, project);
      seen.set(anchor, {
        anchor,
        label: text,
        netLabel: text,
        rank: anchorRank(anchor),
        pin,
      });
    };
    for (const board of project.boards ?? []) {
      const def = BOARDS.find((item) => item.template === board.template);
      for (const pin of def?.pins ?? []) addFallback(`${board.id}:${pin.name}`);
    }
    for (const wire of project.wires ?? []) {
      addFallback(wire.from);
      addFallback(wire.to);
    }
    for (const part of project.parts ?? []) {
      for (const anchor of Object.values(part.pins)) {
        if (typeof anchor === 'string') addFallback(anchor);
      }
    }
    for (const item of moduleAnchors(project.modules ?? [])) addFallback(item.anchor);
  }
  return [...seen.values()].sort((a, b) => {
    if (a.rank !== b.rank) return a.rank - b.rank;
    if (a.netLabel !== b.netLabel) return a.netLabel.localeCompare(b.netLabel);
    return a.anchor.localeCompare(b.anchor);
  });
}

export function defaultAnchors(options: AnchorOption[]): { from: string; to: string } {
  const find = (predicate: (option: AnchorOption) => boolean) =>
    options.find(predicate)?.anchor;
  const from =
    find((option) => option.rank === 0) ??
    find((option) => option.rank === 2) ??
    options[0]?.anchor ??
    '';
  const to =
    find((option) => option.pin !== null && option.pin.startsWith('GND')) ??
    options.find((option) => option.anchor !== from)?.anchor ??
    options[0]?.anchor ??
    '';
  return { from, to };
}

export function buildPartOptions(project: ProjectDoc | null): PartOption[] {
  const options: PartOption[] = [{ id: 'supply', label: 'Supply' }];
  if (!project) return options;
  for (const part of project.parts ?? []) {
    const kind = KIND_LABELS[part.kind] ?? part.kind;
    options.push({ id: part.id, label: `${part.name} ${kind}` });
  }
  return options;
}

export function formatPowerMw(mw: number): string {
  if (!Number.isFinite(mw) || Math.abs(mw) < 0.0005) return '0 mW';
  return `${Number(mw.toFixed(3))} mW`;
}
