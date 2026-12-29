import { Html, OrbitControls, RoundedBox } from '@react-three/drei';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { useEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import { Breadboard } from './Breadboard';
import { BreadboardParts } from './BreadboardParts';
import { WiresLayer } from './WiresLayer';
import {
  BREADBOARD,
  UNO,
  anchorLabel,
  anchorWorld,
  type Vec3,
} from './layout';
import { UnoBoard } from './UnoBoard';
import { useProject } from '../state/project';
import type { ProjectDoc } from '../types';

type LabelItem = {
  key: string;
  pos: Vec3;
  text: string;
  tone: 'hover' | 'agent';
};

function midpoint(a: Vec3, b: Vec3): Vec3 {
  return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2];
}

function partPoint(project: ProjectDoc | null, partId: string): Vec3 | null {
  const part = project?.parts.find((item) => item.id === partId);
  if (!part) return null;
  const points = Object.values(part.pins)
    .map((anchor) => anchorWorld(anchor))
    .filter((point): point is Vec3 => point !== null);
  if (points.length < 2) return points[0] ?? null;
  return midpoint(points[0], points[1]);
}

function wirePoint(project: ProjectDoc | null, wireId: string): Vec3 | null {
  const wire = project?.wires.find((item) => item.id === wireId);
  if (!wire) return null;
  const a = anchorWorld(wire.from);
  const b = anchorWorld(wire.to);
  if (!a || !b) return a ?? b ?? null;
  return midpoint(a, b);
}

function objectPoint(project: ProjectDoc | null, id: string): Vec3 | null {
  const direct = anchorWorld(id);
  if (direct) return direct;
  return partPoint(project, id) ?? wirePoint(project, id);
}

function AnchorLabels() {
  const hoverAnchor = useProject((state) => state.hoverAnchor);
  const highlight = useProject((state) => state.highlight);
  const focus = useProject((state) => state.focus);
  const project = useProject((state) => state.project);
  const circuit = useProject((state) => state.circuit);

  const items = useMemo(() => {
    const out: LabelItem[] = [];
    if (hoverAnchor) {
      const pos = anchorWorld(hoverAnchor.id);
      if (pos) {
        out.push({
          key: `hover-${hoverAnchor.id}`,
          pos,
          text: hoverAnchor.id.includes(':') ? `pin ${hoverAnchor.label}` : `hole ${hoverAnchor.label}`,
          tone: 'hover',
        });
      }
    }
    if (highlight) {
      let pos: Vec3 | null = null;
      let text = highlight.label ?? highlight.id;
      if (highlight.kind === 'anchor') {
        pos = anchorWorld(highlight.id);
        if (!highlight.label) text = `pin ${anchorLabel(highlight.id)}`;
      } else if (highlight.kind === 'part') {
        pos = partPoint(project, highlight.id);
        text = highlight.label ?? project?.parts.find((part) => part.id === highlight.id)?.name ?? highlight.id;
      } else if (highlight.kind === 'wire') {
        pos = wirePoint(project, highlight.id);
      } else if (highlight.kind === 'net' && circuit) {
        const net = circuit.nets.find((item) => item.id === highlight.id);
        const point = net?.anchors.map((anchor) => anchorWorld(anchor)).find((item) => item !== null);
        pos = point ?? null;
      }
      if (pos) out.push({ key: `highlight-${highlight.kind}-${highlight.id}`, pos, text, tone: 'agent' });
    }
    if (focus) {
      const pos = objectPoint(project, focus.id);
      if (pos) {
        out.push({
          key: `focus-${focus.id}`,
          pos,
          text: focus.label ?? anchorLabel(focus.id),
          tone: 'agent',
        });
      }
    }
    return out;
  }, [hoverAnchor, highlight, focus, project, circuit]);

  return (
    <>
      {items.map((item) => (
        <Html
          key={item.key}
          position={[item.pos[0], item.pos[1] + 0.32, item.pos[2]]}
          center
          zIndexRange={[20, 0]}
          style={{ pointerEvents: 'none' }}
        >
          <div className={`bench-label bench-label-${item.tone}`}>{item.text}</div>
        </Html>
      ))}
    </>
  );
}

function FocusController() {
  const focus = useProject((state) => state.focus);
  const controls = useThree((state) => state.controls) as unknown as
    | { target: THREE.Vector3; update: () => void }
    | null;
  const targetRef = useRef<THREE.Vector3 | null>(null);

  useEffect(() => {
    if (!focus) {
      targetRef.current = null;
      return;
    }
    const project = useProject.getState().project;
    const pos = objectPoint(project, focus.id);
    targetRef.current = pos ? new THREE.Vector3(pos[0], Math.max(0.3, pos[1] - 0.15), pos[2]) : null;
  }, [focus]);

  useFrame((_, delta) => {
    const target = targetRef.current;
    if (!target || !controls) return;
    const step = Math.min(1, delta * 4.5);
    controls.target.lerp(target, step);
    if (controls.target.distanceTo(target) < 0.02) {
      controls.target.copy(target);
      targetRef.current = null;
    }
    controls.update();
  });

  return null;
}

export function Bench() {
  return (
    <Canvas
      shadows
      dpr={[1, 2]}
      camera={{ position: [21, 15, 23], fov: 33, near: 0.1, far: 200 }}
      gl={{ antialias: true, alpha: true, powerPreference: 'high-performance' }}
      onPointerMissed={() => {
        const state = useProject.getState();
        if (state.tool === 'select') state.clearSelection();
      }}
    >
      <ambientLight intensity={0.35} />
      <hemisphereLight args={['#e7efe8', '#1a2320', 0.65]} />
      <directionalLight
        position={[15, 26, 12]}
        intensity={2.3}
        color="#fff1de"
        castShadow
        shadow-mapSize={[2048, 2048]}
        shadow-camera-left={-24}
        shadow-camera-right={24}
        shadow-camera-top={24}
        shadow-camera-bottom={-24}
        shadow-camera-near={1}
        shadow-camera-far={80}
        shadow-bias={-0.0004}
      />
      <directionalLight position={[-14, 9, -12]} intensity={0.75} color="#ffcf9e" />

      <group>
        <RoundedBox
          args={[38, 0.32, 25]}
          radius={0.45}
          smoothness={4}
          position={[0, -0.16, 0]}
          receiveShadow
        >
          <meshStandardMaterial color="#14201c" roughness={0.95} metalness={0.04} />
        </RoundedBox>

        <UnoBoard position={UNO.position} rotation={[0, UNO.rotationY, 0]} />
        <Breadboard position={BREADBOARD.position} rotation={[0, BREADBOARD.rotationY, 0]} />
        <BreadboardParts />
        <WiresLayer />
        <AnchorLabels />
      </group>

      <FocusController />
      <OrbitControls
        makeDefault
        enableDamping
        dampingFactor={0.08}
        target={[0, 0.5, 0]}
        minDistance={10}
        maxDistance={52}
        minPolarAngle={0.35}
        maxPolarAngle={Math.PI / 2 - 0.04}
      />
    </Canvas>
  );
}
