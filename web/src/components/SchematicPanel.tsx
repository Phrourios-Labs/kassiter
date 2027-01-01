import { useId, useMemo, useRef, type CSSProperties } from 'react';
import { useProject } from '../state/project';
import type { CircuitStatus } from '../types';
import {
  SCHEMATIC,
  buildSchematicLayout,
  describeSchematic,
  truncateLabel,
  type PlacedPart,
  type SchematicLane,
  type SchematicModule,
  type TerminalPort,
} from '../schematic';
import '../schematic.css';

type StatusKey = 'ok' | 'warn' | 'error' | 'off' | 'wait';

const STATUS_VIEW: Record<CircuitStatus, { key: Exclude<StatusKey, 'wait'>; label: string }> = {
  ok: { key: 'ok', label: 'Powered' },
  warning: { key: 'warn', label: 'Powered, check warnings' },
  error: { key: 'error', label: 'Error' },
  off: { key: 'off', label: 'Power off' },
};

type SvgStyle = CSSProperties & Record<`--${string}`, string>;

const SVG_EXPORT_CSS = `
.sch-bg{fill:#0b1110}
.sch-grid-dot{fill:#1d2a25}
.sch-grid{opacity:.55}
.sch-root text{font-family:ui-monospace,"SFMono-Regular","JetBrains Mono",Menlo,Consolas,monospace;font-variant-numeric:tabular-nums}
.sch-wire{fill:none;stroke:#d98a54;stroke-width:1.6;stroke-linecap:round}
.sch-root.is-unpowered .sch-wire{stroke:#7c8a84}
.sch-glyph{fill:none;stroke:#eae6da;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}
.sch-cap-plate{stroke-width:2}
.sch-diode-body{fill:#0b1110}
.sch-buzzer-body{fill:#0b1110}
.sch-polarity{fill:#e0a33a;font-size:12px;font-weight:600}
.sch-led-body{fill:#0b1110}
.sch-part-led.is-lit .sch-led-body{fill:var(--sch-led,#df6b5f);stroke:var(--sch-led,#df6b5f)}
.sch-led-halo{fill:var(--sch-led,#df6b5f);opacity:.10}
.sch-led-halo-inner{opacity:.22}
.sch-led-arrow{fill:none;stroke:#93a19b;stroke-width:1.4;stroke-linecap:round}
.sch-part-led.is-lit .sch-led-arrow{stroke:var(--sch-led,#df6b5f);stroke-width:1.8}
.sch-tag{fill:#18211e;stroke:#33443d;stroke-width:1.2}
.sch-tag-text{fill:#eae6da;font-size:12px;font-weight:600}
.sch-sublabel{fill:#93a19b;font-size:11px}
.sch-ref{fill:#eae6da;font-size:12px;font-weight:600}
.sch-value{fill:#93a19b;font-size:12px}
.sch-current{fill:#93a19b;font-size:11px}
.sch-current.is-lit{fill:#6fc49a;font-weight:600}
.sch-supply-line{fill:none;stroke:#e0a33a;stroke-width:1.6}
.sch-supply-arrow{fill:#e0a33a;stroke:none}
.sch-supply-text{fill:#e0a33a;font-size:12px;font-weight:600}
.sch-terminal-supply.is-dim{opacity:.5}
.sch-ground-line,.sch-ground-bar{fill:none;stroke:#93a19b;stroke-width:1.6;stroke-linecap:round}
.sch-ground-text{fill:#93a19b;font-size:11px}
.sch-open-port{fill:#0b1110;stroke:#93a19b;stroke-width:1.4}
.sch-net-label{fill:#93a19b;font-size:11px}
.sch-junction{fill:#e8aa6f}
.sch-anchor-dot{fill:#0b1110;stroke:#e8aa6f;stroke-width:1.5}
.sch-anchor-label{fill:#93a19b;font-size:11px}
.sch-anchor-label.is-overflow{fill:#66746e}
.sch-contact{fill:#0b1110}
.sch-button-bar,.sch-button-stem{fill:none;stroke:#eae6da;stroke-width:2;stroke-linecap:round}
.sch-part-button.is-pressed .sch-button-bar,.sch-part-button.is-pressed .sch-button-stem{stroke:#e8aa6f}
.sch-module-box{fill:#101816;stroke:#33443d;stroke-width:1.2}
.sch-module-stripe{fill:var(--sch-pcb,#1f6f43)}
.sch-module-name{fill:#eae6da;font-size:12px;font-weight:600}
.sch-module-meta{fill:#93a19b;font-size:11px}
.sch-module-pin{fill:#eae6da;font-size:11px;font-weight:600}
.sch-module-role{fill:#93a19b;font-size:10px}
.sch-module-net{font-size:11px}
.sch-module-net-supply{fill:#e0a33a}
.sch-module-net-ground{fill:#93a19b}
.sch-module-net-signal{fill:#6fc49a}
.sch-module-net-net{fill:#93a19b}
.sch-module-net-open{fill:#66746e}
.sch-module-power{fill:#6fc49a;font-size:10px;font-weight:600}
`;

