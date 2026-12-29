import { RoundedBox } from '@react-three/drei';
import { ThreeEvent } from '@react-three/fiber';
import { useLayoutEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import {
  BB,
  breadboardHolePositions,
  holeLocal,
  snapHoleFromLocal,
  type Vec3,
} from './layout';
import { useProject } from '../state/project';

type Props = {
  position?: Vec3;
  rotation?: [number, number, number];
};

const RING_COLOR_HOVER = '#e8aa6f';
const RING_COLOR_AGENT = '#68c7b5';
const RING_COLOR_SELECTED = '#e0a33a';

function Ring({ pos, color, radius = 0.13 }: { pos: Vec3; color: string; radius?: number }) {
  return (
    <mesh position={[pos[0], BB.height + 0.012, pos[2]]} rotation={[-Math.PI / 2, 0, 0]}>
      <ringGeometry args={[radius - 0.035, radius, 20]} />
      <meshBasicMaterial color={color} transparent opacity={0.95} depthWrite={false} />
    </mesh>
  );
}

export function Breadboard({ position, rotation }: Props) {
  const holes = useMemo(breadboardHolePositions, []);
  const holeRef = useRef<THREE.InstancedMesh>(null);
  const groupRef = useRef<THREE.Group>(null);
  const hoverAnchor = useProject((state) => state.hoverAnchor);
  const highlight = useProject((state) => state.highlight);
  const circuit = useProject((state) => state.circuit);
  const handleAnchorClick = useProject((state) => state.handleAnchorClick);
  const setHoverAnchor = useProject((state) => state.setHoverAnchor);
  const clearSelection = useProject((state) => state.clearSelection);
  const tool = useProject((state) => state.tool);

  useLayoutEffect(() => {
    const mesh = holeRef.current;
    if (!mesh) return;
    const matrix = new THREE.Matrix4();
    holes.forEach(([x, z], index) => {
      matrix.makeTranslation(x, BB.height + 0.006, z);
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
          if (!anchor.includes(':') && holeLocal(anchor)) ids.push(anchor);
        }
      }
    }
    return ids.map((id) => ({ id, pos: holeLocal(id) })).filter((item): item is { id: string; pos: Vec3 } => item.pos !== null);
  }, [highlight, circuit]);

  const hoverPos = hoverAnchor && !hoverAnchor.id.includes(':') ? holeLocal(hoverAnchor.id) : null;
  const highlightPinHover = hoverAnchor?.id.startsWith('uno-1:');

  const onPointerMove = (event: ThreeEvent<PointerEvent>) => {
    if (!groupRef.current) return;
    const local = groupRef.current.worldToLocal(event.point.clone());
    const snap = snapHoleFromLocal(local.x, local.z);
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
    if (event.delta > 4 || !groupRef.current) return;
    event.stopPropagation();
    const local = groupRef.current.worldToLocal(event.point.clone());
    const snap = snapHoleFromLocal(local.x, local.z);
    if (snap) {
      handleAnchorClick(snap.id);
    } else if (tool === 'select') {
      clearSelection();
    }
  };

  return (
    <group ref={groupRef} position={position} rotation={rotation}>
      <RoundedBox
        args={[16.5, BB.height, 5.5]}
        radius={0.16}
        smoothness={4}
        position={[0, BB.height / 2, 0]}
        castShadow
        receiveShadow
      >
        <meshStandardMaterial color="#e7e2d4" roughness={0.62} metalness={0.02} />
      </RoundedBox>

      <mesh position={[0, BB.height + 0.003, 0]} receiveShadow>
        <boxGeometry args={[15.3, 0.008, 0.56]} />
        <meshStandardMaterial color="#c8c2b1" roughness={0.85} />
      </mesh>

      {[-1, 1].map((side) => (
        <group key={side}>
          <mesh position={[0, BB.height + 0.004, side * 2.16]}>
            <boxGeometry args={[15.2, 0.006, 0.045]} />
            <meshStandardMaterial color="#b3453d" roughness={0.7} />
          </mesh>
          <mesh position={[0, BB.height + 0.004, side * 2.36]}>
            <boxGeometry args={[15.2, 0.006, 0.045]} />
            <meshStandardMaterial color="#3c6fa3" roughness={0.7} />
          </mesh>
        </group>
      ))}

      <instancedMesh ref={holeRef} args={[undefined, undefined, holes.length]} frustumCulled={false}>
        <cylinderGeometry args={[0.072, 0.072, 0.014, 10]} />
        <meshStandardMaterial color="#262b28" roughness={0.95} metalness={0} />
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
        <planeGeometry args={[16.4, 5.4]} />
        <meshBasicMaterial transparent opacity={0} depthWrite={false} />
      </mesh>
    </group>
  );
}
