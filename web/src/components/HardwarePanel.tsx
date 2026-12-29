import { useEffect, useId, useRef, useState } from 'react';
import { listHardwarePorts, probeHardware } from '../api';
import {
  HARDWARE_BAUD,
  HARDWARE_TIMEOUT_MS,
  formatDelta,
  formatHexId,
  formatMillivolts,
  formatSampleTime,
  profileLabel,
  statusLabel,
  type HardwarePort,
  type HardwareProbeResult,
} from '../hardware';
import { useProject } from '../state/project';
import '../hardware.css';

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

export function HardwarePanel() {
  const project = useProject((state) => state.project);
  const serverOnline = useProject((state) => state.serverOnline);
  const saveState = useProject((state) => state.saveState);
  const flushSave = useProject((state) => state.flushSave);
  const projectId = project?.id ?? null;

  const [ports, setPorts] = useState<HardwarePort[]>([]);
  const [portsNote, setPortsNote] = useState<string | null>(null);
  const [portsError, setPortsError] = useState<string | null>(null);
  const [scanning, setScanning] = useState(false);
  const [selectedPort, setSelectedPort] = useState('');
  const [probing, setProbing] = useState(false);
  const [probeError, setProbeError] = useState<string | null>(null);
  const [result, setResult] = useState<HardwareProbeResult | null>(null);
  const scanToken = useRef(0);
  const probeToken = useRef(0);
  const headingId = useId();
  const portSelectId = useId();
  const noteId = useId();

  const scanPorts = async () => {
    if (!serverOnline) {
      setPortsError('Port scan needs the local server.');
      return;
    }
    const token = ++scanToken.current;
    setScanning(true);
    setPortsError(null);
    try {
      const data = await listHardwarePorts();
      if (scanToken.current !== token) return;
      setPorts(data.ports);
      setPortsNote(
        data.pyserial
          ? (data.message ?? null)
          : (data.message ?? 'pyserial is not available on the server.'),
      );
      setSelectedPort((current) => {
        if (current && data.ports.some((port) => port.device === current)) return current;
        const preferred = data.ports.find((port) => port.profile !== 'unknown') ?? data.ports[0];
        return preferred?.device ?? '';
      });
    } catch (error) {
      if (scanToken.current !== token) return;
      setPorts([]);
      setPortsNote(null);
      setPortsError(errorMessage(error, 'Port scan failed.'));
      setSelectedPort('');
    } finally {
      if (scanToken.current === token) setScanning(false);
    }
  };

  useEffect(() => {
    if (!serverOnline) return;
    void scanPorts();
  }, [serverOnline]);

  useEffect(() => {
    probeToken.current += 1;
    setProbeError(null);
    setResult(null);
    setProbing(false);
  }, [projectId]);

  const blockedReason = !project
    ? 'Open a project first'
    : project.id === 'preview-blink'
      ? 'Probe needs a saved project'
      : !serverOnline
        ? 'Probe needs the local server'
        : saveState === 'conflict'
          ? 'Reload the server copy before probing'
          : null;
  const probeDisabled = probing || !project || !selectedPort || blockedReason !== null;
  const selected = ports.find((port) => port.device === selectedPort) ?? null;
  const selectedVid = formatHexId(selected?.vid ?? null);
  const selectedPid = formatHexId(selected?.pid ?? null);
  const hardwareIds = [selectedVid, selectedPid].filter(Boolean).join(':');
  const nonOkFindings = result
    ? result.findings.filter((finding) => finding.status !== 'ok')
    : [];

  const handleProbe = async () => {
    if (!project || !selectedPort || probing) return;
    const token = ++probeToken.current;
    setProbing(true);
    setProbeError(null);
    try {
      const saved = await flushSave();
      if (probeToken.current !== token) return;
      const current = useProject.getState().project;
      if (!saved || !current) {
        const reason =
          useProject.getState().saveState === 'conflict'
            ? 'Reload the server copy before probing.'
            : 'Probe needs a saved project and the local server.';
        setProbeError(reason);
        return;
      }
      const data = await probeHardware({
        project_id: current.id,
        port: selectedPort,
        baud: HARDWARE_BAUD,
        timeout_ms: HARDWARE_TIMEOUT_MS,
      });
      if (probeToken.current !== token) return;
      if (useProject.getState().project?.id !== current.id) return;
      setResult(data);
    } catch (error) {
      if (probeToken.current !== token) return;
      setProbeError(errorMessage(error, 'Probe request failed.'));
      setResult(null);
    } finally {
      if (probeToken.current === token) setProbing(false);
    }
  };

  return (
    <section
      className="dock-section hardware-panel"
      aria-labelledby={headingId}
      aria-busy={probing || scanning}
    >
      <p className="eyebrow">Bench hardware</p>
      <h3 id={headingId}>Hardware probe</h3>

      {!serverOnline && (
        <p className="small-note">Server offline. Start the local server to scan serial ports.</p>
      )}

      <div className="hw-field">
        <label className="field-label" htmlFor={portSelectId}>
          Serial port
        </label>
        <select
          id={portSelectId}
          className="select-input hw-select mono"
          value={selectedPort}
          disabled={scanning || ports.length === 0}
          onChange={(event) => setSelectedPort(event.target.value)}
          aria-describedby={noteId}
        >
          <option value="">
            {ports.length === 0 ? 'No serial ports found' : 'Select a port'}
          </option>
          {ports.map((port) => (
            <option key={port.device} value={port.device}>
              {port.device} - {port.description || 'no description'} ({profileLabel(port.profile)})
            </option>
          ))}
        </select>
        {selected && (
          <p className="small-note hw-port-meta">
            <span className="mono">{selected.device}</span>
            {selected.manufacturer ? ` - ${selected.manufacturer}` : ''}
            {hardwareIds ? ` - ${hardwareIds}` : ''}
            {` - suggested ${profileLabel(selected.profile)}`}
          </p>
        )}
      </div>

      <div className="hw-actions">
        <button
          type="button"
          className="btn"
          onClick={() => void scanPorts()}
          disabled={!serverOnline || scanning}
          title={serverOnline ? 'List serial ports without opening them' : 'Port scan needs the local server'}
        >
          {scanning ? 'Scanning...' : 'Scan ports'}
        </button>
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => void handleProbe()}
          disabled={probeDisabled}
          title={
            blockedReason ??
            (!selectedPort
              ? 'Select a serial port'
              : 'Read live bench values and compare with the saved project')
          }
        >
          {probing ? 'Reading...' : 'Read live bench'}
        </button>
      </div>

      {portsNote && <p className="small-note">{portsNote}</p>}
      {portsError && (
        <p className="inline-error" role="status">
          {portsError}
        </p>
      )}
      {probing && (
        <p className="small-note" role="status">
          Reading live bench values
        </p>
      )}
      {probeError && (
        <p className="inline-error" role="alert">
          {probeError}
        </p>
      )}

      {result && (
        <div className="hw-result">
          <div className="hw-result-head">
            <span className={`hw-chip hw-${result.summary.status}`}>
              {statusLabel(result.summary.status)}
            </span>
            <span className="hw-meta mono">
              {result.board} / {result.firmware} / protocol {result.protocol}
            </span>
          </div>
          <p className="small-note">
            {result.summary.ok} ok, {result.summary.warn} warn, {result.summary.error} error.{' '}
            {result.summary.matched} of {result.summary.expected} nets matched. Sampled{' '}
            {formatSampleTime(result.sampled_at)}.
          </p>

          <div
            className="hw-table-wrap"
            tabIndex={0}
            role="region"
            aria-label="Probe results"
          >
            <table className="hw-table">
              <thead>
                <tr>
                  <th scope="col">Channel</th>
                  <th scope="col">Expected</th>
                  <th scope="col">Measured</th>
                  <th scope="col">Status</th>
                </tr>
              </thead>
              <tbody>
                {result.findings.map((finding, index) => (
                  <tr key={`${finding.channel_id ?? finding.label}-${index}`}>
                    <td>
                      <span className="hw-channel-label">{finding.label}</span>
                      {finding.channel_id && (
                        <span className="hw-channel-id mono">{finding.channel_id}</span>
                      )}
                    </td>
                    <td className="mono">{formatMillivolts(finding.expected)}</td>
                    <td className="mono">{formatMillivolts(finding.measured)}</td>
                    <td>
                      <span className={`hw-status hw-${finding.status}`}>
                        {statusLabel(finding.status)}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {nonOkFindings.length > 0 ? (
            <ul className="hw-findings">
              {nonOkFindings.map((finding, index) => (
                <li
                  key={`${finding.channel_id ?? finding.label}-${index}`}
                  className={`hw-finding hw-finding-${finding.status}`}
                >
                  <div className="hw-finding-head">
                    <span className="hw-finding-label">{finding.label}</span>
                    {finding.delta !== null && (
                      <span className="hw-finding-delta mono">
                        {formatDelta(finding.delta)}
                      </span>
                    )}
                  </div>
                  <span className="hw-finding-text">{finding.suggestion}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="small-note">All matched nets are within tolerance.</p>
          )}
        </div>
      )}

      <p className="small-note" id={noteId}>
        Protocol 1: the host sends PING and SAMPLE, and the device answers one ASCII JSON line at
        115200 baud. Expected values come from the saved project's bench power and outputs.
        ESP32 GPIO is 3.3 V only; use a resistor divider or buffer for 5 V signals. See
        docs/HARDWARE.md.
      </p>
    </section>
  );
}
