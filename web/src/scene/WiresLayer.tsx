import { useEffect, useMemo } from 'react';
import { ThreeEvent } from '@react-three/fiber';
import * as THREE from 'three';
import { useProject } from '../state/project';
import { wireColorValue } from '../state/docOps';
import { anchorWorld, type Vec3 } from './layout';
import { useSceneProfile } from './device';
import {
  NEUTRAL_ROUTE,
  buildWireCurve,
  computeWireRoutes,
  wireEndKind,
  type WireEndKind,
  type WireRoute,
} from './wireRoutes';

const WIRE_RADIUS = 0.055;
const SELECTED_RADIUS = 0.068;
const PREVIEW_RADIUS = 0.05;
const TOUCH_HIT_RADIUS = 0.17;

const PLUG_GEOMETRY = {
  housing: new THREE.BoxGeometry(0.15, 0.25, 0.15),
  collar: new THREE.CylinderGeometry(0.078, 0.084, 0.06, 12),
  stub: new THREE.CylinderGeometry(0.026, 0.026, 0.1, 8),
};

const PLUG_OFFSET: Record<WireEndKind, { housing: number; collar: number }> = {
  hole: { housing: 0.155, collar: 0.31 },
  pin: { housing: 0.075, collar: 0.23 },
};

const PLUG_MATERIAL = {
  housing: new THREE.MeshStandardMaterial({ color: '#1a1f1d', roughness: 0.52, metalness: 0.06 }),
  metal: new THREE.MeshStandardMaterial({ color: '#c5cac6', roughness: 0.32, metalness: 0.86 }),
  previewHousing: new THREE.MeshStandardMaterial({
    color: '#1a1f1d',
    roughness: 0.52,
    metalness: 0.06,
    transparent: true,
    opacity: 0.72,
    depthWrite: false,
  }),
  previewMetal: new THREE.MeshStandardMaterial({
    color: '#c5cac6',
    roughness: 0.32,
    metalness: 0.86,
    transparent: true,
    opacity: 0.72,
    depthWrite: false,
  }),
};

const collarCache = new Map<string, THREE.MeshStandardMaterial>();

function collarMaterial(color: string, preview: boolean): THREE.MeshStandardMaterial {
  const key = `${color}|${preview ? 'preview' : 'solid'}`;
  let material = collarCache.get(key);
  if (!material) {
    material = new THREE.MeshStandardMaterial({
      color,
      roughness: 0.4,
      metalness: 0.02,
      transparent: preview,
      opacity: preview ? 0.72 : 1,
      depthWrite: !preview,
    });
    collarCache.set(key, material);
  }
  return material;
}

const tubeCache = new Map<string, THREE.MeshStandardMaterial>();

function tubeMaterial(
  color: string,
  highlighted: boolean,
  selected: boolean,
  preview: boolean,
  opacity: number,
): THREE.MeshStandardMaterial {
  const key = `${color}|${highlighted ? 1 : 0}|${selected ? 1 : 0}|${preview ? 1 : 0}|${opacity.toFixed(2)}`;
  let material = tubeCache.get(key);
  if (!material) {
    const glow = highlighted || selected;
    material = new THREE.MeshStandardMaterial({
      color,
      roughness: 0.34,
      metalness: 0.02,
      emissive: glow ? color : '#000000',
      emissiveIntensity: selected ? 0.7 : highlighted ? 0.45 : 0,
      transparent: preview || opacity < 1,
      opacity,
      depthWrite: !(preview || opacity < 1),
    });
    tubeCache.set(key, material);
  }
  return material;
}

function WirePlug({
  at,
  kind,
  color,
  preview,
}: {
  at: Vec3;
  kind: WireEndKind;
  color: string;
  preview?: boolean;
}) {
  const offset = PLUG_OFFSET[kind];
  return (
    <group position={[at[0], at[1], at[2]]}>
      {kind === 'hole' && (
        <mesh
          geometry={PLUG_GEOMETRY.stub}
          material={preview ? PLUG_MATERIAL.previewMetal : PLUG_MATERIAL.metal}
          position={[0, 0.02, 0]}
        />
      )}
      <mesh
        geometry={PLUG_GEOMETRY.housing}
        material={preview ? PLUG_MATERIAL.previewHousing : PLUG_MATERIAL.housing}
        position={[0, offset.housing, 0]}
        castShadow={!preview}
      />
      <mesh
        geometry={PLUG_GEOMETRY.collar}
        material={collarMaterial(color, Boolean(preview))}
        position={[0, offset.collar, 0]}
      />
    </group>
  );
}

type TubeProps = {
  start: Vec3;
  end: Vec3;
  color: string;
  radius?: number;
  opacity?: number;
  highlighted?: boolean;
  selected?: boolean;
  onClick?: (event: ThreeEvent<MouseEvent>) => void;
  preview?: boolean;
  hitRadius?: number;
  startKind: WireEndKind;
  endKind: WireEndKind;
  route?: WireRoute;
  lowPower: boolean;
};

