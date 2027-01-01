import { Html, OrbitControls, RoundedBox } from '@react-three/drei';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { useEffect, useLayoutEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { Breadboard } from './Breadboard';
import { BreadboardParts } from './BreadboardParts';
import { ModuleInstances } from './ModuleInstances';
import { WiresLayer } from './WiresLayer';
import { CAMERA_FOV, FRAME_DIR, computeFramePose } from './framing';
import {
  BREADBOARD,
  UNO,
  anchorLabel,
  anchorWorld,
  breadboardSpec,
  projectBoard,
  projectBreadboardSize,
  setActiveScene,
  type Vec3,
} from './layout';
import { ModuleBoard } from './ModuleBoard';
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

const FRAME_FOG_NEAR = 60;
const FRAME_FOG_FAR = 140;
const ORBIT_MAX_DISTANCE_MIN = 62;
const TOUCH_MAP = { ONE: THREE.TOUCH.ROTATE, TWO: THREE.TOUCH.DOLLY_PAN };
const KEY_TARGET: [number, number, number] = [1, 0.5, 3];
const MAT_POSITION: Vec3 = [1, -0.04, 2.5];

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

function modulePoint(project: ProjectDoc | null, id: string): Vec3 | null {
  const module = project?.modules.find((item) => item.id === id);
  if (!module) return null;
  return [module.position[0], 0.35, module.position[2]];
}

function objectPoint(project: ProjectDoc | null, id: string): Vec3 | null {
  const direct = anchorWorld(id);
  if (direct) return direct;
  return partPoint(project, id) ?? wirePoint(project, id) ?? modulePoint(project, id);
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
      } else if (highlight.kind === 'module') {
        pos = modulePoint(project, highlight.id);
        text = highlight.label ?? project?.modules.find((item) => item.id === highlight.id)?.id ?? highlight.id;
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
  const project = useProject((state) => state.project);
  const movedRef = useRef(false);
  const fittedRef = useRef(false);
  const lastAspectRef = useRef<number | null>(null);
  const lastSceneRef = useRef<string | null>(null);
  const shiftRef = useRef({ x: 0, y: 0 });
  const targetVec = useRef(new THREE.Vector3()).current;
  const aspect = size.width / Math.max(1, size.height);
  const fov = (camera as THREE.PerspectiveCamera).fov ?? CAMERA_FOV;
  const sceneKey = useMemo(
    () =>
      JSON.stringify([
        project?.breadboard ?? '600',
        (project?.modules ?? []).map((item) => [
          item.id,
          item.template,
          item.position,
          item.rotation,
        ]),
      ]),
    [project?.breadboard, project?.modules],
  );
  const pose = useMemo(() => computeFramePose(aspect, fov), [aspect, fov, sceneKey]);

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
      const near = pose.distance + 52;
      fog.near = near;
      fog.far = near + 96;
    }
    const last = lastAspectRef.current;
    const aspectChanged = last === null || Math.abs(last - aspect) > 0.001;
    const sceneChanged = lastSceneRef.current !== sceneKey;
    if ((aspectChanged || sceneChanged) && !movedRef.current) {
      shiftRef.current = { x: pose.shiftX, y: pose.shiftY };
    }
    if (controls && !movedRef.current && (aspectChanged || sceneChanged || !fittedRef.current)) {
      targetVec.set(pose.target[0], pose.target[1], pose.target[2]);
      camera.position.copy(FRAME_DIR).multiplyScalar(pose.distance).add(targetVec);
      controls.target.copy(targetVec);
      camera.lookAt(targetVec);
      controls.update();
      fittedRef.current = true;
    }
    lastAspectRef.current = aspect;
    lastSceneRef.current = sceneKey;

    const shift = shiftRef.current;
    const perspective = camera as THREE.PerspectiveCamera;
    perspective.aspect = aspect;
    if (focus || (Math.abs(shift.x) < 1e-4 && Math.abs(shift.y) < 1e-4)) {
      perspective.clearViewOffset();
    } else {
      perspective.setViewOffset(
        size.width,
        size.height,
        (shift.x * size.width) / 2,
        (-shift.y * size.height) / 2,
        size.width,
        size.height,
      );
    }
  }, [aspect, camera, controls, focus, pose, scene, sceneKey, size.height, size.width, targetVec]);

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
  const project = useProject((state) => state.project);
  const aspect = size.width / Math.max(1, size.height);
  const sceneKey = JSON.stringify([
    project?.breadboard ?? '600',
    project?.modules?.length ?? 0,
  ]);
  const fitDistance = useMemo(
    () => computeFramePose(aspect, CAMERA_FOV).distance,
    [aspect, sceneKey],
  );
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
  const rawSize = useProject((state) => state.project?.breadboard);
  const spec = breadboardSpec(projectBreadboardSize({ breadboard: rawSize }));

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
        args={[110, 0.4, 84]}
        radius={0.16}
        smoothness={2}
        position={[0, -0.28, 0]}
        receiveShadow
      >
        <meshStandardMaterial color="#0a0f0e" roughness={0.95} metalness={0.03} />
      </RoundedBox>

      <RoundedBox
        args={[106, 0.08, 79]}
        radius={0.035}
        smoothness={2}
        position={MAT_POSITION}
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
              <planeGeometry args={[8.8, 7.2]} />
              <meshBasicMaterial
                map={shadowTexture}
                transparent
                opacity={0.68}
                depthWrite={false}
                toneMapped={false}
              />
            </mesh>
          </group>
          <group position={[BREADBOARD.position[0], 0, BREADBOARD.position[2]]} rotation={[0, BREADBOARD.rotationY, 0]}>
            <mesh position={[0, 0.002, 0]} rotation={[-Math.PI / 2, 0, 0]}>
              <planeGeometry args={[spec.width + 2.7, spec.depth + 2.7]} />
              <meshBasicMaterial
                map={shadowTexture}
                transparent
                opacity={0.6}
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
    scene.environmentIntensity = 0.42;
    return () => {
      if (scene.environment === target.texture) scene.environment = null;
      target.dispose();
      pmrem.dispose();
      room.dispose();
    };
  }, [gl, scene]);

  return null;
}

