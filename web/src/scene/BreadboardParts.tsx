import { BREADBOARD, bbLocal } from './layout';

const RESISTOR_COL = 27;
const LED_COL_A = 32;
const LED_COL_B = 33;
const LED_ROW = 'd';

const BAND_COLORS = ['#6f4a2a', '#211c18', '#b43c30', '#c8a64b'];
const BAND_OFFSETS = [-0.18, -0.08, 0.04, 0.14];

function LeadedResistor() {
  const [x] = bbLocal(RESISTOR_COL, 'e');
  const y = 0.94;

  return (
    <group>
      <mesh position={[x, y, 0]} rotation={[Math.PI / 2, 0, 0]} castShadow>
        <cylinderGeometry args={[0.105, 0.105, 0.62, 16]} />
        <meshStandardMaterial color="#d9c397" roughness={0.6} />
      </mesh>

      {BAND_OFFSETS.map((offset, index) => (
        <mesh
          key={offset}
          position={[x, y, offset]}
          rotation={[Math.PI / 2, 0, 0]}
          castShadow
        >
          <cylinderGeometry args={[0.109, 0.109, 0.035, 16]} />
          <meshStandardMaterial color={BAND_COLORS[index]} roughness={0.55} />
        </mesh>
      ))}

      {[-0.54, 0.54].map((z) => (
        <mesh key={z} position={[x, y - 0.03, z]} rotation={[Math.PI / 2, 0, 0]} castShadow>
          <cylinderGeometry args={[0.022, 0.022, 0.46, 8]} />
          <meshStandardMaterial color="#b9bdb8" metalness={0.9} roughness={0.3} />
        </mesh>
      ))}
    </group>
  );
}

function Led() {
  const [x1, , z] = bbLocal(LED_COL_A, LED_ROW);
  const [x2] = bbLocal(LED_COL_B, LED_ROW);
  const x = (x1 + x2) / 2;
  const baseY = 1.26;

  return (
    <group>
      {[x1, x2].map((legX) => (
        <mesh key={legX} position={[legX, 1.05, z]} castShadow>
          <cylinderGeometry args={[0.022, 0.022, 0.36, 8]} />
          <meshStandardMaterial color="#b9bdb8" metalness={0.9} roughness={0.3} />
        </mesh>
      ))}

      <mesh position={[x, baseY - 0.02, z]} castShadow>
        <cylinderGeometry args={[0.13, 0.13, 0.08, 20]} />
        <meshStandardMaterial color="#4b1210" roughness={0.5} />
      </mesh>

      <mesh position={[x, baseY + 0.06, z]} scale={[1, 1.06, 1]} castShadow>
        <sphereGeometry args={[0.14, 22, 16]} />
        <meshStandardMaterial
          color="#c8372e"
          emissive="#4a0a06"
          emissiveIntensity={0.4}
          roughness={0.28}
          metalness={0}
        />
      </mesh>
    </group>
  );
}

export function BreadboardParts() {
  return (
    <group position={BREADBOARD.position} rotation={[0, BREADBOARD.rotationY, 0]}>
      <LeadedResistor />
      <Led />
    </group>
  );
}
