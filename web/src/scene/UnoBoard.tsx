import { RoundedBox } from '@react-three/drei';
import { ThreeEvent } from '@react-three/fiber';
import { useEffect, useMemo } from 'react';
import * as THREE from 'three';
import { UNO_PIN_WIRE_Y, UNO_PINS, UNO_PIN_MAP, type UnoPinDef } from './layout';
import { useProject } from '../state/project';

type Props = {
  position?: [number, number, number];
  rotation?: [number, number, number];
};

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

const TOP_BLOCKS: Array<{ pins: UnoPinDef[]; z: number }> = [
  { pins: ['D0', 'D1', 'D2', 'D3', 'D4', 'D5', 'D6', 'D7'].map((name) => UNO_PIN_MAP[name]), z: -2.22 },
  {
    pins: ['D8', 'D9', 'D10', 'D11', 'D12', 'D13', 'GND3', 'AREF', 'SDA', 'SCL'].map(
      (name) => UNO_PIN_MAP[name],
    ),
    z: -2.22,
  },
];
const BOTTOM_BLOCKS: Array<{ pins: UnoPinDef[]; z: number }> = [
  {
    pins: ['NC', 'IOREF', 'RESET', '3V3', '5V', 'GND1', 'GND2', 'VIN'].map(
      (name) => UNO_PIN_MAP[name],
    ),
    z: 2.22,
  },
  { pins: ['A0', 'A1', 'A2', 'A3', 'A4', 'A5'].map((name) => UNO_PIN_MAP[name]), z: 2.22 },
];

function makeSilkscreenTexture(): THREE.CanvasTexture | null {
  const width = 2048;
  const height = Math.round((width * 5.34) / 6.86);
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  ctx.clearRect(0, 0, width, height);

  const toX = (x: number) => ((x + 3.43) / 6.86) * width;
  const toY = (z: number) => ((z + 2.67) / 5.34) * height;

  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';

  // Group labels.
  ctx.fillStyle = 'rgba(214, 229, 220, 0.56)';
  ctx.font = '600 27px ui-monospace, "SFMono-Regular", Menlo, monospace';
  ctx.fillText('DIGITAL', toX(0.88), toY(-1.38));
  ctx.fillText('POWER', toX(-0.42), toY(1.38));
  ctx.fillText('ANALOG', toX(2.42), toY(1.38));

  // Board name, kept subtle under the components.
  ctx.fillStyle = 'rgba(214, 229, 220, 0.42)';
  ctx.font = '700 56px ui-monospace, "SFMono-Regular", Menlo, monospace';
  ctx.fillText('UNO R3', toX(0.1), toY(-0.15));
  ctx.font = '500 22px ui-monospace, "SFMono-Regular", Menlo, monospace';
  ctx.fillStyle = 'rgba(214, 229, 220, 0.34)';
  ctx.fillText('PADSTACK BENCH TEMPLATE', toX(-0.4), toY(1.0));

  // Pin labels and short ticks back toward the header.
  ctx.font = '600 25px ui-monospace, "SFMono-Regular", Menlo, monospace';
  ctx.strokeStyle = 'rgba(214, 229, 220, 0.4)';
  ctx.lineWidth = 2.5;
  for (const pin of UNO_PINS) {
    const inside = pin.side === 'top' ? pin.z + 0.37 : pin.z - 0.37;
    ctx.fillStyle = 'rgba(226, 238, 231, 0.82)';
    ctx.fillText(pin.label, toX(pin.x), toY(inside));
    const tickStart = pin.side === 'top' ? pin.z + 0.17 : pin.z - 0.17;
    const tickEnd = pin.side === 'top' ? pin.z + 0.07 : pin.z - 0.07;
    ctx.beginPath();
    ctx.moveTo(toX(pin.x), toY(tickStart));
    ctx.lineTo(toX(pin.x), toY(tickEnd));
    ctx.stroke();
  }

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  texture.needsUpdate = true;
  return texture;
}

function HeaderBlock({ pins }: { pins: UnoPinDef[] }) {
  const xs = pins.map((pin) => pin.x);
  const center = (Math.min(...xs) + Math.max(...xs)) / 2;
  const width = Math.max(...xs) - Math.min(...xs) + 0.3;
  const z = pins[0].z;
  return (
    <group>
      <RoundedBox
        args={[width, 0.3, 0.26]}
        radius={0.05}
        smoothness={2}
        position={[center, 0.33, z]}
        castShadow
      >
        <meshStandardMaterial color="#141816" roughness={0.65} />
      </RoundedBox>
      {pins.map((pin) => (
        <mesh key={pin.name} position={[pin.x, 0.56, z]} castShadow>
          <boxGeometry args={[0.06, 0.44, 0.06]} />
          <meshStandardMaterial color="#d7aa4e" metalness={0.95} roughness={0.3} />
        </mesh>
      ))}
    </group>
  );
}

function PinTargets({ highlighted }: { highlighted: Set<string> }) {
  const hoverAnchor = useProject((state) => state.hoverAnchor);
  const handleAnchorClick = useProject((state) => state.handleAnchorClick);
  const setHoverAnchor = useProject((state) => state.setHoverAnchor);

  const click = (pin: UnoPinDef, event: ThreeEvent<MouseEvent>) => {
    if (event.delta > 4) return;
    event.stopPropagation();
    handleAnchorClick(`uno-1:${pin.name}`);
  };

  return (
    <>
      {UNO_PINS.map((pin) => {
        const anchor = `uno-1:${pin.name}`;
        const hovered = hoverAnchor?.id === anchor;
        const marked = highlighted.has(pin.name);
        return (
          <group key={anchor}>
            <mesh
              position={[pin.x, UNO_PIN_WIRE_Y, pin.z]}
              onPointerOver={(event) => {
                event.stopPropagation();
                setHoverAnchor({ id: anchor, label: pin.label });
              }}
              onPointerOut={() => setHoverAnchor(null)}
              onClick={(event) => click(pin, event)}
            >
              <sphereGeometry args={[0.15, 12, 8]} />
              <meshBasicMaterial transparent opacity={0} depthWrite={false} />
            </mesh>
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
    </>
  );
}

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
  const texture = useMemo(makeSilkscreenTexture, []);
  const highlight = useProject((state) => state.highlight);
  const circuit = useProject((state) => state.circuit);

  useEffect(() => () => texture?.dispose(), [texture]);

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
        args={[6.86, 0.18, 5.34]}
        radius={0.07}
        smoothness={3}
        position={[0, 0.09, 0]}
        castShadow
        receiveShadow
      >
        <meshStandardMaterial color="#1d6b49" roughness={0.5} metalness={0.12} />
      </RoundedBox>

      {texture && (
        <mesh position={[0, 0.186, 0]} rotation={[-Math.PI / 2, 0, 0]} renderOrder={1}>
          <planeGeometry args={[6.86, 5.34]} />
          <meshStandardMaterial
            map={texture}
            transparent
            depthWrite={false}
            roughness={0.6}
            metalness={0}
            polygonOffset
            polygonOffsetFactor={-2}
          />
        </mesh>
      )}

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

      {TOP_BLOCKS.map((block) => (
        <HeaderBlock key={`top-${block.pins[0].name}`} pins={block.pins} />
      ))}
      {BOTTOM_BLOCKS.map((block) => (
        <HeaderBlock key={`bottom-${block.pins[0].name}`} pins={block.pins} />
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

      <PinTargets highlighted={highlightedPins} />
    </group>
  );
}
