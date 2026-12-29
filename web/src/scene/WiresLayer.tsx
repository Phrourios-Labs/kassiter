import { useEffect, useMemo } from 'react';
import { ThreeEvent } from '@react-three/fiber';
import * as THREE from 'three';
import { useProject } from '../state/project';
import { wireColorValue } from '../state/docOps';
import { anchorWorld, type Vec3 } from './layout';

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
};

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
}: TubeProps) {
  const geometry = useMemo(() => {
    const dx = end[0] - start[0];
    const dy = end[1] - start[1];
    const dz = end[2] - start[2];
    const dist = Math.hypot(dx, dy, dz);
    const arch = Math.min(3.2, Math.max(0.33, 0.25 + dist * 0.22));
    const s = new THREE.Vector3(start[0], start[1] + 0.02, start[2]);
    const e = new THREE.Vector3(end[0], end[1] + 0.02, end[2]);
    const up = new THREE.Vector3(0, 1, 0);
    const p1 = s.clone().add(up.clone().multiplyScalar(arch * 0.62));
    const p2 = e.clone().add(up.clone().multiplyScalar(arch * 0.62));
    const mid = s.clone().add(e).multiplyScalar(0.5).add(up.clone().multiplyScalar(arch));
    const curve = new THREE.CatmullRomCurve3([s, p1, mid, p2, e], false, 'centripetal');
    return new THREE.TubeGeometry(curve, 56, radius, 7, false);
  }, [start, end, radius]);

  useEffect(() => () => geometry.dispose(), [geometry]);

  return (
    <mesh
      geometry={geometry}
      castShadow={!preview}
      onClick={onClick}
      onPointerOver={(event) => {
        if (onClick) event.stopPropagation();
      }}
    >
      <meshStandardMaterial
        color={color}
        roughness={0.48}
        metalness={0.03}
        transparent={preview || opacity < 1}
        opacity={opacity}
        emissive={highlighted || selected ? color : '#000000'}
        emissiveIntensity={highlighted || selected ? 0.55 : 0}
        depthWrite={!preview}
      />
    </mesh>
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
          />
        );
      })}
      {previewStart && previewEnd && (
        <WireTube
          start={previewStart}
          end={previewEnd}
          color={wireColorValue(wireColor)}
          radius={0.04}
          opacity={0.72}
          preview
        />
      )}
    </group>
  );
}