function fileSlug(name: string): string {
  const slug = name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
  return slug || 'kassiter';
}

function ledStyle(color: string): SvgStyle {
  return { '--sch-led': color };
}

function zigzagPoints(cx: number, cy: number): string {
  const half = 28;
  const amp = 7;
  const peaks = 6;
  const points: string[] = [`${cx - half},${cy}`];
  for (let index = 0; index < peaks; index += 1) {
    const x = cx - half + ((index + 0.5) * (half * 2)) / peaks;
    const y = cy + (index % 2 === 0 ? -amp : amp);
    points.push(`${x},${y}`);
  }
  points.push(`${cx + half},${cy}`);
  return points.join(' ');
}

function TerminalGlyph({ port }: { port: TerminalPort }) {
  const { x, y, side } = port;
  if (port.kind === 'signal') {
    const tagX = side === 'left' ? x - SCHEMATIC.terminalWidth : x;
    const centerX = tagX + SCHEMATIC.terminalWidth / 2;
    return (
      <g className="sch-terminal sch-terminal-signal">
        <rect
          className="sch-tag"
          x={tagX}
          y={y - 13}
          width={SCHEMATIC.terminalWidth}
          height={26}
          rx={4}
        />
        <text className="sch-tag-text" x={centerX} y={y} dy="0.35em" textAnchor="middle">
          {port.label}
        </text>
        {port.sublabel && (
          <text className="sch-sublabel" x={centerX} y={y - 19} textAnchor="middle">
            {port.sublabel}
          </text>
        )}
        {port.junction && <circle className="sch-junction" cx={x} cy={y} r={3.2} />}
      </g>
    );
  }
  if (port.kind === 'supply') {
    return (
      <g className={`sch-terminal sch-terminal-supply${port.dimmed ? ' is-dim' : ''}`}>
        <line className="sch-supply-line" x1={x} y1={y} x2={x} y2={y - 16} />
        <path
          className="sch-supply-arrow"
          d={`M ${x} ${y - 27} L ${x - 5.5} ${y - 16} L ${x + 5.5} ${y - 16} Z`}
        />
        <text className="sch-supply-text" x={x} y={y - 32} textAnchor="middle">
          {port.label}
        </text>
        {port.junction && <circle className="sch-junction" cx={x} cy={y} r={3.2} />}
      </g>
    );
  }
  if (port.kind === 'ground') {
    return (
      <g className="sch-terminal sch-terminal-ground">
        <line className="sch-ground-line" x1={x} y1={y} x2={x} y2={y + 10} />
        <line className="sch-ground-bar" x1={x - 12} y1={y + 10} x2={x + 12} y2={y + 10} />
        <line className="sch-ground-bar" x1={x - 8} y1={y + 15} x2={x + 8} y2={y + 15} />
        <line className="sch-ground-bar" x1={x - 4} y1={y + 20} x2={x + 4} y2={y + 20} />
        <text className="sch-ground-text" x={x} y={y + 34} textAnchor="middle">
          {port.label}
        </text>
        {port.junction && <circle className="sch-junction" cx={x} cy={y} r={3.2} />}
      </g>
    );
  }
  return (
    <g className={`sch-terminal sch-terminal-${port.kind}`}>
      <circle className="sch-open-port" cx={x} cy={y} r={4.2} />
      <text className="sch-net-label" x={x} y={y - 12} textAnchor="middle">
        {port.label}
      </text>
      {port.junction && <circle className="sch-junction" cx={x} cy={y} r={3.2} />}
    </g>
  );
}

