import { RoundedBox } from '@react-three/drei';
import { useEffect, useLayoutEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import { BoardPins } from './BoardPins';
import { isEsp32Board, isNanoBoard, isS3Board, MODULE_SOCKET_HEIGHT, type BoardDef } from './layout';
import { makeModuleTexture, moduleOutlineShape, moduleTopGeometry } from './textures';
import { useProject } from '../state/project';

type Props = {
  board: BoardDef;
  position?: [number, number, number];
  rotation?: [number, number, number];
};

function Metal({ color = '#c3c8ca' }: { color?: string }) {
  return <meshStandardMaterial color={color} metalness={0.82} roughness={0.32} />;
}

function Button({ x, z, y, cap }: { x: number; z: number; y: number; cap: string }) {
  return (
    <group position={[x, y, z]}>
      <mesh position={[0, 0.08, 0]} castShadow>
        <boxGeometry args={[0.34, 0.16, 0.3]} />
        <Metal />
      </mesh>
      <mesh position={[0, 0.19, 0]} castShadow>
        <cylinderGeometry args={[0.08, 0.08, 0.07, 20]} />
        <meshStandardMaterial color={cap} roughness={0.5} />
      </mesh>
    </group>
  );
}

function Chip({ x, z, y, size }: { x: number; z: number; y: number; size: number }) {
  return (
    <RoundedBox args={[size, 0.09, size]} radius={0.012} smoothness={2} position={[x, y + 0.046, z]} castShadow>
      <meshStandardMaterial color="#111516" roughness={0.55} />
    </RoundedBox>
  );
}

/** Micro USB socket on the left edge. */
function MicroUsb({ board }: { board: BoardDef }) {
  return (
    <group position={[-board.width / 2 + 0.16, board.top, 0]}>
      <RoundedBox args={[0.58, 0.27, 0.76]} radius={0.05} smoothness={2} position={[0, 0.135, 0]} castShadow>
        <Metal />
      </RoundedBox>
      <mesh position={[-0.291, 0.14, 0]}>
        <boxGeometry args={[0.008, 0.15, 0.58]} />
        <meshStandardMaterial color="#0b0e0e" roughness={0.8} />
      </mesh>
    </group>
  );
}

function PicoParts({ board }: { board: BoardDef }) {
  return (
    <>
      <Chip x={0.12} z={0} y={board.top} size={0.7} />
      <Chip x={-0.85} z={0.1} y={board.top} size={0.32} />
      <Button x={-1.35} z={-0.32} y={board.top} cap="#e8e6dc" />
    </>
  );
}

/** The radio module hangs over the right board edge, as on the real board. */
function Esp32Parts({ board }: { board: BoardDef }) {
  const y = board.top;
  return (
    <>
      <mesh position={[1.76, y + 0.04, 0]} castShadow>
        <boxGeometry args={[2.55, 0.08, 1.8]} />
        <meshStandardMaterial color="#101413" roughness={0.6} />
      </mesh>
      <RoundedBox args={[1.76, 0.23, 1.58]} radius={0.03} smoothness={2} position={[1.45, y + 0.19, 0]} castShadow>
        <Metal color="#b9bfc0" />
      </RoundedBox>
      {[-0.6, -0.36, -0.12, 0.12, 0.36, 0.6].map((z) => (
        <mesh key={z} position={[2.68, y + 0.083, z]}>
          <boxGeometry args={[0.48, 0.006, 0.05]} />
          <Metal color="#c49a48" />
        </mesh>
      ))}
      <Chip x={-0.7} z={0} y={y} size={0.48} />
      <Button x={-1.72} z={-0.72} y={y} cap="#1c2224" />
      <Button x={-1.72} z={0.72} y={y} cap="#1c2224" />
    </>
  );
}

function SmallS3Parts({ board }: { board: BoardDef }) {
  return (
    <>
      <Chip x={0.12} z={0} y={board.top} size={Math.min(0.62, board.width * 0.34)} />
      <Chip x={-0.55} z={0.18} y={board.top} size={0.28} />
    </>
  );
}

/** A two-row board drawn from its pin file: sockets, labels and main parts. */
export function ModuleBoard({ board, position, rotation }: Props) {
  const texture = useMemo(() => makeModuleTexture(board), [board]);
  const topGeometry = useMemo(() => moduleTopGeometry(board), [board]);
  const boardGeometry = useMemo(
    () =>
      new THREE.ExtrudeGeometry(moduleOutlineShape(board), {
        depth: board.top,
        bevelEnabled: false,
        curveSegments: 20,
      }),
    [board],
  );
  const contactRef = useRef<THREE.InstancedMesh>(null);
  const holeRef = useRef<THREE.InstancedMesh>(null);
  const benchOn = useProject((state) => Boolean(state.project?.bench.power));

  useEffect(
    () => () => {
      texture?.dispose();
      topGeometry.dispose();
      boardGeometry.dispose();
    },
    [texture, topGeometry, boardGeometry],
  );

  useLayoutEffect(() => {
    const matrix = new THREE.Matrix4();
    [contactRef.current, holeRef.current].forEach((mesh, layer) => {
      if (!mesh) return;
      board.pins.forEach((pin, index) => {
        mesh.setMatrixAt(index, matrix.makeTranslation(pin.x, board.wireY + 0.001 + layer * 0.002, pin.z));
      });
      mesh.instanceMatrix.needsUpdate = true;
      mesh.computeBoundingSphere();
    });
  }, [board]);

  const esp32 = isEsp32Board(board.template);
  const s3 = isS3Board(board.template);
  const nano = isNanoBoard(board.template);
  const dark = esp32 || s3;
  return (
    <group position={position} rotation={rotation}>
      <mesh geometry={boardGeometry} rotation={[-Math.PI / 2, 0, 0]} castShadow receiveShadow>
        <meshStandardMaterial color={dark ? '#0f1413' : nano ? '#1c5b9c' : '#17583c'} roughness={0.52} metalness={0.08} />
      </mesh>
      <mesh
        position={[0, board.top + 0.0014, 0]}
        rotation={[-Math.PI / 2, 0, 0]}
        geometry={topGeometry}
        receiveShadow
      >
        <meshStandardMaterial map={texture ?? undefined} roughness={0.5} metalness={0.08} />
      </mesh>

      {(['top', 'bottom'] as const).map((side) => {
        const row = board.pins.filter((pin) => pin.side === side);
        const centre = (row[0].x + row[row.length - 1].x) / 2;
        return (
          <mesh
            key={side}
            position={[centre, board.top + MODULE_SOCKET_HEIGHT / 2, row[0].z]}
            castShadow
            receiveShadow
          >
            <boxGeometry args={[row.length * 0.254, MODULE_SOCKET_HEIGHT, 0.25]} />
            <meshStandardMaterial color="#1b201e" roughness={0.6} metalness={0.04} />
          </mesh>
        );
      })}
      <instancedMesh ref={contactRef} args={[undefined, undefined, board.pins.length]}>
        <boxGeometry args={[0.13, 0.002, 0.13]} />
        <meshStandardMaterial color="#c49a48" metalness={0.8} roughness={0.38} />
      </instancedMesh>
      <instancedMesh ref={holeRef} args={[undefined, undefined, board.pins.length]}>
        <boxGeometry args={[0.085, 0.002, 0.085]} />
        <meshStandardMaterial color="#030404" roughness={1} />
      </instancedMesh>

      <MicroUsb board={board} />
      {esp32 ? (
        <Esp32Parts board={board} />
      ) : s3 ? (
        board.width < 3 ? <SmallS3Parts board={board} /> : <Esp32Parts board={board} />
      ) : (
        <PicoParts board={board} />
      )}
      {(esp32 || (s3 && board.width >= 3)) && (
        <mesh position={[-1.2, board.top + 0.04, 0.62]}>
          <boxGeometry args={[0.16, 0.06, 0.09]} />
          <meshStandardMaterial
            color="#d9483b"
            emissive="#d9483b"
            emissiveIntensity={benchOn ? 1.6 : 0.02}
            roughness={0.3}
          />
        </mesh>
      )}

      <BoardPins board={board} />
    </group>
  );
}
