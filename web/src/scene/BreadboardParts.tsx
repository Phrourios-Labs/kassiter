import { RoundedBox } from '@react-three/drei';
import { ThreeEvent } from '@react-three/fiber';
import { useMemo } from 'react';
import * as THREE from 'three';
import type { LedColor, Part, ResistorPart, LedPart, ButtonPart } from '../types';
import { useProject } from '../state/project';
import { BB, anchorWorld, type Vec3 } from './layout';
import { useSceneProfile } from './device';

const LEAD_COLOR = '#b9bdb8';
const BODY_COLOR = '#d9c397';

const LED_COLORS: Record<LedColor, string> = {
  red: '#d94b3d',
  yellow: '#e6c24d',
  green: '#4fbf7a',
  blue: '#4d86e0',
  white: '#e8e6dc',
};

const BAND_COLORS: Record<number, string> = {
  0: '#1b1b1b',
  1: '#5a3a20',
  2: '#b23a30',
  3: '#cc6a26',
  4: '#d9b944',
  5: '#2f7d4f',
  6: '#2f5da8',
  7: '#6a4396',
  8: '#8a9094',
  9: '#e9e5da',
};

const GOLD_BAND = '#c9a24a';

const PREFIXES = ['', 'k', 'M'];

function formatOhms(value: number): string {
  let scaled = value;
  let power = 0;
  while (scaled >= 1000 && power < PREFIXES.length - 1) {
    scaled /= 1000;
    power += 1;
  }
  const rendered = Number.isInteger(scaled) ? String(scaled) : scaled.toFixed(1);
  return `${rendered} ${PREFIXES[power]}Ω`;
}

function resistorBands(value: number): string[] {
  const digits = String(Math.round(value));
  let first: number;
  let second: number;
  let multiplier: number;
  if (digits.length === 1) {
    first = Number(digits);
    second = 0;
    multiplier = 0;
  } else if (digits.length === 2) {
    first = Number(digits[0]);
    second = Number(digits[1]);
    multiplier = 0;
  } else {
    first = Number(digits[0]);
    second = Number(digits[1]);
    multiplier = Math.min(9, digits.length - 2);
  }
  return [
    BAND_COLORS[first] ?? BAND_COLORS[0],
    BAND_COLORS[second] ?? BAND_COLORS[0],
    BAND_COLORS[multiplier] ?? BAND_COLORS[0],
    GOLD_BAND,
  ];
}