function PartGlyph({ part }: { part: PlacedPart }) {
  const { x, y } = part;
  const half = part.cellWidth / 2;
  const leadStart = x - half;
  const leadEnd = x + half;
  const refY = y - 28;
  const valueY = y + 28;

  if (part.kind === 'resistor') {
    return (
      <g className="sch-part sch-part-resistor">
        <line className="sch-wire" x1={leadStart} y1={y} x2={x - 28} y2={y} />
        <line className="sch-wire" x1={x + 28} y1={y} x2={leadEnd} y2={y} />
        <polyline className="sch-glyph" points={zigzagPoints(x, y)} />
        <text className="sch-ref" x={x} y={refY} textAnchor="middle">
          {part.ref}
        </text>
        <text className="sch-value" x={x} y={valueY} textAnchor="middle">
          {part.valueLabel}
        </text>
      </g>
    );
  }

  if (part.kind === 'led') {
    const baseX = part.mirrored ? x + 18 : x - 18;
    const tipX = part.mirrored ? x - 8 : x + 8;
    const leftLeadEnd = part.mirrored ? tipX : baseX;
    const rightLeadStart = part.mirrored ? baseX : tipX;
    const arrows = [
      { sx: x - 6, sy: y - 13 },
      { sx: x + 4, sy: y - 13 },
    ];
    return (
      <g
        className={`sch-part sch-part-led${part.lit ? ' is-lit' : ''}`}
        style={ledStyle(part.ledColorHex ?? '#df6b5f')}
      >
        {part.lit && (
          <g className="sch-led-glow" aria-hidden="true">
            <circle className="sch-led-halo" cx={x} cy={y} r={20} />
            <circle className="sch-led-halo sch-led-halo-inner" cx={x} cy={y} r={12} />
          </g>
        )}
        <line className="sch-wire" x1={leadStart} y1={y} x2={leftLeadEnd} y2={y} />
        <line className="sch-wire" x1={rightLeadStart} y1={y} x2={leadEnd} y2={y} />
        <polygon
          className="sch-glyph sch-led-body"
          points={`${baseX},${y - 11} ${baseX},${y + 11} ${tipX},${y}`}
        />
        <line className="sch-glyph" x1={tipX} y1={y - 11} x2={tipX} y2={y + 11} />
        {arrows.map((arrow) => {
          const ex = arrow.sx + 8;
          const ey = arrow.sy - 8;
          return (
            <g key={`${arrow.sx}-${arrow.sy}`}>
              <line className="sch-led-arrow" x1={arrow.sx} y1={arrow.sy} x2={ex} y2={ey} />
              <polyline
                className="sch-led-arrow"
                points={`${ex - 1},${ey + 5} ${ex},${ey} ${ex - 5},${ey + 1}`}
              />
            </g>
          );
        })}
        <text className="sch-ref" x={x} y={refY} textAnchor="middle">
          {part.ref}
        </text>
        <text className="sch-value" x={x} y={valueY} textAnchor="middle">
          {part.ledColor ?? 'led'}
        </text>
        {part.currentLabel && (
          <text
            className={`sch-current${part.lit ? ' is-lit' : ''}`}
            x={x}
            y={y + 42}
            textAnchor="middle"
          >
            {part.currentLabel}
          </text>
        )}
      </g>
    );
  }

  if (part.kind === 'capacitor') {
    const plateHalf = 12;
    const gap = 5;
    return (
      <g className="sch-part sch-part-capacitor">
        <line className="sch-wire" x1={leadStart} y1={y} x2={x - gap} y2={y} />
        <line className="sch-wire" x1={x + gap} y1={y} x2={leadEnd} y2={y} />
        <line
          className="sch-glyph sch-cap-plate"
          x1={x - gap}
          y1={y - plateHalf}
          x2={x - gap}
          y2={y + plateHalf}
        />
        <line
          className="sch-glyph sch-cap-plate"
          x1={x + gap}
          y1={y - plateHalf}
          x2={x + gap}
          y2={y + plateHalf}
        />
        <text className="sch-ref" x={x} y={refY} textAnchor="middle">
          {part.ref}
        </text>
        <text className="sch-value" x={x} y={valueY} textAnchor="middle">
          {part.valueLabel ?? 'capacitor'}
        </text>
      </g>
    );
  }

  if (part.kind === 'electrolytic') {
    const plateHalf = 12;
    const gap = 5;
    const plusOnLeft = !part.mirrored;
    const plusX = plusOnLeft ? x - gap : x + gap;
    const minusX = plusOnLeft ? x + gap : x - gap;
    const curve = plusOnLeft ? 9 : -9;
    return (
      <g className="sch-part sch-part-electrolytic">
        <line className="sch-wire" x1={leadStart} y1={y} x2={x - gap} y2={y} />
        <line className="sch-wire" x1={x + gap} y1={y} x2={leadEnd} y2={y} />
        <line
          className="sch-glyph sch-cap-plate"
          x1={plusX}
          y1={y - plateHalf}
          x2={plusX}
          y2={y + plateHalf}
        />
        <path
          className="sch-glyph"
          d={`M ${minusX} ${y - plateHalf} Q ${minusX + curve} ${y} ${minusX} ${y + plateHalf}`}
        />
        <text
          className="sch-polarity"
          x={plusX + (plusOnLeft ? -7 : 7)}
          y={y - 16}
          textAnchor="middle"
        >
          +
        </text>
        <text className="sch-ref" x={x} y={refY} textAnchor="middle">
          {part.ref}
        </text>
        <text className="sch-value" x={x} y={valueY} textAnchor="middle">
          {part.valueLabel ?? 'capacitor'}
        </text>
      </g>
    );
  }

  if (part.kind === 'diode') {
    const baseX = part.mirrored ? x + 12 : x - 12;
    const tipX = part.mirrored ? x - 10 : x + 10;
    const leftConnect = Math.min(baseX, tipX);
    const rightConnect = Math.max(baseX, tipX);
    return (
      <g className="sch-part sch-part-diode">
        <line className="sch-wire" x1={leadStart} y1={y} x2={leftConnect} y2={y} />
        <line className="sch-wire" x1={rightConnect} y1={y} x2={leadEnd} y2={y} />
        <polygon
          className="sch-glyph sch-diode-body"
          points={`${baseX},${y - 11} ${baseX},${y + 11} ${tipX},${y}`}
        />
        <line className="sch-glyph" x1={tipX} y1={y - 11} x2={tipX} y2={y + 11} />
        <text className="sch-ref" x={x} y={refY} textAnchor="middle">
          {part.ref}
        </text>
        <text className="sch-value" x={x} y={valueY} textAnchor="middle">
          {part.valueLabel ?? 'diode'}
        </text>
      </g>
    );
  }

  if (part.kind === 'buzzer') {
    const radius = 13;
    const plusOnLeft = !part.mirrored;
    return (
      <g className="sch-part sch-part-buzzer">
        <line className="sch-wire" x1={leadStart} y1={y} x2={x - radius} y2={y} />
        <line className="sch-wire" x1={x + radius} y1={y} x2={leadEnd} y2={y} />
        <circle className="sch-glyph sch-buzzer-body" cx={x} cy={y} r={radius} />
        <polygon
          className="sch-glyph"
          points={`${x - 4},${y - 5} ${x - 4},${y + 5} ${x + 4},${y + 8} ${x + 4},${y - 8}`}
        />
        <text
          className="sch-polarity"
          x={x + (plusOnLeft ? -19 : 19)}
          y={y - 14}
          textAnchor="middle"
        >
          +
        </text>
        <text className="sch-ref" x={x} y={refY} textAnchor="middle">
          {part.ref}
        </text>
        <text className="sch-value" x={x} y={valueY} textAnchor="middle">
          {part.valueLabel ?? 'buzzer'}
        </text>
      </g>
    );
  }

  const pressed = part.pressed === true;
  const barY = pressed ? y - 3.5 : y - 10;
  return (
    <g className={`sch-part sch-part-button${pressed ? ' is-pressed' : ''}`}>
      <line className="sch-wire" x1={leadStart} y1={y} x2={x - 17.5} y2={y} />
      <line className="sch-wire" x1={x + 17.5} y1={y} x2={leadEnd} y2={y} />
      <circle className="sch-glyph sch-contact" cx={x - 14} cy={y} r={3.5} />
      <circle className="sch-glyph sch-contact" cx={x + 14} cy={y} r={3.5} />
      <line className="sch-button-bar" x1={x - 16} y1={barY} x2={x + 16} y2={barY} />
      <line className="sch-button-stem" x1={x} y1={barY} x2={x} y2={barY - 7} />
      <text className="sch-ref" x={x} y={refY} textAnchor="middle">
        {part.ref}
      </text>
      <text className="sch-value" x={x} y={valueY} textAnchor="middle">
        {pressed ? 'pressed' : 'open'}
      </text>
    </g>
  );
}

