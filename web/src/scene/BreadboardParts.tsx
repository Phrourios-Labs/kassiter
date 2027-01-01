import { RoundedBox } from '@react-three/drei';
import { ThreeEvent } from '@react-three/fiber';
import { useEffect, useMemo } from 'react';
import * as THREE from 'three';
import type {
  ButtonPart,
  BuzzerPart,
  CapacitorPart,
  DiodePart,
  ElectrolyticPart,
  LedColor,
  LedPart,
  Part,
  ResistorPart,
} from '../types';
import { useProject } from '../state/project';
import { partPinKeys } from '../state/docOps';
import { BB, anchorWorld, type Vec3 } from './layout';
import { useSceneProfile } from './device';

const LEAD_COLOR = '#c4c8c3';
const BODY_COLOR = '#d9c59a';
const LEAD_RADIUS = 0.026;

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

const LABEL_Y: Record<Part['kind'], number> = {
  resistor: 0.95,
  led: 1.0,
  button: 0.85,
  capacitor: 0.9,
  electrolytic: 1.0,
  diode: 0.78,
  buzzer: 0.95,
};

const LABEL_HEIGHT = 0.5;

const labelTextureCache = new Map<string, { texture: THREE.CanvasTexture; aspect: number }>();

function labelTexture(text: string): { texture: THREE.CanvasTexture; aspect: number } | null {
  if (typeof document === 'undefined') return null;
  const cached = labelTextureCache.get(text);
  if (cached) return cached;
  const fontPx = 44;
  const padX = 18;
  const padY = 10;
  const font = `600 ${fontPx}px ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace`;
  const measure = document.createElement('canvas').getContext('2d');
  if (!measure) return null;
  measure.font = font;
  const W = Math.ceil(measure.measureText(text).width + padX * 2);
  const H = Math.ceil(fontPx * 1.15 + padY * 2);
  const canvas = document.createElement('canvas');
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  const r = 12;
  ctx.beginPath();
  ctx.moveTo(r, 1);
  ctx.lineTo(W - r, 1);
  ctx.quadraticCurveTo(W - 1, 1, W - 1, r);
  ctx.lineTo(W - 1, H - r);
  ctx.quadraticCurveTo(W - 1, H - 1, W - r, H - 1);
  ctx.lineTo(r, H - 1);
  ctx.quadraticCurveTo(1, H - 1, 1, H - r);
  ctx.lineTo(1, r);
  ctx.quadraticCurveTo(1, 1, r, 1);
  ctx.closePath();
  ctx.fillStyle = 'rgba(10, 14, 12, 0.82)';
  ctx.fill();
  ctx.lineWidth = 2;
  ctx.strokeStyle = 'rgba(147, 161, 155, 0.42)';
  ctx.stroke();
  ctx.font = font;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = 'rgba(236, 240, 232, 0.96)';
  ctx.fillText(text, W / 2, H / 2 + 2);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  texture.needsUpdate = true;
  const entry = { texture, aspect: W / H };
  labelTextureCache.set(text, entry);
  return entry;
}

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

const materialCache = new Map<string, THREE.MeshStandardMaterial>();

function sharedMaterial(color: string, roughness: number, metalness: number): THREE.MeshStandardMaterial {
  const key = `${color}|${roughness}|${metalness}`;
  let material = materialCache.get(key);
  if (!material) {
    material = new THREE.MeshStandardMaterial({ color, roughness, metalness });
    materialCache.set(key, material);
  }
  return material;
}

