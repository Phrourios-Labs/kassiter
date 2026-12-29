import { useEffect, useMemo } from 'react';
import { ThreeEvent } from '@react-three/fiber';
import * as THREE from 'three';
import { useProject } from '../state/project';
import { wireColorValue } from '../state/docOps';
import { anchorWorld, type Vec3 } from './layout';

type EndKind = 'hole' | 'pin';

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
  startKind?: EndKind;
  endKind?: EndKind;
};

const END_LIFT = 0.16;

function bowValue(start: Vec3, end: Vec3): number {
  const raw = Math.sin(
    start[0] * 12.9898 + start[2] * 78.233 + end[0] * 37.719 + end[2] * 43.123,
  ) * 43758.5453;
  return (raw - Math.floor(raw)) * 2 - 1;
}

function WirePlug({
  at,
  kind,
  color,
  preview,
}: {
  at: Vec3;
  kind: EndKind;
  color: string;
  preview?: boolean;
}) {
  const materialProps = {
    transparent: Boolean(preview),
    opacity: preview ? 0.72 : 1,
    depthWrite: !preview,
  };
  if (kind === 'pin') {
    return (
      <group position={[at[0], at[1], at[2]]}>
        <mesh position={[0, 0.08, 0]} castShadow={!preview}>
          <boxGeometry args={[0.14, 0.16, 0.14]} />
          <meshStandardMaterial color="#161b19" roughness={0.55} metalness={0.08} {...materialProps} />
        </mesh>
        <mesh position={[0, 0.165, 0]}>
          <boxGeometry args={[0.1, 0.02, 0.1]} />
          <meshStandardMaterial color={color} roughness={0.5} metalness={0.02} {...materialProps} />
        </mesh>
      </group>
    );
  }
  return (
    <group position={[at[0], at[1], at[2]]}>
      <mesh position={[0, 0.045, 0]} castShadow={!preview}>
        <cylinderGeometry args={[0.03, 0.026, 0.09, 8]} />
        <meshStandardMaterial color="#b9bdb8" metalness={0.88} roughness={0.3} {...materialProps} />
      </mesh>
      <mesh position={[0, 0.125, 0]} castShadow={!preview}>
        <cylinderGeometry args={[0.052, 0.056, 0.095, 10]} />
        <meshStandardMaterial color={color} roughness={0.44} metalness={0.02} {...materialProps} />
      </mesh>
    </group>
  );
}

function WireTube({
  start,
  end,
  color,
  radius = 0.042,
  opacity = 1,
  highlighted,
  selected,
  onClick,
  preview,
  startKind,
  endKind,
}: TubeProps) {
  const geometry = useMemo(() => {
    const dx = end[0] - start[0];
    const dy = end[1] - start[1];
    const dz = end[2] - start[2];
    const dist = Math.hypot(dx, dy, dz);
    const arch = Math.min(2.2, Math.max(0.26, 0.18 + dist * 0.16));
    const s = new THREE.Vector3(start[0], start[1] + END_LIFT, start[2]);
    const e = new THREE.Vector3(end[0], end[1] + END_LIFT, end[2]);
    const up = new THREE.Vector3(0, 1, 0);
    const side = new THREE.Vector3(-dz, 0, dx);
    if (side.lengthSq() > 1e-6) side.normalize();
    const bow = dist > 1.4 ? bowValue(start, end) * Math.min(0.42, dist * 0.04) : 0;
    const mid = s.clone().add(e).multiplyScalar(0.5).add(up.clone().multiplyScalar(arch)).add(side.clone().multiplyScalar(bow));
    const p1 = s.clone().add(up.clone().multiplyScalar(arch * 0.62)).add(side.clone().multiplyScalar(bow * 0.25));
    const p2 = e.clone().add(up.clone().multiplyScalar(arch * 0.62)).add(side.clone().multiplyScalar(bow * 0.25));
    const curve = new THREE.CatmullRomCurve3([s, p1, mid, p2, e], false, 'centripetal');
    const segments = preview ? 24 : dist > 6 ? 44 : dist > 1.6 ? 32 : 22;
    const radial = preview ? 5 : 6;
    return new THREE.TubeGeometry(curve, segments, radius, radial, false);
  }, [start, end, radius, preview]);

  useEffect(() => () => geometry.dispose(), [geometry]);

  return (
    <group onClick={onClick} onPointerOver={(event) => { if (onClick) event.stopPropagation(); }}>
      <mesh geometry={geometry} castShadow={!preview} receiveShadow={!preview}>
        <meshStandardMaterial
          color={color}
          roughness={0.44}
          metalness={0.02}
          transparent={preview || opacity < 1}
          opacity={opacity}
          emissive={highlighted || selected ? color : '#000000'}
          emissiveIntensity={highlighted || selected ? 0.55 : 0}
          depthWrite={!preview}
        />
      </mesh>
      {startKind && <WirePlug at={start} kind={startKind} color={color} preview={preview} />}
      {endKind && <WirePlug at={end} kind={endKind} color={color} preview={preview} />}
    </group>
  );
}

function endKind(anchor: string): EndKind {
  return anchor.includes(':') ? 'pin' : 'hole';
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

  const netAnchors = useMemo(() => {
    if (highlight?.kind !== 'net' || !circuit) return null;
    const net = circuit.nets.find((item) => item.id === highlight.id);
    return new Set(net?.anchors ?? []);
  }, [highlight, circuit]);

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
          if (tool !== 'select' || event.delta > 4) return;
          event.stopPropagation();
          selectWire(wire.id);
        };
        return (
          <WireTube
            key={wire.id}
            start={start}
            end={end}
            color={wireColorValue(wire.color)}
            radius={selected ? 0.052 : 0.042}
            highlighted={directHighlighted || netHighlighted}
            selected={selected}
            onClick={click}
            startKind={endKind(wire.from)}
            endKind={endKind(wire.to)}
          />
        );
      })}
      {previewStart && previewEnd && wireStart && hoverAnchor && (
        <WireTube
          start={previewStart}
          end={previewEnd}
          color={wireColorValue(wireColor)}
          radius={0.04}
          opacity={0.72}
          preview
          startKind={endKind(wireStart)}
          endKind={endKind(hoverAnchor.id)}
        />
      )}
    </group>
  );
}