function ModuleGlyph({ module }: { module: SchematicModule }) {
  const style = { '--sch-pcb': module.pcbColor } as SvgStyle;
  const pinStart = module.y + 48;
  return (
    <g className="sch-module" style={style}>
      <rect
        className="sch-module-box"
        x={module.x}
        y={module.y}
        width={module.width}
        height={module.height}
        rx={6}
      />
      <rect
        className="sch-module-stripe"
        x={module.x}
        y={module.y}
        width={module.width}
        height={5}
        rx={2}
      />
      <text className="sch-module-name" x={module.x + 12} y={module.y + 23}>
        {truncateLabel(module.name, Math.max(16, Math.floor((module.width - 24) / 7)))}
      </text>
      <text className="sch-module-meta" x={module.x + 12} y={module.y + 38}>
        {truncateLabel(`${module.category} · ${module.interface}`, Math.max(18, Math.floor((module.width - 24) / 6)))}
      </text>
      {module.powered && (
        <text
          className="sch-module-power"
          x={module.x + module.width - 12}
          y={module.y + 23}
          textAnchor="end"
        >
          Powered
        </text>
      )}
      {module.pins.map((pin, index) => {
        const y = pinStart + index * 17;
        const netClass = pin.connected ? `sch-module-net-${pin.netKind}` : 'sch-module-net-open';
        return (
          <g key={pin.name}>
            <text className="sch-module-pin" x={module.x + 12} y={y}>
              {truncateLabel(pin.label, 10)}
            </text>
            <text
              className="sch-module-role"
              x={module.x + 82}
              y={y}
            >
              {truncateLabel(pin.role, Math.max(8, Math.floor((module.width - 190) / 5.4)))}
            </text>
            <text
              className={`sch-module-net ${netClass}`}
              x={module.x + module.width - 12}
              y={y}
              textAnchor="end"
            >
              {pin.connected ? truncateLabel(pin.netLabel, 10) : 'open'}
            </text>
          </g>
        );
      })}
    </g>
  );
}

