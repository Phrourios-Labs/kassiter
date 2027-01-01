import { useEffect, useMemo, useState } from 'react';
import '../diagnostics.css';
import { useProject } from '../state/project';
import {
  BUZZER_RATED_VALUES,
  CAPACITOR_NF_MAX,
  CAPACITOR_NF_MIN,
  DIODE_MODELS,
  ELECTROLYTIC_UF_MAX,
  ELECTROLYTIC_UF_MIN,
  ELECTROLYTIC_VOLTAGE_MAX,
  ELECTROLYTIC_VOLTAGE_MIN,
  LED_COLORS,
  WIRE_COLORS,
  formatBuzzerValue,
  formatCapacitanceNf,
  formatElectrolyticValue,
  wireColorValue,
} from '../state/docOps';
import { anchorLabel, projectBoard } from '../scene/layout';
import { formatOhms } from '../scene/BreadboardParts';
import { getModule, modulePin } from '../modules/catalog';
import type { CircuitModule, ModuleInstance, ProjectDoc } from '../types';
import type {
  ButtonPart,
  BuzzerPart,
  BuzzerRatedV,
  CapacitorPart,
  CircuitProbe,
  DiodeModel,
  DiodePart,
  ElectrolyticPart,
  LedColor,
  LedPart,
  Part,
  ResistorPart,
  Wire,
} from '../types';

function formatCurrent(ma: number): string {
  const abs = Math.abs(ma);
  if (abs < 0.0005) return '0 mA';
  if (abs < 1) return `${(ma * 1000).toFixed(1)} µA`;
  if (abs < 100) return `${ma.toFixed(2)} mA`;
  return `${ma.toFixed(1)} mA`;
}

function formatVoltage(value: number): string {
  if (Math.abs(value) < 0.0005) return '0 V';
  if (Math.abs(value) < 10) return `${value.toFixed(3)} V`;
  return `${value.toFixed(2)} V`;
}

function BenchControls() {
  const project = useProject((state) => state.project);
  const setBenchPower = useProject((state) => state.setBenchPower);
  const setOutput = useProject((state) => state.setOutput);
  const [picked, setPicked] = useState<string | null>(null);
  if (!project) return null;
  const power = project.bench.power;
  const board = projectBoard(project);
  const driven = board.outputs.find((name) => name in project.bench.outputs);
  const pin = picked && board.outputs.includes(picked) ? picked : driven ?? board.defaultOutput;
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
        <label htmlFor="output-pin">Output pin</label>
        <select
          id="output-pin"
          className="select-input"
          value={pin}
          onChange={(event) => setPicked(event.target.value)}
        >
          {board.outputs.map((name) => (
            <option key={name} value={name}>
              {name in project.bench.outputs ? `${name} (${project.bench.outputs[name]})` : name}
            </option>
          ))}
        </select>
      </div>
      <div className="control-row">
        <label htmlFor="output-state">{pin} output</label>
        <select
          id="output-state"
          className="select-input"
          value={project.bench.outputs[pin] ?? 'off'}
          onChange={(event) => setOutput(pin, event.target.value as 'high' | 'low' | 'off')}
        >
          <option value="high">High ({board.logicV} V)</option>
          <option value="low">Low (0 V)</option>
          <option value="off">Off (high-Z)</option>
        </select>
      </div>
    </div>
  );
}

