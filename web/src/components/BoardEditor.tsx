import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from 'react';
import type { PcbDesign } from '../types';
import type { PcbPart, PcbSpec } from '../pcb';
import {
  BOARD_MAX_MM,
  BOARD_MIN_MM,
  DRAG_SNAP_MM,
  HOLE_DIAMETER_MAX_MM,
  HOLE_DIAMETER_MIN_MM,
  MAX_COORD_MM,
  MAX_MOUNTING_HOLES,
  MIN_COORD_MM,
  MIN_HIT_PX,
  THICKNESS_MAX_MM,
  THICKNESS_MIN_MM,
  addMountingHole,
  clamp,
  cloneDesign,
  designsEqual,
  formatMm,
  layoutModuleHeaders,
  moduleRectPoints,
  netSegments,
  nextRotation,
  normalizeRotation,
  partCourtyardHalf,
  partCourtyardPoints,
  partPadPoints,
  partValueText,
  placementForPart,
  removeHole,
  round3,
  snapMm,
  updateBoardDimensions,
  updateHole,
  updateModulePlacement,
  updatePartPlacement,
  type Point,
} from '../boardEditor';
import '../pcb.css';

const MODULE_ID = 'module';
const NET_COLORS = ['#e0a33a', '#6fc49a', '#7fb3e0', '#d18fd0', '#e08a6a', '#9bbf6a'];

type BoardItemKind = 'part' | 'hole' | 'module';
type BoardSelection = { kind: BoardItemKind; id: string } | null;

export type BoardEditorProps = {
  design: PcbDesign;
  spec: PcbSpec;
  readOnly?: boolean;
  onChange: (design: PcbDesign) => void;
  onReset: () => void;
};

type DragInfo = {
  pointerId: number;
  kind: BoardItemKind;
  id: string;
  base: PcbDesign;
  startX: number;
  startY: number;
  originX: number;
  originY: number;
  moved: boolean;
};

function polygonPoints(points: Point[]): string {
  return points
    .map((point) => `${point.x.toFixed(3)},${(-point.y).toFixed(3)}`)
    .join(' ');
}

function clientToBoard(
  svg: SVGSVGElement | null,
  clientX: number,
  clientY: number,
): Point | null {
  if (!svg) return null;
  try {
    const matrix = svg.getScreenCTM();
    if (!matrix) return null;
    const point = svg.createSVGPoint();
    point.x = clientX;
    point.y = clientY;
    const mapped = point.matrixTransform(matrix.inverse());
    return { x: mapped.x, y: -mapped.y };
  } catch {
    return null;
  }
}

function fallbackPlacement(part: PcbPart) {
  return {
    x_mm: part.x_mm,
    y_mm: part.y_mm,
    rotation_deg: normalizeRotation(part.rotation_deg),
  };
}

function itemPosition(
  design: PcbDesign,
  kind: BoardItemKind,
  id: string,
  spec: PcbSpec,
): Point | null {
  if (kind === 'module') {
    return { x: design.module.x_mm, y: design.module.y_mm };
  }
  if (kind === 'hole') {
    const hole = design.mounting_holes.find((item) => item.id === id);
    return hole ? { x: hole.x_mm, y: hole.y_mm } : null;
  }
  const part = (spec.parts ?? []).find((item) => item.id === id);
  if (!part) return null;
  const placement = design.parts[id] ?? fallbackPlacement(part);
  return { x: placement.x_mm, y: placement.y_mm };
}

function moveItem(
  design: PcbDesign,
  kind: BoardItemKind,
  id: string,
  x: number,
  y: number,
  spec: PcbSpec,
): PcbDesign {
  if (kind === 'module') return updateModulePlacement(design, { x_mm: x, y_mm: y });
  if (kind === 'hole') return updateHole(design, id, { x_mm: x, y_mm: y });
  const part = (spec.parts ?? []).find((item) => item.id === id);
  return updatePartPlacement(
    design,
    id,
    { x_mm: x, y_mm: y },
    part ? fallbackPlacement(part) : undefined,
  );
}