function ChainLane({ lane }: { lane: SchematicLane }) {
  return (
    <g className={`sch-lane sch-lane-${lane.kind}`}>
      {lane.parts.map((part) => (
        <PartGlyph key={part.partId} part={part} />
      ))}
      {lane.left && <TerminalGlyph port={lane.left} />}
      {lane.right && <TerminalGlyph port={lane.right} />}
    </g>
  );
}

function NetLane({ lane }: { lane: SchematicLane }) {
  if (!lane.left) return null;
  return (
    <g className="sch-lane sch-lane-net">
      <line
        className="sch-wire sch-bus"
        x1={lane.left.x}
        y1={lane.cy}
        x2={lane.wireEndX ?? lane.left.x}
        y2={lane.cy}
      />
      {lane.anchors.map((mark) => (
        <g key={`${mark.label}-${mark.x}`}>
          {!mark.overflow && (
            <circle className="sch-anchor-dot" cx={mark.x} cy={lane.cy} r={3} />
          )}
          <text
            className={`sch-anchor-label${mark.overflow ? ' is-overflow' : ''}`}
            x={mark.x}
            y={mark.y}
            textAnchor="middle"
          >
            {mark.label}
          </text>
        </g>
      ))}
      <TerminalGlyph port={lane.left} />
    </g>
  );
}