function PartActions({ part }: { part: Part }) {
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

function ReadingRows({ rows }: { rows: Array<[string, string]> }) {
  return (
    <div className="insp-reading-block">
      {rows.map(([label, value]) => (
        <div key={label} className="insp-reading-row">
          <span>{label}</span>
          <span>{value}</span>
        </div>
      ))}
    </div>
  );
}

function PinRows({
  rows,
  probeByAnchor,
}: {
  rows: Array<[string, string]>;
  probeByAnchor: Map<string, CircuitProbe>;
}) {
  return (
    <dl className="insp-pin-list">
      {rows.map(([name, anchor]) => {
        const probe = probeByAnchor.get(anchor);
        return (
          <div key={name} className="insp-pin-row">
            <div className="insp-pin-top">
              <dt className="insp-pin-label">{name}</dt>
              <dd className="insp-pin-anchor" title={anchor}>
                {anchorLabel(anchor)}
              </dd>
            </div>
            {probe ? (
              <>
                <div className="insp-pin-meta">
                  <span className="insp-pin-net">{probe.net_label}</span>
                  <span className={`dx-kind dx-kind-${probe.kind}`}>{probe.kind}</span>
                  <span className="insp-pin-v">{formatVoltage(probe.voltage)}</span>
                </div>
                <div className="insp-pin-source">Connected: {probe.source}</div>
              </>
            ) : (
              <div className="insp-pin-meta">Not in the circuit check</div>
            )}
          </div>
        );
      })}
    </dl>
  );
}

function pinNetText(anchor: string, probeByAnchor: Map<string, CircuitProbe>): string {
  const probe = probeByAnchor.get(anchor);
  if (!probe) return 'not connected';
  return `${probe.net_label} (${probe.kind}, ${formatVoltage(probe.voltage)})`;
}

function ConnectionSummary({ text }: { text: string }) {
  return <p className="insp-summary">{text}</p>;
}

function ResistorEditor({
  part,
  probeByAnchor,
}: {
  part: ResistorPart;
  probeByAnchor: Map<string, CircuitProbe>;
}) {
  const updateResistorValue = useProject((state) => state.updateResistorValue);
  const reading = useProject((state) =>
    state.circuit?.resistors.find((item) => item.part_id === part.id),
  );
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
      {reading ? (
        <ReadingRows
          rows={[
            ['Resistance', formatOhms(part.value)],
            ['Current', formatCurrent(reading.current_ma)],
            ['Voltage drop', formatVoltage(reading.voltage_drop_v)],
          ]}
        />
      ) : (
        <p className="reading-line">No reading yet</p>
      )}
      <PinRows
        rows={[
          ['Pin a', part.pins.a],
          ['Pin b', part.pins.b],
        ]}
        probeByAnchor={probeByAnchor}
      />
      <ConnectionSummary
        text={`Between ${pinNetText(part.pins.a, probeByAnchor)} and ${pinNetText(part.pins.b, probeByAnchor)}.`}
      />
      <PartActions part={part} />
    </div>
  );
}

function LedEditor({
  part,
  probeByAnchor,
}: {
  part: LedPart;
  probeByAnchor: Map<string, CircuitProbe>;
}) {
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
      {reading ? (
        <ReadingRows
          rows={[
            ['State', reading.on ? 'Lit' : 'Off'],
            ['Current', formatCurrent(reading.current_ma)],
            ['Forward drop', formatVoltage(reading.voltage_drop_v)],
            ['Rated Vf', `${reading.vf.toFixed(1)} V`],
          ]}
        />
      ) : (
        <p className="reading-line">No reading yet</p>
      )}
      <PinRows
        rows={[
          ['Anode +', part.pins.anode],
          ['Cathode −', part.pins.cathode],
        ]}
        probeByAnchor={probeByAnchor}
      />
      <ConnectionSummary
        text={`Anode on ${pinNetText(part.pins.anode, probeByAnchor)}; cathode on ${pinNetText(part.pins.cathode, probeByAnchor)}.`}
      />
      <p className="small-note">The flat side of the lens marks the cathode.</p>
      <PartActions part={part} />
    </div>
  );
}

function ButtonEditor({
  part,
  probeByAnchor,
}: {
  part: ButtonPart;
  probeByAnchor: Map<string, CircuitProbe>;
}) {
  const setPartPressed = useProject((state) => state.setPartPressed);
  const reading = useProject((state) =>
    state.circuit?.buttons.find((item) => item.part_id === part.id),
  );
  const probeA = probeByAnchor.get(part.pins.a);
  const probeB = probeByAnchor.get(part.pins.b);
  const across = probeA && probeB ? Math.abs(probeA.voltage - probeB.voltage) : null;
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
      <ReadingRows
        rows={[
          ['State', reading ? (reading.pressed ? 'Closed' : 'Open') : 'No reading yet'],
          ['Voltage across', across === null ? 'No reading yet' : formatVoltage(across)],
        ]}
      />
      <PinRows
        rows={[
          ['Pin a', part.pins.a],
          ['Pin b', part.pins.b],
        ]}
        probeByAnchor={probeByAnchor}
      />
      <ConnectionSummary
        text={`Between ${pinNetText(part.pins.a, probeByAnchor)} and ${pinNetText(part.pins.b, probeByAnchor)}.`}
      />
      <PartActions part={part} />
    </div>
  );
}


