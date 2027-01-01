import * as THREE from 'three';
import { getModule } from '../modules/catalog';
import {
  BREADBOARD,
  UNO,
  UNO_BOARD,
  UNO_PIN_MAP,
  UNO_PIN_WIRE_Y,
  activeBreadboardSize,
  activeProjectModules,
  breadboardSpec,
  localBreadboardToWorld,
  unoWorld,
  type UnoPinName,
  type Vec3,
} from './layout';
import type { BreadboardSize, ModuleInstance } from '../types';

export const CAMERA_FOV = 33;
export const FRAME_DIR = new THREE.Vector3(19, 30, 23).normalize();
export const FRAME_MARGIN = 0.9;
export const FRAME_MAX_DISTANCE = 165;

const FIT_MIN_DISTANCE = 16;
const UNO_HALF_W = UNO_BOARD.width / 2;
const UNO_HALF_D = UNO_BOARD.depth / 2;
const BB_HALF_W = 8.29;
const BB_HALF_D = 2.79;

export function sceneSignature(
  size: BreadboardSize = activeBreadboardSize(),
  modules: ModuleInstance[] = activeProjectModules(),
): string {
  const modulePart = modules
    .map((item) => `${item.id}@${item.template}:${item.position.join(',')}#${item.rotation}`)
    .join(';');
  return `${size}|${modulePart}`;
}

function pushFootprint(
  points: THREE.Vector3[],
  position: Vec3,
  rotationY: number,
  halfW: number,
  halfD: number,
  scale: number,
  y: number,
): void {
  const c = Math.cos(rotationY);
  const s = Math.sin(rotationY);
  for (const sx of [-1, 1]) {
    for (const sz of [-1, 1]) {
      const lx = sx * halfW * scale;
      const lz = sz * halfD * scale;
      points.push(
        new THREE.Vector3(
          position[0] + lx * c + lz * s,
          position[1] + y,
          position[2] - lx * s + lz * c,
        ),
      );
    }
  }
}

function buildFramePoints(
  size: BreadboardSize = activeBreadboardSize(),
  modules: ModuleInstance[] = activeProjectModules(),
): THREE.Vector3[] {
  const points: THREE.Vector3[] = [];
  const spec = breadboardSpec(size);
  const bbHalfW = spec.size === '600' ? BB_HALF_W : spec.width / 2 + 0.04;
  const bbHalfD = spec.size === '600' ? BB_HALF_D : spec.depth / 2 + 0.04;

  pushFootprint(points, UNO.position, UNO.rotationY, UNO_HALF_W, UNO_HALF_D, 1, 0);
  pushFootprint(points, UNO.position, UNO.rotationY, UNO_HALF_W, UNO_HALF_D, 1, 0.2);
  pushFootprint(points, UNO.position, UNO.rotationY, UNO_HALF_W, UNO_HALF_D, 0.72, 1.12);

  pushFootprint(points, BREADBOARD.position, BREADBOARD.rotationY, bbHalfW, bbHalfD, 1, 0);
  pushFootprint(points, BREADBOARD.position, BREADBOARD.rotationY, bbHalfW, bbHalfD, 1, 0.86);
  pushFootprint(points, BREADBOARD.position, BREADBOARD.rotationY, bbHalfW, bbHalfD, 0.82, 1.38);
  pushFootprint(points, BREADBOARD.position, BREADBOARD.rotationY, bbHalfW, bbHalfD, 0.45, 1.82);

  // The USB socket sticks out past the left board edge.
  const usbX = UNO_BOARD.usb.x_min_mm * UNO_BOARD.mm;
  const usbZ = -UNO_BOARD.usb.y_mm * UNO_BOARD.mm;
  for (const side of [-0.6, 0.6]) {
    points.push(new THREE.Vector3(...unoWorld([usbX, 1.3, usbZ + side])));
  }

  const cornerPins: UnoPinName[] = ['SCL', 'D0', 'NC', 'A5'];
  const unoPins: Vec3[] = cornerPins.map((name) => {
    const pin = UNO_PIN_MAP[name];
    return unoWorld([pin.x, UNO_PIN_WIRE_Y + 0.3, pin.z]);
  });
  for (const pin of unoPins) points.push(new THREE.Vector3(...pin));
  const bbEdge = Math.max(1.0, spec.width / 2 - 0.65);
  const bbCorners: Vec3[] = [
    localBreadboardToWorld([-bbEdge, 1.1, -2.35]),
    localBreadboardToWorld([bbEdge, 1.1, -2.35]),
    localBreadboardToWorld([-bbEdge, 1.1, 2.35]),
    localBreadboardToWorld([bbEdge, 1.1, 2.35]),
  ];
  // Wire arches between an Uno pin and a breadboard hole peak over the gap
  // between the boards.
  for (const pin of unoPins) {
    for (const corner of bbCorners) {
      points.push(new THREE.Vector3((pin[0] + corner[0]) / 2, 1.86, (pin[2] + corner[2]) / 2));
    }
  }

  for (const module of modules) {
    const def = getModule(module.template);
    if (!def) continue;
    const rotation =
      module.rotation === 90 || module.rotation === 270
        ? { halfW: def.height_mm / 20, halfD: def.width_mm / 20 }
        : { halfW: def.width_mm / 20, halfD: def.height_mm / 20 };
    const angle = (-module.rotation * Math.PI) / 180;
    pushFootprint(
      points,
      module.position,
      angle,
      rotation.halfW + 0.35,
      rotation.halfD + 0.35,
      1,
      0,
    );
    pushFootprint(
      points,
      module.position,
      angle,
      rotation.halfW + 0.35,
      rotation.halfD + 0.35,
      1,
      0.95,
    );
  }
  return points;
}

