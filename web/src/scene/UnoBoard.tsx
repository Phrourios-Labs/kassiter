import { RoundedBox } from '@react-three/drei';

type Props = {
  position?: [number, number, number];
  rotation?: [number, number, number];
};

const HEADER_PINS = Array.from({ length: 18 }, (_, index) => -1.16 + index * 0.254);
const MOUNT_HOLES: Array<[number, number]> = [
  [-3.05, -1.95],
  [3.05, -1.95],
  [-3.05, 1.95],
  [3.05, 1.95],
];
const ICSP_Z = [-1.22, -0.95, -0.68];

const SMDS: Array<{
  position: [number, number, number];
  size: [number, number, number];
  color: string;
}> = [
  { position: [2.2, 0.21, 0.25], size: [0.32, 0.06, 0.16], color: '#c8c0ad' },
  { position: [2.42, 0.21, 0.55], size: [0.24, 0.06, 0.14], color: '#151817' },
  { position: [2.15, 0.21, 0.92], size: [0.28, 0.06, 0.15], color: '#c8c0ad' },
  { position: [2.5, 0.21, 1.3], size: [0.22, 0.06, 0.13], color: '#151817' },
  { position: [-0.55, 0.21, -1.0], size: [0.3, 0.06, 0.16], color: '#c8c0ad' },
  { position: [-0.2, 0.21, -1.32], size: [0.24, 0.06, 0.14], color: '#151817' },
];

function HeaderPin({ x, z }: { x: number; z: number }) {
  return (
    <mesh position={[x, 0.56, z]} castShadow>
      <boxGeometry args={[0.06, 0.44, 0.06]} />
      <meshStandardMaterial color="#d7aa4e" metalness={0.95} roughness={0.3} />
    </mesh>
  );
}

function Capacitor({ x, z }: { x: number; z: number }) {
  return (
    <group position={[x, 0.45, z]}>
      <mesh castShadow>
        <cylinderGeometry args={[0.27, 0.27, 0.5, 20]} />
        <meshStandardMaterial color="#1b1e20" roughness={0.55} metalness={0.25} />
      </mesh>
      <mesh position={[0, 0.26, 0]}>
        <cylinderGeometry args={[0.245, 0.245, 0.03, 20]} />
        <meshStandardMaterial color="#c4c8c9" metalness={0.85} roughness={0.32} />
      </mesh>
    </group>
  );
}

