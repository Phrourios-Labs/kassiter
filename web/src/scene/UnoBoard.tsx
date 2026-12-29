import { RoundedBox } from '@react-three/drei';
import { ThreeEvent } from '@react-three/fiber';
import { useEffect, useLayoutEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import {
  UNO_BOARD,
  UNO_HEADERS,
  UNO_PIN_WIRE_Y,
  UNO_PINS,
  UNO_SOCKET_HEIGHT,
  type UnoPinDef,
} from './layout';
import { makeChipTexture, makeUnoTexture, unoOutlineShape, unoTopGeometry } from './textures';
import { UNO_CHIP } from './unoParts';
import { isTouchPointer, useSceneProfile } from './device';
import { useProject } from '../state/project';

type Props = {
  position?: [number, number, number];
  rotation?: [number, number, number];
};

const BOARD_TOP = UNO_BOARD.top;

/** Programming headers are bare pins; all other headers are sockets. */
const ICSP_PINS: Array<[number, number]> = [-0.254, 0, 0.254].flatMap((offset) => [
  [2.92, offset] as [number, number],
  [3.174, offset] as [number, number],
  [-2.07 + offset, -1.977] as [number, number],
  [-2.07 + offset, -1.723] as [number, number],
]);

const { usb: USB, power: JACK, mm: MM } = UNO_BOARD;
const USB_L = (USB.x_max_mm - USB.x_min_mm) * MM;
const JACK_L = (JACK.x_max_mm - JACK.x_min_mm) * MM;

const TOP_PINS = UNO_PINS.filter((pin) => pin.side === 'top');
const BOTTOM_PINS = UNO_PINS.filter((pin) => pin.side === 'bottom');
const PIN_ROW_HIT_DEPTH = 0.7;
const PIN_HIT_PADDING = 0.26;
const PIN_SNAP_X = 0.2;

const CHIP_XS = Array.from({ length: 14 }, (_, index) => UNO_CHIP.x + (index - 6.5) * UNO_CHIP.pitch);
const CHIP_BODY_W = UNO_CHIP.pitch * 14;

const SMD_LIST: Array<{ x: number; z: number; size: [number, number, number]; color: string }> = [
  { x: -0.42, z: 0.12, size: [0.2, 0.06, 0.125], color: '#c9c1ae' },
  { x: -0.42, z: 0.34, size: [0.2, 0.06, 0.125], color: '#161a19' },
  { x: 0.35, z: 0.3, size: [0.32, 0.09, 0.13], color: '#b9a36b' },
  { x: 2.62, z: 0.12, size: [0.2, 0.06, 0.125], color: '#c9c1ae' },
  { x: 2.62, z: 0.34, size: [0.2, 0.06, 0.125], color: '#161a19' },
  { x: 2.72, z: -0.55, size: [0.2, 0.05, 0.125], color: '#161a19' },
  { x: -1.12, z: -0.62, size: [0.2, 0.06, 0.125], color: '#c9c1ae' },
  { x: -1.12, z: -0.42, size: [0.2, 0.06, 0.125], color: '#161a19' },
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
              <mesh position={[pin.x, UNO_PIN_WIRE_Y + 0.012, pin.z]} rotation={[-Math.PI / 2, 0, 0]}>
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
        <cylinderGeometry args={[0.32, 0.32, 0.028, 28]} />
        <meshStandardMaterial color="#141817" roughness={0.6} />
      </mesh>
      <mesh position={[0, 0.238, 0]} castShadow>
        <cylinderGeometry args={[0.315, 0.315, 0.42, 28]} />
        <meshStandardMaterial color="#1c2224" roughness={0.38} metalness={0.42} />
      </mesh>
      <mesh position={[0, 0.457, 0]} castShadow>
        <cylinderGeometry args={[0.29, 0.29, 0.018, 28]} />
        <meshStandardMaterial color="#c2c7c8" metalness={0.88} roughness={0.28} />
      </mesh>
      <mesh position={[-0.06, 0.468, 0]}>
        <boxGeometry args={[0.1, 0.004, 0.22]} />
        <meshStandardMaterial color="#2b3231" roughness={0.55} />
      </mesh>
      <mesh position={[0.302, 0.238, 0.02]}>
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

const SOIC_X = -1.7;
const SOIC_Z = -1.143;

export function UnoBoard({ position, rotation }: Props) {
  const texture = useMemo(makeUnoTexture, []);
  const chipTexture = useMemo(makeChipTexture, []);
  const topGeometry = useMemo(unoTopGeometry, []);
  const boardGeometry = useMemo(
    () => new THREE.ExtrudeGeometry(unoOutlineShape(), { depth: BOARD_TOP, bevelEnabled: false, curveSegments: 24 }),
    [],
  );
  const socketRef = useRef<THREE.InstancedMesh>(null);
  const contactRef = useRef<THREE.InstancedMesh>(null);
  const icspPinRef = useRef<THREE.InstancedMesh>(null);
  const icspBaseRef = useRef<THREE.InstancedMesh>(null);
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
      boardGeometry.dispose();
    },
    [texture, chipTexture, topGeometry, boardGeometry],
  );

  useLayoutEffect(() => {
    const matrix = new THREE.Matrix4();
    const setAll = (mesh: THREE.InstancedMesh | null, place: (index: number) => THREE.Matrix4) => {
      if (!mesh) return;
      for (let i = 0; i < mesh.count; i += 1) mesh.setMatrixAt(i, place(i));
      mesh.instanceMatrix.needsUpdate = true;
      mesh.computeBoundingSphere();
    };
    setAll(socketRef.current, (i) =>
      matrix.makeTranslation(UNO_PINS[i].x, UNO_PIN_WIRE_Y + 0.001, UNO_PINS[i].z),
    );
    setAll(contactRef.current, (i) =>
      matrix.makeTranslation(UNO_PINS[i].x, UNO_PIN_WIRE_Y + 0.003, UNO_PINS[i].z),
    );
    setAll(icspBaseRef.current, (i) =>
      matrix.makeTranslation(ICSP_PINS[i][0], BOARD_TOP + 0.125, ICSP_PINS[i][1]),
    );
    setAll(icspPinRef.current, (i) =>
      matrix.makeTranslation(ICSP_PINS[i][0], BOARD_TOP + 0.43, ICSP_PINS[i][1]),
    );
    setAll(chipLegsRef.current, (i) => {
      const side = i < 14 ? -1 : 1;
      return matrix.makeTranslation(CHIP_XS[i % 14], 0.6, UNO_CHIP.z + side * 0.345);
    });
    setAll(chipDropsRef.current, (i) => {
      const side = i < 14 ? -1 : 1;
      return matrix.makeTranslation(CHIP_XS[i % 14], 0.51, UNO_CHIP.z + (side * UNO_CHIP.rowSpacing) / 2);
    });
    setAll(soicPinsRef.current, (i) => {
      const along = ((i % 8) - 3.5) * 0.05;
      const side = i % 16 < 8 ? -1 : 1;
      return i < 16
        ? matrix.makeTranslation(SOIC_X + along, BOARD_TOP + 0.012, SOIC_Z + side * 0.255)
        : matrix.makeTranslation(SOIC_X + side * 0.255, BOARD_TOP + 0.012, SOIC_Z + along);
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
      <mesh geometry={boardGeometry} rotation={[-Math.PI / 2, 0, 0]} castShadow receiveShadow>
        <meshStandardMaterial color="#17583c" roughness={0.52} metalness={0.08} />
      </mesh>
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

      {UNO_BOARD.holes.map(([x, z]) => (
        <mesh key={`${x}:${z}`} position={[x, BOARD_TOP + 0.003, z]} rotation={[-Math.PI / 2, 0, 0]}>
          <ringGeometry args={[UNO_BOARD.holeRadius, UNO_BOARD.holeRadius + 0.055, 28]} />
          <meshStandardMaterial color="#d8dcd6" metalness={0.75} roughness={0.35} />
        </mesh>
      ))}

      {UNO_HEADERS.map(([x, z, count]) => (
        <mesh key={`${x}:${z}`} position={[x, BOARD_TOP + UNO_SOCKET_HEIGHT / 2, z]} castShadow receiveShadow>
          <boxGeometry args={[count * 0.254, UNO_SOCKET_HEIGHT, 0.25]} />
          <meshStandardMaterial color="#1b201e" roughness={0.6} metalness={0.04} />
        </mesh>
      ))}
      <instancedMesh ref={socketRef} args={[undefined, undefined, UNO_PINS.length]}>
        <boxGeometry args={[0.13, 0.002, 0.13]} />
        <meshStandardMaterial color="#c49a48" metalness={0.8} roughness={0.38} />
      </instancedMesh>
      <instancedMesh ref={contactRef} args={[undefined, undefined, UNO_PINS.length]}>
        <boxGeometry args={[0.085, 0.002, 0.085]} />
        <meshStandardMaterial color="#030404" roughness={1} />
      </instancedMesh>

      <instancedMesh ref={icspBaseRef} args={[undefined, undefined, ICSP_PINS.length]} castShadow>
        <boxGeometry args={[0.246, 0.25, 0.246]} />
        <meshStandardMaterial color="#151a18" roughness={0.66} />
      </instancedMesh>
      <instancedMesh ref={icspPinRef} args={[undefined, undefined, ICSP_PINS.length]} castShadow>
        <boxGeometry args={[0.064, 0.62, 0.064]} />
        <meshStandardMaterial color="#d2a64a" metalness={0.9} roughness={0.32} />
      </instancedMesh>

      {/* ATmega328P in its DIP-28 socket */}
      <RoundedBox
        args={[CHIP_BODY_W + 0.04, 0.3, 0.98]}
        radius={0.03}
        smoothness={2}
        position={[UNO_CHIP.x, BOARD_TOP + 0.15, UNO_CHIP.z]}
        castShadow
        receiveShadow
      >
        <meshStandardMaterial color="#20272a" roughness={0.7} />
      </RoundedBox>
      <RoundedBox
        args={[CHIP_BODY_W - 0.06, 0.32, 0.65]}
        radius={0.03}
        smoothness={2}
        position={[UNO_CHIP.x, 0.66, UNO_CHIP.z]}
        castShadow
      >
        <meshStandardMaterial color="#111516" roughness={0.6} metalness={0.05} />
      </RoundedBox>
      {chipTexture && (
        <mesh position={[UNO_CHIP.x, 0.823, UNO_CHIP.z]} rotation={[-Math.PI / 2, 0, 0]}>
          <planeGeometry args={[2.4, 0.6]} />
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
      <mesh position={[UNO_CHIP.x - CHIP_BODY_W / 2 + 0.035, 0.8215, UNO_CHIP.z]} rotation={[-Math.PI / 2, 0, -Math.PI / 2]}>
        <circleGeometry args={[0.1, 20, 0, Math.PI]} />
        <meshStandardMaterial color="#030505" roughness={0.9} />
      </mesh>
      <instancedMesh ref={chipLegsRef} args={[undefined, undefined, 28]} castShadow>
        <boxGeometry args={[0.13, 0.026, 0.08]} />
        <meshStandardMaterial color="#b9bdb8" metalness={0.9} roughness={0.3} />
      </instancedMesh>
      <instancedMesh ref={chipDropsRef} args={[undefined, undefined, 28]} castShadow>
        <boxGeometry args={[0.1, 0.2, 0.026]} />
        <meshStandardMaterial color="#b9bdb8" metalness={0.9} roughness={0.3} />
      </instancedMesh>

      {/* 16 MHz crystal, lying next to the USB chip */}
      <group position={[-1.75, BOARD_TOP, -0.42]}>
        <mesh position={[0, 0.17, 0]} scale={[2.3, 1, 1]} castShadow>
          <cylinderGeometry args={[0.2, 0.2, 0.32, 28]} />
          <meshStandardMaterial color="#c9cdcf" metalness={0.86} roughness={0.26} />
        </mesh>
        <mesh position={[0, 0.02, 0]} scale={[2.3, 1, 1]}>
          <cylinderGeometry args={[0.23, 0.23, 0.035, 28]} />
          <meshStandardMaterial color="#aeb4b5" metalness={0.8} roughness={0.36} />
        </mesh>
      </group>

      {/* Reset button, pressed from above */}
      <group position={[-2.86, BOARD_TOP, -2.2]}>
        <RoundedBox args={[0.6, 0.34, 0.6]} radius={0.03} smoothness={2} position={[0, 0.17, 0]} castShadow>
          <meshStandardMaterial color="#c3c8c9" metalness={0.75} roughness={0.36} />
        </RoundedBox>
        <mesh position={[0, 0.4, 0]} castShadow>
          <cylinderGeometry args={[0.165, 0.175, 0.14, 24]} />
          <meshStandardMaterial color="#b4493d" roughness={0.5} />
        </mesh>
      </group>

      {/* USB-B socket: overhangs the board edge like the real one */}
      <group position={[((USB.x_min_mm + USB.x_max_mm) / 2) * MM, BOARD_TOP, -USB.y_mm * MM]}>
        <RoundedBox
          args={[USB_L, USB.height_mm * MM, USB.width_mm * MM]}
          radius={0.045}
          smoothness={2}
          position={[0, (USB.height_mm * MM) / 2, 0]}
          castShadow
        >
          <meshStandardMaterial color="#c3c8ca" metalness={0.82} roughness={0.3} />
        </RoundedBox>
        <mesh position={[-USB_L / 2 - 0.002, 0.55, 0]}>
          <boxGeometry args={[0.012, 0.8, 0.86]} />
          <meshStandardMaterial color="#0b0e0e" roughness={0.8} />
        </mesh>
        <mesh position={[-USB_L / 2 - 0.006, 0.55, 0]}>
          <boxGeometry args={[0.014, 0.34, 0.56]} />
          <meshStandardMaterial color="#e4e4dc" roughness={0.6} />
        </mesh>
        <mesh position={[0.1, USB.height_mm * MM + 0.001, 0]}>
          <boxGeometry args={[0.5, 0.004, 0.05]} />
          <meshStandardMaterial color="#7d8486" metalness={0.7} roughness={0.5} />
        </mesh>
      </group>

      {/* DC jack */}
      <group position={[((JACK.x_min_mm + JACK.x_max_mm) / 2) * MM, BOARD_TOP, -JACK.y_mm * MM]}>
        <RoundedBox
          args={[JACK_L - 0.3, 0.62, JACK.width_mm * MM]}
          radius={0.04}
          smoothness={2}
          position={[0.15, 0.31, 0]}
          castShadow
        >
          <meshStandardMaterial color="#15191a" roughness={0.56} />
        </RoundedBox>
        <mesh position={[0.15, 0.64, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
          <cylinderGeometry args={[0.4, 0.4, JACK_L - 0.32, 28]} />
          <meshStandardMaterial color="#15191a" roughness={0.56} />
        </mesh>
        <RoundedBox
          args={[0.32, JACK.height_mm * MM, JACK.width_mm * MM]}
          radius={0.05}
          smoothness={2}
          position={[-JACK_L / 2 + 0.16, (JACK.height_mm * MM) / 2, 0]}
          castShadow
        >
          <meshStandardMaterial color="#191e1f" roughness={0.52} />
        </RoundedBox>
        <mesh position={[-JACK_L / 2 - 0.002, 0.62, 0]} rotation={[0, 0, Math.PI / 2]}>
          <cylinderGeometry args={[0.3, 0.3, 0.012, 28]} />
          <meshStandardMaterial color="#030404" roughness={0.9} />
        </mesh>
        <mesh position={[-JACK_L / 2 - 0.004, 0.62, 0]} rotation={[0, 0, Math.PI / 2]}>
          <cylinderGeometry args={[0.1, 0.1, 0.02, 16]} />
          <meshStandardMaterial color="#c8a45a" metalness={0.85} roughness={0.32} />
        </mesh>
      </group>

      {/* USB interface chip */}
      <RoundedBox args={[0.5, 0.1, 0.5]} radius={0.012} smoothness={2} position={[SOIC_X, BOARD_TOP + 0.055, SOIC_Z]} castShadow>
        <meshStandardMaterial color="#14181a" roughness={0.6} />
      </RoundedBox>
      <instancedMesh ref={soicPinsRef} args={[undefined, undefined, 32]}>
        <boxGeometry args={[0.026, 0.022, 0.026]} />
        <meshStandardMaterial color="#c3c8c4" metalness={0.86} roughness={0.35} />
      </instancedMesh>

      {/* 5 V regulator */}
      <group position={[-2.72, BOARD_TOP, 0.62]}>
        <RoundedBox args={[0.36, 0.17, 0.65]} radius={0.02} smoothness={2} position={[0, 0.09, 0]} castShadow>
          <meshStandardMaterial color="#15191a" roughness={0.6} />
        </RoundedBox>
        <mesh position={[-0.24, 0.015, 0]} castShadow>
          <boxGeometry args={[0.16, 0.03, 0.3]} />
          <meshStandardMaterial color="#b9bdbb" metalness={0.85} roughness={0.35} />
        </mesh>
        {[-0.23, 0, 0.23].map((dz) => (
          <mesh key={dz} position={[0.24, 0.015, dz]}>
            <boxGeometry args={[0.16, 0.03, 0.075]} />
            <meshStandardMaterial color="#b9bdbb" metalness={0.85} roughness={0.35} />
          </mesh>
        ))}
      </group>

      {SMD_LIST.map((smd) => (
        <Smd key={`${smd.x}:${smd.z}`} x={smd.x} z={smd.z} size={smd.size} color={smd.color} />
      ))}

      <Capacitor x={-1.85} z={1.15} />
      <Capacitor x={-1.1} z={1.15} />

      <OnboardLed x={2.72} z={-0.9} color="#6fc49a" lit={benchOn} />
      <OnboardLed x={-0.24} z={-1.34} color="#f0a030" lit={benchOn && d13High} />
      <OnboardLed x={-0.24} z={-1.0} color="#8a6a34" lit={false} />
      <OnboardLed x={-0.24} z={-0.78} color="#8a6a34" lit={false} />

      <PinTargets highlighted={highlightedPins} />
    </group>
  );
}
