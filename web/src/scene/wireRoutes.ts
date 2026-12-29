import * as THREE from 'three';
import { anchorWorld, type Vec3 } from './layout';

export type WireEndKind = 'hole' | 'pin';

export type WireRoute = {
  lateral: number;
  arch: number;
  fanFrom: number;
  fanTo: number;
};

export const NEUTRAL_ROUTE: WireRoute = { lateral: 0, arch: 0, fanFrom: 0, fanTo: 0 };

/** Height of the connector collar above the anchor point for each end kind. */
export const PLUG_EXIT: Record<WireEndKind, number> = {
  hole: 0.32,
  pin: 0.26,
};

export function wireEndKind(anchor: string): WireEndKind {
  return anchor.includes(':') ? 'pin' : 'hole';
}

export type WireEndpointPair = {
  id: string;
  from: string;
  to: string;
};

function rotateAzimuth(x: number, z: number, delta: number): [number, number] {
  const c = Math.cos(delta);
  const s = Math.sin(delta);
  return [x * c - z * s, x * s + z * c];
}

export function archForSpan(span: number, boost = 0): number {
  const base = Math.min(0.58, Math.max(0.14, 0.12 + span * 0.058));
  return Math.min(0.62, Math.max(0.12, base + boost));
}

export function buildWireCurve(
  start: Vec3,
  end: Vec3,
  startKind: WireEndKind,
  endKind: WireEndKind,
  route: WireRoute = NEUTRAL_ROUTE,
): THREE.CatmullRomCurve3 {
  const sx = start[0];
  const sy = start[1] + PLUG_EXIT[startKind];
  const sz = start[2];
  const ex = end[0];
  const ey = end[1] + PLUG_EXIT[endKind];
  const ez = end[2];

  const dx = ex - sx;
  const dz = ez - sz;
  const spanH = Math.hypot(dx, dz);
  const span = Math.hypot(dx, ey - sy, dz);
  const hx = spanH > 1e-4 ? dx / spanH : 1;
  const hz = spanH > 1e-4 ? dz / spanH : 0;
  const sideX = -hz;
  const sideZ = hx;

  const arch = archForSpan(span, route.arch);
  const stub = 0.1 + arch * 0.28;
  const run = Math.min(span * 0.2, 1.15);
  const lateral = route.lateral;

  const [fx, fz] = rotateAzimuth(hx, hz, route.fanFrom);
  const [tx, tz] = rotateAzimuth(-hx, -hz, route.fanTo);

  const mx = (sx + ex) / 2;
  const my = (sy + ey) / 2;
  const mz = (sz + ez) / 2;

  const points = [
    new THREE.Vector3(sx, sy, sz),
    new THREE.Vector3(
      sx + fx * 0.06 + sideX * lateral * 0.35,
      sy + stub,
      sz + fz * 0.06 + sideZ * lateral * 0.35,
    ),
    new THREE.Vector3(
      mx - hx * run + sideX * lateral,
      my + arch,
      mz - hz * run + sideZ * lateral,
    ),
    new THREE.Vector3(
      mx + hx * run + sideX * lateral,
      my + arch,
      mz + hz * run + sideZ * lateral,
    ),
    new THREE.Vector3(
      ex + tx * 0.06 + sideX * lateral * 0.35,
      ey + stub,
      ez + tz * 0.06 + sideZ * lateral * 0.35,
    ),
    new THREE.Vector3(ex, ey, ez),
  ];
  return new THREE.CatmullRomCurve3(points, false, 'centripetal');
}

const PAIR_ARCH_STAGGER = 0.045;
const FAN_STEP = 0.18;
const FAN_SIDE_STEP = 0.13;

type AnchorIncidence = {
  id: string;
  other: string;
  end: 'from' | 'to';
};

function horizontalSpan(a: string, b: string): number {
  const pa = anchorWorld(a);
  const pb = anchorWorld(b);
  if (!pa || !pb) return 1;
  return Math.hypot(pb[0] - pa[0], pb[2] - pa[2]);
}

export function computeWireRoutes(wires: WireEndpointPair[]): Map<string, WireRoute> {
  const routes = new Map<string, WireRoute>();
  const pairTotals = new Map<string, number>();
  const pairSeen = new Map<string, number>();
  const spans = new Map<string, number>();
  const pairKey = (wire: WireEndpointPair): string =>
    wire.from < wire.to ? `${wire.from}\u0000${wire.to}` : `${wire.to}\u0000${wire.from}`;

  for (const wire of wires) {
    const key = pairKey(wire);
    pairTotals.set(key, (pairTotals.get(key) ?? 0) + 1);
    spans.set(wire.id, horizontalSpan(wire.from, wire.to));
  }

  const byAnchor = new Map<string, AnchorIncidence[]>();
  for (const wire of wires) {
    const fromList = byAnchor.get(wire.from);
    const fromEntry: AnchorIncidence = { id: wire.id, other: wire.to, end: 'from' };
    if (fromList) fromList.push(fromEntry);
    else byAnchor.set(wire.from, [fromEntry]);

    const toList = byAnchor.get(wire.to);
    const toEntry: AnchorIncidence = { id: wire.id, other: wire.from, end: 'to' };
    if (toList) toList.push(toEntry);
    else byAnchor.set(wire.to, [toEntry]);
  }

  const fanFrom = new Map<string, { angle: number; side: number }>();
  const fanTo = new Map<string, { angle: number; side: number }>();
  for (const [anchor, list] of byAnchor) {
    if (list.length < 2) continue;
    const anchorPos = anchorWorld(anchor);
    if (!anchorPos) continue;
    const sorted = list.slice().sort((a, b) => {
      const pa = anchorWorld(a.other);
      const pb = anchorWorld(b.other);
      const aa = pa ? Math.atan2(pa[2] - anchorPos[2], pa[0] - anchorPos[0]) : 0;
      const ab = pb ? Math.atan2(pb[2] - anchorPos[2], pb[0] - anchorPos[0]) : 0;
      if (aa !== ab) return aa - ab;
      if (a.id !== b.id) return a.id < b.id ? -1 : 1;
      return a.end === b.end ? 0 : a.end === 'from' ? -1 : 1;
    });
    sorted.forEach((entry, index) => {
      const centered = index - (sorted.length - 1) / 2;
      const value = { angle: centered * FAN_STEP, side: centered * FAN_SIDE_STEP };
      if (entry.end === 'from') fanFrom.set(entry.id, value);
      else fanTo.set(entry.id, value);
    });
  }

  for (const wire of wires) {
    const key = pairKey(wire);
    const total = pairTotals.get(key) ?? 1;
    const index = pairSeen.get(key) ?? 0;
    pairSeen.set(key, index + 1);
    const centered = index - (total - 1) / 2;
    const span = spans.get(wire.id) ?? 1;
    const pairSpacing = Math.min(0.2, Math.max(0.12, span * 0.03));
    const fromFan = fanFrom.get(wire.id);
    const toFan = fanTo.get(wire.id);
    const fanSide = fromFan ? fromFan.side : toFan ? toFan.side : 0;
    routes.set(wire.id, {
      lateral: centered * pairSpacing + fanSide,
      arch: centered * PAIR_ARCH_STAGGER,
      fanFrom: fromFan?.angle ?? 0,
      fanTo: toFan?.angle ?? 0,
    });
  }

  return routes;
}
