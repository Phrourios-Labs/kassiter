import { useEffect, useState } from 'react';
import { useProject } from '../state/project';
import { LED_COLORS, WIRE_COLORS, wireColorValue } from '../state/docOps';
import { anchorLabel } from '../scene/layout';
import { formatOhms } from '../scene/BreadboardParts';
import type { ButtonPart, LedColor, LedPart, ResistorPart, Wire } from '../types';

function BenchControls() {
  const project = useProject((state) => state.project);
  const setBenchPower = useProject((state) => state.setBenchPower);
  const setOutput = useProject((state) => state.setOutput);
  if (!project) return null;
  const power = project.bench.power;
  const d13 = project.bench.outputs.D13 ?? 'off';
  return (
    <div className="bench-controls">
      <div className="control-row">
        <span>Bench power</span>
        <button
          type="button"
          className={power ? 'toggle-btn on' : 'toggle-btn'}
          aria-pressed={power}
          onClick={() => setBenchPower(!power)}
        >
          {power ? 'On' : 'Off'}
        </button>
      </div>
      <div className="control-row">
        <label htmlFor="d13-output">D13 output</label>
        <select
          id="d13-output"
          className="select-input"
          value={d13}
          onChange={(event) =>
            setOutput('D13', event.target.value as 'high' | 'low' | 'off')
          }
        >
          <option value="high">High (5 V)</option>
          <option value="low">Low (0 V)</option>
          <option value="off">Off (high-Z)</option>
        </select>
      </div>
    </div>
  );
}

function PartActions({ part }: { part: ResistorPart | LedPart | ButtonPart }) {
  const beginMove = useProject((state) => state.beginMove);
  const swapPartPins = useProject((state) => state.swapPartPins);
  const removePart = useProject((state) => state.removePart);
  return (
    <div className="inspector-actions">
      <button type="button" className="btn" onClick={() => beginMove(part.id)}>
        Move
      </button>
      <button type="button" className="btn" onClick={() => swapPartPins(part.id)}>
        Swap pins
      </button>
      <button type="button" className="btn btn-danger" onClick={() => removePart(part.id)}>
        Delete
      </button>
    </div>
  );
}

function PinRows({ rows }: { rows: Array<[string, string]> }) {
  return (
    <dl className="pin-list">
      {rows.map(([name, anchor]) => (
        <div key={name} className="pin-row">
          <dt>{name}</dt>
          <dd className="mono">{anchor}</dd>
        </div>
      ))}
    </dl>
  );
}

function ResistorEditor({ part }: { part: ResistorPart }) {
  const updateResistorValue = useProject((state) => state.updateResistorValue);
  const [draft, setDraft] = useState(String(part.value));
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setDraft(String(part.value));
    setError(null);
  }, [part.id, part.value]);

  const commit = () => {
    const parsed = Number(draft);
    if (!Number.isFinite(parsed) || parsed < 1 || parsed > 10_000_000) {
      setError('Use a value from 1 Ω to 10 MΩ.');
      return;
    }
    setError(null);
    if (parsed !== part.value) updateResistorValue(part.id, parsed);
  };

  return (
    <div className="inspector-editor">
      <div className="inspector-title">
        <span className="mono">{part.name}</span>
        <span className="kind-tag">Resistor</span>
      </div>
      <label className="field-label" htmlFor={`value-${part.id}`}>
        Resistance (Ω)
      </label>
      <input
        id={`value-${part.id}`}
        className="text-input mono"
        inputMode="decimal"
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === 'Enter') {
            event.currentTarget.blur();
          }
        }}
      />
      {error ? (
        <p className="inline-error">{error}</p>
      ) : (
        <p className="small-note">Four-band code reads {formatOhms(part.value)}.</p>
      )}
      <PinRows
        rows={[
          ['Pin a', anchorLabel(part.pins.a)],
          ['Pin b', anchorLabel(part.pins.b)],
        ]}
      />
      <PartActions part={part} />
    </div>
  );
}

