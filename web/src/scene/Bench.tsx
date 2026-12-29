import { OrbitControls, RoundedBox } from '@react-three/drei';
import { Canvas } from '@react-three/fiber';
import { Breadboard } from './Breadboard';
import { BreadboardParts } from './BreadboardParts';
import { Jumpers } from './Jumpers';
import { BREADBOARD, UNO } from './layout';
import { UnoBoard } from './UnoBoard';

export function Bench() {
  return (
    <Canvas
      shadows
      dpr={[1, 2]}
      camera={{ position: [21, 15, 23], fov: 33, near: 0.1, far: 200 }}
      gl={{ antialias: true, alpha: true, powerPreference: 'high-performance' }}
    >
      <ambientLight intensity={0.35} />
      <hemisphereLight args={['#e7efe8', '#1a2320', 0.65]} />
      <directionalLight
        position={[15, 26, 12]}
        intensity={2.3}
        color="#fff1de"
        castShadow
        shadow-mapSize={[2048, 2048]}
        shadow-camera-left={-24}
        shadow-camera-right={24}
        shadow-camera-top={24}
        shadow-camera-bottom={-24}
        shadow-camera-near={1}
        shadow-camera-far={80}
        shadow-bias={-0.0004}
      />
      <directionalLight position={[-14, 9, -12]} intensity={0.75} color="#ffcf9e" />

      <group>
        <RoundedBox
          args={[38, 0.32, 25]}
          radius={0.45}
          smoothness={4}
          position={[0, -0.16, 0]}
          receiveShadow
        >
          <meshStandardMaterial color="#14201c" roughness={0.95} metalness={0.04} />
        </RoundedBox>

        <UnoBoard position={UNO.position} rotation={[0, UNO.rotationY, 0]} />
        <Breadboard position={BREADBOARD.position} rotation={[0, BREADBOARD.rotationY, 0]} />
        <BreadboardParts />
        <Jumpers />
      </group>

      <OrbitControls
        makeDefault
        enableDamping
        dampingFactor={0.08}
        target={[0, 0.5, 0]}
        minDistance={10}
        maxDistance={52}
        minPolarAngle={0.35}
        maxPolarAngle={Math.PI / 2 - 0.04}
      />
    </Canvas>
  );
}