function KeyLight({ shadowMap }: { shadowMap: number }) {
  const ref = useRef<THREE.DirectionalLight>(null);
  const scene = useThree((state) => state.scene);

  useEffect(() => {
    const light = ref.current;
    if (!light) return;
    light.target.position.set(KEY_TARGET[0], KEY_TARGET[1], KEY_TARGET[2]);
    light.target.updateMatrixWorld();
    scene.add(light.target);
    const cam = light.shadow.camera;
    cam.left = -15.5;
    cam.right = 15.5;
    cam.top = 14;
    cam.bottom = -14;
    cam.near = 4;
    cam.far = 48;
    cam.updateProjectionMatrix();
    light.shadow.bias = -0.0004;
    light.shadow.normalBias = 0.025;
    light.shadow.radius = 2.5;
    return () => {
      scene.remove(light.target);
    };
  }, [scene]);

  return (
    <directionalLight
      ref={ref}
      position={[15, 24, 15]}
      intensity={2.35}
      color="#ffe4c4"
      castShadow
      shadow-mapSize={[shadowMap, shadowMap]}
    />
  );
}

export function Bench() {
  const profile = useSceneProfile();
  const project = useProject((state) => state.project);
  setActiveScene(project);
  const board = useProject((state) => projectBoard(state.project));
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
      shadows="percentage"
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

      <ambientLight intensity={0.16} />
      <hemisphereLight args={['#e7efe9', '#0c1311', 0.52]} />
      <KeyLight shadowMap={shadowMap} />
      <directionalLight position={[-17, 13, -9]} intensity={0.78} color="#a7c9e2" />

      <LocalEnvironment />

      <BenchStage />
      {board.template === 'arduino-uno-r3' ? (
        <UnoBoard position={UNO.position} rotation={[0, UNO.rotationY, 0]} />
      ) : (
        <ModuleBoard board={board} position={UNO.position} rotation={[0, UNO.rotationY, 0]} />
      )}
      <Breadboard position={BREADBOARD.position} rotation={[0, BREADBOARD.rotationY, 0]} />
      <BreadboardParts />
      <ModuleInstances />
      <WiresLayer />
      <AnchorLabels />

      <FitCamera />
      <FocusController />
      <BenchOrbitControls />
      <PointerHoverGuard />
    </Canvas>
  );
}