function CapacitorEditor({
  part,
  probeByAnchor,
}: {
  part: CapacitorPart;
  probeByAnchor: Map<string, CircuitProbe>;
}) {
  const updateCapacitor = useProject((state) => state.updateCapacitor);
  const reading = useProject((state) =>
    state.circuit?.capacitors?.find(
      (item) => item.part_id === part.id && item.kind === 'capacitor',
    ),
  );
  const [draft, setDraft] = useState(String(part.capacitance_nf));
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setDraft(String(part.capacitance_nf));
    setError(null);
  }, [part.id, part.capacitance_nf]);

  const commit = () => {
    const parsed = Number(draft);
    if (
      !Number.isFinite(parsed) ||
      parsed < CAPACITOR_NF_MIN ||
      parsed > CAPACITOR_NF_MAX
    ) {
      setError('Use a capacitance from 0.1 nF to 10000000 nF.');
      return;
    }
    setError(null);
    if (parsed !== part.capacitance_nf) updateCapacitor(part.id, parsed);
  };

  return (
    <div className="inspector-editor">
      <div className="inspector-title">
        <span className="mono">{part.name}</span>
        <span className="kind-tag">Capacitor</span>
      </div>
      <label className="field-label" htmlFor={`cap-${part.id}`}>
        Capacitance (nF)
      </label>
      <input
        id={`cap-${part.id}`}
        className="text-input mono"
        inputMode="decimal"
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === 'Enter') event.currentTarget.blur();
        }}
      />
      {error ? (
        <p className="inline-error">{error}</p>
      ) : (
        <p className="small-note">Reads {formatCapacitanceNf(part.capacitance_nf)}.</p>
      )}
      {reading ? (
        <ReadingRows
          rows={[
            ['Capacitance', formatCapacitanceNf(part.capacitance_nf)],
            ['Voltage drop', formatVoltage(reading.voltage_drop_v)],
          ]}
        />
      ) : (
        <p className="reading-line">No reading yet</p>
      )}
      <PinRows
        rows={[
          ['Pin a', part.pins.a],
          ['Pin b', part.pins.b],
        ]}
        probeByAnchor={probeByAnchor}
      />
      <ConnectionSummary
        text={`Between ${pinNetText(part.pins.a, probeByAnchor)} and ${pinNetText(part.pins.b, probeByAnchor)}.`}
      />
      <p className="small-note">The DC check treats a capacitor as an open circuit.</p>
      <PartActions part={part} />
    </div>
  );
}

