import { RoundedBox } from '@react-three/drei';
import { ThreeEvent } from '@react-three/fiber';
import { useEffect, useLayoutEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import {
  BB,
  breadboardHolePositions,
  breadboardSpec,
  holeLocal,
  normalizeBreadboardSize,
  snapHoleFromLocal,
  type Vec3,
} from './layout';
import { makeBreadboardTexture, topPlateGeometry } from './textures';
import { isTouchPointer, useSceneProfile } from './device';
import { useProject } from '../state/project';

type Props = {
  position?: Vec3;
  rotation?: [number, number, number];
};

const RING_COLOR_HOVER = '#e8aa6f';
const RING_COLOR_AGENT = '#68c7b5';
const RING_COLOR_SELECTED = '#e0a33a';

const BEVEL = 0.14;

function Ring({ pos, color, radius = 0.13 }: { pos: Vec3; color: string; radius?: number }) {
  return (
    <mesh position={[pos[0], BB.height + 0.022, pos[2]]} rotation={[-Math.PI / 2, 0, 0]}>
      <ringGeometry args={[radius - 0.035, radius, 22]} />
      <meshBasicMaterial color={color} transparent opacity={0.95} depthWrite={false} />
    </mesh>
  );
}

export function Breadboard({ position, rotation }: Props) {
  const rawSize = useProject((state) => state.project?.breadboard);
  const size = normalizeBreadboardSize(rawSize);
  const spec = breadboardSpec(size);
  const holes = useMemo(() => breadboardHolePositions(size), [size]);
  const texture = useMemo(() => makeBreadboardTexture(size), [size]);
  const topGeometry = useMemo(
    () => topPlateGeometry(spec.width, spec.depth, BEVEL, 0.03),
    [spec.width, spec.depth],
  );
  const holeRef = useRef<THREE.InstancedMesh>(null);
  const groupRef = useRef<THREE.Group>(null);
  const localPoint = useRef(new THREE.Vector3()).current;
  const profile = useSceneProfile();
  const hoverAnchor = useProject((state) => state.hoverAnchor);
  const highlight = useProject((state) => state.highlight);
  const circuit = useProject((state) => state.circuit);
  const handleAnchorClick = useProject((state) => state.handleAnchorClick);
  const setHoverAnchor = useProject((state) => state.setHoverAnchor);
  const clearSelection = useProject((state) => state.clearSelection);
  const tool = useProject((state) => state.tool);

  useEffect(
    () => () => {
      texture?.dispose();
    },
    [texture],
  );
  useEffect(() => () => topGeometry.dispose(), [topGeometry]);

  useLayoutEffect(() => {
    const mesh = holeRef.current;
    if (!mesh) return;
    const matrix = new THREE.Matrix4();
    holes.forEach(([x, z], index) => {
      matrix.makeTranslation(x, BB.height + 0.007, z);
      mesh.setMatrixAt(index, matrix);
    });
    mesh.instanceMatrix.needsUpdate = true;
    mesh.computeBoundingSphere();
  }, [holes]);

  const highlightHoles = useMemo(() => {
    const ids: string[] = [];
    if (highlight?.kind === 'anchor' && !highlight.id.includes(':')) {
      ids.push(highlight.id);
    } else if (highlight?.kind === 'net' && circuit) {
      const net = circuit.nets.find((item) => item.id === highlight.id);
      if (net) {
        for (const anchor of net.anchors) {
          if (!anchor.includes(':') && holeLocal(anchor, size)) ids.push(anchor);
        }
      }
    }
    return ids
      .map((id) => ({ id, pos: holeLocal(id, size) }))
      .filter((item): item is { id: string; pos: Vec3 } => item.pos !== null);
  }, [highlight, circuit, size]);

  const hoverPos =
    hoverAnchor && !hoverAnchor.id.includes(':') ? holeLocal(hoverAnchor.id, size) : null;
  const highlightPinHover = hoverAnchor?.id.includes(':');

  const onPointerMove = (event: ThreeEvent<PointerEvent>) => {
    if (!groupRef.current || isTouchPointer(event)) return;
    const local = groupRef.current.worldToLocal(localPoint.copy(event.point));
    const snap = snapHoleFromLocal(local.x, local.z, size);
    if (snap) {
      setHoverAnchor({ id: snap.id, label: snap.id });
    } else if (!highlightPinHover) {
      setHoverAnchor(null);
    }
  };

  const onPointerOut = () => {
    if (hoverAnchor && !hoverAnchor.id.includes(':')) setHoverAnchor(null);
  };

  const onClick = (event: ThreeEvent<MouseEvent>) => {
    if (event.delta > profile.tapSlop || !groupRef.current) return;
    event.stopPropagation();
    const local = groupRef.current.worldToLocal(localPoint.copy(event.point));
    const snap = snapHoleFromLocal(local.x, local.z, size);
    if (snap) {
      handleAnchorClick(snap.id);
    } else if (tool === 'select') {
      clearSelection();
    }
  };

  return (
    <group ref={groupRef} position={position} rotation={rotation}>
      <RoundedBox
        args={[spec.width + 0.08, 0.12, spec.depth + 0.08]}
        radius={0.05}
        smoothness={2}
        position={[0, 0.06, 0]}
        castShadow
        receiveShadow
      >
        <meshStandardMaterial color="#cbc4b2" roughness={0.82} metalness={0.02} />
      </RoundedBox>

      <RoundedBox
        args={[spec.width, 0.78, spec.depth]}
        radius={BEVEL}
        smoothness={3}
        position={[0, 0.46, 0]}
        castShadow
        receiveShadow
      >
        <meshStandardMaterial color="#d8d2c1" roughness={0.74} metalness={0.02} />
      </RoundedBox>

      <mesh position={[0, BB.height + 0.002, 0]} rotation={[-Math.PI / 2, 0, 0]} geometry={topGeometry} receiveShadow>
        <meshStandardMaterial
          map={texture ?? undefined}
          color={texture ? '#ffffff' : '#e7e1d2'}
          roughness={0.8}
          metalness={0.02}
        />
      </mesh>

      <instancedMesh ref={holeRef} args={[undefined, undefined, holes.length]} frustumCulled={false}>
        <cylinderGeometry args={[0.062, 0.062, 0.012, 8]} />
        <meshStandardMaterial color="#202523" roughness={0.95} metalness={0.04} />
      </instancedMesh>

      {hoverPos && <Ring pos={hoverPos} color={RING_COLOR_HOVER} radius={0.15} />}
      {highlightHoles.map(({ id, pos }) => (
        <Ring
          key={`hl-${id}`}
          pos={pos}
          color={highlight?.kind === 'net' ? RING_COLOR_AGENT : RING_COLOR_SELECTED}
        />
      ))}

      <mesh
        position={[0, BB.height + 0.02, 0]}
        rotation={[-Math.PI / 2, 0, 0]}
        onPointerMove={onPointerMove}
        onPointerOut={onPointerOut}
        onClick={onClick}
      >
        <planeGeometry args={[spec.width - 0.1, spec.depth - 0.1]} />
        <meshBasicMaterial transparent opacity={0} depthWrite={false} />
      </mesh>
    </group>
  );
}
