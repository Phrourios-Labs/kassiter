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
import { useSceneProfile } from './device';
import { useProject } from '../state/project';
import type { ProjectDoc } from '../types';

type LabelItem = {
  key: string;
  pos: Vec3;
  text: string;
  tone: 'hover' | 'agent';
};

const CAMERA_FOV = 33;
const FRAME_TARGET = new THREE.Vector3(0.6, -0.15, -0.3);
const ORBIT_TARGET: [number, number, number] = [FRAME_TARGET.x, FRAME_TARGET.y, FRAME_TARGET.z];
const FRAME_DIR = new THREE.Vector3(19, 20, 23).normalize();
const FRAME_MARGIN = 0.86;
const FRAME_FOG_NEAR = 60;
const FRAME_FOG_FAR = 120;
const FIT_MIN_DISTANCE = 16;
const FIT_MAX_DISTANCE = 132;
const ORBIT_MAX_DISTANCE_MIN = 62;
const TOUCH_MAP = { ONE: THREE.TOUCH.ROTATE, TWO: THREE.TOUCH.DOLLY_PAN };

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

const fitProbe = new THREE.PerspectiveCamera(CAMERA_FOV, 1, 0.1, 220);
const fitCandidate = new THREE.Vector3();
const fitProjected = new THREE.Vector3();

function fitDistanceForAspect(aspect: number, fov: number): number {
  if (!Number.isFinite(aspect) || aspect <= 0) return 41;
  fitProbe.fov = fov;
  fitProbe.aspect = aspect;
  fitProbe.near = 0.1;
  fitProbe.far = 220;
  fitProbe.updateProjectionMatrix();
  const fits = (dist: number): boolean => {
    fitCandidate.copy(FRAME_DIR).multiplyScalar(dist).add(FRAME_TARGET);
    fitProbe.position.copy(fitCandidate);
    fitProbe.lookAt(FRAME_TARGET);
    fitProbe.updateMatrixWorld(true);
    for (const point of FIT_POINTS) {
      fitProjected.copy(point).project(fitProbe);
      if (Math.abs(fitProjected.x) > FRAME_MARGIN || Math.abs(fitProjected.y) > FRAME_MARGIN) {
        return false;
      }
    }
    return true;
  };
  let lo = 12;
  let hi = FIT_MAX_DISTANCE;
  if (!fits(hi)) return hi;
  for (let i = 0; i < 22; i += 1) {
    const mid = (lo + hi) / 2;
    if (fits(mid)) hi = mid;
    else lo = mid;
  }
  return Math.max(FIT_MIN_DISTANCE, hi);
}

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
  const scene = useThree((state) => state.scene);
  const controls = useThree((state) => state.controls) as unknown as OrbitLike | null;
  const focus = useProject((state) => state.focus);
  const movedRef = useRef(false);
  const lastRef = useRef<{ bucket: string; aspect: number } | null>(null);
  const aspect = size.width / Math.max(1, size.height);
  const fov = (camera as THREE.PerspectiveCamera).fov ?? CAMERA_FOV;
  const fitDistance = useMemo(() => fitDistanceForAspect(aspect, fov), [aspect, fov]);

  useEffect(() => {
    if (!controls) return;
    const onStart = () => {
      movedRef.current = true;
    };
    controls.addEventListener('start', onStart);
    return () => controls.removeEventListener('start', onStart);
  }, [controls]);

  useEffect(() => {
    if (focus) movedRef.current = true;
  }, [focus]);

  useLayoutEffect(() => {
    const fog = scene.fog;
    if (fog instanceof THREE.Fog) {
      const near = fitDistance > 48 ? fitDistance + 24 : FRAME_FOG_NEAR;
      fog.near = near;
      fog.far = near > FRAME_FOG_NEAR ? near + 55 : FRAME_FOG_FAR;
    }
    if (!controls) return;
    const bucket = aspect > 1.55 ? 'wide' : aspect > 1.1 ? 'mid' : 'narrow';
    const last = lastRef.current;
    if (last && last.bucket === bucket && Math.abs(last.aspect - aspect) <= 0.001) return;
    lastRef.current = { bucket, aspect };
    if (movedRef.current) return;
    fitCandidate.copy(FRAME_DIR).multiplyScalar(fitDistance).add(FRAME_TARGET);
    camera.position.copy(fitCandidate);
    controls.target.copy(FRAME_TARGET);
    camera.lookAt(FRAME_TARGET);
    controls.update();
  }, [aspect, camera, controls, fitDistance, scene]);

  return null;
}