type NumberFieldProps = {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  disabled?: boolean;
  onCommit: (value: number) => void;
};

function NumberField({
  label,
  value,
  min,
  max,
  step,
  disabled,
  onCommit,
}: NumberFieldProps) {
  const id = useId();
  const [text, setText] = useState(() => formatMm(value));
  const focused = useRef(false);
  const lastCommitted = useRef<number | null>(null);
  const cancelBlur = useRef(false);

  useEffect(() => {
    lastCommitted.current = null;
    if (focused.current) return;
    setText(formatMm(value));
  }, [value]);

  const commit = (raw: number) => {
    const rounded = round3(raw);
    if (rounded === round3(value) || rounded === lastCommitted.current) return;
    lastCommitted.current = rounded;
    onCommit(rounded);
  };

  const commitText = (raw: string) => {
    const parsed = Number(raw);
    if (raw.trim() === '' || !Number.isFinite(parsed)) {
      setText(formatMm(value));
      return;
    }
    const rounded = round3(clamp(parsed, min, max));
    setText(formatMm(rounded));
    commit(rounded);
  };

  return (
    <label className="board-field" htmlFor={id}>
      <span className="board-field-label">{label}</span>
      <input
        id={id}
        className="board-input mono"
        type="number"
        inputMode="decimal"
        step={step}
        min={min}
        max={max}
        value={text}
        disabled={disabled}
        onFocus={() => {
          focused.current = true;
          lastCommitted.current = null;
          cancelBlur.current = false;
        }}
        onChange={(event) => {
          const raw = event.target.value;
          setText(raw);
          const parsed = Number(raw);
          if (
            raw.trim() !== '' &&
            Number.isFinite(parsed) &&
            parsed >= min &&
            parsed <= max
          ) {
            commit(parsed);
          }
        }}
        onBlur={(event) => {
          focused.current = false;
          if (cancelBlur.current) {
            cancelBlur.current = false;
            setText(formatMm(value));
            return;
          }
          commitText(event.target.value);
        }}
        onKeyDown={(event) => {
          if (event.key === 'Enter') {
            event.preventDefault();
            event.currentTarget.blur();
          } else if (event.key === 'Escape') {
            cancelBlur.current = true;
            setText(formatMm(value));
            event.currentTarget.blur();
          }
        }}
      />
    </label>
  );
}

