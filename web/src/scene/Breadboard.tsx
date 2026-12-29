import { RoundedBox } from '@react-three/drei';
import { useLayoutEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import { BB } from './layout';

type Props = {
  position?: [number, number, number];
  rotation?: [number, number, number];
};

const ROW_LIST: number[] = Object.values(BB.rows);

function holePositions(): Array<[number, number]> {
  const out: Array<[number, number]> = [];
  for (let col = 0; col < BB.cols; col += 1) {
    const x = (col - (BB.cols - 1) / 2) * BB.pitch;
    for (const z of ROW_LIST) out.push([x, z]);
  }
  return out;
}

export function Breadboard({ position, rotation }: Props) {
  const holes = useMemo(holePositions, []);
  const holeRef = useRef<THREE.InstancedMesh>(null);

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

  return (
    <group position={position} rotation={rotation}>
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
    </group>
  );
}