function LedEditor({ part }: { part: LedPart }) {
  const updateLedColor = useProject((state) => state.updateLedColor);
  const reading = useProject((state) =>
    state.circuit?.leds.find((item) => item.part_id === part.id),
  );
  return (
    <div className="inspector-editor">
      <div className="inspector-title">
        <span className="mono">{part.name}</span>
        <span className="kind-tag">LED</span>
      </div>
      <label className="field-label" htmlFor={`color-${part.id}`}>
        Lens color
      </label>
      <select
        id={`color-${part.id}`}
        className="select-input"
        value={part.color}
        onChange={(event) => updateLedColor(part.id, event.target.value as LedColor)}
      >
        {LED_COLORS.map((color) => (
          <option key={color} value={color}>
            {color.charAt(0).toUpperCase() + color.slice(1)}
          </option>
        ))}
      </select>
      <p className="reading-line">
        {reading
          ? `${reading.on ? 'Lit' : 'Off'}, ${reading.current_ma.toFixed(1)} mA (Vf ${reading.vf.toFixed(1)} V)`
          : 'No reading yet'}
      </p>
      <PinRows
        rows={[
          ['Anode +', anchorLabel(part.pins.anode)],
          ['Cathode −', anchorLabel(part.pins.cathode)],
        ]}
      />
      <p className="small-note">The flat side of the lens marks the cathode.</p>
      <PartActions part={part} />
    </div>
  );
}

function ButtonEditor({ part }: { part: ButtonPart }) {
  const setPartPressed = useProject((state) => state.setPartPressed);
  const reading = useProject((state) =>
    state.circuit?.buttons.find((item) => item.part_id === part.id),
  );
  return (
    <div className="inspector-editor">
      <div className="inspector-title">
        <span className="mono">{part.name}</span>
        <span className="kind-tag">Pushbutton</span>
      </div>
      <label className="check-row">
        <input
          type="checkbox"
          checked={part.pressed}
          onChange={(event) => setPartPressed(part.id, event.target.checked)}
        />
        <span>Pressed (simulated)</span>
      </label>
      <p className="reading-line">
        {reading ? (reading.pressed ? 'Closed' : 'Open') : 'No reading yet'}
      </p>
      <PinRows
        rows={[
          ['Pin a', anchorLabel(part.pins.a)],
          ['Pin b', anchorLabel(part.pins.b)],
        ]}
      />
      <PartActions part={part} />
    </div>
  );
}

function WireEditor({ wire }: { wire: Wire }) {
  const setWireColorById = useProject((state) => state.setWireColorById);
  const removeWire = useProject((state) => state.removeWire);
  return (
    <div className="inspector-editor">
      <div className="inspector-title">
        <span className="mono">{wire.id}</span>
        <span className="kind-tag">Wire</span>
      </div>
      <PinRows
        rows={[
          ['From', anchorLabel(wire.from)],
          ['To', anchorLabel(wire.to)],
        ]}
      />
      <span className="field-label">Wire color</span>
      <div className="wire-swatches">
        {WIRE_COLORS.map((color) => (
          <button
            key={color.name}
            type="button"
            className={wire.color === color.name ? 'swatch active' : 'swatch'}
            style={{ background: color.value }}
            title={color.name}
            aria-label={`${color.name} wire`}
            aria-pressed={wire.color === color.name}
            onClick={() => setWireColorById(wire.id, color.name)}
          />
        ))}
      </div>
      <p className="small-note">Wire color {wireColorValue(wire.color)}.</p>
      <div className="inspector-actions">
        <button type="button" className="btn btn-danger" onClick={() => removeWire(wire.id)}>
          Delete
        </button>
      </div>
    </div>
  );
}

export function Inspector() {
  const project = useProject((state) => state.project);
  const selection = useProject((state) => state.selection);
  if (!project) return null;

  const part =
    selection.kind === 'part' ? project.parts.find((item) => item.id === selection.id) : undefined;
  const wire =
    selection.kind === 'wire' ? project.wires.find((item) => item.id === selection.id) : undefined;

  return (
    <section className="dock-section inspector">
      <h3>Inspector</h3>
      <BenchControls />
      {part?.kind === 'resistor' && <ResistorEditor part={part} />}
      {part?.kind === 'led' && <LedEditor part={part} />}
      {part?.kind === 'button' && <ButtonEditor part={part} />}
      {wire && <WireEditor wire={wire} />}
      {!part && !wire && (
        <p className="muted">Select a part or wire on the bench to edit its value or pins.</p>
      )}
    </section>
  );
}
