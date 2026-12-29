import { Html, OrbitControls, RoundedBox } from '@react-three/drei';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { useEffect, useLayoutEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { Breadboard } from './Breadboard';
import { BreadboardParts } from './BreadboardParts';
import { WiresLayer } from './WiresLayer';
import {
  BREADBOARD,
  UNO,
  anchorLabel,
  anchorWorld,
  localBreadboardToWorld,
  unoWorld,
  type Vec3,
} from './layout';
import { makeBenchTexture, makeContactShadowTexture } from './textures';
import { UnoBoard } from './UnoBoard';
import { useProject } from '../state/project';
import type { ProjectDoc } from '../types';

type LabelItem = {
  key: string;
  pos: Vec3;
  text: string;
  tone: 'hover' | 'agent';
};

const FRAME_TARGET = new THREE.Vector3(0.6, -0.15, -0.3);
const ORBIT_TARGET: [number, number, number] = [FRAME_TARGET.x, FRAME_TARGET.y, FRAME_TARGET.z];
const FRAME_DIR = new THREE.Vector3(19, 20, 23).normalize();
const FRAME_MARGIN = 0.86;

const FIT_POINTS: THREE.Vector3[] = (() => {
  const points: THREE.Vector3[] = [];
  for (const lx of [-3.55, 3.55]) {
    for (const lz of [-2.8, 2.8]) {
      for (const ly of [0, 0.95]) {
        const [x, y, z] = unoWorld([lx, ly, lz]);
        points.push(new THREE.Vector3(x, y, z));
      }
    }
  }
  for (const lx of [-8.35, 8.35]) {
    for (const lz of [-2.85, 2.85]) {
      for (const ly of [0, 1.0]) {
        const [x, y, z] = localBreadboardToWorld([lx, ly, lz]);
        points.push(new THREE.Vector3(x, y, z));
      }
    }
  }
  return points;
})();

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

type OrbitLike = {
  target: THREE.Vector3;
  update: () => void;
  addEventListener: (type: string, listener: () => void) => void;
  removeEventListener: (type: string, listener: () => void) => void;
};

function FitCamera() {
  const camera = useThree((state) => state.camera);
  const size = useThree((state) => state.size);
  const controls = useThree((state) => state.controls) as unknown as OrbitLike | null;
  const movedRef = useRef(false);
  const bucketRef = useRef('');

  useEffect(() => {
    if (!controls) return;
    const onStart = () => {
      movedRef.current = true;
    };
    controls.addEventListener('start', onStart);
    return () => controls.removeEventListener('start', onStart);
  }, [controls]);

  useLayoutEffect(() => {
    if (!controls) return;
    const aspect = size.width / Math.max(1, size.height);
    const bucket = aspect > 1.55 ? 'wide' : aspect > 1.1 ? 'mid' : 'narrow';
    if (movedRef.current || bucketRef.current === bucket) return;
    bucketRef.current = bucket;
    const perspective = camera as THREE.PerspectiveCamera;
    const probe = new THREE.PerspectiveCamera(perspective.fov, aspect, perspective.near, perspective.far);
    probe.updateProjectionMatrix();
    const projected = new THREE.Vector3();
    const candidate = new THREE.Vector3();
    let dist = 14;
    for (; dist < 70; dist += 0.5) {
      candidate.copy(FRAME_DIR).multiplyScalar(dist).add(FRAME_TARGET);
      probe.position.copy(candidate);
      probe.lookAt(FRAME_TARGET);
      probe.updateMatrixWorld(true);
      let fits = true;
      for (const point of FIT_POINTS) {
        projected.copy(point).project(probe);
        if (Math.abs(projected.x) > FRAME_MARGIN || Math.abs(projected.y) > FRAME_MARGIN) {
          fits = false;
          break;
        }
      }
      if (fits) break;
    }
    const finalDist = Math.min(58, Math.max(16, dist));
    candidate.copy(FRAME_DIR).multiplyScalar(finalDist).add(FRAME_TARGET);
    camera.position.copy(candidate);
    controls.target.copy(FRAME_TARGET);
    camera.lookAt(FRAME_TARGET);
    controls.update();
  }, [camera, controls, size]);

  return null;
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

function BenchStage() {
  const matTexture = useMemo(makeBenchTexture, []);
  const shadowTexture = useMemo(makeContactShadowTexture, []);

  useEffect(
    () => () => {
      matTexture?.dispose();
      shadowTexture?.dispose();
    },
    [matTexture, shadowTexture],
  );

  return (
    <>
      <RoundedBox
        args={[80, 0.4, 60]}
        radius={0.5}
        smoothness={2}
        position={[0, -0.26, 0]}
        receiveShadow
      >
        <meshStandardMaterial color="#0c1210" roughness={0.94} metalness={0.04} />
      </RoundedBox>

      <RoundedBox
        args={[30, 0.06, 18]}
        radius={0.24}
        smoothness={2}
        position={[0.4, -0.03, -0.4]}
        receiveShadow
      >
        <meshStandardMaterial
          map={matTexture ?? undefined}
          color={matTexture ? '#ffffff' : '#151e1a'}
          roughness={0.96}
          metalness={0.02}
        />
      </RoundedBox>

      {shadowTexture && (
        <>
          <group position={[UNO.position[0], 0, UNO.position[2]]} rotation={[0, UNO.rotationY, 0]}>
            <mesh position={[0, 0.002, 0]} rotation={[-Math.PI / 2, 0, 0]}>
              <planeGeometry args={[9, 7.4]} />
              <meshBasicMaterial
                map={shadowTexture}
                transparent
                opacity={0.62}
                depthWrite={false}
                toneMapped={false}
              />
            </mesh>
          </group>
          <group position={[BREADBOARD.position[0], 0, BREADBOARD.position[2]]} rotation={[0, BREADBOARD.rotationY, 0]}>
            <mesh position={[0, 0.002, 0]} rotation={[-Math.PI / 2, 0, 0]}>
              <planeGeometry args={[19.5, 8.6]} />
              <meshBasicMaterial
                map={shadowTexture}
                transparent
                opacity={0.55}
                depthWrite={false}
                toneMapped={false}
              />
            </mesh>
          </group>
        </>
      )}
    </>
  );
}

function LocalEnvironment() {
  const gl = useThree((state) => state.gl);
  const scene = useThree((state) => state.scene);

  useEffect(() => {
    const pmrem = new THREE.PMREMGenerator(gl);
    const room = new RoomEnvironment();
    const target = pmrem.fromScene(room, 0.04);
    scene.environment = target.texture;
    scene.environmentIntensity = 0.55;
    return () => {
      if (scene.environment === target.texture) scene.environment = null;
      target.dispose();
      pmrem.dispose();
      room.dispose();
    };
  }, [gl, scene]);

  return null;
}

export function Bench() {
  return (
    <Canvas
      shadows
      dpr={[1, 1.5]}
      camera={{ position: [17, 17, 21], fov: 33, near: 0.1, far: 160 }}
      gl={{ antialias: true, alpha: false, powerPreference: 'high-performance' }}
      onPointerMissed={() => {
        const state = useProject.getState();
        if (state.tool === 'select') state.clearSelection();
      }}
    >
      <color attach="background" args={['#0b0f0e']} />
      <fog attach="fog" args={['#0b0f0e', 60, 120]} />

      <ambientLight intensity={0.14} />
      <hemisphereLight args={['#dfe9e2', '#0f1513', 0.5]} />
      <directionalLight
        position={[15, 24, 14]}
        intensity={2.4}
        color="#ffdfb8"
        castShadow
        shadow-mapSize={[1024, 1024]}
        shadow-camera-left={-20}
        shadow-camera-right={20}
        shadow-camera-top={18}
        shadow-camera-bottom={-18}
        shadow-camera-near={2}
        shadow-camera-far={64}
        shadow-bias={-0.0004}
        shadow-normalBias={0.025}
      />
      <directionalLight position={[-18, 11, -12]} intensity={0.62} color="#9fc6dc" />
      <directionalLight position={[-6, 5, 16]} intensity={0.26} color="#d98a54" />

      <LocalEnvironment />

      <BenchStage />
      <UnoBoard position={UNO.position} rotation={[0, UNO.rotationY, 0]} />
      <Breadboard position={BREADBOARD.position} rotation={[0, BREADBOARD.rotationY, 0]} />
      <BreadboardParts />
      <WiresLayer />
      <AnchorLabels />

      <FitCamera />
      <FocusController />
      <OrbitControls
        makeDefault
        enableDamping
        dampingFactor={0.08}
        target={ORBIT_TARGET}
        minDistance={8}
        maxDistance={62}
        minPolarAngle={0.35}
        maxPolarAngle={Math.PI / 2 - 0.04}
      />
    </Canvas>
  );
}