function ElectrolyticEditor({
  part,
  probeByAnchor,
}: {
  part: ElectrolyticPart;
  probeByAnchor: Map<string, CircuitProbe>;
}) {
  const updateElectrolytic = useProject((state) => state.updateElectrolytic);
  const reading = useProject((state) =>
    state.circuit?.capacitors?.find(
      (item) => item.part_id === part.id && item.kind === 'electrolytic',
    ),
  );
  const [capDraft, setCapDraft] = useState(String(part.capacitance_uf));
  const [voltageDraft, setVoltageDraft] = useState(String(part.voltage));
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setCapDraft(String(part.capacitance_uf));
    setVoltageDraft(String(part.voltage));
    setError(null);
  }, [part.id, part.capacitance_uf, part.voltage]);

  const commit = () => {
    const capacitance = Number(capDraft);
    const voltage = Number(voltageDraft);
    if (
      !Number.isFinite(capacitance) ||
      capacitance < ELECTROLYTIC_UF_MIN ||
      capacitance > ELECTROLYTIC_UF_MAX
    ) {
      setError('Use a capacitance from 0.1 µF to 100000 µF.');
      return;
    }
    if (
      !Number.isFinite(voltage) ||
      voltage < ELECTROLYTIC_VOLTAGE_MIN ||
      voltage > ELECTROLYTIC_VOLTAGE_MAX
    ) {
      setError('Use a voltage rating from 1 V to 100 V.');
      return;
    }
    setError(null);
    const patch: { capacitance_uf?: number; voltage?: number } = {};
    if (capacitance !== part.capacitance_uf) patch.capacitance_uf = capacitance;
    if (voltage !== part.voltage) patch.voltage = voltage;
    if (patch.capacitance_uf !== undefined || patch.voltage !== undefined) {
      updateElectrolytic(part.id, patch);
    }
  };

  return (
    <div className="inspector-editor">
      <div className="inspector-title">
        <span className="mono">{part.name}</span>
        <span className="kind-tag">Electrolytic</span>
      </div>
      <label className="field-label" htmlFor={`ecap-${part.id}`}>
        Capacitance (µF)
      </label>
      <input
        id={`ecap-${part.id}`}
        className="text-input mono"
        inputMode="decimal"
        value={capDraft}
        onChange={(event) => setCapDraft(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === 'Enter') event.currentTarget.blur();
        }}
      />
      <label className="field-label" htmlFor={`evolt-${part.id}`}>
        Voltage rating (V)
      </label>
      <input
        id={`evolt-${part.id}`}
        className="text-input mono"
        inputMode="decimal"
        value={voltageDraft}
        onChange={(event) => setVoltageDraft(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === 'Enter') event.currentTarget.blur();
        }}
      />
      {error ? (
        <p className="inline-error">{error}</p>
      ) : (
        <p className="small-note">
          Reads {formatElectrolyticValue(part.capacitance_uf, part.voltage)}.
        </p>
      )}
      {reading ? (
        <ReadingRows
          rows={[
            ['Voltage drop', formatVoltage(reading.voltage_drop_v)],
            ['Reversed', reading.reverse ? 'Yes' : 'No'],
            ['Over voltage', reading.overvoltage ? 'Yes' : 'No'],
          ]}
        />
      ) : (
        <p className="reading-line">No reading yet</p>
      )}
      <PinRows
        rows={[
          ['Plus +', part.pins.plus],
          ['Minus −', part.pins.minus],
        ]}
        probeByAnchor={probeByAnchor}
      />
      <ConnectionSummary
        text={`Plus on ${pinNetText(part.pins.plus, probeByAnchor)}; minus on ${pinNetText(part.pins.minus, probeByAnchor)}.`}
      />
      <p className="small-note">
        The stripe marks the minus lead. The DC check treats it as open and flags
        reverse polarity or over voltage.
      </p>
      <PartActions part={part} />
    </div>
  );
}

function DiodeEditor({
  part,
  probeByAnchor,
}: {
  part: DiodePart;
  probeByAnchor: Map<string, CircuitProbe>;
}) {
  const updateDiodeModel = useProject((state) => state.updateDiodeModel);
  const reading = useProject((state) =>
    state.circuit?.diodes?.find((item) => item.part_id === part.id),
  );
  const limit = part.model === '1N4148' ? '0.2 A' : '1 A';
  return (
    <div className="inspector-editor">
      <div className="inspector-title">
        <span className="mono">{part.name}</span>
        <span className="kind-tag">Diode</span>
      </div>
      <label className="field-label" htmlFor={`model-${part.id}`}>
        Model
      </label>
      <select
        id={`model-${part.id}`}
        className="select-input"
        value={part.model}
        onChange={(event) => updateDiodeModel(part.id, event.target.value as DiodeModel)}
      >
        {DIODE_MODELS.map((model) => (
          <option key={model} value={model}>
            {model}
          </option>
        ))}
      </select>
      {reading ? (
        <ReadingRows
          rows={[
            ['State', reading.forward ? 'Forward' : 'Blocked'],
            ['Current', formatCurrent(reading.current_ma)],
            ['Forward drop', formatVoltage(reading.voltage_drop_v)],
          ]}
        />
      ) : (
        <p className="reading-line">No reading yet</p>
      )}
      <PinRows
        rows={[
          ['Anode +', part.pins.anode],
          ['Cathode −', part.pins.cathode],
        ]}
        probeByAnchor={probeByAnchor}
      />
      <ConnectionSummary
        text={`Anode on ${pinNetText(part.pins.anode, probeByAnchor)}; cathode on ${pinNetText(part.pins.cathode, probeByAnchor)}.`}
      />
      <p className="small-note">
        The band marks the cathode. Forward current limit {limit}.
      </p>
      <PartActions part={part} />
    </div>
  );
}

