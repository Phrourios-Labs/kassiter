import type { ThreeEvent } from '@react-three/fiber';
import { useMemo, useRef } from 'react';
import * as THREE from 'three';
import type { BoardDef, BoardPin } from './layout';
import { isTouchPointer, useSceneProfile } from './device';
import { useProject } from '../state/project';

const PIN_ROW_HIT_DEPTH = 0.7;
const PIN_HIT_PADDING = 0.26;
const PIN_SNAP_X = 0.2;

function PinRowTarget({
  pins,
  z,
  onHover,
  onPick,
  tapSlop,
  wireY,
}: {
  pins: BoardPin[];
  z: number;
  onHover: (pin: BoardPin | null) => void;
  onPick: (pin: BoardPin) => void;
  tapSlop: number;
  wireY: number;
}) {
  const groupRef = useRef<THREE.Group>(null);
  const scratch = useRef(new THREE.Vector3()).current;
  const minX = Math.min(...pins.map((pin) => pin.x));
  const maxX = Math.max(...pins.map((pin) => pin.x));
  const width = maxX - minX + PIN_HIT_PADDING * 2;
  const centerX = (minX + maxX) / 2;

  const nearestAt = (point: THREE.Vector3): BoardPin | null => {
    if (!groupRef.current) return null;
    const local = groupRef.current.worldToLocal(scratch.copy(point));
    let best: BoardPin | null = null;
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
        position={[centerX, wireY, z]}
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

/** Click, hover and highlight targets for every pin of one board. */
export function BoardPins({ board }: { board: BoardDef }) {
  const prefix = `${board.instance}:`;
  const highlight = useProject((state) => state.highlight);
  const circuit = useProject((state) => state.circuit);
  const highlighted = useMemo(() => {
    const names = new Set<string>();
    if (highlight?.kind === 'anchor' && highlight.id.startsWith(prefix)) {
      names.add(highlight.id.slice(prefix.length));
    } else if (highlight?.kind === 'net' && circuit) {
      const net = circuit.nets.find((item) => item.id === highlight.id);
      for (const anchor of net?.anchors ?? []) {
        if (anchor.startsWith(prefix)) names.add(anchor.slice(prefix.length));
      }
    }
    return names;
  }, [highlight, circuit, prefix]);
  const hoverAnchor = useProject((state) => state.hoverAnchor);
  const handleAnchorClick = useProject((state) => state.handleAnchorClick);
  const setHoverAnchor = useProject((state) => state.setHoverAnchor);
  const profile = useSceneProfile();

  const click = (pin: BoardPin, event: ThreeEvent<MouseEvent>) => {
    if (event.delta > profile.tapSlop) return;
    event.stopPropagation();
    handleAnchorClick(`${prefix}${pin.name}`);
  };
  const pickPin = (pin: BoardPin) => handleAnchorClick(`${prefix}${pin.name}`);
  const hoverPin = (pin: BoardPin | null) => {
    if (pin) {
      setHoverAnchor({ id: `${prefix}${pin.name}`, label: pin.label });
    } else if (hoverAnchor?.id.startsWith(prefix)) {
      setHoverAnchor(null);
    }
  };

  return (
    <>
      {board.pins.map((pin) => {
        const anchor = `${prefix}${pin.name}`;
        const hovered = hoverAnchor?.id === anchor;
        const marked = highlighted.has(pin.name);
        return (
          <group key={anchor}>
            {!profile.coarse && (
              <mesh
                position={[pin.x, board.wireY, pin.z]}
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
              <mesh position={[pin.x, board.wireY + 0.012, pin.z]} rotation={[-Math.PI / 2, 0, 0]}>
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
          {(['top', 'bottom'] as const).map((side) => {
            const pins = board.pins.filter((pin) => pin.side === side);
            return (
              <PinRowTarget
                key={side}
                pins={pins}
                z={pins[0].z}
                onHover={hoverPin}
                onPick={pickPin}
                tapSlop={profile.tapSlop}
                wireY={board.wireY}
              />
            );
          })}
        </>
      )}
    </>
  );
}