export function UnoBoard({ position, rotation }: Props) {
  return (
    <group position={position} rotation={rotation}>
      <RoundedBox
        args={[6.86, 0.18, 5.34]}
        radius={0.07}
        smoothness={3}
        position={[0, 0.09, 0]}
        castShadow
        receiveShadow
      >
        <meshStandardMaterial color="#1d6b49" roughness={0.5} metalness={0.12} />
      </RoundedBox>

      {MOUNT_HOLES.map(([x, z]) => (
        <group key={`${x}:${z}`} position={[x, 0.184, z]}>
          <mesh>
            <cylinderGeometry args={[0.16, 0.16, 0.012, 18]} />
            <meshStandardMaterial color="#cfa258" metalness={0.85} roughness={0.35} />
          </mesh>
          <mesh position={[0, 0.004, 0]}>
            <cylinderGeometry args={[0.095, 0.095, 0.016, 16]} />
            <meshStandardMaterial color="#0a0f0d" roughness={0.9} />
          </mesh>
        </group>
      ))}

      <RoundedBox
        args={[4.9, 0.3, 0.26]}
        radius={0.05}
        smoothness={2}
        position={[1.0, 0.33, -2.22]}
        castShadow
      >
        <meshStandardMaterial color="#141816" roughness={0.65} />
      </RoundedBox>
      {HEADER_PINS.map((x) => (
        <HeaderPin key={`top-${x}`} x={x} z={-2.22} />
      ))}

      <RoundedBox
        args={[4.9, 0.3, 0.26]}
        radius={0.05}
        smoothness={2}
        position={[1.0, 0.33, 2.22]}
        castShadow
      >
        <meshStandardMaterial color="#141816" roughness={0.65} />
      </RoundedBox>
      {HEADER_PINS.map((x) => (
        <HeaderPin key={`bottom-${x}`} x={x} z={2.22} />
      ))}

      <RoundedBox
        args={[0.28, 0.28, 0.88]}
        radius={0.05}
        smoothness={2}
        position={[3.08, 0.32, -0.95]}
        castShadow
      >
        <meshStandardMaterial color="#141816" roughness={0.65} />
      </RoundedBox>
      {ICSP_Z.map((z) => (
        <group key={z}>
          <HeaderPin x={3.02} z={z} />
          <HeaderPin x={3.14} z={z} />
        </group>
      ))}

      <RoundedBox
        args={[1.35, 0.68, 1.16]}
        radius={0.05}
        smoothness={2}
        position={[-2.72, 0.52, -1.52]}
        castShadow
      >
        <meshStandardMaterial color="#c6cbce" metalness={0.88} roughness={0.28} />
      </RoundedBox>
      <mesh position={[-3.4, 0.5, -1.52]}>
        <boxGeometry args={[0.04, 0.36, 0.64]} />
        <meshStandardMaterial color="#171b1a" roughness={0.6} />
      </mesh>

      <RoundedBox
        args={[2.05, 0.84, 0.95]}
        radius={0.06}
        smoothness={2}
        position={[-2.38, 0.6, 0.35]}
        castShadow
      >
        <meshStandardMaterial color="#171b1a" roughness={0.62} />
      </RoundedBox>
      <mesh position={[-3.43, 0.58, 0.35]} rotation={[0, 0, Math.PI / 2]}>
        <cylinderGeometry args={[0.27, 0.27, 0.06, 20]} />
        <meshStandardMaterial color="#2c3130" metalness={0.6} roughness={0.4} />
      </mesh>
      <mesh position={[-3.47, 0.58, 0.35]} rotation={[0, 0, Math.PI / 2]}>
        <cylinderGeometry args={[0.11, 0.11, 0.06, 16]} />
        <meshStandardMaterial color="#070909" roughness={0.8} />
      </mesh>

      <RoundedBox
        args={[2.15, 0.2, 0.62]}
        radius={0.04}
        smoothness={2}
        position={[0.45, 0.28, 0.65]}
        castShadow
      >
        <meshStandardMaterial color="#151817" roughness={0.58} />
      </RoundedBox>
      {[-0.41, 0.41].map((dz) => (
        <mesh key={dz} position={[0.45, 0.2, 0.65 + dz]}>
          <boxGeometry args={[2.05, 0.04, 0.08]} />
          <meshStandardMaterial color="#b9bdc0" metalness={0.9} roughness={0.3} />
        </mesh>
      ))}
      <mesh position={[-0.48, 0.383, 0.65]}>
        <cylinderGeometry args={[0.055, 0.055, 0.012, 12]} />
        <meshStandardMaterial color="#3a3f3d" roughness={0.7} />
      </mesh>

      {SMDS.map((smd) => (
        <mesh key={smd.position.join(':')} position={smd.position} castShadow>
          <boxGeometry args={smd.size} />
          <meshStandardMaterial color={smd.color} roughness={0.55} metalness={0.08} />
        </mesh>
      ))}

      <Capacitor x={-0.95} z={0} />
      <Capacitor x={-0.95} z={0.85} />

      <RoundedBox
        args={[0.42, 0.18, 0.42]}
        radius={0.04}
        smoothness={2}
        position={[2.25, 0.27, -1.45]}
        castShadow
      >
        <meshStandardMaterial color="#c4c8c9" metalness={0.85} roughness={0.3} />
      </RoundedBox>
      <mesh position={[2.25, 0.4, -1.45]}>
        <cylinderGeometry args={[0.12, 0.12, 0.12, 16]} />
        <meshStandardMaterial color="#222625" roughness={0.6} />
      </mesh>
    </group>
  );
}
