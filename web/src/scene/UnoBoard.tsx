import { RoundedBox } from '@react-three/drei';
import { ThreeEvent } from '@react-three/fiber';
import { useEffect, useLayoutEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import { UNO_PIN_WIRE_Y, UNO_PINS, type UnoPinDef } from './layout';
import { makeChipTexture, makeUnoTexture, topPlateGeometry } from './textures';
import { isTouchPointer, useSceneProfile } from './device';
import { useProject } from '../state/project';

type Props = {
  position?: [number, number, number];
  rotation?: [number, number, number];
};

const BOARD_W = 6.86;
const BOARD_D = 5.34;
const BOARD_TOP = 0.18;
const BOARD_BEVEL = 0.05;

const MOUNT_HOLES: Array<[number, number]> = [
  [-3.05, -1.95],
  [3.05, -1.95],
  [-3.05, 1.95],
  [3.05, 1.95],
];
const ICSP_Z = [-1.22, -0.95, -0.68];
const ICSP_POS: Array<[number, number]> = ICSP_Z.flatMap((z) => [
  [3.02, z] as [number, number],
  [3.14, z] as [number, number],
]);
const ALL_PINS: Array<[number, number]> = [
  ...UNO_PINS.map((pin) => [pin.x, pin.z] as [number, number]),
  ...ICSP_POS,
];

const TOP_PINS = UNO_PINS.filter((pin) => pin.side === 'top');
const BOTTOM_PINS = UNO_PINS.filter((pin) => pin.side === 'bottom');
const PIN_ROW_HIT_DEPTH = 0.7;
const PIN_HIT_PADDING = 0.26;
const PIN_SNAP_X = 0.2;

const CHIP_X = 0.45;
const CHIP_Z = 0.72;
const CHIP_XS = Array.from({ length: 14 }, (_, index) => CHIP_X + (index - 6.5) * 0.14);

const SMD_LIST: Array<{ x: number; z: number; size: [number, number, number]; color: string }> = [
  { x: 0.35, z: -0.3, size: [0.28, 0.06, 0.14], color: '#c9c1ae' },
  { x: 0.78, z: -0.3, size: [0.22, 0.06, 0.12], color: '#161a19' },
  { x: 1.18, z: -0.3, size: [0.28, 0.06, 0.14], color: '#c9c1ae' },
  { x: 0.55, z: -0.72, size: [0.22, 0.06, 0.12], color: '#161a19' },
  { x: 1.55, z: -0.55, size: [0.26, 0.06, 0.14], color: '#c9c1ae' },
  { x: 2.52, z: 0.22, size: [0.3, 0.07, 0.16], color: '#c9c1ae' },
  { x: 2.55, z: 0.95, size: [0.24, 0.07, 0.12], color: '#161a19' },
  { x: 2.45, z: 1.55, size: [0.3, 0.07, 0.15], color: '#c9c1ae' },
  { x: -0.55, z: -0.85, size: [0.24, 0.06, 0.13], color: '#161a19' },
];

function PinRowTarget({
  pins,
  z,
  onHover,
  onPick,
  tapSlop,
}: {
  pins: UnoPinDef[];
  z: number;
  onHover: (pin: UnoPinDef | null) => void;
  onPick: (pin: UnoPinDef) => void;
  tapSlop: number;
}) {
  const groupRef = useRef<THREE.Group>(null);
  const scratch = useRef(new THREE.Vector3()).current;
  const minX = Math.min(...pins.map((pin) => pin.x));
  const maxX = Math.max(...pins.map((pin) => pin.x));
  const width = maxX - minX + PIN_HIT_PADDING * 2;
  const centerX = (minX + maxX) / 2;

  const nearestAt = (point: THREE.Vector3): UnoPinDef | null => {
    if (!groupRef.current) return null;
    const local = groupRef.current.worldToLocal(scratch.copy(point));
    let best: UnoPinDef | null = null;
    let bestDx = PIN_SNAP_X;
    for (const pin of pins) {
      const dx = Math.abs(local.x - pin.x);
      if (dx <= bestDx) {
        bestDx = dx;
        best = pin;
      }
    }
    return best;
  };

  return (
    <group ref={groupRef}>
      <mesh
        position={[centerX, UNO_PIN_WIRE_Y, z]}
        rotation={[-Math.PI / 2, 0, 0]}
        onPointerMove={(event) => {
          if (isTouchPointer(event)) return;
          onHover(nearestAt(event.point));
        }}
        onPointerOut={() => onHover(null)}
        onClick={(event) => {
          if (event.delta > tapSlop) return;
          const pin = nearestAt(event.point);
          if (!pin) return;
          event.stopPropagation();
          onPick(pin);
        }}
      >
        <planeGeometry args={[width, PIN_ROW_HIT_DEPTH]} />
        <meshBasicMaterial transparent opacity={0} depthWrite={false} />
      </mesh>
    </group>
  );
}

function PinTargets({ highlighted }: { highlighted: Set<string> }) {
  const hoverAnchor = useProject((state) => state.hoverAnchor);
  const handleAnchorClick = useProject((state) => state.handleAnchorClick);
  const setHoverAnchor = useProject((state) => state.setHoverAnchor);
  const profile = useSceneProfile();

  const click = (pin: UnoPinDef, event: ThreeEvent<MouseEvent>) => {
    if (event.delta > profile.tapSlop) return;
    event.stopPropagation();
    handleAnchorClick(`uno-1:${pin.name}`);
  };
  const pickPin = (pin: UnoPinDef) => handleAnchorClick(`uno-1:${pin.name}`);
  const hoverPin = (pin: UnoPinDef | null) => {
    if (pin) {
      setHoverAnchor({ id: `uno-1:${pin.name}`, label: pin.label });
    } else if (hoverAnchor?.id.startsWith('uno-1:')) {
      setHoverAnchor(null);
    }
  };

  return (
    <>
      {UNO_PINS.map((pin) => {
        const anchor = `uno-1:${pin.name}`;
        const hovered = hoverAnchor?.id === anchor;
        const marked = highlighted.has(pin.name);
        return (
          <group key={anchor}>
            {!profile.coarse && (
              <mesh
                position={[pin.x, UNO_PIN_WIRE_Y, pin.z]}
                onPointerOver={(event) => {
                  if (isTouchPointer(event)) return;
                  event.stopPropagation();
                  setHoverAnchor({ id: anchor, label: pin.label });
                }}
                onPointerOut={() => {
                  if (hoverAnchor?.id === anchor) setHoverAnchor(null);
                }}
                onClick={(event) => click(pin, event)}
              >
                <sphereGeometry args={[0.15, 12, 8]} />
                <meshBasicMaterial transparent opacity={0} depthWrite={false} />
              </mesh>
            )}
            {(hovered || marked) && (
              <mesh position={[pin.x, 0.82, pin.z]} rotation={[-Math.PI / 2, 0, 0]}>
                <ringGeometry args={[0.13, 0.2, 18]} />
                <meshBasicMaterial
                  color={marked ? '#68c7b5' : '#e8aa6f'}
                  transparent
                  opacity={0.96}
                  depthWrite={false}
                />
              </mesh>
            )}
          </group>
        );
      })}
      {profile.coarse && (
        <>
          <PinRowTarget
            pins={TOP_PINS}
            z={TOP_PINS[0].z}
            onHover={hoverPin}
            onPick={pickPin}
            tapSlop={profile.tapSlop}
          />
          <PinRowTarget
            pins={BOTTOM_PINS}
            z={BOTTOM_PINS[0].z}
            onHover={hoverPin}
            onPick={pickPin}
            tapSlop={profile.tapSlop}
          />
        </>
      )}
    </>
  );
}

function Capacitor({ x, z }: { x: number; z: number }) {
  return (
    <group position={[x, BOARD_TOP, z]}>
      <mesh position={[0, 0.014, 0]} castShadow>
        <cylinderGeometry args={[0.25, 0.25, 0.028, 18]} />
        <meshStandardMaterial color="#141817" roughness={0.6} />
      </mesh>
      <mesh position={[0, 0.238, 0]} castShadow>
        <cylinderGeometry args={[0.235, 0.235, 0.42, 18]} />
        <meshStandardMaterial color="#1c2224" roughness={0.38} metalness={0.42} />
      </mesh>
      <mesh position={[0, 0.457, 0]} castShadow>
        <cylinderGeometry args={[0.215, 0.215, 0.018, 18]} />
        <meshStandardMaterial color="#c2c7c8" metalness={0.88} roughness={0.28} />
      </mesh>
      <mesh position={[-0.06, 0.468, 0]}>
        <boxGeometry args={[0.1, 0.004, 0.22]} />
        <meshStandardMaterial color="#2b3231" roughness={0.55} />
      </mesh>
      <mesh position={[0.222, 0.238, 0.02]}>
        <boxGeometry args={[0.03, 0.34, 0.13]} />
        <meshStandardMaterial color="#93a5a8" roughness={0.65} />
      </mesh>
    </group>
  );
}

function Smd({
  x,
  z,
  size,
  color,
}: {
  x: number;
  z: number;
  size: [number, number, number];
  color: string;
}) {
  const [sx, sy, sz] = size;
  const y = BOARD_TOP + sy / 2 + 0.004;
  return (
    <group position={[x, 0, z]}>
      <mesh position={[0, y, 0]} castShadow>
        <boxGeometry args={[sx, sy, sz]} />
        <meshStandardMaterial color={color} roughness={0.55} metalness={0.08} />
      </mesh>
      {[-1, 1].map((side) => (
        <mesh key={side} position={[side * (sx / 2 - 0.015), y + 0.002, 0]} castShadow>
          <boxGeometry args={[0.03, sy + 0.008, sz + 0.008]} />
          <meshStandardMaterial color="#b9bdbb" metalness={0.86} roughness={0.35} />
        </mesh>
      ))}
    </group>
  );
}

function OnboardLed({ x, z, color, lit }: { x: number; z: number; color: string; lit: boolean }) {
  return (
    <group position={[x, BOARD_TOP, z]}>
      <mesh position={[0, 0.03, 0]} castShadow>
        <boxGeometry args={[0.16, 0.06, 0.1]} />
        <meshStandardMaterial color="#d7d2c2" roughness={0.55} />
      </mesh>
      <mesh position={[0, 0.07, 0]}>
        <boxGeometry args={[0.075, 0.03, 0.07]} />
        <meshStandardMaterial
          color={color}
          emissive={color}
          emissiveIntensity={lit ? 1.7 : 0.02}
          roughness={0.25}
        />
      </mesh>
      {[-1, 1].map((side) => (
        <mesh key={side} position={[side * 0.085, 0.03, 0]} castShadow>
          <boxGeometry args={[0.02, 0.062, 0.1]} />
          <meshStandardMaterial color="#b9bdbb" metalness={0.85} roughness={0.35} />
        </mesh>
      ))}
    </group>
  );
}

export function UnoBoard({ position, rotation }: Props) {
  const texture = useMemo(makeUnoTexture, []);
  const chipTexture = useMemo(makeChipTexture, []);
  const topGeometry = useMemo(() => topPlateGeometry(BOARD_W, BOARD_D, BOARD_BEVEL, 0.02), []);
  const pinRef = useRef<THREE.InstancedMesh>(null);
  const baseRef = useRef<THREE.InstancedMesh>(null);
  const solderRef = useRef<THREE.InstancedMesh>(null);
  const chipLegsRef = useRef<THREE.InstancedMesh>(null);
  const chipDropsRef = useRef<THREE.InstancedMesh>(null);
  const soicPinsRef = useRef<THREE.InstancedMesh>(null);
  const highlight = useProject((state) => state.highlight);
  const circuit = useProject((state) => state.circuit);
  const benchOn = useProject((state) => Boolean(state.project?.bench.power));
  const d13High = useProject((state) => state.project?.bench.outputs.D13 === 'high');

  useEffect(
    () => () => {
      texture?.dispose();
      chipTexture?.dispose();
      topGeometry.dispose();
    },
    [texture, chipTexture, topGeometry],
  );

  useLayoutEffect(() => {
    const matrix = new THREE.Matrix4();
    const setAll = (mesh: THREE.InstancedMesh | null, place: (index: number) => THREE.Matrix4) => {
      if (!mesh) return;
      for (let i = 0; i < mesh.count; i += 1) mesh.setMatrixAt(i, place(i));
      mesh.instanceMatrix.needsUpdate = true;
      mesh.computeBoundingSphere();
    };
    setAll(pinRef.current, (i) => {
      const [x, z] = ALL_PINS[i];
      return matrix.makeTranslation(x, 0.56, z);
    });
    setAll(baseRef.current, (i) => {
      const [x, z] = ALL_PINS[i];
      return matrix.makeTranslation(x, 0.265, z);
    });
    setAll(solderRef.current, (i) => {
      const [x, z] = ALL_PINS[i];
      return matrix.makeTranslation(x, 0.206, z);
    });
    setAll(chipLegsRef.current, (i) => {
      const side = i < 14 ? -1 : 1;
      const x = CHIP_XS[i % 14];
      return matrix.makeTranslation(x, 0.445, CHIP_Z + side * 0.315);
    });
    setAll(chipDropsRef.current, (i) => {
      const side = i < 14 ? -1 : 1;
      const x = CHIP_XS[i % 14];
      return matrix.makeTranslation(x, 0.376, CHIP_Z + side * 0.375);
    });
    setAll(soicPinsRef.current, (i) => {
      const side = i < 6 ? 1 : -1;
      const x = -1.45 + (i % 6 - 2.5) * 0.085;
      return matrix.makeTranslation(x, 0.198, -1.45 + side * 0.245);
    });
  }, []);

  const highlightedPins = useMemo(() => {
    const names = new Set<string>();
    if (highlight?.kind === 'anchor' && highlight.id.startsWith('uno-1:')) {
      names.add(highlight.id.slice('uno-1:'.length));
    } else if (highlight?.kind === 'net' && circuit) {
      const net = circuit.nets.find((item) => item.id === highlight.id);
      if (net) {
        for (const anchor of net.anchors) {
          if (anchor.startsWith('uno-1:')) names.add(anchor.slice('uno-1:'.length));
        }
      }
    }
    return names;
  }, [highlight, circuit]);

  return (
    <group position={position} rotation={rotation}>
      <RoundedBox
        args={[BOARD_W, BOARD_TOP, BOARD_D]}
        radius={BOARD_BEVEL}
        smoothness={3}
        position={[0, BOARD_TOP / 2, 0]}
        castShadow
        receiveShadow
      >
        <meshStandardMaterial color="#17583c" roughness={0.52} metalness={0.08} />
      </RoundedBox>

      <mesh
        position={[0, BOARD_TOP + 0.0014, 0]}
        rotation={[-Math.PI / 2, 0, 0]}
        geometry={topGeometry}
        receiveShadow
      >
        <meshStandardMaterial
          map={texture ?? undefined}
          color={texture ? '#ffffff' : '#1e6a49'}
          roughness={0.5}
          metalness={0.08}
        />
      </mesh>

      {MOUNT_HOLES.map(([x, z]) => (
        <group key={`${x}:${z}`} position={[x, BOARD_TOP + 0.003, z]}>
          <mesh>
            <cylinderGeometry args={[0.17, 0.17, 0.012, 18]} />
            <meshStandardMaterial color="#cfa258" metalness={0.82} roughness={0.35} />
          </mesh>
          <mesh position={[0, 0.003, 0]}>
            <cylinderGeometry args={[0.095, 0.095, 0.018, 14]} />
            <meshStandardMaterial color="#090d0c" roughness={0.9} />
          </mesh>
        </group>
      ))}

      <instancedMesh ref={solderRef} args={[undefined, undefined, ALL_PINS.length]} castShadow>
        <cylinderGeometry args={[0.042, 0.096, 0.06, 10]} />
        <meshStandardMaterial color="#b8bdb9" metalness={0.88} roughness={0.33} />
      </instancedMesh>
      <instancedMesh ref={baseRef} args={[undefined, undefined, ALL_PINS.length]} castShadow receiveShadow>
        <boxGeometry args={[0.13, 0.17, 0.13]} />
        <meshStandardMaterial color="#111513" roughness={0.68} />
      </instancedMesh>
      <instancedMesh ref={pinRef} args={[undefined, undefined, ALL_PINS.length]} castShadow>
        <boxGeometry args={[0.06, 0.44, 0.06]} />
        <meshStandardMaterial color="#d2a64a" metalness={0.9} roughness={0.32} />
      </instancedMesh>

      <RoundedBox
        args={[2.32, 0.14, 0.78]}
        radius={0.03}
        smoothness={2}
        position={[CHIP_X, 0.25, CHIP_Z]}
        castShadow
      >
        <meshStandardMaterial color="#111413" roughness={0.62} />
      </RoundedBox>
      <RoundedBox
        args={[1.96, 0.22, 0.5]}
        radius={0.025}
        smoothness={2}
        position={[CHIP_X, 0.47, CHIP_Z]}
        castShadow
      >
        <meshStandardMaterial color="#141819" roughness={0.66} metalness={0.05} />
      </RoundedBox>
      {chipTexture && (
        <mesh position={[CHIP_X, 0.583, CHIP_Z]} rotation={[-Math.PI / 2, 0, 0]}>
          <planeGeometry args={[1.84, 0.4]} />
          <meshStandardMaterial
            map={chipTexture}
            transparent
            depthWrite={false}
            roughness={0.6}
            polygonOffset
            polygonOffsetFactor={-1}
          />
        </mesh>
      )}
      <instancedMesh ref={chipLegsRef} args={[undefined, undefined, 28]} castShadow>
        <boxGeometry args={[0.045, 0.026, 0.17]} />
        <meshStandardMaterial color="#b9bdb8" metalness={0.9} roughness={0.3} />
      </instancedMesh>
      <instancedMesh ref={chipDropsRef} args={[undefined, undefined, 28]} castShadow>
        <boxGeometry args={[0.045, 0.115, 0.026]} />
        <meshStandardMaterial color="#b9bdb8" metalness={0.9} roughness={0.3} />
      </instancedMesh>

      <group position={[2.15, BOARD_TOP, 0.72]}>
        <mesh position={[0, 0.3, 0]} scale={[1.5, 1, 0.82]} castShadow>
          <cylinderGeometry args={[0.115, 0.115, 0.44, 16]} />
          <meshStandardMaterial color="#c5c9cb" metalness={0.86} roughness={0.28} />
        </mesh>
        {[-1, 1].map((side) => (
          <mesh key={side} position={[side * 0.11, 0.05, 0]} castShadow>
            <cylinderGeometry args={[0.018, 0.018, 0.1, 8]} />
            <meshStandardMaterial color="#b9bdb8" metalness={0.9} roughness={0.3} />
          </mesh>
        ))}
        <mesh position={[0, 0.02, 0]}>
          <cylinderGeometry args={[0.085, 0.095, 0.04, 12]} />
          <meshStandardMaterial color="#161a19" roughness={0.7} />
        </mesh>
      </group>

      <group position={[-2.35, BOARD_TOP, -2.37]}>
        <RoundedBox args={[0.44, 0.12, 0.38]} radius={0.03} smoothness={2} position={[0, 0.06, 0]} castShadow>
          <meshStandardMaterial color="#bfc4c5" metalness={0.8} roughness={0.34} />
        </RoundedBox>
        <mesh position={[0, 0.15, 0]} castShadow>
          <cylinderGeometry args={[0.105, 0.115, 0.1, 16]} />
          <meshStandardMaterial color="#2b322f" roughness={0.55} />
        </mesh>
      </group>

      <group position={[-2.78, BOARD_TOP, -1.55]}>
        <RoundedBox args={[1.42, 0.66, 1.14]} radius={0.05} smoothness={2} position={[0, 0.33, 0]} castShadow>
          <meshStandardMaterial color="#b9bec1" metalness={0.82} roughness={0.32} />
        </RoundedBox>
        <mesh position={[-0.714, 0.34, 0]}>
          <boxGeometry args={[0.032, 0.52, 0.94]} />
          <meshStandardMaterial color="#1a1e1f" roughness={0.5} />
        </mesh>
        <mesh position={[-0.732, 0.34, 0]}>
          <boxGeometry args={[0.018, 0.34, 0.64]} />
          <meshStandardMaterial color="#070909" roughness={0.85} />
        </mesh>
        <mesh position={[-0.743, 0.32, 0]}>
          <boxGeometry args={[0.014, 0.07, 0.46]} />
          <meshStandardMaterial color="#c7c9c4" roughness={0.62} />
        </mesh>
        {[-1, 1].map((side) => (
          <mesh key={side} position={[0, 0.015, side * 0.63]} castShadow>
            <boxGeometry args={[0.26, 0.03, 0.12]} />
            <meshStandardMaterial color="#b9bec1" metalness={0.8} roughness={0.35} />
          </mesh>
        ))}
      </group>

      <group position={[-2.38, BOARD_TOP, 0.35]}>
        <RoundedBox args={[2.05, 0.78, 0.95]} radius={0.06} smoothness={2} position={[0, 0.39, 0]} castShadow>
          <meshStandardMaterial color="#161a19" roughness={0.58} metalness={0.15} />
        </RoundedBox>
        <mesh position={[0, 0.782, 0]}>
          <boxGeometry args={[1.3, 0.01, 0.03]} />
          <meshStandardMaterial color="#0c100f" roughness={0.7} />
        </mesh>
        <mesh position={[-1.06, 0.37, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
          <cylinderGeometry args={[0.27, 0.27, 0.09, 18]} />
          <meshStandardMaterial color="#2d3231" metalness={0.7} roughness={0.36} />
        </mesh>
        <mesh position={[-1.115, 0.37, 0]} rotation={[0, 0, Math.PI / 2]}>
          <cylinderGeometry args={[0.115, 0.115, 0.05, 16]} />
          <meshStandardMaterial color="#050707" roughness={0.85} />
        </mesh>
        <mesh position={[-1.13, 0.37, 0]} rotation={[0, 0, Math.PI / 2]}>
          <cylinderGeometry args={[0.032, 0.032, 0.1, 10]} />
          <meshStandardMaterial color="#b99a5a" metalness={0.85} roughness={0.35} />
        </mesh>
      </group>

      <RoundedBox args={[0.58, 0.12, 0.42]} radius={0.02} smoothness={2} position={[-1.45, 0.24, -1.45]} castShadow>
        <meshStandardMaterial color="#161a1b" roughness={0.62} />
      </RoundedBox>
      <instancedMesh ref={soicPinsRef} args={[undefined, undefined, 12]} castShadow>
        <boxGeometry args={[0.028, 0.028, 0.09]} />
        <meshStandardMaterial color="#b9bdbb" metalness={0.86} roughness={0.35} />
      </instancedMesh>

      <group position={[-0.15, BOARD_TOP, -0.45]}>
        <RoundedBox args={[0.4, 0.12, 0.3]} radius={0.02} smoothness={2} position={[0, 0.06, 0]} castShadow>
          <meshStandardMaterial color="#15191a" roughness={0.6} />
        </RoundedBox>
        <mesh position={[0, 0.005, -0.19]} castShadow>
          <boxGeometry args={[0.2, 0.02, 0.12]} />
          <meshStandardMaterial color="#b9bdbb" metalness={0.85} roughness={0.35} />
        </mesh>
        {[-0.12, 0, 0.12].map((dx) => (
          <mesh key={dx} position={[dx, 0.008, 0.18]}>
            <boxGeometry args={[0.05, 0.02, 0.1]} />
            <meshStandardMaterial color="#b9bdbb" metalness={0.85} roughness={0.35} />
          </mesh>
        ))}
      </group>

      {SMD_LIST.map((smd) => (
        <Smd key={`${smd.x}:${smd.z}`} x={smd.x} z={smd.z} size={smd.size} color={smd.color} />
      ))}

      <Capacitor x={-1.02} z={0.15} />
      <Capacitor x={-1.02} z={0.95} />

      <OnboardLed x={2.08} z={-1.65} color="#6fc49a" lit={benchOn} />
      <OnboardLed x={2.4} z={-1.65} color="#e0a33a" lit={benchOn && d13High} />
      <OnboardLed x={2.72} z={-1.65} color="#7c5c2e" lit={false} />
      <OnboardLed x={3.04} z={-1.65} color="#7c5c2e" lit={false} />

      <PinTargets highlighted={highlightedPins} />
    </group>
  );
}