export function SchematicPanel() {
  const project = useProject((state) => state.project);
  const circuit = useProject((state) => state.circuit);
  const circuitError = useProject((state) => state.circuitError);
  const rawId = useId();
  const idBase = rawId.replace(/[^a-zA-Z0-9_-]/g, '') || 'sch';
  const headingId = `${idBase}-heading`;
  const captionId = `${idBase}-caption`;
  const svgTitleId = `${idBase}-svg-title`;
  const svgDescId = `${idBase}-svg-desc`;
  const gridId = `${idBase}-grid`;
  const svgRef = useRef<SVGSVGElement>(null);

  const layout = useMemo(
    () => (project && circuit ? buildSchematicLayout(project, circuit) : null),
    [project, circuit],
  );

  if (!project) return null;

  const caption = !circuit
    ? 'DC check waiting.'
    : layout && !layout.isEmpty
      ? describeSchematic(layout, circuit.powered)
      : 'No parts or wires on the bench yet.';
  const status = circuit
    ? STATUS_VIEW[circuit.status]
    : { key: 'wait' as const, label: 'DC check waiting' };
  const errorWarnings = circuit
    ? circuit.warnings.filter((warning) => warning.severity === 'error')
    : [];
  const errorText =
    circuitError ??
    (errorWarnings.length > 0
      ? `${errorWarnings[0].message}${errorWarnings.length > 1 ? ` (+${errorWarnings.length - 1} more)` : ''}`
      : null);
  const canDownload = Boolean(circuit && layout && !layout.isEmpty);
  const downloadTitle = !circuit
    ? 'Schematic waits for the DC check'
    : !layout || layout.isEmpty
      ? 'Nothing to download yet'
      : 'Download the schematic as an SVG file';

  const downloadSvg = () => {
    const svg = svgRef.current;
    if (!svg || !layout || layout.isEmpty) return;
    const clone = svg.cloneNode(true) as SVGSVGElement;
    clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
    clone.setAttribute('width', String(layout.width));
    clone.setAttribute('height', String(layout.height));
    const style = document.createElementNS('http://www.w3.org/2000/svg', 'style');
    style.textContent = SVG_EXPORT_CSS;
    clone.insertBefore(style, clone.firstChild);
    const source = `<?xml version="1.0" encoding="UTF-8"?>\n${new XMLSerializer().serializeToString(clone)}`;
    const blob = new Blob([source], { type: 'image/svg+xml;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `${fileSlug(project.name)}-schematic.svg`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  };

  return (
    <section
      className="dock-section schematic-panel"
      aria-labelledby={headingId}
      aria-describedby={captionId}
    >
      <div className="sch-head">
        <div className="sch-head-text">
          <p className="sch-eyebrow">Schematic</p>
          <h3 id={headingId}>Circuit schematic</h3>
        </div>
        <button
          type="button"
          className="sch-download"
          onClick={downloadSvg}
          disabled={!canDownload}
          title={downloadTitle}
        >
          Download SVG
        </button>
      </div>

      <div className="sch-status-row">
        <span className={`sch-chip sch-chip-${status.key}`}>
          {circuit?.status === 'warning' && !circuit.powered
            ? 'Power off, check warnings'
            : status.label}
        </span>
        {circuit?.short && <span className="sch-chip sch-chip-error">Short</span>}
      </div>

      {errorText && (
        <p className="sch-error" role="status">
          {errorText}
        </p>
      )}

      <figure className="sch-figure">
        {!circuit ? (
          <div className="sch-canvas sch-canvas-state" role="status">
            <p className="sch-state-title">DC check waiting</p>
            <p className="sch-state-note">The schematic draws from the solved DC connectivity.</p>
          </div>
        ) : !layout || layout.isEmpty ? (
          <div className="sch-canvas sch-canvas-state">
            <p className="sch-state-title">Empty bench</p>
            <p className="sch-state-note">Place a part, module or wire to see its schematic.</p>
          </div>
        ) : (
          <div className="sch-canvas">
            <svg
              ref={svgRef}
              className="sch-svg"
              viewBox={`0 0 ${layout.width} ${layout.height}`}
              width={layout.width}
              height={layout.height}
              role="img"
              aria-labelledby={svgTitleId}
              aria-describedby={svgDescId}
              xmlns="http://www.w3.org/2000/svg"
              preserveAspectRatio="xMidYMid meet"
            >
              <title id={svgTitleId}>Circuit schematic for {project.name}</title>
              <desc id={svgDescId}>{caption}</desc>
              <defs>
                <pattern id={gridId} width="16" height="16" patternUnits="userSpaceOnUse">
                  <circle cx="8" cy="8" r="0.7" className="sch-grid-dot" />
                </pattern>
              </defs>
              <rect
                className="sch-bg"
                x={0}
                y={0}
                width={layout.width}
                height={layout.height}
              />
              <rect
                className="sch-grid"
                x={0}
                y={0}
                width={layout.width}
                height={layout.height}
                fill={`url(#${gridId})`}
              />
              <g
                className={`sch-root ${circuit.powered ? 'is-powered' : 'is-unpowered'}`}
              >
                {layout.lanes.map((lane) =>
                  lane.kind === 'net' ? (
                    <NetLane key={lane.key} lane={lane} />
                  ) : (
                    <ChainLane key={lane.key} lane={lane} />
                  ),
                )}
                {layout.modules.map((module) => (
                  <ModuleGlyph key={module.moduleId} module={module} />
                ))}
              </g>
            </svg>
          </div>
        )}
        <figcaption id={captionId} className="sch-caption">
          {caption}
        </figcaption>
      </figure>

      <p className="sch-note">
        Reads the solved DC nets from the circuit check. Kassiter did not run electrical
        sign-off.
      </p>
    </section>
  );
}
