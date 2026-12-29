import { RoundedBox } from '@react-three/drei';
import { ThreeEvent } from '@react-three/fiber';
import { useMemo } from 'react';
import * as THREE from 'three';
import type { LedColor, Part, ResistorPart, LedPart, ButtonPart } from '../types';
import { useProject } from '../state/project';
import { BB, anchorWorld, type Vec3 } from './layout';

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
  0: '#1c1c1c',
  1: '#6f4a2a',
  2: '#b43c30',
  3: '#d9772f',
  4: '#d7b84a',
  5: '#3f8a5c',
  6: '#3d6fb3',
  7: '#7a4ea3',
  8: '#80868a',
  9: '#e8e4da',
};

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
    '#c8a64b',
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
        <cylinderGeometry args={[0.018, 0.018, length, 8]} />
        <meshStandardMaterial color={LEAD_COLOR} metalness={0.9} roughness={0.3} />
      </mesh>
    );
  }
  return (
    <mesh position={[x, y ?? 0, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
      <cylinderGeometry args={[0.018, 0.018, length, 8]} />
      <meshStandardMaterial color={LEAD_COLOR} metalness={0.9} roughness={0.3} />
    </mesh>
  );
}

function Resistor({ part, span }: { part: ResistorPart; span: number }) {
  const bands = useMemo(() => resistorBands(part.value), [part.value]);
  const half = span / 2;
  const bodyHalf = 0.31;
  const leadFrom = bodyHalf;
  const leadTo = half;
  const horizLength = Math.max(0, leadTo - leadFrom);
  const horizCenter = (leadFrom + leadTo) / 2;
  return (
    <group>
      {[-1, 1].map((side) => (
        <group key={side}>
          <Lead x={side * half} length={0.2} vertical />
          <Lead x={side * horizCenter} y={0.2} length={horizLength} />
        </group>
      ))}
      <mesh position={[0, 0.2, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
        <cylinderGeometry args={[0.105, 0.105, 0.62, 16]} />
        <meshStandardMaterial color={BODY_COLOR} roughness={0.6} />
      </mesh>
      {bands.map((color, index) => (
        <mesh
          key={`${index}-${color}`}
          position={[-0.18 + index * 0.12, 0.2, 0]}
          rotation={[0, 0, Math.PI / 2]}
          castShadow
        >
          <cylinderGeometry args={[0.109, 0.109, 0.035, 16]} />
          <meshStandardMaterial color={color} roughness={0.55} />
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
  const intensity = lit ? Math.min(2.4, 0.65 + currentMa / 14) : 0.02;
  return (
    <group>
      {[-1, 1].map((side) => (
        <group key={side}>
          <Lead x={side * half} length={0.26} vertical />
          <Lead x={side * ((half + 0.12) / 2)} y={0.26} length={Math.max(0, half - 0.12)} />
        </group>
      ))}
      <mesh position={[0, 0.29, 0]} castShadow>
        <cylinderGeometry args={[0.13, 0.13, 0.08, 20]} />
        <meshStandardMaterial color="#3b1d1a" roughness={0.5} />
      </mesh>
      <mesh position={[0.134, 0.29, 0]}>
        <boxGeometry args={[0.018, 0.07, 0.15]} />
        <meshStandardMaterial color="#1c0d0c" roughness={0.7} />
      </mesh>
      <mesh position={[0, 0.37, 0]} scale={[1, 1.06, 1]} castShadow>
        <sphereGeometry args={[0.14, 22, 16]} />
        <meshStandardMaterial
          color={lens}
          emissive={lens}
          emissiveIntensity={intensity}
          roughness={0.28}
          metalness={0}
        />
      </mesh>
      {lit && (
        <mesh position={[0, 0.37, 0]} scale={[1.22, 1.28, 1.22]}>
          <sphereGeometry args={[0.14, 18, 12]} />
          <meshBasicMaterial
            color={lens}
            transparent
            opacity={Math.min(0.28, 0.08 + currentMa / 100)}
            blending={THREE.AdditiveBlending}
            depthWrite={false}
          />
        </mesh>
      )}
    </group>
  );
}

function ButtonPartMesh({ part, span }: { part: ButtonPart; span: number }) {
  const half = span / 2;
  const baseWidth = Math.max(0.38, Math.min(0.56, span * 0.72));
  const horizLength = Math.max(0, half - baseWidth / 2);
  const plungerY = part.pressed ? 0.285 : 0.325;
  return (
    <group>
      {[-1, 1].map((side) => (
        <group key={side}>
          <Lead x={side * half} length={0.16} vertical />
          <Lead x={side * ((baseWidth / 2 + half) / 2)} y={0.16} length={horizLength} />
        </group>
      ))}
      <RoundedBox
        args={[baseWidth, 0.15, 0.42]}
        radius={0.04}
        smoothness={2}
        position={[0, 0.2, 0]}
        castShadow
      >
        <meshStandardMaterial color="#252b28" roughness={0.58} />
      </RoundedBox>
      <mesh position={[0, plungerY, 0]} castShadow>
        <cylinderGeometry args={[0.105, 0.115, 0.085, 18]} />
        <meshStandardMaterial color={part.pressed ? '#59615c' : '#3d4540'} roughness={0.5} />
      </mesh>
    </group>
  );
}

function PartMesh({
  part,
  selected,
  highlighted,
  onSelect,
}: {
  part: Part;
  selected: boolean;
  highlighted: boolean;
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

  const click = (event: ThreeEvent<MouseEvent>) => {
    if (tool !== 'select' || event.delta > 4) return;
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

      {(selected || highlighted) && (
        <mesh position={[0, 0.012, 0]} rotation={[-Math.PI / 2, 0, 0]}>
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
            onSelect={selectPart}
          />
        );
      })}
    </group>
  );
}

export { formatOhms };
