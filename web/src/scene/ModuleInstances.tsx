import { RoundedBox } from '@react-three/drei';
import { ThreeEvent, useThree } from '@react-three/fiber';
import { useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import { getModule } from '../modules/catalog';
import {
  MODULE_HEADER_HEIGHT,
  MODULE_PCB_BASE,
  MODULE_PIN_TOP,
  moduleAnchorLabel,
  moduleRotationRad,
  type Vec3,
} from './layout';
import { makeModulePcbTexture, topPlateGeometry } from './textures';
import { isTouchPointer, useSceneProfile } from './device';
import { useProject } from '../state/project';
import type { ModuleDef, ModuleInstance, ModulePin } from '../types';

const HEADER_COLOR = '#161b19';
const PIN_COLOR = '#c9a558';
const RING_HOVER = '#e8aa6f';
const RING_MARK = '#68c7b5';
const RING_SELECTED = '#e0a33a';

type LabelEntry = { texture: THREE.CanvasTexture; aspect: number };
const labelCache = new Map<string, LabelEntry>();

function moduleLabel(text: string): LabelEntry | null {
  if (typeof document === 'undefined') return null;
  const cached = labelCache.get(text);
  if (cached) return cached;
  const fontPx = 40;
  const padX = 16;
  const padY = 8;
  const font = `700 ${fontPx}px ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace`;
  const measure = document.createElement('canvas').getContext('2d');
  if (!measure) return null;
  measure.font = font;
  const W = Math.max(48, Math.ceil(measure.measureText(text).width + padX * 2));
  const H = Math.ceil(fontPx * 1.15 + padY * 2);
  const canvas = document.createElement('canvas');
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  const r = 10;
  ctx.beginPath();
  ctx.moveTo(r, 1);
  ctx.lineTo(W - r, 1);
  ctx.quadraticCurveTo(W - 1, 1, W - 1, r);
  ctx.lineTo(W - 1, H - r);
  ctx.quadraticCurveTo(W - 1, H - 1, W - r, H - 1);
  ctx.lineTo(r, H - 1);
  ctx.quadraticCurveTo(1, H - 1, 1, H - r);
  ctx.lineTo(1, r);
  ctx.quadraticCurveTo(1, 1, r, 1);
  ctx.closePath();
  ctx.fillStyle = 'rgba(10, 14, 12, 0.84)';
  ctx.fill();
  ctx.lineWidth = 2;
  ctx.strokeStyle = 'rgba(147, 161, 155, 0.45)';
  ctx.stroke();
  ctx.font = font;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = 'rgba(236, 240, 232, 0.96)';
  ctx.fillText(text, W / 2, H / 2 + 2);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  texture.needsUpdate = true;
  const entry = { texture, aspect: W / H };
  labelCache.set(text, entry);
  return entry;
}

type PinGroup = { y_mm: number; pins: ModulePin[] };

function pinRows(def: ModuleDef): PinGroup[] {
  const rows = new Map<number, ModulePin[]>();
  for (const pin of def.pins) {
    const key = Math.round(pin.y_mm * 100) / 100;
    const list = rows.get(key);
    if (list) list.push(pin);
    else rows.set(key, [pin]);
  }
  return [...rows.entries()].map(([y_mm, pins]) => ({
    y_mm,
    pins: pins.slice().sort((a, b) => a.x_mm - b.x_mm),
  }));
}

function ModulePinTarget({
  def,
  pin,
  selectedPin,
  hovered,
  marked,
  coarse,
  tapSlop,
  onPick,
  onHover,
}: {
  def: ModuleDef;
  pin: ModulePin;
  selectedPin: boolean;
  hovered: boolean;
  marked: boolean;
  coarse: boolean;
  tapSlop: number;
  onPick: (pinName: string) => void;
  onHover: (active: boolean) => void;
}) {
  const local = modulePinLocalY(def, pin);
  const ring = hovered || marked || selectedPin;
  const ringColor = marked ? RING_MARK : selectedPin ? RING_SELECTED : RING_HOVER;
  return (
    <group>
      {!coarse && (
        <mesh
          position={[local[0], local[1], local[2]]}
          onPointerOver={(event) => {
            if (isTouchPointer(event)) return;
            event.stopPropagation();
            onHover(true);
          }}
          onPointerOut={() => onHover(false)}
          onClick={(event) => {
            if (event.delta > tapSlop) return;
            event.stopPropagation();
            onPick(pin.name);
          }}
        >
          <sphereGeometry args={[0.115, 12, 8]} />
          <meshBasicMaterial transparent opacity={0} depthWrite={false} />
        </mesh>
      )}
      {coarse && (
        <mesh
          position={[local[0], local[1] + 0.02, local[2]]}
          onClick={(event) => {
            if (event.delta > tapSlop) return;
            event.stopPropagation();
            onPick(pin.name);
          }}
        >
          <cylinderGeometry args={[0.11, 0.11, 0.16, 10]} />
          <meshBasicMaterial transparent opacity={0.001} depthWrite={false} />
        </mesh>
      )}
      {ring && (
        <mesh
          position={[local[0], local[1] + 0.07, local[2]]}
          rotation={[-Math.PI / 2, 0, 0]}
        >
          <ringGeometry args={[0.07, 0.125, 18]} />
          <meshBasicMaterial color={ringColor} transparent opacity={0.95} depthWrite={false} />
        </mesh>
      )}
    </group>
  );
}

function modulePinLocalY(def: ModuleDef, pin: ModulePin): [number, number, number] {
  const top = MODULE_PCB_BASE + def.thickness_mm * 0.1;
  return [
    (pin.x_mm - def.width_mm / 2) * 0.1,
    top + MODULE_PIN_TOP,
    (pin.y_mm - def.height_mm / 2) * 0.1,
  ];
}

function ModuleMesh({
  instance,
  def,
  selected,
  selectedPin,
  moduleHighlighted,
}: {
  instance: ModuleInstance;
  def: ModuleDef;
  selected: boolean;
  selectedPin?: string;
  moduleHighlighted: boolean;
}) {
  const groupRef = useRef<THREE.Group>(null);
  const tool = useProject((state) => state.tool);
  const hoverAnchor = useProject((state) => state.hoverAnchor);
  const highlight = useProject((state) => state.highlight);
  const circuit = useProject((state) => state.circuit);
  const selectModule = useProject((state) => state.selectModule);
  const handleAnchorClick = useProject((state) => state.handleAnchorClick);
  const setHoverAnchor = useProject((state) => state.setHoverAnchor);
  const moveModule = useProject((state) => state.moveModule);
  const profile = useSceneProfile();
  const gl = useThree((state) => state.gl);
  const camera = useThree((state) => state.camera);
  const controls = useThree((state) => state.controls) as unknown as
    | { enabled: boolean }
    | null;
  const [dragPos, setDragPos] = useState<Vec3 | null>(null);
  const dragPosRef = useRef<Vec3 | null>(null);
  dragPosRef.current = dragPos;
  const dragRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    grabX: number;
    grabZ: number;
    moved: boolean;
    position: Vec3;
  } | null>(null);

  const width = def.width_mm / 10;
  const depth = def.height_mm / 10;
  const thickness = def.thickness_mm / 10;
  const top = MODULE_PCB_BASE + thickness;
  const texture = useMemo(() => makeModulePcbTexture(def), [def]);
  const topGeometry = useMemo(
    () => topPlateGeometry(width, depth, 0.012, 0.045),
    [width, depth],
  );
  const rows = useMemo(() => pinRows(def), [def]);
  const label = useMemo(() => moduleLabel(def.short_name), [def.short_name]);
  const circuitModule = circuit?.modules?.find((item) => item.module_id === instance.id);

  useEffect(() => () => texture?.dispose(), [texture]);
  useEffect(() => () => topGeometry.dispose(), [topGeometry]);

  const outlineGeometry = useMemo(
    () => new THREE.EdgesGeometry(new THREE.BoxGeometry(width + 0.14, thickness + 0.08, depth + 0.14)),
    [width, thickness, depth],
  );
  useEffect(() => () => outlineGeometry.dispose(), [outlineGeometry]);

  const netAnchors = useMemo(() => {
    if (highlight?.kind !== 'net' || !circuit) return null;
    const net = circuit.nets.find((item) => item.id === highlight.id);
    return new Set(net?.anchors ?? []);
  }, [highlight, circuit]);

  const endDrag = useRef<(() => void) | null>(null);
  useEffect(
    () => () => {
      endDrag.current?.();
    },
    [],
  );

  const startDrag = (event: ThreeEvent<PointerEvent>) => {
    if (tool !== 'select' || event.button !== 0 || event.delta > profile.tapSlop) return;
    if (selected) event.stopPropagation();
    else event.stopPropagation();
    const rect = gl.domElement.getBoundingClientRect();
    const raycaster = new THREE.Raycaster();
    const plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), -instance.position[1]);
    const ndc = new THREE.Vector2(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1,
    );
    raycaster.setFromCamera(ndc, camera);
    const hit = new THREE.Vector3();
    if (!raycaster.ray.intersectPlane(plane, hit)) return;
    dragRef.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      grabX: hit.x - instance.position[0],
      grabZ: hit.z - instance.position[2],
      moved: false,
      position: instance.position,
    };
    if (controls) controls.enabled = false;

    const onMove = (moveEvent: PointerEvent) => {
      const drag = dragRef.current;
      if (!drag || moveEvent.pointerId !== drag.pointerId) return;
      if (
        !drag.moved &&
        Math.hypot(moveEvent.clientX - drag.startX, moveEvent.clientY - drag.startY) < 5
      ) {
        return;
      }
      drag.moved = true;
      const liveRect = gl.domElement.getBoundingClientRect();
      const liveNdc = new THREE.Vector2(
        ((moveEvent.clientX - liveRect.left) / liveRect.width) * 2 - 1,
        -((moveEvent.clientY - liveRect.top) / liveRect.height) * 2 + 1,
      );
      raycaster.setFromCamera(liveNdc, camera);
      if (!raycaster.ray.intersectPlane(plane, hit)) return;
      const next: Vec3 = [hit.x - drag.grabX, 0, hit.z - drag.grabZ];
      dragPosRef.current = next;
      setDragPos(next);
    };
    const onUp = (upEvent: PointerEvent) => {
      const drag = dragRef.current;
      if (!drag || upEvent.pointerId !== drag.pointerId) return;
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onUp);
      if (controls) controls.enabled = true;
      dragRef.current = null;
      endDrag.current = null;
      const finalPos = drag.moved ? dragPosRef.current : null;
      dragPosRef.current = null;
      setDragPos(null);
      if (finalPos) {
        moveModule(instance.id, finalPos);
      } else if (!drag.moved && tool === 'select') {
        selectModule(instance.id);
      }
    };
    dragPosRef.current = null;
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onUp);
    endDrag.current = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onUp);
      if (controls) controls.enabled = true;
      dragRef.current = null;
    };
  };

  const position = dragPos ?? instance.position;
  const rotationY = moduleRotationRad(instance.rotation);
  const prefix = `${instance.id}:`;
  const powered = Boolean(circuitModule?.powered);

  return (
    <group
      ref={groupRef}
      position={[position[0], instance.position[1], position[2]]}
      rotation={[0, rotationY, 0]}
    >
      <RoundedBox
        args={[width, thickness, depth]}
        radius={Math.min(0.03, thickness * 0.4)}
        smoothness={2}
        position={[0, MODULE_PCB_BASE + thickness / 2, 0]}
        castShadow
        receiveShadow
        onClick={(event) => {
          if (tool !== 'select' || event.delta > profile.tapSlop) return;
          event.stopPropagation();
          selectModule(instance.id);
        }}
        onPointerDown={startDrag}
      >
        <meshStandardMaterial color={def.pcb_color} roughness={0.56} metalness={0.06} />
      </RoundedBox>

      <mesh
        position={[0, top + 0.0012, 0]}
        rotation={[-Math.PI / 2, 0, 0]}
        geometry={topGeometry}
        receiveShadow
        raycast={() => null}
      >
        <meshStandardMaterial
          map={texture ?? undefined}
          color={texture ? '#ffffff' : def.pcb_color}
          roughness={0.52}
          metalness={0.05}
        />
      </mesh>

      {rows.map((row) => {
        const minX = Math.min(...row.pins.map((pin) => pin.x_mm));
        const maxX = Math.max(...row.pins.map((pin) => pin.x_mm));
        const midX = (minX + maxX) / 2;
        const widthUnits = Math.max(0.16, (maxX - minX) / 10 + 0.16);
        return (
          <mesh
            key={`row-${row.y_mm}`}
            position={[
              (midX - def.width_mm / 2) * 0.1,
              top + MODULE_HEADER_HEIGHT / 2,
              (row.y_mm - def.height_mm / 2) * 0.1,
            ]}
            castShadow
            raycast={() => null}
          >
            <boxGeometry args={[widthUnits, MODULE_HEADER_HEIGHT, 0.22]} />
            <meshStandardMaterial color={HEADER_COLOR} roughness={0.62} metalness={0.04} />
          </mesh>
        );
      })}

      {def.pins.map((pin) => {
        const lx = (pin.x_mm - def.width_mm / 2) * 0.1;
        const lz = (pin.y_mm - def.height_mm / 2) * 0.1;
        const headY = top + MODULE_HEADER_HEIGHT + (MODULE_PIN_TOP - MODULE_HEADER_HEIGHT) / 2;
        const headH = MODULE_PIN_TOP - MODULE_HEADER_HEIGHT;
        return (
          <mesh
            key={`head-${pin.name}`}
            position={[lx, headY, lz]}
            castShadow
            raycast={() => null}
          >
            <cylinderGeometry args={[0.036, 0.036, Math.max(0.04, headH), 10]} />
            <meshStandardMaterial color={PIN_COLOR} metalness={0.85} roughness={0.32} />
          </mesh>
        );
      })}

      {def.pins.map((pin) => {
        const anchor = `${prefix}${pin.name}`;
        const hovered = hoverAnchor?.id === anchor;
        const marked =
          (highlight?.kind === 'anchor' && highlight.id === anchor) ||
          Boolean(netAnchors && netAnchors.has(anchor));
        return (
          <ModulePinTarget
            key={`target-${pin.name}`}
            def={def}
            pin={pin}
            selectedPin={selected && selectedPin === pin.name}
            hovered={Boolean(hovered)}
            marked={marked}
            coarse={profile.coarse}
            tapSlop={profile.tapSlop}
            onPick={(pinName) => {
              if (tool === 'select') selectModule(instance.id, pinName);
              else handleAnchorClick(anchor);
            }}
            onHover={(active) => {
              if (active) {
                setHoverAnchor({ id: anchor, label: moduleAnchorLabel(def, pin.name) });
              } else if (hoverAnchor?.id === anchor) {
                setHoverAnchor(null);
              }
            }}
          />
        );
      })}

      {powered && (
        <mesh
          position={[width / 2 - 0.22, top + 0.03, -depth / 2 + 0.2]}
          raycast={() => null}
        >
          <sphereGeometry args={[0.045, 8, 6]} />
          <meshStandardMaterial
            color="#6fc49a"
            emissive="#6fc49a"
            emissiveIntensity={1.6}
            roughness={0.4}
          />
        </mesh>
      )}

      {(selected || moduleHighlighted) && (
        <lineSegments
          geometry={outlineGeometry}
          position={[0, MODULE_PCB_BASE + thickness / 2, 0]}
          raycast={() => null}
        >
          <lineBasicMaterial
            color={moduleHighlighted ? RING_MARK : RING_SELECTED}
            transparent
            opacity={0.95}
          />
        </lineSegments>
      )}

      {label && (
        <sprite
          position={[0, top + 0.62, 0]}
          scale={[0.34 * label.aspect, 0.34, 1]}
          renderOrder={12}
          raycast={() => null}
        >
          <spriteMaterial
            map={label.texture}
            transparent
            depthTest={false}
            depthWrite={false}
            toneMapped={false}
          />
        </sprite>
      )}
    </group>
  );
}

export function ModuleInstances() {
  const project = useProject((state) => state.project);
  const selection = useProject((state) => state.selection);
  const highlight = useProject((state) => state.highlight);
  if (!project) return null;
  return (
    <group>
      {project.modules.map((instance) => {
        const def = getModule(instance.template);
        if (!def) return null;
        const selected = selection.kind === 'module' && selection.id === instance.id;
        const moduleHighlighted =
          highlight?.kind === 'module' && highlight.id === instance.id;
        return (
          <ModuleMesh
            key={instance.id}
            instance={instance}
            def={def}
            selected={selected}
            selectedPin={selected && selection.kind === 'module' ? selection.pin : undefined}
            moduleHighlighted={moduleHighlighted}
          />
        );
      })}
    </group>
  );
}
