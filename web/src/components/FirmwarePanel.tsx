import { useEffect, useId, useRef, useState } from 'react';
import { ApiError, compileFirmware, listHardwarePorts, uploadFirmware } from '../api';
import {
  blinkSketch,
  FirmwareSimulation,
  normalizeFirmware,
  type FirmwareSimState,
} from '../firmware';
import type { HardwarePort, HardwarePortProfile } from '../hardware';
import { useProject } from '../state/project';
import { projectBoard } from '../scene/layout';
import type { BoardTemplateId } from '../types';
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

const COMPILABLE_BOARDS: BoardTemplateId[] = [
  'arduino-uno-r3',
  'arduino-nano',
  'xiao-esp32s3',
  'lilygo-t-display-s3-amoled',
  'esp32-s3-n16r8',
  'esp32-devkitc-v4',
  'esp32-devkit-v1',
  'raspberry-pi-pico',
];

const BOARD_PORT_PROFILE: Record<BoardTemplateId, HardwarePortProfile> = {
  'arduino-uno-r3': 'uno',
  'arduino-nano': 'uno',
  'xiao-esp32s3': 'esp32',
  'lilygo-t-display-s3-amoled': 'esp32',
  'esp32-s3-n16r8': 'esp32',
  'esp32-devkitc-v4': 'esp32',
  'esp32-devkit-v1': 'esp32',
  'raspberry-pi-pico': 'pico',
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

function failureFrom(error: unknown, fallback: string): CompileFailure {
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
    const message = error.message || fallback;
    return {
      message,
      diagnostics: diagnostics || message,
      output: output && output !== diagnostics ? output : '',
    };
  }
  const message = errorMessage(error, fallback);
  return { message, diagnostics: message, output: '' };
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
  const [hasBuild, setHasBuild] = useState(false);
  const [ports, setPorts] = useState<HardwarePort[]>([]);
  const [portsNote, setPortsNote] = useState<string | null>(null);
  const [portsError, setPortsError] = useState<string | null>(null);
  const [scanningPorts, setScanningPorts] = useState(false);
  const [uploadPort, setUploadPort] = useState('');
  const [uploading, setUploading] = useState(false);
  const [uploadFailure, setUploadFailure] = useState<CompileFailure | null>(null);
  const [uploadInfo, setUploadInfo] = useState<string | null>(null);
  const [uploadOutput, setUploadOutput] = useState<string | null>(null);
  const simRef = useRef<FirmwareSimulation | null>(null);
  const compileToken = useRef(0);
  const scanToken = useRef(0);
  const uploadToken = useRef(0);
  const headingId = useId();
  const fileSelectId = useId();
  const editorId = useId();
  const noteId = useId();
  const portSelectId = useId();
  const projectId = project?.id ?? null;
  const boardTemplate: BoardTemplateId | null = project
    ? projectBoard(project).template
    : null;

  const scanPorts = async () => {
    if (!serverOnline) {
      setPortsError('Port scan needs the local server.');
      return;
    }
    const token = ++scanToken.current;
    setScanningPorts(true);
    setPortsError(null);
    try {
      const data = await listHardwarePorts();
      if (scanToken.current !== token) return;
      setPorts(data.ports);
      setPortsNote(
        data.pyserial ? (data.message ?? null) : (data.message ?? 'pyserial is not available on the server.'),
      );
    } catch (error) {
      if (scanToken.current !== token) return;
      setPorts([]);
      setPortsNote(null);
      setPortsError(errorMessage(error, 'Port scan failed.'));
    } finally {
      if (scanToken.current === token) setScanningPorts(false);
    }
  };

  useEffect(() => {
    if (!serverOnline) {
      setPorts([]);
      return;
    }
    void scanPorts();
  }, [serverOnline]);

  useEffect(() => {
    if (ports.length === 0) return;
    setUploadPort((current) => {
      if (current && ports.some((port) => port.device === current)) return current;
      const wanted = boardTemplate ? BOARD_PORT_PROFILE[boardTemplate] : null;
      const preferred =
        (wanted ? ports.find((port) => port.profile === wanted) : undefined) ?? ports[0];
      return preferred?.device ?? '';
    });
  }, [ports, boardTemplate]);

  useEffect(() => {
    compileToken.current += 1;
    uploadToken.current += 1;
    setSelectedPath(null);
    setSimState(IDLE_SIM);
    setCompiling(false);
    setCompileFailure(null);
    setSimSource(null);
    setCompiledInfo(null);
    setHasBuild(false);
    setUploading(false);
    setUploadFailure(null);
    setUploadInfo(null);
    setUploadOutput(null);
    const simulation = simRef.current;
    simRef.current = null;
    simulation?.stop();
    useProject.getState().setRuntimeOutput('D13', 'off');
    return () => {
      compileToken.current += 1;
      uploadToken.current += 1;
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
  const canCompile = COMPILABLE_BOARDS.includes(board.template);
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
  const uploadBlocked = !hasBuild
    ? 'Compile the sketch first'
    : !uploadPort
      ? 'Select a serial port'
      : !serverOnline
        ? 'Upload needs the local server'
        : saveState === 'conflict'
          ? 'Reload the server copy before uploading'
          : uploading || compiling
            ? 'Wait for the current job to finish'
            : null;
  const uploadDisabled = uploadBlocked !== null;

  const clearUploadState = () => {
    setUploadFailure(null);
    setUploadInfo(null);
    setUploadOutput(null);
  };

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

  const handleCompile = async () => {
    if (compiling) return;
    const token = ++compileToken.current;
    setCompiling(true);
    setCompileFailure(null);
    setCompiledInfo(null);
    setHasBuild(false);
    clearUploadState();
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
      setHasBuild(true);
      if (canRun) {
        startSimulation(result.hex, 'compiled');
      }
    } catch (error) {
      if (compileToken.current !== token) return;
      setCompileFailure(failureFrom(error, 'Compilation failed.'));
      setSimState(IDLE_SIM);
      setSimSource(null);
    } finally {
      if (compileToken.current === token) setCompiling(false);
    }
  };

  const handleUpload = async () => {
    if (uploading || !uploadPort) return;
    const token = ++uploadToken.current;
    setUploading(true);
    clearUploadState();
    try {
      const current = useProject.getState().project;
      if (!current) return;
      const result = await uploadFirmware(current.id, uploadPort);
      if (uploadToken.current !== token) return;
      if (useProject.getState().project?.id !== current.id) return;
      setUploadInfo(`Uploaded ${result.file} to ${result.port}.`);
      setUploadOutput(result.output || null);
    } catch (error) {
      if (uploadToken.current !== token) return;
      setUploadFailure(failureFrom(error, 'Upload failed.'));
    } finally {
      if (uploadToken.current === token) setUploading(false);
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

  const handleEdit = (content: string) => {
    updateFirmwareFile(activeFile.path, content);
    setHasBuild(false);
    setCompiledInfo(null);
    clearUploadState();
  };

  const handleReset = () => {
    if (!canReset) return;
    updateFirmwareFile(entryFile.path, blinkSketch(board));
    setSelectedPath(null);
    setHasBuild(false);
    setCompiledInfo(null);
    clearUploadState();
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
          onChange={(event) => handleEdit(event.target.value)}
          spellCheck={false}
          autoCapitalize="off"
          autoCorrect="off"
          aria-describedby={noteId}
          rows={12}
        />
      </div>

      <div className="firmware-actions">
        {canCompile && (
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => void handleCompile()}
            disabled={compileDisabled}
            title={
              blockedReason ??
              (canRun
                ? 'Compile the saved sketch for the Uno and run it'
                : `Compile the saved sketch for the ${board.shortName}`)
            }
          >
            {compiling ? 'Compiling…' : canRun ? 'Compile and run' : 'Compile sketch'}
          </button>
        )}
        {canRun && (
          <>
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

      {canCompile && (
        <div className="firmware-upload">
          <div className="firmware-field">
            <label className="field-label" htmlFor={portSelectId}>
              Upload port
            </label>
            <select
              id={portSelectId}
              className="select-input mono"
              value={uploadPort}
              disabled={scanningPorts || ports.length === 0 || uploading}
              onChange={(event) => setUploadPort(event.target.value)}
            >
              <option value="">
                {ports.length === 0 ? 'No serial ports found' : 'Select a port'}
              </option>
              {ports.map((port) => (
                <option key={port.device} value={port.device}>
                  {port.device} - {port.description || 'no description'}
                </option>
              ))}
            </select>
          </div>
          <div className="firmware-actions">
            <button
              type="button"
              className="btn"
              onClick={() => void scanPorts()}
              disabled={!serverOnline || scanningPorts}
              title={
                serverOnline
                  ? 'List serial ports on the computer running the server'
                  : 'Port scan needs the local server'
              }
            >
              {scanningPorts ? 'Scanning…' : 'Scan ports'}
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => void handleUpload()}
              disabled={uploadDisabled}
              title={uploadBlocked ?? `Upload the compiled sketch to ${uploadPort}`}
            >
              {uploading ? 'Uploading…' : 'Upload to board'}
            </button>
          </div>
          {portsNote && <p className="small-note">{portsNote}</p>}
          {portsError && (
            <p className="inline-error" role="status">
              {portsError}
            </p>
          )}
          {uploadInfo && !uploading && (
            <p className="small-note firmware-compiled-meta">{uploadInfo}</p>
          )}
          {uploadOutput && (
            <details className="firmware-details">
              <summary>Upload output</summary>
              <pre className="firmware-diagnostics mono" tabIndex={0}>
                {uploadOutput}
              </pre>
            </details>
          )}
          {uploadFailure && (
            <div className="firmware-error" role="alert">
              <p className="firmware-error-title">{uploadFailure.message}</p>
              {uploadFailure.diagnostics &&
                uploadFailure.diagnostics !== uploadFailure.message && (
                  <pre className="firmware-diagnostics mono" tabIndex={0}>
                    {uploadFailure.diagnostics}
                  </pre>
                )}
              {uploadFailure.output &&
                uploadFailure.output !== uploadFailure.diagnostics &&
                uploadFailure.output !== uploadFailure.message && (
                  <details className="firmware-details">
                    <summary>Full upload output</summary>
                    <pre className="firmware-diagnostics mono" tabIndex={0}>
                      {uploadFailure.output}
                    </pre>
                  </details>
                )}
            </div>
          )}
          {!hasBuild && !uploading && (
            <p className="small-note">
              Compile the sketch first. Upload sends the image to a board plugged into the computer
              running the server.
            </p>
          )}
        </div>
      )}

      <p className="small-note" id={noteId}>
        {canRun
          ? 'Compile and run saves the sketch, compiles it on the server with arduino-cli for the Uno (arduino:avr:uno), and runs the returned Intel HEX in the browser simulator. Run built-in Blink skips compilation and runs the bundled image. Upload sends the compiled HEX to a board plugged into the computer running the server. While a simulation runs it overrides D13 on the bench.'
          : canCompile
            ? `Compile sketch saves the sketch and builds it on the server with arduino-cli for the ${board.name}. Upload sends the image to a board plugged into the computer running the server. Kassiter cannot simulate ${board.shortName} boards in the browser.`
            : `Kassiter cannot compile or simulate sketches for the ${board.name} yet. Compile this one in the Arduino IDE. To test the circuit here, set an output pin in the Inspector.`}
      </p>
    </section>
  );
}