function PointerHoverGuard() {
  const gl = useThree((state) => state.gl);

  useEffect(() => {
    const element = gl.domElement;
    const clearTouchHover = (event: PointerEvent) => {
      if (event.pointerType !== 'touch') return;
      const state = useProject.getState();
      if (state.hoverAnchor) state.setHoverAnchor(null);
    };
    const clearHover = () => {
      const state = useProject.getState();
      if (state.hoverAnchor) state.setHoverAnchor(null);
    };
    element.addEventListener('pointerdown', clearTouchHover);
    element.addEventListener('pointerup', clearTouchHover);
    element.addEventListener('pointercancel', clearHover);
    element.addEventListener('pointerleave', clearHover);
    return () => {
      element.removeEventListener('pointerdown', clearTouchHover);
      element.removeEventListener('pointerup', clearTouchHover);
      element.removeEventListener('pointercancel', clearHover);
      element.removeEventListener('pointerleave', clearHover);
    };
  }, [gl]);

  return null;
}

function BenchOrbitControls() {
  const profile = useSceneProfile();
  const size = useThree((state) => state.size);
  const aspect = size.width / Math.max(1, size.height);
  const fitDistance = useMemo(() => fitDistanceForAspect(aspect, CAMERA_FOV), [aspect]);
  const maxDistance = Math.max(ORBIT_MAX_DISTANCE_MIN, Math.ceil(fitDistance * 1.25));
  return (
    <OrbitControls
      makeDefault
      enableDamping
      dampingFactor={profile.coarse ? 0.11 : 0.08}
      rotateSpeed={profile.coarse ? 0.72 : 1}
      zoomSpeed={profile.coarse ? 0.84 : 1}
      panSpeed={profile.coarse ? 0.7 : 1}
      touches={TOUCH_MAP}
      screenSpacePanning
      target={ORBIT_TARGET}
      minDistance={profile.coarse ? 9 : 8}
      maxDistance={maxDistance}
      minPolarAngle={0.35}
      maxPolarAngle={Math.PI / 2 - 0.04}
    />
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
  const profile = useSceneProfile();
  const dpr = useMemo<[number, number]>(
    () => (profile.lowPower ? [1, 1.2] : [1, 1.5]),
    [profile.lowPower],
  );
  const gl = useMemo(
    () => ({ antialias: true, alpha: false, powerPreference: 'high-performance' as const }),
    [],
  );
  const shadowMap = profile.lowPower ? 512 : 1024;
  return (
    <Canvas
      shadows={profile.lowPower ? 'percentage' : 'soft'}
      dpr={dpr}
      camera={{ position: [17, 17, 21], fov: CAMERA_FOV, near: 0.1, far: 220 }}
      gl={gl}
      onPointerMissed={() => {
        const state = useProject.getState();
        if (state.tool === 'select') state.clearSelection();
      }}
    >
      <color attach="background" args={['#0b0f0e']} />
      <fog attach="fog" args={['#0b0f0e', FRAME_FOG_NEAR, FRAME_FOG_FAR]} />

      <ambientLight intensity={0.14} />
      <hemisphereLight args={['#dfe9e2', '#0f1513', 0.5]} />
      <directionalLight
        position={[15, 24, 14]}
        intensity={2.4}
        color="#ffdfb8"
        castShadow
        shadow-mapSize={[shadowMap, shadowMap]}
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
      <BenchOrbitControls />
      <PointerHoverGuard />
    </Canvas>
  );
}