function WireTube({
  start,
  end,
  color,
  radius = WIRE_RADIUS,
  opacity = 1,
  highlighted,
  selected,
  onClick,
  preview,
  hitRadius = 0,
  startKind,
  endKind,
  route = NEUTRAL_ROUTE,
  lowPower,
}: TubeProps) {
  const sx = start[0];
  const sy = start[1];
  const sz = start[2];
  const ex = end[0];
  const ey = end[1];
  const ez = end[2];
  const span = Math.hypot(ex - sx, ey - sy, ez - sz);
  const lateral = route.lateral;
  const arch = route.arch;
  const fanFrom = route.fanFrom;
  const fanTo = route.fanTo;

  const curve = useMemo(
    () =>
      buildWireCurve(
        [sx, sy, sz],
        [ex, ey, ez],
        startKind,
        endKind,
        { lateral, arch, fanFrom, fanTo },
      ),
    [sx, sy, sz, ex, ey, ez, startKind, endKind, lateral, arch, fanFrom, fanTo],
  );

  const geometry = useMemo(() => {
    const tubular = preview
      ? 18
      : lowPower
        ? span > 6
          ? 22
          : span > 1.6
            ? 16
            : 10
        : span > 6
          ? 36
          : span > 1.6
            ? 26
            : 16;
    const radial = preview ? 5 : lowPower ? 5 : 7;
    return new THREE.TubeGeometry(curve, tubular, radius, radial, false);
  }, [curve, span, radius, preview, lowPower]);

  const hitGeometry = useMemo(() => {
    if (hitRadius <= 0) return null;
    return new THREE.TubeGeometry(curve, lowPower ? 16 : 22, hitRadius, 5, false);
  }, [curve, hitRadius, lowPower]);

  useEffect(() => () => geometry.dispose(), [geometry]);
  useEffect(
    () => () => {
      hitGeometry?.dispose();
    },
    [hitGeometry],
  );

  const material = tubeMaterial(color, Boolean(highlighted), Boolean(selected), Boolean(preview), opacity);

  return (
    <group
      onClick={onClick}
      onPointerOver={(event) => {
        if (onClick) event.stopPropagation();
      }}
    >
      {hitGeometry && (
        <mesh geometry={hitGeometry}>
          <meshBasicMaterial transparent opacity={0} depthWrite={false} />
        </mesh>
      )}
      <mesh geometry={geometry} material={material} castShadow={!preview} receiveShadow={!preview} />
      <WirePlug at={start} kind={startKind} color={color} preview={preview} />
      <WirePlug at={end} kind={endKind} color={color} preview={preview} />
    </group>
  );
}

export function WiresLayer() {
  const project = useProject((state) => state.project);
  const selection = useProject((state) => state.selection);
  const highlight = useProject((state) => state.highlight);
  const circuit = useProject((state) => state.circuit);
  const tool = useProject((state) => state.tool);
  const wireStart = useProject((state) => state.wireStart);
  const hoverAnchor = useProject((state) => state.hoverAnchor);
  const wireColor = useProject((state) => state.wireColor);
  const selectWire = useProject((state) => state.selectWire);
  const profile = useSceneProfile();
  const wireHitRadius = profile.coarse ? TOUCH_HIT_RADIUS : 0;

  const netAnchors = useMemo(() => {
    if (highlight?.kind !== 'net' || !circuit) return null;
    const net = circuit.nets.find((item) => item.id === highlight.id);
    return new Set(net?.anchors ?? []);
  }, [highlight, circuit]);

  const routes = useMemo(() => computeWireRoutes(project?.wires ?? []), [project?.wires]);

  if (!project) return null;

  const previewStart = wireStart ? anchorWorld(wireStart) : null;
  const previewEnd =
    wireStart && hoverAnchor && hoverAnchor.id !== wireStart
      ? anchorWorld(hoverAnchor.id)
      : null;

  return (
    <group>
      {project.wires.map((wire) => {
        const start = anchorWorld(wire.from);
        const end = anchorWorld(wire.to);
        if (!start || !end) return null;
        const selected = selection.kind === 'wire' && selection.id === wire.id;
        const netHighlighted = Boolean(
          netAnchors && (netAnchors.has(wire.from) || netAnchors.has(wire.to)),
        );
        const directHighlighted = highlight?.kind === 'wire' && highlight.id === wire.id;
        const click = (event: ThreeEvent<MouseEvent>) => {
          if (tool !== 'select' || event.delta > profile.tapSlop) return;
          event.stopPropagation();
          selectWire(wire.id);
        };
        return (
          <WireTube
            key={wire.id}
            start={start}
            end={end}
            color={wireColorValue(wire.color)}
            radius={selected ? SELECTED_RADIUS : WIRE_RADIUS}
            highlighted={directHighlighted || netHighlighted}
            selected={selected}
            onClick={click}
            hitRadius={wireHitRadius}
            startKind={wireEndKind(wire.from)}
            endKind={wireEndKind(wire.to)}
            route={routes.get(wire.id) ?? NEUTRAL_ROUTE}
            lowPower={profile.lowPower}
          />
        );
      })}
      {previewStart && previewEnd && wireStart && hoverAnchor && (
        <WireTube
          start={previewStart}
          end={previewEnd}
          color={wireColorValue(wireColor)}
          radius={PREVIEW_RADIUS}
          opacity={0.72}
          preview
          startKind={wireEndKind(wireStart)}
          endKind={wireEndKind(hoverAnchor.id)}
          lowPower={profile.lowPower}
        />
      )}
    </group>
  );
}
