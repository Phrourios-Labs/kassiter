import { useProject } from '../state/project';

const STATUS_LABEL: Record<string, string> = {
  off: 'Power off',
  ok: 'OK',
  warning: 'Warning',
  error: 'Error',
};

function ma(value: number): string {
  const rounded = Math.abs(value) < 0.005 ? 0 : value;
  return `${rounded.toFixed(1)} mA`;
}

export function Diagnostics() {
  const project = useProject((state) => state.project);
  const circuit = useProject((state) => state.circuit);
  const circuitError = useProject((state) => state.circuitError);
  if (!project) return null;

  return (
    <section className="dock-section diagnostics">
      <h3>Circuit check</h3>
      {circuitError && (
        <p className="inline-error" role="status">
          {circuitError}
        </p>
      )}
      {!circuit && !circuitError && <p className="small-note">Checking the bench</p>}
      {circuit && (
        <>
          <div className="diag-head">
            <span className={`diag-chip diag-${circuit.status}`}>
              {STATUS_LABEL[circuit.status] ?? circuit.status}
            </span>
            {circuit.short && <span className="diag-chip diag-error">Short</span>}
            {!circuit.powered && <span className="diag-note">Readings are zero until power is on.</span>}
          </div>

          {circuit.warnings.length > 0 && (
            <ul className="warning-list">
              {circuit.warnings.map((warning, index) => (
                <li key={`${warning.code}-${index}`} className={`warn-${warning.severity}`}>
                  {warning.message}
                </li>
              ))}
            </ul>
          )}

          <div className="readout-list">
            {circuit.leds.map((led) => (
              <div key={led.part_id} className="readout-row">
                <span className="mono">{led.name}</span>
                <span className={led.on ? 'readout-good' : 'muted'}>
                  {led.on ? 'Lit' : 'Off'}, {ma(led.current_ma)}
                </span>
              </div>
            ))}
            {circuit.resistors.map((resistor) => (
              <div key={resistor.part_id} className="readout-row">
                <span className="mono">{resistor.name}</span>
                <span className="muted">{ma(resistor.current_ma)}</span>
              </div>
            ))}
            {circuit.buttons.map((button) => (
              <div key={button.part_id} className="readout-row">
                <span className="mono">{button.name}</span>
                <span className="muted">{button.pressed ? 'Closed' : 'Open'}</span>
              </div>
            ))}
            <div className="readout-row readout-supply">
              <span>5 V supply</span>
              <span className="mono">{ma(circuit.supply.current_ma)}</span>
            </div>
            <div className="readout-row">
              <span>D13 source</span>
              <span className="mono">{ma(circuit.supply.d13_current_ma)}</span>
            </div>
          </div>

          {circuit.leds.length === 0 && circuit.resistors.length === 0 && (
            <p className="small-note">No parts on the breadboard yet. Pick one from the parts tray.</p>
          )}
        </>
      )}
      <p className="small-note">
        DC model: 5 V and 3V3 rails, D13 output, resistors, LEDs and buttons. No firmware or
        transient model yet.
      </p>
    </section>
  );
}