const LEAD_MATERIAL = sharedMaterial(LEAD_COLOR, 0.32, 0.9);
const RESISTOR_BODY_MATERIAL = sharedMaterial(BODY_COLOR, 0.62, 0.02);
const CERAMIC_MATERIAL = sharedMaterial('#c98232', 0.58, 0.02);
const ELECTROLYTIC_CAN_MATERIAL = sharedMaterial('#22303e', 0.36, 0.55);
const ELECTROLYTIC_TOP_MATERIAL = sharedMaterial('#b9bfc2', 0.28, 0.85);
const POLARITY_STRIPE_MATERIAL = sharedMaterial('#d9dde0', 0.5, 0.05);
const DIODE_BODY_MATERIAL = sharedMaterial('#211b18', 0.5, 0.08);
const DIODE_GLASS_MATERIAL = sharedMaterial('#d9822b', 0.32, 0.05);
const DIODE_BAND_MATERIAL = sharedMaterial('#c9cdca', 0.35, 0.7);
const BUZZER_CAN_MATERIAL = sharedMaterial('#171b1d', 0.45, 0.25);
const BUZZER_TOP_MATERIAL = sharedMaterial('#2a3134', 0.42, 0.3);
const BUZZER_HOLE_MATERIAL = sharedMaterial('#070908', 0.9, 0);

function bandMaterial(color: string): THREE.MeshStandardMaterial {
  return sharedMaterial(color, 0.42, 0.02);
}

