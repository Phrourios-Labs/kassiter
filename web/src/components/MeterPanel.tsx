import { useEffect, useId, useMemo, useRef, useState } from 'react';
import '../meter.css';
import {
  buildAnchorOptions,
  buildPartOptions,
  defaultAnchors,
  formatPowerMw,
  measureCircuit,
  type MeterMode,
  type MeterRequest,
  type MeterResult,
} from '../meter';
import { useProject } from '../state/project';

const MODES: Array<{ id: MeterMode; label: string }> = [
  { id: 'voltage', label: 'Voltage' },
  { id: 'current', label: 'Current' },
  { id: 'resistance', label: 'Resistance' },
  { id: 'continuity', label: 'Continuity' },
];

type StatusKind = 'ready' | 'measuring' | 'blocked' | 'open' | 'error';

const POWERED_REFUSAL = 'Turn bench power off to measure resistance or continuity.';

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function MeterHeader({ titleId }: { titleId: string }) {
  return (
    <div className="meter-head">
      <p className="meter-eyebrow">Measure</p>
      <h3 id={titleId}>Virtual meter</h3>
    </div>
  );
}

export function MeterPanel() {
  const project = useProject((state) => state.project);
  const circuit = useProject((state) => state.circuit);
  const serverOnline = useProject((state) => state.serverOnline);

  const [mode, setMode] = useState<MeterMode>('voltage');
  const [fromAnchor, setFromAnchor] = useState('');
  const [toAnchor, setToAnchor] = useState('');
  const [partId, setPartId] = useState('supply');
  const [result, setResult] = useState<MeterResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [measuring, setMeasuring] = useState(false);
  const requestSeq = useRef(0);
  const titleId = useId();
  const fromSelectId = useId();
  const toSelectId = useId();
  const partSelectId = useId();

  const anchorOptions = useMemo(
    () => buildAnchorOptions(project, circuit),
    [project, circuit],
  );
  const partOptions = useMemo(() => buildPartOptions(project), [project]);
  const needsAnchors = mode !== 'current';

  useEffect(() => {
    if (anchorOptions.length === 0) {
      setFromAnchor('');
      setToAnchor('');
      return;
    }
    const anchors = new Set(anchorOptions.map((option) => option.anchor));
    const defaults = defaultAnchors(anchorOptions);
    setFromAnchor((current) => (anchors.has(current) ? current : defaults.from));
    setToAnchor((current) => (anchors.has(current) ? current : defaults.to));
  }, [anchorOptions]);

  useEffect(() => {
    if (partId === 'supply') return;
    if (!partOptions.some((option) => option.id === partId)) setPartId('supply');
  }, [partOptions, partId]);

  useEffect(() => {
    if (!serverOnline || !project) {
      requestSeq.current += 1;
      setMeasuring(false);
      setResult(null);
      setError(null);
      return;
    }
    if (needsAnchors && (!fromAnchor || !toAnchor || anchorOptions.length === 0)) {
      requestSeq.current += 1;
      setMeasuring(false);
      setResult(null);
      setError(null);
      return;
    }
    if (!needsAnchors && !partId) {
      requestSeq.current += 1;
      setMeasuring(false);
      setResult(null);
      setError(null);
      return;
    }
    const seq = ++requestSeq.current;
    const controller = new AbortController();
    setMeasuring(true);
    setResult(null);
    setError(null);
    const timer = setTimeout(() => {
      const payload: MeterRequest = needsAnchors
        ? { project, mode, from: fromAnchor, to: toAnchor }
        : { project, mode, part_id: partId };
      measureCircuit(payload, controller.signal)
        .then((data) => {
          if (requestSeq.current !== seq) return;
          setResult(data);
          setMeasuring(false);
        })
        .catch((caught: unknown) => {
          if (controller.signal.aborted || requestSeq.current !== seq) return;
          setError(errorMessage(caught, 'Measurement failed.'));
          setResult(null);
          setMeasuring(false);
        });
    }, 180);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [project, mode, fromAnchor, toAnchor, partId, needsAnchors, anchorOptions.length, serverOnline]);

  if (!project) {
    return (
      <section className="dock-section meter-panel" aria-labelledby={titleId}>
        <MeterHeader titleId={titleId} />
        <p className="meter-note">Open a project to use the virtual meter.</p>
      </section>
    );
  }

  if (!serverOnline) {
    return (
      <section className="dock-section meter-panel" aria-labelledby={titleId}>
        <MeterHeader titleId={titleId} />
        <p className="meter-note">Virtual meter needs the local server.</p>
      </section>
    );
  }

  const powerOn = project.bench?.power === true;
  const poweredRefusal =
    (mode === 'resistance' || mode === 'continuity') && powerOn;
  const anchorBlocked = needsAnchors && anchorOptions.length === 0;
  const hasReading = !poweredRefusal && result !== null && result.valid;

  let statusLabel = 'DC model';
  let statusKind: StatusKind = 'ready';
  if (poweredRefusal) {
    statusLabel = 'Power off required';
    statusKind = 'blocked';
  } else if (measuring) {
    statusLabel = 'Measuring';
    statusKind = 'measuring';
  } else if (anchorBlocked) {
    statusLabel = 'Not connected';
    statusKind = 'open';
  } else if (error) {
    statusLabel = 'Not connected';
    statusKind = 'error';
  } else if (result && !result.valid) {
    statusLabel = 'Not connected';
    statusKind = 'open';
  } else if (result && result.display === 'O.L.') {
    statusLabel = 'Not connected';
    statusKind = 'open';
  }

  const displayText = poweredRefusal ? '---' : result ? result.display : '---';

  return (
    <section className="dock-section meter-panel" aria-labelledby={titleId}>
      <MeterHeader titleId={titleId} />

      <div className="meter-modes" role="group" aria-label="Meter mode">
        {MODES.map((item) => (
          <button
            key={item.id}
            type="button"
            className={mode === item.id ? 'meter-mode is-active' : 'meter-mode'}
            aria-pressed={mode === item.id}
            onClick={() => setMode(item.id)}
          >
            {item.label}
          </button>
        ))}
      </div>

      {needsAnchors ? (
        <div className="meter-fields">
          <div className="meter-field">
            <label htmlFor={fromSelectId}>From</label>
            <select
              id={fromSelectId}
              className="meter-select"
              value={fromAnchor}
              onChange={(event) => setFromAnchor(event.target.value)}
              disabled={anchorOptions.length === 0}
            >
              {anchorOptions.length === 0 && <option value="">No anchors</option>}
              {anchorOptions.map((option) => (
                <option key={option.anchor} value={option.anchor}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
          <div className="meter-field">
            <label htmlFor={toSelectId}>To</label>
            <select
              id={toSelectId}
              className="meter-select"
              value={toAnchor}
              onChange={(event) => setToAnchor(event.target.value)}
              disabled={anchorOptions.length === 0}
            >
              {anchorOptions.length === 0 && <option value="">No anchors</option>}
              {anchorOptions.map((option) => (
                <option key={option.anchor} value={option.anchor}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
        </div>
      ) : (
        <div className="meter-fields">
          <div className="meter-field meter-field-wide">
            <label htmlFor={partSelectId}>Part</label>
            <select
              id={partSelectId}
              className="meter-select"
              value={partId}
              onChange={(event) => setPartId(event.target.value)}
            >
              {partOptions.map((option) => (
                <option key={option.id} value={option.id}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
        </div>
      )}

      <div className="meter-readout-block">
        <div className="meter-readout" role="status" aria-live="polite">
          <span className={hasReading ? 'meter-value' : 'meter-value is-placeholder'}>
            {displayText}
          </span>
        </div>
        <div className="meter-status-row">
          <span className={`meter-status meter-status-${statusKind}`}>
            <span className="meter-status-dot" aria-hidden="true" />
            {statusLabel}
          </span>
          {needsAnchors && result?.valid && result.from && result.to && (
            <span className="meter-span">
              {result.from.label} to {result.to.label}
            </span>
          )}
          {!needsAnchors && result?.valid && result.part && (
            <span className="meter-span">{result.part.name}</span>
          )}
        </div>
      </div>

      {poweredRefusal && <p className="meter-reason">{POWERED_REFUSAL}</p>}
      {!poweredRefusal && error && (
        <p className="meter-error" role="alert">
          {error}
        </p>
      )}
      {!poweredRefusal && !error && anchorBlocked && (
        <p className="meter-detail">No probe anchors in this project yet.</p>
      )}
      {!poweredRefusal && !error && result?.reason && (
        <p className="meter-reason">{result.reason}</p>
      )}
      {!poweredRefusal && !error && result?.detail && (
        <p className="meter-detail">{result.detail}</p>
      )}

      {mode === 'current' &&
        !poweredRefusal &&
        result?.valid &&
        typeof result.power_mw === 'number' && (
          <div className="meter-power-row">
            <span>Power</span>
            <span className="meter-power-value">{formatPowerMw(result.power_mw)}</span>
          </div>
        )}

      <p className="meter-note">
        DC model only. LEDs are treated as open for resistance; press a button to close
        it.
      </p>
    </section>
  );
}