export function BoardEditor({
  design,
  spec,
  readOnly = false,
  onChange,
  onReset,
}: BoardEditorProps) {
  const [local, setLocal] = useState<PcbDesign>(() => cloneDesign(design));
  const localRef = useRef(local);
  localRef.current = local;
  const [selection, setSelection] = useState<BoardSelection>(null);
  const [showNets, setShowNets] = useState(true);
  const [dragging, setDragging] = useState(false);
  const dragRef = useRef<DragInfo | null>(null);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [frameWidth, setFrameWidth] = useState(0);

  useEffect(() => {
    if (dragRef.current) return;
    const incoming = cloneDesign(design);
    if (designsEqual(incoming, localRef.current)) return;
    localRef.current = incoming;
    setLocal(incoming);
  }, [design]);

  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    const update = () => {
      const width = svg.getBoundingClientRect().width;
      if (width > 0) setFrameWidth(width);
    };
    update();
    if (typeof ResizeObserver !== 'undefined') {
      const observer = new ResizeObserver(update);
      observer.observe(svg);
      return () => observer.disconnect();
    }
    window.addEventListener('resize', update);
    return () => window.removeEventListener('resize', update);
  }, []);

  const pad = 6;
  const viewWidth = local.width_mm + pad * 2;
  const viewHeight = local.height_mm + pad * 2;
  const viewBox = `${-viewWidth / 2} ${-viewHeight / 2} ${viewWidth} ${viewHeight}`;
  const pxPerMm = frameWidth > 0 ? frameWidth / viewWidth : 4;
  const minHitMm = MIN_HIT_PX / 2 / Math.max(pxPerMm, 0.1);

  const moduleInfo = spec.module ?? null;
  const moduleRect = useMemo(
    () => (moduleInfo ? moduleRectPoints(moduleInfo, local.module) : []),
    [moduleInfo, local.module],
  );
  const headerLayouts = useMemo(
    () =>
      moduleInfo
        ? layoutModuleHeaders(spec.headers ?? [], moduleInfo, local.module)
        : [],
    [spec.headers, moduleInfo, local.module],
  );
  const netLines = useMemo(
    () => (showNets ? netSegments(spec, local) : []),
    [showNets, spec, local],
  );
  const traceableNetIds = useMemo(
    () => (spec.nets ?? []).filter((net) => net.traceable).map((net) => net.id),
    [spec.nets],
  );

  const partViews = useMemo(
    () =>
      (spec.parts ?? []).map((part) => {
        const placement = placementForPart(local, part);
        return {
          part,
          placement,
          courtyard: partCourtyardPoints(part, placement),
          pads: partPadPoints(part, placement),
        };
      }),
    [spec.parts, local],
  );

  const commitEdit = (next: PcbDesign) => {
    if (readOnly) return;
    const normalized = cloneDesign(next);
    if (designsEqual(normalized, localRef.current)) return;
    localRef.current = normalized;
    setLocal(normalized);
    onChange(normalized);
  };

  const startDrag = (
    event: ReactPointerEvent<SVGGElement>,
    kind: BoardItemKind,
    id: string,
  ) => {
    if (event.pointerType === 'mouse' && event.button !== 0) return;
    if (dragRef.current) return;
    event.preventDefault();
    event.stopPropagation();
    setSelection({ kind, id });
    if (readOnly) return;
    const origin = itemPosition(localRef.current, kind, id, spec);
    if (!origin) return;
    const point = clientToBoard(svgRef.current, event.clientX, event.clientY);
    const base = cloneDesign(localRef.current);
    dragRef.current = {
      pointerId: event.pointerId,
      kind,
      id,
      base,
      startX: point?.x ?? origin.x,
      startY: point?.y ?? origin.y,
      originX: origin.x,
      originY: origin.y,
      moved: false,
    };
    setDragging(true);
    try {
      svgRef.current?.setPointerCapture(event.pointerId);
    } catch {
      // Synthetic pointer events have no active pointer to capture.
    }
  };

  const onPointerMove = (event: ReactPointerEvent<SVGSVGElement>) => {
    const info = dragRef.current;
    if (!info || info.pointerId !== event.pointerId) return;
    event.preventDefault();
    const point = clientToBoard(svgRef.current, event.clientX, event.clientY);
    if (!point) return;
    const nextX = clamp(
      snapMm(info.originX + (point.x - info.startX)),
      MIN_COORD_MM,
      MAX_COORD_MM,
    );
    const nextY = clamp(
      snapMm(info.originY + (point.y - info.startY)),
      MIN_COORD_MM,
      MAX_COORD_MM,
    );
    if (nextX !== info.originX || nextY !== info.originY) info.moved = true;
    const current = itemPosition(localRef.current, info.kind, info.id, spec);
    if (current && current.x === nextX && current.y === nextY) return;
    const next = moveItem(info.base, info.kind, info.id, nextX, nextY, spec);
    localRef.current = next;
    setLocal(next);
  };

  const finishDrag = (
    event: ReactPointerEvent<SVGSVGElement>,
    cancelled: boolean,
  ) => {
    const info = dragRef.current;
    if (!info || info.pointerId !== event.pointerId) return;
    dragRef.current = null;
    setDragging(false);
    try {
      if (svgRef.current?.hasPointerCapture?.(event.pointerId)) {
        svgRef.current.releasePointerCapture(event.pointerId);
      }
    } catch {
      // Pointer capture may not be active.
    }
    if (cancelled) {
      localRef.current = info.base;
      setLocal(info.base);
      return;
    }
    let final = cloneDesign(localRef.current);
    const hasPoint =
      Number.isFinite(event.clientX) &&
      Number.isFinite(event.clientY) &&
      (event.clientX !== 0 || event.clientY !== 0);
    if (hasPoint) {
      const point = clientToBoard(svgRef.current, event.clientX, event.clientY);
      if (point) {
        const nextX = clamp(
          snapMm(info.originX + (point.x - info.startX)),
          MIN_COORD_MM,
          MAX_COORD_MM,
        );
        const nextY = clamp(
          snapMm(info.originY + (point.y - info.startY)),
          MIN_COORD_MM,
          MAX_COORD_MM,
        );
        final = moveItem(info.base, info.kind, info.id, nextX, nextY, spec);
      }
    }
    const normalized = cloneDesign(final);
    if (!designsEqual(normalized, info.base)) {
      localRef.current = normalized;
      setLocal(normalized);
      onChange(normalized);
    } else {
      localRef.current = info.base;
      setLocal(info.base);
    }
  };

  const clearOnBackground = (event: ReactPointerEvent<SVGSVGElement>) => {
    if (dragRef.current) return;
    const target = event.target as Element | null;
    if (
      target === event.currentTarget ||
      Boolean(target?.classList?.contains('board-outline'))
    ) {
      setSelection(null);
    }
  };

  const onItemKeyDown = (
    event: ReactKeyboardEvent<SVGGElement>,
    kind: BoardItemKind,
    id: string,
  ) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      setSelection({ kind, id });
    }
  };

  const handleAddHole = () => {
    if (readOnly) return;
    const next = addMountingHole(localRef.current, moduleInfo);
    if (!next) return;
    const added = next.mounting_holes[next.mounting_holes.length - 1];
    commitEdit(next);
    if (added) setSelection({ kind: 'hole', id: added.id });
  };

  const handleReset = () => {
    if (readOnly) return;
    setSelection(null);
    onReset();
  };

  const selectedPart =
    selection?.kind === 'part'
      ? (spec.parts ?? []).find((part) => part.id === selection.id) ?? null
      : null;
  const selectedHole =
    selection?.kind === 'hole'
      ? local.mounting_holes.find((hole) => hole.id === selection.id) ?? null
      : null;
  const selectedModule = selection?.kind === 'module' ? moduleInfo : null;

  let selectionControls: ReactNode = null;
  if (selectedPart) {
    const placement = placementForPart(local, selectedPart);
    const fallback = fallbackPlacement(selectedPart);
    selectionControls = (
      <>
        <p className="board-selection-title">
          <span className="mono">{selectedPart.ref}</span> {partValueText(selectedPart)}
        </p>
        <div className="board-field-grid">
          <NumberField
            label="X (mm)"
            value={placement.x_mm}
            min={MIN_COORD_MM}
            max={MAX_COORD_MM}
            step={DRAG_SNAP_MM}
            disabled={readOnly}
            onCommit={(value) =>
              commitEdit(
                updatePartPlacement(
                  localRef.current,
                  selectedPart.id,
                  { x_mm: value },
                  fallback,
                ),
              )
            }
          />
          <NumberField
            label="Y (mm)"
            value={placement.y_mm}
            min={MIN_COORD_MM}
            max={MAX_COORD_MM}
            step={DRAG_SNAP_MM}
            disabled={readOnly}
            onCommit={(value) =>
              commitEdit(
                updatePartPlacement(
                  localRef.current,
                  selectedPart.id,
                  { y_mm: value },
                  fallback,
                ),
              )
            }
          />
        </div>
        <button
          type="button"
          className="btn board-btn"
          disabled={readOnly}
          onClick={() =>
            commitEdit(
              updatePartPlacement(
                localRef.current,
                selectedPart.id,
                { rotation_deg: nextRotation(placement.rotation_deg) },
                fallback,
              ),
            )
          }
        >
          Rotate 90°
        </button>
      </>
    );
  } else if (selectedHole) {
    selectionControls = (
      <>
        <p className="board-selection-title">
          Hole <span className="mono">{selectedHole.id}</span>
        </p>
        <div className="board-field-grid">
          <NumberField
            label="X (mm)"
            value={selectedHole.x_mm}
            min={MIN_COORD_MM}
            max={MAX_COORD_MM}
            step={DRAG_SNAP_MM}
            disabled={readOnly}
            onCommit={(value) =>
              commitEdit(
                updateHole(localRef.current, selectedHole.id, { x_mm: value }),
              )
            }
          />
          <NumberField
            label="Y (mm)"
            value={selectedHole.y_mm}
            min={MIN_COORD_MM}
            max={MAX_COORD_MM}
            step={DRAG_SNAP_MM}
            disabled={readOnly}
            onCommit={(value) =>
              commitEdit(
                updateHole(localRef.current, selectedHole.id, { y_mm: value }),
              )
            }
          />
          <NumberField
            label="Diameter (mm)"
            value={selectedHole.diameter_mm}
            min={HOLE_DIAMETER_MIN_MM}
            max={HOLE_DIAMETER_MAX_MM}
            step={0.1}
            disabled={readOnly}
            onCommit={(value) =>
              commitEdit(
                updateHole(localRef.current, selectedHole.id, {
                  diameter_mm: value,
                }),
              )
            }
          />
        </div>
        <button
          type="button"
          className="btn board-btn"
          disabled={readOnly}
          onClick={() => {
            commitEdit(removeHole(localRef.current, selectedHole.id));
            setSelection(null);
          }}
        >
          Delete hole
        </button>
      </>
    );
  } else if (selectedModule) {
    selectionControls = (
      <>
        <p className="board-selection-title">{selectedModule.name}</p>
        <div className="board-field-grid">
          <NumberField
            label="X (mm)"
            value={local.module.x_mm}
            min={MIN_COORD_MM}
            max={MAX_COORD_MM}
            step={DRAG_SNAP_MM}
            disabled={readOnly}
            onCommit={(value) =>
              commitEdit(updateModulePlacement(localRef.current, { x_mm: value }))
            }
          />
          <NumberField
            label="Y (mm)"
            value={local.module.y_mm}
            min={MIN_COORD_MM}
            max={MAX_COORD_MM}
            step={DRAG_SNAP_MM}
            disabled={readOnly}
            onCommit={(value) =>
              commitEdit(updateModulePlacement(localRef.current, { y_mm: value }))
            }
          />
        </div>
        <button
          type="button"
          className="btn board-btn"
          disabled={readOnly}
          onClick={() =>
            commitEdit(
              updateModulePlacement(localRef.current, {
                rotation_deg: nextRotation(local.module.rotation_deg),
              }),
            )
          }
        >
          Rotate 90°
        </button>
      </>
    );
  } else {
    selectionControls = (
      <p className="small-note">
        Select a part, a hole or the module. Drag moves in 0.5 mm steps.
      </p>
    );
  }

  return (
    <div
      className={`board-editor${readOnly ? ' is-readonly' : ''}${dragging ? ' is-dragging' : ''}`}
      data-testid="board-editor"
      data-readonly={readOnly ? 'true' : 'false'}
    >
      <div className="board-editor-stage">
        <svg
          ref={svgRef}
          className="board-svg"
          viewBox={viewBox}
          role="group"
          aria-label="Carrier board drawing"
          onPointerDown={clearOnBackground}
          onPointerMove={onPointerMove}
          onPointerUp={(event) => finishDrag(event, false)}
          onPointerCancel={(event) => finishDrag(event, true)}
        >
          <rect
            className="board-outline"
            x={-local.width_mm / 2}
            y={-local.height_mm / 2}
            width={local.width_mm}
            height={local.height_mm}
            rx={local.corner_radius_mm}
            ry={local.corner_radius_mm}
          />

          {showNets && (
            <g className="board-net-lines" aria-hidden="true">
              {netLines.map((line, index) => {
                const netIndex = traceableNetIds.indexOf(line.netId);
                const color =
                  NET_COLORS[(netIndex >= 0 ? netIndex : 0) % NET_COLORS.length];
                return (
                  <line
                    key={`${line.netId}-${index}`}
                    className="board-net-line"
                    x1={line.x1}
                    y1={-line.y1}
                    x2={line.x2}
                    y2={-line.y2}
                    stroke={color}
                  />
                );
              })}
            </g>
          )}

          {moduleInfo && (
            <g
              className={`board-item board-module${selection?.kind === 'module' ? ' is-selected' : ''}`}
              data-item-kind="module"
              data-item-id={moduleInfo.board_id || MODULE_ID}
              role="button"
              tabIndex={0}
              aria-label={`Module ${moduleInfo.name}`}
              aria-pressed={selection?.kind === 'module'}
              onPointerDown={(event) => startDrag(event, 'module', MODULE_ID)}
              onKeyDown={(event) => onItemKeyDown(event, 'module', MODULE_ID)}
            >
              <title>{moduleInfo.name}</title>
              <polygon
                className="board-module-body"
                points={polygonPoints(moduleRect)}
              />
              {headerLayouts.map((row) => (
                <g key={row.header.id} className="board-header-row">
                  <polygon
                    className="board-header-strip"
                    points={polygonPoints(row.strip)}
                  />
                  {row.pins.map((pin) => (
                    <rect
                      key={`${pin.pin.pin}-${pin.pin.name}`}
                      className="board-header-pin"
                      x={pin.x - 0.85}
                      y={-pin.y - 0.85}
                      width={1.7}
                      height={1.7}
                      rx={0.25}
                    />
                  ))}
                  <text
                    className="board-text board-header-label"
                    x={row.center.x}
                    y={-row.center.y}
                  >
                    {row.header.id}
                  </text>
                </g>
              ))}
              <text
                className="board-text board-module-label"
                x={local.module.x_mm}
                y={-local.module.y_mm}
              >
                {moduleInfo.name}
              </text>
            </g>
          )}

          {local.mounting_holes.map((hole) => {
            const selected =
              selection?.kind === 'hole' && selection.id === hole.id;
            const hitRadius = Math.max(hole.diameter_mm / 2, minHitMm);
            return (
              <g
                key={hole.id}
                className={`board-item board-hole-item${selected ? ' is-selected' : ''}`}
                data-item-kind="hole"
                data-item-id={hole.id}
                role="button"
                tabIndex={0}
                aria-label={`Mounting hole ${hole.id}`}
                aria-pressed={selected}
                onPointerDown={(event) => startDrag(event, 'hole', hole.id)}
                onKeyDown={(event) => onItemKeyDown(event, 'hole', hole.id)}
              >
                <title>{`${hole.id}, ${formatMm(hole.diameter_mm)} mm`}</title>
                <circle
                  className="board-hole"
                  cx={hole.x_mm}
                  cy={-hole.y_mm}
                  r={hole.diameter_mm / 2}
                />
                <circle
                  className="board-hit"
                  cx={hole.x_mm}
                  cy={-hole.y_mm}
                  r={hitRadius}
                />
              </g>
            );
          })}

          {partViews.map(({ part, placement, courtyard, pads }) => {
            const selected =
              selection?.kind === 'part' && selection.id === part.id;
            const size = partCourtyardHalf(part.kind);
            const hitPad = Math.max(0, minHitMm - Math.min(size.hx, size.hy));
            const hitPoints = partCourtyardPoints(part, placement, hitPad);
            const valueText = partValueText(part);
            const cx = placement.x_mm;
            const cy = -placement.y_mm;
            return (
              <g
                key={part.id}
                className={`board-item board-part${selected ? ' is-selected' : ''}`}
                data-item-kind="part"
                data-item-id={part.id}
                role="button"
                tabIndex={0}
                aria-label={`Part ${part.ref}, ${valueText}`}
                aria-pressed={selected}
                onPointerDown={(event) => startDrag(event, 'part', part.id)}
                onKeyDown={(event) => onItemKeyDown(event, 'part', part.id)}
              >
                <title>{`${part.ref}, ${valueText}`}</title>
                <polygon
                  className="board-hit"
                  points={polygonPoints(hitPoints)}
                />
                <polygon
                  className="board-part-body"
                  points={polygonPoints(courtyard)}
                />
                {Object.entries(pads).map(([pin, point]) => (
                  <circle
                    key={pin}
                    className="board-part-pad"
                    cx={point.x}
                    cy={-point.y}
                    r={0.9}
                  />
                ))}
                <text
                  className="board-text board-part-ref"
                  x={cx}
                  y={cy - 0.5}
                >
                  {part.ref}
                </text>
                {selected && (
                  <text
                    className="board-text board-part-value"
                    x={cx}
                    y={cy + 1.9}
                  >
                    {valueText}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      </div>

      <div className="board-editor-bar">
        <label className="board-toggle">
          <input
            type="checkbox"
            checked={showNets}
            onChange={(event) => setShowNets(event.target.checked)}
          />
          <span>Show net lines</span>
        </label>
        {readOnly && <span className="board-readonly-note">Read only</span>}
      </div>

      <div
        className="board-selection"
        aria-live="polite"
        key={selection ? `${selection.kind}:${selection.id}` : 'none'}
      >
        {selectionControls}
      </div>

      <div className="board-board-fields">
        <p className="board-selection-title">Board</p>
        <div className="board-field-grid">
          <NumberField
            label="Width (mm)"
            value={local.width_mm}
            min={BOARD_MIN_MM}
            max={BOARD_MAX_MM}
            step={1}
            disabled={readOnly}
            onCommit={(value) =>
              commitEdit(updateBoardDimensions(localRef.current, { width_mm: value }))
            }
          />
          <NumberField
            label="Height (mm)"
            value={local.height_mm}
            min={BOARD_MIN_MM}
            max={BOARD_MAX_MM}
            step={1}
            disabled={readOnly}
            onCommit={(value) =>
              commitEdit(updateBoardDimensions(localRef.current, { height_mm: value }))
            }
          />
          <NumberField
            label="Thickness (mm)"
            value={local.thickness_mm}
            min={THICKNESS_MIN_MM}
            max={THICKNESS_MAX_MM}
            step={0.1}
            disabled={readOnly}
            onCommit={(value) =>
              commitEdit(
                updateBoardDimensions(localRef.current, { thickness_mm: value }),
              )
            }
          />
          <NumberField
            label="Corner radius (mm)"
            value={local.corner_radius_mm}
            min={0}
            max={round3(Math.min(local.width_mm, local.height_mm) / 2)}
            step={0.5}
            disabled={readOnly}
            onCommit={(value) =>
              commitEdit(
                updateBoardDimensions(localRef.current, { corner_radius_mm: value }),
              )
            }
          />
        </div>
      </div>

      <div className="board-editor-actions">
        <button
          type="button"
          className="btn board-btn"
          disabled={readOnly || local.mounting_holes.length >= MAX_MOUNTING_HOLES}
          onClick={handleAddHole}
        >
          Add hole
        </button>
        <button
          type="button"
          className="btn board-btn"
          disabled={readOnly}
          onClick={handleReset}
        >
          Reset layout
        </button>
      </div>
    </div>
  );
}