function BuzzerEditor({
  part,
  probeByAnchor,
}: {
  part: BuzzerPart;
  probeByAnchor: Map<string, CircuitProbe>;
}) {
  const updateBuzzerRatedV = useProject((state) => state.updateBuzzerRatedV);
  const reading = useProject((state) =>
    state.circuit?.buzzers?.find((item) => item.part_id === part.id),
  );
  return (
    <div className="inspector-editor">
      <div className="inspector-title">
        <span className="mono">{part.name}</span>
        <span className="kind-tag">Buzzer</span>
      </div>
      <label className="field-label" htmlFor={`rated-${part.id}`}>
        Rated voltage
      </label>
      <select
        id={`rated-${part.id}`}
        className="select-input"
        value={String(part.rated_v)}
        onChange={(event) =>
          updateBuzzerRatedV(part.id, Number(event.target.value) as BuzzerRatedV)
        }
      >
        {BUZZER_RATED_VALUES.map((value) => (
          <option key={value} value={String(value)}>
            {formatBuzzerValue(value)}
          </option>
        ))}
      </select>
      {reading ? (
        <ReadingRows
          rows={[
            ['State', reading.sounding ? 'Sounding' : 'Silent'],
            ['Voltage', formatVoltage(reading.voltage_v)],
            ['Current', formatCurrent(reading.current_ma)],
          ]}
        />
      ) : (
        <p className="reading-line">No reading yet</p>
      )}
      <PinRows
        rows={[
          ['Plus +', part.pins.plus],
          ['Minus −', part.pins.minus],
        ]}
        probeByAnchor={probeByAnchor}
      />
      <ConnectionSummary
        text={`Plus on ${pinNetText(part.pins.plus, probeByAnchor)}; minus on ${pinNetText(part.pins.minus, probeByAnchor)}.`}
      />
      <p className="small-note">Bench reading only. Kassiter plays no audio.</p>
      <PartActions part={part} />
    </div>
  );
}

