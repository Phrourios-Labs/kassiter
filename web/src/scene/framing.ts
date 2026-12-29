import * as THREE from 'three';
import {
  BREADBOARD,
  UNO,
  UNO_BOARD,
  UNO_PIN_MAP,
  UNO_PIN_WIRE_Y,
  localBreadboardToWorld,
  unoWorld,
  type UnoPinName,
  type Vec3,
} from './layout';

export const CAMERA_FOV = 33;
export const FRAME_DIR = new THREE.Vector3(19, 30, 23).normalize();
export const FRAME_MARGIN = 0.9;
export const FRAME_MAX_DISTANCE = 165;

const FIT_MIN_DISTANCE = 16;
const UNO_HALF_W = UNO_BOARD.width / 2;
const UNO_HALF_D = UNO_BOARD.depth / 2;
const BB_HALF_W = 8.29;
const BB_HALF_D = 2.79;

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

function buildFramePoints(): THREE.Vector3[] {
  const points: THREE.Vector3[] = [];

  pushFootprint(points, UNO.position, UNO.rotationY, UNO_HALF_W, UNO_HALF_D, 1, 0);
  pushFootprint(points, UNO.position, UNO.rotationY, UNO_HALF_W, UNO_HALF_D, 1, 0.2);
  pushFootprint(points, UNO.position, UNO.rotationY, UNO_HALF_W, UNO_HALF_D, 0.72, 1.12);

  pushFootprint(points, BREADBOARD.position, BREADBOARD.rotationY, BB_HALF_W, BB_HALF_D, 1, 0);
  pushFootprint(points, BREADBOARD.position, BREADBOARD.rotationY, BB_HALF_W, BB_HALF_D, 1, 0.86);
  pushFootprint(points, BREADBOARD.position, BREADBOARD.rotationY, BB_HALF_W, BB_HALF_D, 0.82, 1.38);
  pushFootprint(points, BREADBOARD.position, BREADBOARD.rotationY, BB_HALF_W, BB_HALF_D, 0.45, 1.82);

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
  const bbCorners: Vec3[] = [
    localBreadboardToWorld([-7.6, 1.1, -2.35]),
    localBreadboardToWorld([7.6, 1.1, -2.35]),
    localBreadboardToWorld([-7.6, 1.1, 2.35]),
    localBreadboardToWorld([7.6, 1.1, 2.35]),
  ];
  // Wire arches between an Uno pin and a breadboard hole peak over the gap
  // between the boards.
  for (const pin of unoPins) {
    for (const corner of bbCorners) {
      points.push(new THREE.Vector3((pin[0] + corner[0]) / 2, 1.86, (pin[2] + corner[2]) / 2));
    }
  }

  return points;
}

export const FRAME_POINTS: THREE.Vector3[] = buildFramePoints();

const frameBox = new THREE.Box3().setFromPoints(FRAME_POINTS);
export const FRAME_CENTER: THREE.Vector3 = frameBox.getCenter(new THREE.Vector3());
export const FRAME_TARGET: [number, number, number] = [
  FRAME_CENTER.x,
  FRAME_CENTER.y,
  FRAME_CENTER.z,
];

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

function placeProbe(aspect: number, fov: number, distance: number): void {
  probe.fov = fov;
  probe.aspect = aspect;
  probe.near = 0.1;
  probe.far = 500;
  probe.updateProjectionMatrix();
  tmpPos.copy(FRAME_DIR).multiplyScalar(distance).add(FRAME_CENTER);
  probe.position.copy(tmpPos);
  probe.lookAt(FRAME_CENTER);
  probe.updateMatrixWorld(true);
}

function measure(): void {
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const point of FRAME_POINTS) {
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
  const safeAspect = Number.isFinite(aspect) && aspect > 0.05 ? aspect : 1.5;
  const safeFov = Number.isFinite(fov) && fov > 5 ? fov : CAMERA_FOV;
  const key = `${safeAspect.toFixed(4)}|${safeFov.toFixed(2)}|${margin.toFixed(3)}`;
  const cached = poseCache.get(key);
  if (cached) return cached;

  const limit = margin * 2;
  let lo = FIT_MIN_DISTANCE;
  let hi = FRAME_MAX_DISTANCE;
  placeProbe(safeAspect, safeFov, hi);
  measure();
  if (probeMaxX - probeMinX > limit || probeMaxY - probeMinY > limit) {
    const pose: FramePose = {
      target: FRAME_TARGET,
      distance: hi,
      shiftX: 0,
      shiftY: 0,
    };
    poseCache.set(key, pose);
    return pose;
  }
  for (let i = 0; i < 24; i += 1) {
    const mid = (lo + hi) / 2;
    placeProbe(safeAspect, safeFov, mid);
    measure();
    if (probeMaxX - probeMinX <= limit && probeMaxY - probeMinY <= limit) hi = mid;
    else lo = mid;
  }
  placeProbe(safeAspect, safeFov, hi);
  measure();

  const pose: FramePose = {
    target: FRAME_TARGET,
    distance: hi,
    shiftX: (probeMinX + probeMaxX) / 2,
    shiftY: (probeMinY + probeMaxY) / 2,
  };
  if (poseCache.size > 64) poseCache.clear();
  poseCache.set(key, pose);
  return pose;
}
