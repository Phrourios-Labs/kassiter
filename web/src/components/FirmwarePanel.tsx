import { useEffect, useId, useRef, useState } from 'react';
import {
  DEFAULT_BLINK_SKETCH,
  FirmwareSimulation,
  normalizeFirmware,
  type FirmwareSimState,
} from '../firmware';
import { useProject } from '../state/project';
import '../firmware.css';

const IDLE_SIM: FirmwareSimState = {
  running: false,
  pin13: false,
  cycles: 0,
  error: null,
};

function formatCycles(cycles: number): string {
  return Math.floor(cycles)
    .toString()
    .replace(/\B(?=(\d{3})+(?!\d))/g, ',');
}

export function FirmwarePanel() {
  const project = useProject((state) => state.project);
  const updateFirmwareFile = useProject((state) => state.updateFirmwareFile);
  const [selectedPath, setSelectedPath] = useState<string | null>(null);
  const [simState, setSimState] = useState<FirmwareSimState>(IDLE_SIM);
  const simRef = useRef<FirmwareSimulation | null>(null);
  const headingId = useId();
  const fileSelectId = useId();
  const editorId = useId();
  const noteId = useId();
  const projectId = project?.id ?? null;

  useEffect(() => {
    setSelectedPath(null);
    setSimState(IDLE_SIM);
    return () => {
      const simulation = simRef.current;
      simRef.current = null;
      simulation?.stop();
    };
  }, [projectId]);

  if (!project) return null;

  const firmware = normalizeFirmware(project.firmware);
  const files = firmware.files;
  const activeFile =
    files.find((file) => file.path === selectedPath) ??
    files.find((file) => file.path === firmware.entry) ??
    files[0];
  const entryFile = files.find((file) => file.path === firmware.entry) ?? files[0];
  const canReset = entryFile.content !== DEFAULT_BLINK_SKETCH;
  const running = simState.running;

  const syncPin13 = (high: boolean) => {
    const store = useProject.getState();
    const desired: 'high' | 'low' = high ? 'high' : 'low';
    if ((store.project?.bench.outputs.D13 ?? 'off') !== desired) {
      store.setOutput('D13', desired);
    }
  };

  const handleRun = () => {
    simRef.current?.stop();
    const simulation = new FirmwareSimulation({
      onState: setSimState,
      onPin13: syncPin13,
    });
    simRef.current = simulation;
    setSimState(simulation.start());
  };

  const handleStop = () => {
    const simulation = simRef.current;
    if (!simulation) {
      setSimState(IDLE_SIM);
      return;
    }
    setSimState(simulation.stop());
  };

  const handleReset = () => {
    if (!canReset) return;
    updateFirmwareFile(entryFile.path, DEFAULT_BLINK_SKETCH);
    setSelectedPath(null);
  };

  return (
    <section className="dock-section firmware-panel" aria-labelledby={headingId}>
      <p className="eyebrow">Firmware sketchbook</p>
      <h3 id={headingId}>Blink on Uno</h3>
      <p className="lede">Edit the sketch for the Uno. Changes save with the project.</p>

      {files.length > 1 ? (
        <div className="firmware-field">
          <label className="field-label" htmlFor={fileSelectId}>
            Sketch file
          </label>
          <select
            id={fileSelectId}
            className="select-input mono"
            value={activeFile.path}
            onChange={(event) => setSelectedPath(event.target.value)}
          >
            {files.map((file) => (
              <option key={file.path} value={file.path}>
                {file.path}
              </option>
            ))}
          </select>
        </div>
      ) : (
        <div className="firmware-file-row">
          <span className="field-label">Sketch file</span>
          <span className="mono firmware-file-name">{activeFile.path}</span>
        </div>
      )}

      <div className="firmware-field">
        <label className="field-label" htmlFor={editorId}>
          Sketch source
        </label>
        <textarea
          id={editorId}
          className="firmware-editor mono"
          value={activeFile.content}
          onChange={(event) => updateFirmwareFile(activeFile.path, event.target.value)}
          spellCheck={false}
          autoCapitalize="off"
          autoCorrect="off"
          aria-describedby={noteId}
          rows={12}
        />
      </div>

      <div className="firmware-actions">
        <button
          type="button"
          className={running ? 'btn' : 'btn btn-primary'}
          onClick={running ? handleStop : handleRun}
        >
          {running ? 'Stop simulation' : 'Run simulation'}
        </button>
        <button
          type="button"
          className="btn"
          onClick={handleReset}
          disabled={!canReset}
          title="Restore the entry file to the built-in Blink sketch"
        >
          Reset Blink source
        </button>
      </div>

      <div className="firmware-status">
        <span
          className={running ? 'firmware-state is-running' : 'firmware-state'}
          role="status"
          aria-live="polite"
        >
          <span className="firmware-dot" aria-hidden="true" />
          {simState.error
            ? 'Simulation error'
            : running
              ? 'Simulation running'
              : simState.cycles > 0
                ? 'Simulation stopped'
                : 'Simulation idle'}
        </span>
        <span className="mono firmware-readout">
          D13 {simState.pin13 ? 'HIGH' : 'LOW'} · {formatCycles(simState.cycles)} cycles
        </span>
      </div>

      {simState.error && (
        <p className="inline-error" role="alert">
          {simState.error}
        </p>
      )}

      <p className="small-note" id={noteId}>
        Run executes the built-in compiled Blink image (ATmega328P, PB5/D13). Sketch edits save
        to the project, but source compilation is not built yet.
      </p>
    </section>
  );
}