function WireEditor({
  wire,
  probeByAnchor,
}: {
  wire: Wire;
  probeByAnchor: Map<string, CircuitProbe>;
}) {
  const setWireColorById = useProject((state) => state.setWireColorById);
  const removeWire = useProject((state) => state.removeWire);
  const fromProbe = probeByAnchor.get(wire.from);
  return (
    <div className="inspector-editor">
      <div className="inspector-title">
        <span className="mono">{wire.id}</span>
        <span className="kind-tag">Wire</span>
      </div>
      <PinRows
        rows={[
          ['From', wire.from],
          ['To', wire.to],
        ]}
        probeByAnchor={probeByAnchor}
      />
      <ConnectionSummary
        text={
          fromProbe
            ? `Ideal wire, 0 V drop. Both ends sit on ${fromProbe.net_label} (${fromProbe.kind}) at ${formatVoltage(fromProbe.voltage)}, connected to ${fromProbe.source}.`
            : 'This wire is not part of the circuit check.'
        }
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

function ModuleEditor({
  module,
  project,
  probeByAnchor,
  circuitModule,
}: {
  module: ModuleInstance;
  project: ProjectDoc;
  probeByAnchor: Map<string, CircuitProbe>;
  circuitModule: CircuitModule | undefined;
}) {
  const selection = useProject((state) => state.selection);
  const selectModule = useProject((state) => state.selectModule);
  const rotateModule = useProject((state) => state.rotateModule);
  const removeModule = useProject((state) => state.removeModule);
  const def = getModule(module.template);
  if (!def) {
    return (
      <div className="inspector-editor">
        <div className="inspector-title">
          <span className="mono">{module.id}</span>
          <span className="kind-tag">Module</span>
        </div>
        <p className="inline-error">Template {module.template} is not in the catalog.</p>
        <div className="inspector-actions">
          <button type="button" className="btn btn-danger" onClick={() => removeModule(module.id)}>
            Remove
          </button>
        </div>
      </div>
    );
  }
  const activePin = selection.kind === 'module' && selection.id === module.id ? selection.pin : undefined;
  const wired = new Set<string>();
  const partners = new Map<string, string[]>();
  for (const wire of project.wires) {
    wired.add(wire.from);
    wired.add(wire.to);
    if (wire.from.startsWith(`${module.id}:`)) {
      const list = partners.get(wire.from) ?? [];
      list.push(wire.to);
      partners.set(wire.from, list);
    }
    if (wire.to.startsWith(`${module.id}:`)) {
      const list = partners.get(wire.to) ?? [];
      list.push(wire.from);
      partners.set(wire.to, list);
    }
  }
  const activeDefPin = activePin ? modulePin(def, activePin) : null;
  const activeAnchor = activePin ? `${module.id}:${activePin}` : null;
  const activeProbe = activeAnchor ? probeByAnchor.get(activeAnchor) : undefined;
  const poweredText = circuitModule
    ? circuitModule.powered
      ? `Powered${circuitModule.supply_v !== null ? `, supply ${formatVoltage(circuitModule.supply_v)}` : ''}`
      : 'Not powered by a board supply'
    : 'No circuit reading yet';

  return (
    <div className="inspector-editor module-editor" data-testid="module-inspector">
      <div className="inspector-title">
        <span className="mono">{def.name}</span>
        <span className="kind-tag">{def.category}</span>
      </div>
      <p className="small-note">{def.summary}</p>
      <ReadingRows
        rows={[
          ['Instance', module.id],
          ['Interface', def.interface],
          [
            'Supply',
            `${def.supply.min_v} to ${def.supply.max_v} V (nominal ${def.supply.nominal_v} V)`,
          ],
          ['Logic', `${def.logic_v} V${def.inputs_5v_tolerant ? ', 5 V tolerant inputs' : ', 5 V inputs not allowed'}`],
          ['Power', poweredText],
          ...(circuitModule?.ground_v !== null && circuitModule?.ground_v !== undefined
            ? ([['Ground', formatVoltage(circuitModule.ground_v)]] as Array<[string, string]>)
            : []),
          ['Placement', `${module.rotation}° at ${module.position[0].toFixed(1)}, ${module.position[2].toFixed(1)}`],
        ]}
      />
      <span className="field-label">Pins</span>
      <div className="module-pin-list">
        {def.pins.map((pin) => {
          const anchor = `${module.id}:${pin.name}`;
          const probe = probeByAnchor.get(anchor);
          const isWired = wired.has(anchor);
          const label = pin.label || pin.name;
          const isActive = activePin === pin.name;
          return (
            <button
              key={pin.name}
              type="button"
              className={isActive ? 'module-pin-row active' : 'module-pin-row'}
              aria-pressed={isActive}
              onClick={() => selectModule(module.id, pin.name)}
            >
              <span className="module-pin-main">
                <span className="module-pin-name mono">{label}</span>
                <span className={`module-use module-use-${pin.use}`}>{pin.use}</span>
                <span className={isWired ? 'module-pin-state is-wired' : 'module-pin-state'}>
                  {isWired ? 'wired' : 'unwired'}
                </span>
              </span>
              <span className="module-pin-role">{pin.role}</span>
              {probe && (
                <span className="module-pin-probe">
                  {probe.net_label}, {formatVoltage(probe.voltage)}
                </span>
              )}
            </button>
          );
        })}
      </div>
      {activePin && activeDefPin && activeAnchor && (
        <div className="module-pin-detail" data-testid="module-pin-detail">
          <ReadingRows
            rows={[
              ['Pin', `${activeDefPin.label || activeDefPin.name} (${activeDefPin.name})`],
              ['Use', activeDefPin.use],
              ['Role', activeDefPin.role],
              ['Wired', wired.has(activeAnchor) ? 'Yes' : 'No'],
              [
                'Connected to',
                (partners.get(activeAnchor) ?? []).length > 0
                  ? (partners.get(activeAnchor) ?? []).map((item) => anchorLabel(item)).join(', ')
                  : 'Nothing yet',
              ],
              [
                'Reading',
                activeProbe
                  ? `${activeProbe.net_label}, ${formatVoltage(activeProbe.voltage)}`
                  : 'Not in the circuit check',
              ],
            ]}
          />
        </div>
      )}
      {def.notes && def.notes.length > 0 && (
        <p className="small-note">{def.notes.join(' ')}</p>
      )}
      <div className="inspector-actions">
        <button type="button" className="btn" onClick={() => rotateModule(module.id)}>
          Rotate 90°
        </button>
        <button type="button" className="btn btn-danger" onClick={() => removeModule(module.id)}>
          Remove module
        </button>
      </div>
    </div>
  );
}

export function Inspector() {
  const project = useProject((state) => state.project);
  const selection = useProject((state) => state.selection);
  const circuit = useProject((state) => state.circuit);
  const probeByAnchor = useMemo(() => {
    const map = new Map<string, CircuitProbe>();
    for (const probe of circuit?.probes ?? []) map.set(probe.anchor, probe);
    return map;
  }, [circuit]);

  if (!project) return null;

  const part =
    selection.kind === 'part' ? project.parts.find((item) => item.id === selection.id) : undefined;
  const wire =
    selection.kind === 'wire' ? project.wires.find((item) => item.id === selection.id) : undefined;
  const module =
    selection.kind === 'module'
      ? project.modules.find((item) => item.id === selection.id)
      : undefined;
  const circuitModule = module
    ? circuit?.modules?.find((item) => item.module_id === module.id)
    : undefined;
  const issueCount = circuit?.warnings.length ?? 0;

  return (
    <section className="dock-section inspector">
      <h3>Inspector</h3>
      <BenchControls />
      {part?.kind === 'resistor' && (
        <ResistorEditor part={part} probeByAnchor={probeByAnchor} />
      )}
      {part?.kind === 'led' && <LedEditor part={part} probeByAnchor={probeByAnchor} />}
      {part?.kind === 'button' && <ButtonEditor part={part} probeByAnchor={probeByAnchor} />}
      {part?.kind === 'capacitor' && (
        <CapacitorEditor part={part} probeByAnchor={probeByAnchor} />
      )}
      {part?.kind === 'electrolytic' && (
        <ElectrolyticEditor part={part} probeByAnchor={probeByAnchor} />
      )}
      {part?.kind === 'diode' && <DiodeEditor part={part} probeByAnchor={probeByAnchor} />}
      {part?.kind === 'buzzer' && <BuzzerEditor part={part} probeByAnchor={probeByAnchor} />}
      {wire && <WireEditor wire={wire} probeByAnchor={probeByAnchor} />}
      {module && (
        <ModuleEditor
          module={module}
          project={project}
          probeByAnchor={probeByAnchor}
          circuitModule={circuitModule}
        />
      )}
      {!part && !wire && !module && (
        <div className="insp-empty">
          <p className="muted">
            Select a part, module or wire on the bench to inspect pins, nets and live readings.
          </p>
          {circuit && (
            <p className="insp-quiet">
              Bench {circuit.powered ? 'powered' : 'off'}, supply{' '}
              {formatCurrent(circuit.supply.current_ma)},{' '}
              {issueCount === 0
                ? 'no issues'
                : `${issueCount} issue${issueCount === 1 ? '' : 's'} in Diagnostics`}
            </p>
          )}
        </div>
      )}
    </section>
  );
}
