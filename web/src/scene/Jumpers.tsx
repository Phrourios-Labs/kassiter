import { useEffect, useMemo } from 'react';
import * as THREE from 'three';
import { bbWorld, unoWorld, type Vec3 } from './layout';

type JumperSpec = {
  color: string;
  points: Vec3[];
};

const JUMPERS: JumperSpec[] = [
  {
    color: '#cf4c3e',
    points: [
      unoWorld([2.18, 0.84, 2.22]),
      [-5.25, 2.55, -1.35],
      [-1.05, 3.05, 0.0],
      bbWorld(24, 'a', 0.93),
    ],
  },
  {
    color: '#232826',
    points: [
      unoWorld([1.72, 0.84, 2.22]),
      [-5.95, 2.15, -1.35],
      [-1.3, 2.5, 0.15],
      bbWorld(26, 'a', 0.93),
    ],
  },
  {
    color: '#dfa63d',
    points: [
      unoWorld([1.26, 0.84, 2.22]),
      [-6.3, 2.9, -1.2],
      [-1.5, 3.45, 0.3],
      bbWorld(28, 'b', 0.93),
    ],
  },
  {
    color: '#41876a',
    points: [
      unoWorld([0.8, 0.84, 2.22]),
      [-6.65, 2.45, -1.05],
      [-1.6, 2.85, 0.45],
      bbWorld(30, 'a', 0.93),
    ],
  },
];

function Jumper({ color, points }: JumperSpec) {
  const geometry = useMemo(() => {
    const curve = new THREE.CatmullRomCurve3(
      points.map(([x, y, z]) => new THREE.Vector3(x, y, z)),
      false,
      'centripetal',
    );
    return new THREE.TubeGeometry(curve, 72, 0.043, 7, false);
  }, [points]);

  useEffect(() => () => geometry.dispose(), [geometry]);

  return (
    <mesh geometry={geometry} castShadow>
      <meshStandardMaterial color={color} roughness={0.48} metalness={0.03} />
    </mesh>
  );
}

export function Jumpers() {
  return (
    <group>
      {JUMPERS.map((jumper) => (
        <Jumper key={jumper.color} {...jumper} />
      ))}
    </group>
  );
}