function Lead({
  x,
  y,
  length,
  vertical,
}: {
  x: number;
  y?: number;
  length: number;
  vertical?: boolean;
}) {
  if (length <= 0.005) return null;
  if (vertical) {
    return (
      <mesh position={[x, length / 2, 0]} castShadow>
        <cylinderGeometry args={[0.02, 0.02, length, 8]} />
        <meshStandardMaterial color={LEAD_COLOR} metalness={0.92} roughness={0.28} />
      </mesh>
    );
  }
  return (
    <mesh position={[x, y ?? 0, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
      <cylinderGeometry args={[0.02, 0.02, length, 8]} />
      <meshStandardMaterial color={LEAD_COLOR} metalness={0.92} roughness={0.28} />
    </mesh>
  );
}

function LeadCorner({ x, y }: { x: number; y: number }) {
  return (
    <mesh position={[x, y, 0]}>
      <sphereGeometry args={[0.021, 8, 6]} />
      <meshStandardMaterial color={LEAD_COLOR} metalness={0.92} roughness={0.28} />
    </mesh>
  );
}

function Resistor({ part, span }: { part: ResistorPart; span: number }) {
  const bands = useMemo(() => resistorBands(part.value), [part.value]);
  const half = span / 2;
  const bodyHalf = 0.32;
  const leadFrom = bodyHalf;
  const leadTo = half;
  const horizLength = Math.max(0, leadTo - leadFrom);
  const horizCenter = (leadFrom + leadTo) / 2;
  const bandX = [-0.19, -0.11, -0.03, 0.17];
  return (
    <group>
      {[-1, 1].map((side) => (
        <group key={side}>
          <Lead x={side * half} length={0.21} vertical />
          <Lead x={side * horizCenter} y={0.21} length={horizLength} />
          <LeadCorner x={side * half} y={0.21} />
        </group>
      ))}
      <mesh position={[0, 0.21, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
        <capsuleGeometry args={[0.1, 0.44, 4, 14]} />
        <meshStandardMaterial color={BODY_COLOR} roughness={0.68} metalness={0.02} />
      </mesh>
      {bands.map((color, index) => (
        <mesh
          key={`${index}-${color}`}
          position={[bandX[index], 0.21, 0]}
          rotation={[0, 0, Math.PI / 2]}
          castShadow
        >
          <cylinderGeometry args={[0.103, 0.103, 0.036, 14]} />
          <meshStandardMaterial color={color} roughness={0.5} />
        </mesh>
      ))}
    </group>
  );
}

function Led({
  part,
  span,
  lit,
  currentMa,
}: {
  part: LedPart;
  span: number;
  lit: boolean;
  currentMa: number;
}) {
  const half = span / 2;
  const lens = LED_COLORS[part.color];
  const darkLens = useMemo(() => new THREE.Color(lens).multiplyScalar(0.42).getStyle(), [lens]);
  const intensity = lit ? Math.min(3.2, 1.0 + currentMa / 9) : 0.03;
  const leadY = 0.255;
  const horizLength = Math.max(0, half - 0.09);
  return (
    <group>
      {[-1, 1].map((side) => (
        <group key={side}>
          <Lead x={side * half} length={leadY} vertical />
          <Lead x={side * (0.09 + horizLength / 2)} y={leadY} length={horizLength} />
          <LeadCorner x={side * half} y={leadY} />
        </group>
      ))}
      <mesh position={[0, 0.268, 0]} castShadow>
        <cylinderGeometry args={[0.145, 0.145, 0.03, 20]} />
        <meshStandardMaterial
          color={lens}
          emissive={lens}
          emissiveIntensity={intensity}
          roughness={0.22}
          metalness={0}
        />
      </mesh>
      <mesh position={[0, 0.318, 0]} castShadow>
        <cylinderGeometry args={[0.122, 0.13, 0.07, 20]} />
        <meshStandardMaterial
          color={lens}
          emissive={lens}
          emissiveIntensity={intensity}
          roughness={0.2}
          metalness={0}
        />
      </mesh>
      <mesh position={[0, 0.353, 0]} scale={[1, 1.05, 1]} castShadow>
        <sphereGeometry args={[0.122, 20, 10, 0, Math.PI * 2, 0, Math.PI / 2]} />
        <meshStandardMaterial
          color={lens}
          emissive={lens}
          emissiveIntensity={intensity}
          roughness={0.18}
          metalness={0}
        />
      </mesh>
      <mesh position={[0.126, 0.31, 0]}>
        <boxGeometry args={[0.016, 0.115, 0.15]} />
        <meshStandardMaterial color={darkLens} roughness={0.4} />
      </mesh>
      {lit && (
        <>
          <mesh position={[0, 0.378, 0]} scale={[1.3, 1.35, 1.3]}>
            <sphereGeometry args={[0.135, 14, 10]} />
            <meshBasicMaterial
              color={lens}
              transparent
              opacity={Math.min(0.28, 0.08 + currentMa / 65)}
              blending={THREE.AdditiveBlending}
              depthWrite={false}
            />
          </mesh>
          <mesh position={[0, 0.378, 0]}>
            <sphereGeometry args={[0.26, 16, 12]} />
            <meshBasicMaterial
              color={lens}
              transparent
              opacity={Math.min(0.12, 0.03 + currentMa / 150)}
              blending={THREE.AdditiveBlending}
              depthWrite={false}
            />
          </mesh>
          <pointLight position={[0, 0.45, 0]} color={lens} intensity={1.5} distance={2.2} decay={2} />
        </>
      )}
    </group>
  );
}

function ButtonPartMesh({ part, span }: { part: ButtonPart; span: number }) {
  const half = span / 2;
  const bodyWidth = 0.5;
  const bodyDepth = 0.44;
  const leadY = 0.12;
  const horizLength = Math.max(0, half - bodyWidth / 2);
  const horizCenter = bodyWidth / 2 + horizLength / 2;
  const plungerY = part.pressed ? 0.305 : 0.34;
  const capY = part.pressed ? 0.358 : 0.393;
  return (
    <group>
      {[-1, 1].map((side) => (
        <group key={side}>
          <mesh position={[side * half, 0.065, 0]} castShadow>
            <boxGeometry args={[0.028, 0.13, 0.11]} />
            <meshStandardMaterial color={LEAD_COLOR} metalness={0.9} roughness={0.3} />
          </mesh>
          {horizLength > 0.005 && (
            <mesh position={[side * horizCenter, leadY, 0]} castShadow>
              <boxGeometry args={[horizLength, 0.026, 0.11]} />
              <meshStandardMaterial color={LEAD_COLOR} metalness={0.9} roughness={0.3} />
            </mesh>
          )}
        </group>
      ))}
      <RoundedBox
        args={[bodyWidth, 0.22, bodyDepth]}
        radius={0.03}
        smoothness={2}
        position={[0, 0.16, 0]}
        castShadow
      >
        <meshStandardMaterial color="#1a1f1d" roughness={0.58} metalness={0.08} />
      </RoundedBox>
      <RoundedBox
        args={[bodyWidth + 0.02, 0.028, bodyDepth + 0.02]}
        radius={0.012}
        smoothness={2}
        position={[0, 0.276, 0]}
        castShadow
      >
        <meshStandardMaterial color="#b6babb" roughness={0.34} metalness={0.82} />
      </RoundedBox>
      <mesh position={[0, plungerY, 0]} castShadow>
        <cylinderGeometry args={[0.112, 0.12, 0.1, 18]} />
        <meshStandardMaterial color={part.pressed ? '#2c3431' : '#3d4642'} roughness={0.5} />
      </mesh>
      <mesh position={[0, capY, 0]}>
        <cylinderGeometry args={[0.07, 0.07, 0.008, 16]} />
        <meshStandardMaterial color={part.pressed ? '#222927' : '#2f3734'} roughness={0.55} />
      </mesh>
    </group>
  );
}

function partHitSize(part: Part, span: number): [number, number, number] {
  if (part.kind === 'button') return [Math.max(span + 0.18, 0.82), 0.42, 0.5];
  if (part.kind === 'led') return [Math.max(span + 0.18, 0.62), 0.49, 0.36];
  return [Math.max(span + 0.18, 0.96), 0.34, 0.28];
}

function PartMesh({
  part,
  selected,
  highlighted,
  coarse,
  tapSlop,
  onSelect,
}: {
  part: Part;
  selected: boolean;
  highlighted: boolean;
  coarse: boolean;
  tapSlop: number;
  onSelect: (id: string) => void;
}) {
  const tool = useProject((state) => state.tool);
  const circuit = useProject((state) => state.circuit);

  const firstAnchor = part.kind === 'led' ? part.pins.anode : part.pins.a;
  const secondAnchor = part.kind === 'led' ? part.pins.cathode : part.pins.b;
  const pA = anchorWorld(firstAnchor);
  const pB = anchorWorld(secondAnchor);

  if (!pA || !pB) return null;
  const dx = pB[0] - pA[0];
  const dz = pB[2] - pA[2];
  const span = Math.hypot(dx, dz);
  if (span < 0.05) return null;
  const angle = Math.atan2(-dz, dx);
  const mid: Vec3 = [(pA[0] + pB[0]) / 2, BB.height, (pA[2] + pB[2]) / 2];
  const ledRead = part.kind === 'led' ? circuit?.leds.find((item) => item.part_id === part.id) : undefined;

  const hit = partHitSize(part, span);

  const click = (event: ThreeEvent<MouseEvent>) => {
    if (tool !== 'select' || event.delta > tapSlop) return;
    event.stopPropagation();
    onSelect(part.id);
  };

  return (
    <group
      position={mid}
      rotation={[0, angle, 0]}
      onClick={click}
      onPointerOver={(event) => {
        if (tool === 'select') event.stopPropagation();
      }}
    >
      {part.kind === 'resistor' && <Resistor part={part} span={span} />}
      {part.kind === 'led' && (
        <Led part={part} span={span} lit={Boolean(ledRead?.on)} currentMa={ledRead?.current_ma ?? 0} />
      )}
      {part.kind === 'button' && <ButtonPartMesh part={part} span={span} />}

      {coarse && (
        <mesh position={[0, hit[1] / 2, 0]}>
          <boxGeometry args={hit} />
          <meshBasicMaterial transparent opacity={0} depthWrite={false} />
        </mesh>
      )}

      {(selected || highlighted) && (
        <mesh position={[0, 0.018, 0]} rotation={[-Math.PI / 2, 0, 0]}>
          <ringGeometry args={[Math.max(0.3, span / 2 + 0.02), Math.max(0.37, span / 2 + 0.09), 28]} />
          <meshBasicMaterial
            color={highlighted ? '#68c7b5' : '#e0a33a'}
            transparent
            opacity={0.95}
            depthWrite={false}
          />
        </mesh>
      )}
    </group>
  );
}

export function BreadboardParts() {
  const project = useProject((state) => state.project);
  const selection = useProject((state) => state.selection);
  const highlight = useProject((state) => state.highlight);
  const circuit = useProject((state) => state.circuit);
  const selectPart = useProject((state) => state.selectPart);
  const profile = useSceneProfile();

  const netSet = useMemo(() => {
    if (highlight?.kind !== 'net' || !circuit) return null;
    const net = circuit.nets.find((item) => item.id === highlight.id);
    return new Set(net?.anchors ?? []);
  }, [highlight, circuit]);

  if (!project) return null;
  return (
    <group>
      {project.parts.map((part) => {
        const pins = Object.values(part.pins);
        const highlighted =
          (highlight?.kind === 'part' && highlight.id === part.id) ||
          Boolean(netSet && pins.some((pin) => netSet.has(pin)));
        return (
          <PartMesh
            key={part.id}
            part={part}
            selected={selection.kind === 'part' && selection.id === part.id}
            highlighted={highlighted}
            coarse={profile.coarse}
            tapSlop={profile.tapSlop}
            onSelect={selectPart}
          />
        );
      })}
    </group>
  );
}

export { formatOhms };