function Resistor({ part, span }: { part: ResistorPart; span: number }) {
  const bands = useMemo(() => resistorBands(part.value), [part.value]);
  const half = span / 2;
  const leadY = 0.2;
  const bodyHalf = 0.398;
  const horizLength = Math.max(0, half - bodyHalf);
  const horizCenter = (bodyHalf + half) / 2;
  const bandX = [-0.222, -0.122, -0.022, 0.232];
  return (
    <group>
      {[-1, 1].map((side) => (
        <group key={side}>
          <mesh position={[side * half, 0.09, 0]} material={LEAD_MATERIAL} castShadow>
            <cylinderGeometry args={[LEAD_RADIUS, LEAD_RADIUS, 0.26, 8]} />
          </mesh>
          {horizLength > 0.005 && (
            <mesh
              position={[side * horizCenter, leadY, 0]}
              rotation={[0, 0, Math.PI / 2]}
              material={LEAD_MATERIAL}
              castShadow
            >
              <cylinderGeometry args={[LEAD_RADIUS, LEAD_RADIUS, horizLength, 8]} />
            </mesh>
          )}
          <mesh position={[side * half, leadY, 0]} material={LEAD_MATERIAL}>
            <sphereGeometry args={[LEAD_RADIUS * 1.12, 8, 6]} />
          </mesh>
        </group>
      ))}
      <mesh
        position={[0, leadY, 0]}
        rotation={[0, 0, Math.PI / 2]}
        material={RESISTOR_BODY_MATERIAL}
        castShadow
        receiveShadow
      >
        <capsuleGeometry args={[0.118, 0.56, 5, 16]} />
      </mesh>
      {bands.map((color, index) => (
        <mesh
          key={`${index}-${color}`}
          position={[bandX[index], leadY, 0]}
          rotation={[0, 0, Math.PI / 2]}
          material={bandMaterial(color)}
          castShadow
        >
          <cylinderGeometry args={[0.121, 0.121, 0.072, 16]} />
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
  const intensity = lit ? Math.min(2.8, 1.15 + currentMa / 10) : 0.03;
  const leadY = 0.255;
  const horizLength = Math.max(0, half - 0.07);
  const lensMaterial = useMemo(
    () =>
      new THREE.MeshStandardMaterial({
        color: lens,
        emissive: lens,
        emissiveIntensity: intensity,
        roughness: 0.2,
        metalness: 0,
      }),
    [lens, intensity],
  );
  useEffect(() => () => lensMaterial.dispose(), [lensMaterial]);
  const darkLens = useMemo(() => new THREE.Color(lens).multiplyScalar(0.42).getStyle(), [lens]);
  const darkLensMaterial = bandMaterial(darkLens);
  const haloInner = Math.min(0.28, 0.08 + currentMa / 65);
  const haloOuter = Math.min(0.09, 0.02 + currentMa / 180);
  const lightIntensity = Math.min(2.2, 0.85 + currentMa / 15);
  return (
    <group>
      {[-1, 1].map((side) => (
        <group key={side}>
          <mesh position={[side * half, 0.1125, 0]} material={LEAD_MATERIAL} castShadow>
            <cylinderGeometry args={[LEAD_RADIUS, LEAD_RADIUS, 0.305, 8]} />
          </mesh>
          {horizLength > 0.005 && (
            <mesh
              position={[side * (0.07 + horizLength / 2), leadY, 0]}
              rotation={[0, 0, Math.PI / 2]}
              material={LEAD_MATERIAL}
              castShadow
            >
              <cylinderGeometry args={[LEAD_RADIUS, LEAD_RADIUS, horizLength, 8]} />
            </mesh>
          )}
          <mesh position={[side * half, leadY, 0]} material={LEAD_MATERIAL}>
            <sphereGeometry args={[LEAD_RADIUS * 1.12, 8, 6]} />
          </mesh>
        </group>
      ))}
      <mesh position={[0, 0.28, 0]} material={lensMaterial} castShadow>
        <cylinderGeometry args={[0.185, 0.185, 0.04, 22]} />
      </mesh>
      <mesh position={[0, 0.3425, 0]} material={lensMaterial} castShadow>
        <cylinderGeometry args={[0.158, 0.168, 0.085, 22]} />
      </mesh>
      <mesh position={[0, 0.385, 0]} material={lensMaterial} castShadow>
        <sphereGeometry args={[0.156, 22, 12, 0, Math.PI * 2, 0, Math.PI / 2]} />
      </mesh>
      <mesh position={[0.16, 0.3425, 0]} material={darkLensMaterial}>
        <boxGeometry args={[0.02, 0.115, 0.15]} />
      </mesh>
      {lit && (
        <>
          <mesh position={[0, 0.405, 0]}>
            <sphereGeometry args={[0.19, 14, 10]} />
            <meshBasicMaterial
              color={lens}
              transparent
              opacity={haloInner}
              blending={THREE.AdditiveBlending}
              depthWrite={false}
              toneMapped={false}
            />
          </mesh>
          <mesh position={[0, 0.405, 0]}>
            <sphereGeometry args={[0.34, 16, 12]} />
            <meshBasicMaterial
              color={lens}
              transparent
              opacity={haloOuter}
              blending={THREE.AdditiveBlending}
              depthWrite={false}
              toneMapped={false}
            />
          </mesh>
          <pointLight position={[0, 0.52, 0]} color={lens} intensity={lightIntensity} distance={2.4} decay={2} />
        </>
      )}
    </group>
  );
}

function ButtonPartMesh({ part, span }: { part: ButtonPart; span: number }) {
  const half = span / 2;
  const bodyWidth = 0.58;
  const bodyDepth = 0.5;
  const leadY = 0.14;
  const horizLength = Math.max(0, half - bodyWidth / 2);
  const horizCenter = bodyWidth / 2 + horizLength / 2;
  const plungerY = part.pressed ? 0.31 : 0.345;
  const capY = part.pressed ? 0.365 : 0.4;
  return (
    <group>
      {[-1, 1].map((side) => (
        <group key={side}>
          <mesh position={[side * half, 0.09, 0]} material={LEAD_MATERIAL} castShadow>
            <boxGeometry args={[0.03, 0.26, 0.13]} />
          </mesh>
          {horizLength > 0.005 && (
            <mesh position={[side * horizCenter, leadY, 0]} material={LEAD_MATERIAL} castShadow>
              <boxGeometry args={[horizLength, 0.028, 0.13]} />
            </mesh>
          )}
        </group>
      ))}
      <RoundedBox
        args={[bodyWidth, 0.24, bodyDepth]}
        radius={0.035}
        smoothness={2}
        position={[0, 0.13, 0]}
        castShadow
        receiveShadow
      >
        <meshStandardMaterial color="#1a1f1d" roughness={0.58} metalness={0.08} />
      </RoundedBox>
      <RoundedBox
        args={[bodyWidth + 0.02, 0.03, bodyDepth + 0.02]}
        radius={0.012}
        smoothness={2}
        position={[0, 0.265, 0]}
        castShadow
      >
        <meshStandardMaterial color="#b6babb" roughness={0.34} metalness={0.82} />
      </RoundedBox>
      {[-1, 1].flatMap((sx) =>
        [-1, 1].map((sz) => (
          <mesh key={`${sx}:${sz}`} position={[sx * 0.215, 0.285, sz * 0.175]}>
            <cylinderGeometry args={[0.022, 0.022, 0.012, 10]} />
            <meshStandardMaterial color="#7f8582" roughness={0.4} metalness={0.7} />
          </mesh>
        )),
      )}
      <mesh position={[0, plungerY, 0]} castShadow>
        <cylinderGeometry args={[0.122, 0.128, 0.1, 20]} />
        <meshStandardMaterial color={part.pressed ? '#2c3431' : '#3d4642'} roughness={0.5} />
      </mesh>
      <mesh position={[0, capY, 0]}>
        <cylinderGeometry args={[0.084, 0.084, 0.012, 18]} />
        <meshStandardMaterial color={part.pressed ? '#222927' : '#2f3734'} roughness={0.55} />
      </mesh>
    </group>
  );
}


function leadPair(span: number, bodyHalf: number, leadY: number) {
  const half = span / 2;
  const horizLength = Math.max(0, half - bodyHalf);
  const horizCenter = bodyHalf + horizLength / 2;
  return { half, horizLength, horizCenter, leadY };
}

function CapacitorPartMesh({ span }: { part: CapacitorPart; span: number }) {
  const { half, horizLength, horizCenter, leadY } = leadPair(span, 0.11, 0.28);
  return (
    <group>
      {[-1, 1].map((side) => (
        <group key={side}>
          <mesh position={[side * half, 0.12, 0]} material={LEAD_MATERIAL} castShadow>
            <cylinderGeometry args={[LEAD_RADIUS, LEAD_RADIUS, 0.32, 8]} />
          </mesh>
          {horizLength > 0.005 && (
            <mesh
              position={[side * horizCenter, leadY, 0]}
              rotation={[0, 0, Math.PI / 2]}
              material={LEAD_MATERIAL}
              castShadow
            >
              <cylinderGeometry args={[LEAD_RADIUS, LEAD_RADIUS, horizLength, 8]} />
            </mesh>
          )}
        </group>
      ))}
      <mesh
        position={[0, 0.36, 0]}
        rotation={[Math.PI / 2, 0, 0]}
        material={CERAMIC_MATERIAL}
        castShadow
        receiveShadow
      >
        <cylinderGeometry args={[0.175, 0.175, 0.085, 24]} />
      </mesh>
      <mesh position={[0, 0.36, 0.046]} rotation={[Math.PI / 2, 0, 0]} material={CERAMIC_MATERIAL}>
        <cylinderGeometry args={[0.145, 0.145, 0.008, 20]} />
      </mesh>
    </group>
  );
}

function ElectrolyticPartMesh({ span }: { part: ElectrolyticPart; span: number }) {
  const { half, horizLength, horizCenter, leadY } = leadPair(span, 0.16, 0.2);
  return (
    <group>
      {[-1, 1].map((side) => (
        <group key={side}>
          <mesh position={[side * half, 0.09, 0]} material={LEAD_MATERIAL} castShadow>
            <cylinderGeometry args={[LEAD_RADIUS, LEAD_RADIUS, 0.26, 8]} />
          </mesh>
          {horizLength > 0.005 && (
            <mesh
              position={[side * horizCenter, leadY, 0]}
              rotation={[0, 0, Math.PI / 2]}
              material={LEAD_MATERIAL}
              castShadow
            >
              <cylinderGeometry args={[LEAD_RADIUS, LEAD_RADIUS, horizLength, 8]} />
            </mesh>
          )}
        </group>
      ))}
      <mesh position={[0, 0.36, 0]} material={ELECTROLYTIC_CAN_MATERIAL} castShadow receiveShadow>
        <cylinderGeometry args={[0.21, 0.21, 0.52, 24]} />
      </mesh>
      <mesh position={[0, 0.625, 0]} material={ELECTROLYTIC_TOP_MATERIAL}>
        <cylinderGeometry args={[0.198, 0.198, 0.02, 24]} />
      </mesh>
      <mesh position={[0.208, 0.36, 0]} material={POLARITY_STRIPE_MATERIAL}>
        <boxGeometry args={[0.022, 0.45, 0.13]} />
      </mesh>
      <mesh position={[0, 0.64, 0]} material={POLARITY_STRIPE_MATERIAL}>
        <boxGeometry args={[0.08, 0.008, 0.03]} />
      </mesh>
    </group>
  );
}

function DiodePartMesh({ part, span }: { part: DiodePart; span: number }) {
  const glass = part.model === '1N4148';
  const bodyRadius = glass ? 0.095 : 0.115;
  const bodyLength = glass ? 0.3 : 0.4;
  const bodyHalf = bodyLength / 2;
  const { half, horizLength, horizCenter, leadY } = leadPair(span, bodyHalf, 0.2);
  const bodyMaterial = glass ? DIODE_GLASS_MATERIAL : DIODE_BODY_MATERIAL;
  const bandX = bodyHalf - (glass ? 0.045 : 0.06);
  return (
    <group>
      {[-1, 1].map((side) => (
        <group key={side}>
          <mesh position={[side * half, 0.09, 0]} material={LEAD_MATERIAL} castShadow>
            <cylinderGeometry args={[LEAD_RADIUS, LEAD_RADIUS, 0.26, 8]} />
          </mesh>
          {horizLength > 0.005 && (
            <mesh
              position={[side * horizCenter, leadY, 0]}
              rotation={[0, 0, Math.PI / 2]}
              material={LEAD_MATERIAL}
              castShadow
            >
              <cylinderGeometry args={[LEAD_RADIUS, LEAD_RADIUS, horizLength, 8]} />
            </mesh>
          )}
        </group>
      ))}
      <mesh
        position={[0, leadY, 0]}
        rotation={[0, 0, Math.PI / 2]}
        material={bodyMaterial}
        castShadow
        receiveShadow
      >
        <cylinderGeometry args={[bodyRadius, bodyRadius, bodyLength, 18]} />
      </mesh>
      <mesh
        position={[bandX, leadY, 0]}
        rotation={[0, 0, Math.PI / 2]}
        material={DIODE_BAND_MATERIAL}
      >
        <cylinderGeometry args={[bodyRadius + 0.006, bodyRadius + 0.006, 0.045, 18]} />
      </mesh>
    </group>
  );
}

function BuzzerPartMesh({ span }: { part: BuzzerPart; span: number }) {
  const { half, horizLength, horizCenter, leadY } = leadPair(span, 0.2, 0.2);
  return (
    <group>
      {[-1, 1].map((side) => (
        <group key={side}>
          <mesh position={[side * half, 0.09, 0]} material={LEAD_MATERIAL} castShadow>
            <cylinderGeometry args={[LEAD_RADIUS, LEAD_RADIUS, 0.26, 8]} />
          </mesh>
          {horizLength > 0.005 && (
            <mesh
              position={[side * horizCenter, leadY, 0]}
              rotation={[0, 0, Math.PI / 2]}
              material={LEAD_MATERIAL}
              castShadow
            >
              <cylinderGeometry args={[LEAD_RADIUS, LEAD_RADIUS, horizLength, 8]} />
            </mesh>
          )}
        </group>
      ))}
      <mesh position={[0, 0.33, 0]} material={BUZZER_CAN_MATERIAL} castShadow receiveShadow>
        <cylinderGeometry args={[0.28, 0.28, 0.44, 26]} />
      </mesh>
      <mesh position={[0, 0.555, 0]} material={BUZZER_TOP_MATERIAL}>
        <cylinderGeometry args={[0.245, 0.245, 0.012, 26]} />
      </mesh>
      <mesh position={[0, 0.563, 0]} material={BUZZER_HOLE_MATERIAL}>
        <cylinderGeometry args={[0.055, 0.055, 0.006, 16]} />
      </mesh>
    </group>
  );
}

function partHitSize(part: Part, span: number): [number, number, number] {
  if (part.kind === 'button') return [Math.max(span + 0.18, 0.9), 0.46, 0.58];
  if (part.kind === 'led') return [Math.max(span + 0.18, 0.66), 0.52, 0.4];
  if (part.kind === 'capacitor') return [Math.max(span + 0.18, 0.72), 0.6, 0.42];
  if (part.kind === 'electrolytic') return [Math.max(span + 0.18, 0.76), 0.74, 0.52];
  if (part.kind === 'diode') return [Math.max(span + 0.18, 1.05), 0.4, 0.34];
  if (part.kind === 'buzzer') return [Math.max(span + 0.18, 0.95), 0.64, 0.66];
  return [Math.max(span + 0.18, 1.0), 0.36, 0.3];
}

function PartMesh({
  part,
  selected,
  highlighted,
  coarse,
  tapSlop,
  showLabel,
  onSelect,
}: {
  part: Part;
  selected: boolean;
  highlighted: boolean;
  coarse: boolean;
  tapSlop: number;
  showLabel: boolean;
  onSelect: (id: string) => void;
}) {
  const tool = useProject((state) => state.tool);
  const circuit = useProject((state) => state.circuit);

  const [firstPin, secondPin] = partPinKeys(part.kind);
  const pins = part.pins as unknown as Record<string, string>;
  const pA = anchorWorld(pins[firstPin]);
  const pB = anchorWorld(pins[secondPin]);

  if (!pA || !pB) return null;
  const dx = pB[0] - pA[0];
  const dz = pB[2] - pA[2];
  const span = Math.hypot(dx, dz);
  if (span < 0.05) return null;
  const angle = Math.atan2(-dz, dx);
  const mid: Vec3 = [(pA[0] + pB[0]) / 2, BB.height, (pA[2] + pB[2]) / 2];
  const ledRead = part.kind === 'led' ? circuit?.leds.find((item) => item.part_id === part.id) : undefined;

  const hit = partHitSize(part, span);
  const ringInner = Math.max(0.34, span / 2 + 0.03);
  const ringOuter = ringInner + 0.07;
  const labelInfo = showLabel ? labelTexture(part.name) : null;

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
      {part.kind === 'capacitor' && <CapacitorPartMesh part={part} span={span} />}
      {part.kind === 'electrolytic' && <ElectrolyticPartMesh part={part} span={span} />}
      {part.kind === 'diode' && <DiodePartMesh part={part} span={span} />}
      {part.kind === 'buzzer' && <BuzzerPartMesh part={part} span={span} />}

      {coarse && (
        <mesh position={[0, hit[1] / 2, 0]}>
          <boxGeometry args={hit} />
          <meshBasicMaterial transparent opacity={0} depthWrite={false} />
        </mesh>
      )}

      {(selected || highlighted) && (
        <mesh position={[0, 0.018, 0]} rotation={[-Math.PI / 2, 0, 0]}>
          <ringGeometry args={[ringInner, ringOuter, 28]} />
          <meshBasicMaterial
            color={highlighted ? '#68c7b5' : '#e0a33a'}
            transparent
            opacity={0.95}
            depthWrite={false}
          />
        </mesh>
      )}

      {labelInfo && (
        <sprite position={[0, LABEL_Y[part.kind], 0]} scale={[LABEL_HEIGHT * labelInfo.aspect, LABEL_HEIGHT, 1]} renderOrder={12}>
          <spriteMaterial map={labelInfo.texture} transparent depthTest={false} depthWrite={false} toneMapped={false} />
        </sprite>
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
  const showLabels = project.parts.length <= 10 && !profile.compact;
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
            showLabel={showLabels}
            onSelect={selectPart}
          />
        );
      })}
    </group>
  );
}

export { formatOhms };