export const FRAME_POINTS: THREE.Vector3[] = buildFramePoints();

export type FramePose = {
  target: [number, number, number];
  distance: number;
  shiftX: number;
  shiftY: number;
};

const probe = new THREE.PerspectiveCamera(CAMERA_FOV, 1, 0.1, 500);
const tmpPos = new THREE.Vector3();
const tmpProj = new THREE.Vector3();
let probeMinX = 0;
let probeMaxX = 0;
let probeMinY = 0;
let probeMaxY = 0;

const poseCache = new Map<string, FramePose>();
const poseCacheBase = new Map<string, FramePose>();

type SceneFrame = {
  key: string;
  points: THREE.Vector3[];
  center: THREE.Vector3;
  target: [number, number, number];
};

let cachedScene: SceneFrame | null = null;

function currentScene(): SceneFrame {
  const size = activeBreadboardSize();
  const modules = activeProjectModules();
  const key = sceneSignature(size, modules);
  if (cachedScene && cachedScene.key === key) return cachedScene;
  const points = buildFramePoints(size, modules);
  const box = new THREE.Box3().setFromPoints(points);
  const center = box.getCenter(new THREE.Vector3());
  cachedScene = {
    key,
    points,
    center,
    target: [center.x, center.y, center.z],
  };
  poseCacheBase.clear();
  return cachedScene;
}

function placeProbe(
  scene: SceneFrame,
  aspect: number,
  fov: number,
  distance: number,
): void {
  probe.fov = fov;
  probe.aspect = aspect;
  probe.near = 0.1;
  probe.far = 500;
  probe.updateProjectionMatrix();
  tmpPos.copy(FRAME_DIR).multiplyScalar(distance).add(scene.center);
  probe.position.copy(tmpPos);
  probe.lookAt(scene.center);
  probe.updateMatrixWorld(true);
}

function measure(points: THREE.Vector3[]): void {
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const point of points) {
    tmpProj.copy(point).project(probe);
    if (tmpProj.x < minX) minX = tmpProj.x;
    if (tmpProj.x > maxX) maxX = tmpProj.x;
    if (tmpProj.y < minY) minY = tmpProj.y;
    if (tmpProj.y > maxY) maxY = tmpProj.y;
  }
  probeMinX = minX;
  probeMaxX = maxX;
  probeMinY = minY;
  probeMaxY = maxY;
}

export function computeFramePose(
  aspect: number,
  fov: number = CAMERA_FOV,
  margin: number = FRAME_MARGIN,
): FramePose {
  const scene = currentScene();
  const safeAspect = Number.isFinite(aspect) && aspect > 0.05 ? aspect : 1.5;
  const safeFov = Number.isFinite(fov) && fov > 5 ? fov : CAMERA_FOV;
  const key = `${scene.key}|${safeAspect.toFixed(4)}|${safeFov.toFixed(2)}|${margin.toFixed(3)}`;
  const cached = poseCache.get(key) ?? poseCacheBase.get(key);
  if (cached) return cached;

  const limit = margin * 2;
  let lo = FIT_MIN_DISTANCE;
  let hi = FRAME_MAX_DISTANCE;
  placeProbe(scene, safeAspect, safeFov, hi);
  measure(scene.points);
  if (probeMaxX - probeMinX > limit || probeMaxY - probeMinY > limit) {
    const pose: FramePose = {
      target: scene.target,
      distance: hi,
      shiftX: 0,
      shiftY: 0,
    };
    poseCacheBase.set(key, pose);
    return pose;
  }
  for (let i = 0; i < 24; i += 1) {
    const mid = (lo + hi) / 2;
    placeProbe(scene, safeAspect, safeFov, mid);
    measure(scene.points);
    if (probeMaxX - probeMinX <= limit && probeMaxY - probeMinY <= limit) hi = mid;
    else lo = mid;
  }
  placeProbe(scene, safeAspect, safeFov, hi);
  measure(scene.points);

  const pose: FramePose = {
    target: scene.target,
    distance: hi,
    shiftX: (probeMinX + probeMaxX) / 2,
    shiftY: (probeMinY + probeMaxY) / 2,
  };
  if (poseCache.size > 64) poseCache.clear();
  poseCache.set(key, pose);
  poseCacheBase.set(key, pose);
  return pose;
}
