import { useEffect, useId, useRef, useState } from 'react';
import { ApiError, compileFirmware } from '../api';
import {
  blinkSketch,
  FirmwareSimulation,
  normalizeFirmware,
  type FirmwareSimState,
} from '../firmware';
import { useProject } from '../state/project';
import { projectBoard } from '../scene/layout';
import '../firmware.css';

const IDLE_SIM: FirmwareSimState = {
  running: false,
  pin13: false,
  cycles: 0,
  error: null,
};

type CompileFailure = {
  message: string;
  diagnostics: string;
  output: string;
};

function formatCycles(cycles: number): string {
  return Math.floor(cycles)
    .toString()
    .replace(/\B(?=(\d{3})+(?!\d))/g, ',');
}

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

export function FirmwarePanel() {
  const project = useProject((state) => state.project);
  const serverOnline = useProject((state) => state.serverOnline);
  const saveState = useProject((state) => state.saveState);
  const flushSave = useProject((state) => state.flushSave);
  const updateFirmwareFile = useProject((state) => state.updateFirmwareFile);
  const [selectedPath, setSelectedPath] = useState<string | null>(null);
  const [simState, setSimState] = useState<FirmwareSimState>(IDLE_SIM);
  const [compiling, setCompiling] = useState(false);
  const [compileFailure, setCompileFailure] = useState<CompileFailure | null>(null);
  const [simSource, setSimSource] = useState<'compiled' | 'builtin' | null>(null);
  const [compiledInfo, setCompiledInfo] = useState<string | null>(null);
  const simRef = useRef<FirmwareSimulation | null>(null);
  const compileToken = useRef(0);
  const headingId = useId();
  const fileSelectId = useId();
  const editorId = useId();
  const noteId = useId();
  const projectId = project?.id ?? null;

  useEffect(() => {
    compileToken.current += 1;
    setSelectedPath(null);
    setSimState(IDLE_SIM);
    setCompiling(false);
    setCompileFailure(null);
    setSimSource(null);
    setCompiledInfo(null);
    const simulation = simRef.current;
    simRef.current = null;
    simulation?.stop();
    useProject.getState().setRuntimeOutput('D13', 'off');
    return () => {
      compileToken.current += 1;
      const current = simRef.current;
      simRef.current = null;
      current?.stop();
      useProject.getState().setRuntimeOutput('D13', 'off');
    };
  }, [projectId]);

  if (!project) return null;

  const firmware = normalizeFirmware(project.firmware);
  const files = firmware.files;
  const board = projectBoard(project);
  const canRun = board.template === 'arduino-uno-r3';
  const activeFile =
    files.find((file) => file.path === selectedPath) ??
    files.find((file) => file.path === firmware.entry) ??
    files[0];
  const entryFile = files.find((file) => file.path === firmware.entry) ?? files[0];
  const canReset = entryFile.content !== blinkSketch(board);
  const running = simState.running;
  const blockedReason =
    project.id === 'preview-blink'
      ? 'Compile needs a saved project'
      : !serverOnline
        ? 'Compile needs the local server'
        : saveState === 'conflict'
          ? 'Reload the server copy before compiling'
          : null;
  const compileDisabled = compiling || blockedReason !== null;

  const syncPin13 = (high: boolean) => {
    useProject.getState().setRuntimeOutput('D13', high ? 'high' : 'low');
  };

  const startSimulation = (hex: string | undefined, source: 'compiled' | 'builtin') => {
    simRef.current?.stop();
    useProject.getState().setRuntimeOutput('D13', 'off');
    const simulation = new FirmwareSimulation({
      hex,
      onState: (next) => {
        setSimState(next);
        if (!next.running) useProject.getState().setRuntimeOutput('D13', 'off');
      },
      onPin13: syncPin13,
    });
    simRef.current = simulation;
    setSimSource(source);
    setSimState(simulation.start());
  };

  const handleCompileAndRun = async () => {
    if (compiling) return;
    const token = ++compileToken.current;
    setCompiling(true);
    setCompileFailure(null);
    setCompiledInfo(null);
    simRef.current?.stop();
    simRef.current = null;
    setSimState(IDLE_SIM);
    setSimSource(null);
    useProject.getState().setRuntimeOutput('D13', 'off');
    try {
      const saved = await flushSave();
      if (compileToken.current !== token) return;
      const current = useProject.getState().project;
      if (!saved || !current) {
        setCompileFailure({
          message: 'Compile needs a saved project and the local server.',
          diagnostics: '',
          output: '',
        });
        return;
      }
      const result = await compileFirmware(current.id);
      if (compileToken.current !== token) return;
      if (useProject.getState().project?.id !== current.id) return;
      const warningCount = result.warnings.length;
      setCompiledInfo(
        `${result.bytes} bytes compiled with ${result.compiler}${
          warningCount > 0 ? `, ${warningCount} warning${warningCount === 1 ? '' : 's'}` : ''
        }`,
      );
      setCompileFailure(null);
      startSimulation(result.hex, 'compiled');
    } catch (error) {
      if (compileToken.current !== token) return;
      if (error instanceof ApiError) {
        const payload = (error.payload ?? {}) as {
          diagnostics?: unknown;
          output?: unknown;
        };
        const diagnostics =
          typeof payload.diagnostics === 'string' && payload.diagnostics
            ? payload.diagnostics
            : '';
        const output = typeof payload.output === 'string' ? payload.output : '';
        const message = error.message || 'Compilation failed.';
        setCompileFailure({
          message,
          diagnostics: diagnostics || message,
          output: output && output !== diagnostics ? output : '',
        });
      } else {
        const message = errorMessage(error, 'Compile request failed.');
        setCompileFailure({ message, diagnostics: message, output: '' });
      }
      setSimState(IDLE_SIM);
      setSimSource(null);
    } finally {
      if (compileToken.current === token) setCompiling(false);
    }
  };

  const handleRunBuiltIn = () => {
    setCompileFailure(null);
    setCompiledInfo(null);
    startSimulation(undefined, 'builtin');
  };

  const handleStop = () => {
    const simulation = simRef.current;
    if (!simulation) {
      setSimState(IDLE_SIM);
      useProject.getState().setRuntimeOutput('D13', 'off');
      return;
    }
    setSimState(simulation.stop());
  };

  const handleReset = () => {
    if (!canReset) return;
    updateFirmwareFile(entryFile.path, blinkSketch(board));
    setSelectedPath(null);
  };

  const stateLabel = compiling
    ? 'Compiling sketch'
    : simState.error
      ? 'Simulation error'
      : running
        ? simSource === 'compiled'
          ? 'Simulation running the compiled sketch'
          : 'Simulation running built-in Blink'
        : simState.cycles > 0
          ? 'Simulation stopped'
          : 'Simulation idle';
  const stateClass = compiling
    ? 'firmware-state is-compiling'
    : simState.error
      ? 'firmware-state is-error'
      : running
        ? 'firmware-state is-running'
        : 'firmware-state';

  return (
    <section className="dock-section firmware-panel" aria-labelledby={headingId}>
      <p className="eyebrow">Firmware sketchbook</p>
      <h3 id={headingId}>{board.name} sketch</h3>
      <p className="lede">
        Edit the sketch for the {board.shortName}. Changes save with the project.
      </p>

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
        {canRun && (
          <>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => void handleCompileAndRun()}
              disabled={compileDisabled}
              title={blockedReason ?? 'Compile the saved sketch for the Uno and run it'}
            >
              {compiling ? 'Compiling…' : 'Compile and run'}
            </button>
            <button type="button" className="btn" onClick={handleStop} disabled={!running}>
              Stop
            </button>
            <button
              type="button"
              className="btn"
              onClick={handleRunBuiltIn}
              disabled={compiling}
              title="Run the bundled Blink image without compiling"
            >
              Run built-in Blink
            </button>
          </>
        )}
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

      {canRun && (
        <div className="firmware-status" aria-busy={compiling}>
          <span className={stateClass} role="status" aria-live="polite">
            <span className="firmware-dot" aria-hidden="true" />
            {stateLabel}
          </span>
          <span className="mono firmware-readout">
            D13 {simState.pin13 ? 'high' : 'low'}, {formatCycles(simState.cycles)} cycles
          </span>
        </div>
      )}

      {compiledInfo && !compiling && (
        <p className="small-note firmware-compiled-meta">{compiledInfo}</p>
      )}

      {compileFailure && (
        <div className="firmware-error" role="alert">
          <p className="firmware-error-title">{compileFailure.message}</p>
          {compileFailure.diagnostics &&
            compileFailure.diagnostics !== compileFailure.message && (
              <pre className="firmware-diagnostics mono" tabIndex={0}>
                {compileFailure.diagnostics}
              </pre>
            )}
          {compileFailure.output &&
            compileFailure.output !== compileFailure.diagnostics &&
            compileFailure.output !== compileFailure.message && (
              <details className="firmware-details">
                <summary>Full compiler output</summary>
                <pre className="firmware-diagnostics mono" tabIndex={0}>
                  {compileFailure.output}
                </pre>
              </details>
            )}
        </div>
      )}

      {simState.error && (
        <p className="inline-error" role="alert">
          {simState.error}
        </p>
      )}

      <p className="small-note" id={noteId}>
        {canRun
          ? 'Compile and run saves the sketch, compiles it on the server with arduino-cli for the Uno (arduino:avr:uno), and runs the returned Intel HEX in the browser simulator. Run built-in Blink skips compilation and runs the bundled image. While a simulation runs it overrides D13 on the bench.'
          : `Kassiter cannot compile or simulate sketches for the ${board.name} yet. Compile this one in the Arduino IDE. To test the circuit here, set an output pin in the Inspector.`}
      </p>
    </section>
  );
}
