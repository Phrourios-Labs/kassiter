import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import {
  PCB_EXPORTS,
  PcbRequestError,
  downloadFitCheck,
  downloadPcbExport,
  fetchPcbSpec,
  fetchPcbSvg,
  fetchPcbTsx,
  pcbFitCheckUrl,
  triggerDownload,
  type PcbExportKey,
  type PcbPart,
  type PcbSpec,
} from '../pcb';
import { useProject } from '../state/project';
import { projectBoard } from '../scene/layout';
import { BoardEditor } from './BoardEditor';
import '../pcb.css';

function errorText(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function capValueNf(nf: number): string {
  if (!Number.isFinite(nf)) return '';
  if (nf >= 1000) return `${Number((nf / 1000).toPrecision(3))} µF`;
  return `${Number(nf.toPrecision(3))} nF`;
}

function partValueLabel(part: PcbPart): string {
  if (part.kind === 'resistor') {
    const value = typeof part.value === 'number' ? part.value : Number(part.value);
    if (Number.isFinite(value)) return `resistor, ${value} ohm`;
    return 'resistor';
  }
  if (part.kind === 'led') {
    const color = part.color ?? part.value;
    return color ? `LED, ${String(color)}` : 'LED';
  }
  if (part.kind === 'button') return 'pushbutton';
  const text = typeof part.value === 'string' ? part.value.trim() : '';
  if (part.kind === 'capacitor') {
    if (text) return `capacitor, ${text}`;
    const nf = part.capacitance_nf ?? (typeof part.value === 'number' ? part.value : null);
    if (nf !== null) return `capacitor, ${capValueNf(nf)}`;
    return 'capacitor';
  }
  if (part.kind === 'electrolytic') {
    if (text) return `capacitor, ${text}`;
    const capacitance =
      typeof part.capacitance_uf === 'number'
        ? part.capacitance_uf
        : typeof part.value === 'number'
          ? part.value
          : null;
    if (capacitance !== null) {
      const voltage =
        typeof part.voltage === 'number' ? ` ${Number(part.voltage.toPrecision(3))} V` : '';
      return `capacitor, ${Number(capacitance.toPrecision(3))} µF${voltage}`;
    }
    return 'electrolytic capacitor';
  }
  if (part.kind === 'diode') {
    const model = part.model ?? text;
    return model ? `diode, ${model}` : 'diode';
  }
  if (part.kind === 'buzzer') {
    if (text) return `buzzer, ${text}`;
    const rated =
      typeof part.rated_v === 'number'
        ? part.rated_v
        : typeof part.value === 'number'
          ? part.value
          : null;
    if (rated !== null) return `buzzer, ${Number(rated.toPrecision(3))} V`;
    return 'buzzer';
  }
  const value = part.value === null || part.value === '' ? '' : `, ${String(part.value)}`;
  return `${part.kind}${value}`;
}

type PcbPreviewState =
  | { state: 'idle' }
  | { state: 'loading' }
  | { state: 'ready'; url: string }
  | { state: 'missing'; text: string }
  | { state: 'error'; text: string };

export function PcbPanel() {
  const project = useProject((state) => state.project);
  const serverOnline = useProject((state) => state.serverOnline);
  const saveState = useProject((state) => state.saveState);
  const serverRevision = useProject((state) => state.serverRevision);
  const flushSave = useProject((state) => state.flushSave);
  const setNotice = useProject((state) => state.setNotice);
  const setPcbDesign = useProject((state) => state.setPcbDesign);
  const resetPcbDesign = useProject((state) => state.resetPcbDesign);
  const headingId = useId();

  const projectId = project?.id ?? null;
  const isPreview = projectId === 'preview-blink';
  const blocked = isPreview || !serverOnline || saveState === 'conflict';
  const blockedMessage = isPreview
    ? 'Preview projects cannot be exported'
    : !serverOnline
      ? 'Server offline'
      : saveState === 'conflict'
        ? 'Reload the server copy before exporting'
        : undefined;

  const [spec, setSpec] = useState<PcbSpec | null>(null);
  const [specLoading, setSpecLoading] = useState(false);
  const [specError, setSpecError] = useState<string | null>(null);
  const [preview, setPreview] = useState<PcbPreviewState>({ state: 'idle' });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [errorHint, setErrorHint] = useState<string | null>(null);
  const [errorDetail, setErrorDetail] = useState<string | null>(null);
  const previewUrlRef = useRef<string | null>(null);
  const previewToken = useRef(0);
  const specToken = useRef(0);

  const clearPreviewUrl = useCallback(() => {
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
      previewUrlRef.current = null;
    }
  }, []);

  useEffect(() => () => clearPreviewUrl(), [clearPreviewUrl]);

  useEffect(() => {
    if (!projectId || !serverOnline || isPreview) {
      setSpec(null);
      setSpecError(null);
      setSpecLoading(false);
      return;
    }
    const token = ++specToken.current;
    const controller = new AbortController();
    setSpecLoading(true);
    setSpecError(null);
    fetchPcbSpec(projectId, controller.signal)
      .then((next) => {
        if (specToken.current !== token) return;
        setSpec(next);
      })
      .catch((err) => {
        if (controller.signal.aborted || specToken.current !== token) return;
        setSpec(null);
        setSpecError(errorText(err, 'Board summary could not be loaded.'));
      })
      .finally(() => {
        if (specToken.current === token) setSpecLoading(false);
      });
    return () => controller.abort();
  }, [projectId, serverOnline, isPreview, serverRevision]);

  const loadPreview = useCallback(
    (id: string, signal?: AbortSignal) => {
      const token = ++previewToken.current;
      clearPreviewUrl();
      setPreview({ state: 'loading' });
      fetchPcbSvg(id, signal)
        .then((svg) => {
          if (previewToken.current !== token) return;
          clearPreviewUrl();
          const url = URL.createObjectURL(
            new Blob([svg], { type: 'image/svg+xml' }),
          );
          previewUrlRef.current = url;
          setPreview({ state: 'ready', url });
        })
        .catch((err) => {
          if (signal?.aborted || previewToken.current !== token) return;
          clearPreviewUrl();
          if (
            err instanceof PcbRequestError &&
            (err.status === 503 || err.code === 'pcb_toolchain_unavailable')
          ) {
            setPreview({
              state: 'missing',
              text: 'PCB preview needs the tscircuit CLI on the server. Install it with npm install -g tscircuit, then reload. TSX download works without the CLI.',
            });
          } else if (
            err instanceof PcbRequestError &&
            err.code === 'pcb_export_failed'
          ) {
            setPreview({
              state: 'error',
              text: `PCB preview failed on the server. ${err.message}`,
            });
          } else if (
            err instanceof PcbRequestError &&
            err.code === 'pcb_export_timeout'
          ) {
            setPreview({
              state: 'error',
              text: 'PCB preview timed out on the server.',
            });
          } else {
            setPreview({
              state: 'error',
              text: errorText(err, 'PCB preview is not available.'),
            });
          }
        });
    },
    [clearPreviewUrl],
  );

  useEffect(() => {
    previewToken.current += 1;
    clearPreviewUrl();
    setPreview({ state: 'idle' });
  }, [projectId, serverOnline, isPreview, serverRevision, clearPreviewUrl]);

  const routedNets = useMemo(() => {
    if (!spec) return [];
    return (spec.nets ?? []).filter((net) => net.traceable);
  }, [spec]);

  const showExportError = (err: unknown) => {
    if (err instanceof PcbRequestError) {
      if (err.status === 503 || err.code === 'pcb_toolchain_unavailable') {
        setError('The tscircuit CLI is not available on the server.');
        setErrorHint(
          'Install it with npm install -g tscircuit, then reload. TSX download works without the CLI.',
        );
        setErrorDetail(err.message);
        return;
      }
      if (err.code === 'pcb_export_failed') {
        setError('The PCB export failed on the server.');
        setErrorHint(null);
        setErrorDetail(err.stderr ? `${err.message}\n${err.stderr}` : err.message);
        return;
      }
      if (err.code === 'pcb_export_timeout') {
        setError('The PCB export timed out on the server.');
        setErrorHint(null);
        setErrorDetail(err.message);
        return;
      }
    }
    setError(errorText(err, 'PCB export failed.'));
    setErrorHint(null);
    setErrorDetail(null);
  };

  const runDownload = async (key: 'tsx' | 'fit-letter' | 'fit-a4' | PcbExportKey) => {
    if (!project || blocked || busy) return;
    setBusy(key);
    setError(null);
    setErrorHint(null);
    setErrorDetail(null);
    try {
      const ok = await flushSave();
      const current = useProject.getState().project;
      if (!ok || !current) {
        const currentSaveState = useProject.getState().saveState;
        const text =
          currentSaveState === 'conflict'
            ? 'Reload the server copy before exporting.'
            : 'Export needs a saved project and the local server.';
        setNotice({ kind: 'error', text });
        setError(text);
        return;
      }
      if (key === 'tsx') {
        const tsx = await fetchPcbTsx(current.id);
        triggerDownload(
          new Blob([tsx], { type: 'text/plain;charset=utf-8' }),
          `${current.id}-tscircuit.tsx`,
        );
      } else if (key === 'fit-letter' || key === 'fit-a4') {
        const { blob, filename } = await downloadFitCheck(
          current.id,
          key === 'fit-a4' ? 'a4' : 'letter',
        );
        triggerDownload(blob, filename);
      } else {
        const { blob, filename } = await downloadPcbExport(current.id, key);
        triggerDownload(blob, filename);
      }
    } catch (err) {
      showExportError(err);
    } finally {
      setBusy(null);
    }
  };

  if (!project) return null;

  const boardTemplate = projectBoard(project).template;
  const carrierProject =
    boardTemplate === 'esp32-devkit-v1' || boardTemplate === 'esp32-devkitc-v4';
  const specIsCurrent = !spec || spec.project.id === project.id || spec.project.id === null;
  const carrier =
    carrierProject || (specIsCurrent && spec?.template === 'esp32-carrier');
  const checks = spec?.checks ?? [];
  const specParts = spec?.parts ?? [];
  const specHeaders = spec?.headers ?? [];
  const specHoles = spec?.mounting_holes ?? [];
  const specNets = spec?.nets ?? [];
  const specWarnings = spec?.warnings ?? [];
  const checkErrors = checks.filter((check) => check.severity === 'error').length;
  const checkWarnings = checks.filter((check) => check.severity === 'warning').length;
  const checkInfos = checks.filter((check) => check.severity === 'info').length;
  const checkSummaryParts = [
    `${checkErrors} ${checkErrors === 1 ? 'error' : 'errors'}`,
    `${checkWarnings} ${checkWarnings === 1 ? 'warning' : 'warnings'}`,
  ];
  if (checkInfos > 0) {
    checkSummaryParts.push(`${checkInfos} ${checkInfos === 1 ? 'note' : 'notes'}`);
  }
  const checkSummary = checkSummaryParts.join(', ');
  const design =
    carrier && spec && specIsCurrent ? project.pcb ?? spec.design ?? null : null;

  const busyInfo = busy
    ? busy === 'tsx'
      ? null
      : PCB_EXPORTS.find((item) => item.key === busy)
    : null;
  const busyLabel =
    busy === 'tsx'
      ? 'Preparing tscircuit TSX...'
      : busyInfo
        ? `Exporting ${busyInfo.label}...`
        : null;
  const detailText =
    errorDetail && errorDetail.length > 1200
      ? `${errorDetail.slice(0, 1200)}...`
      : errorDetail;

  return (
    <section
      className="dock-section pcb-panel"
      aria-labelledby={headingId}
    >
      <p className="eyebrow">PCB</p>
      <h3 id={headingId}>{carrier ? 'ESP32 carrier board' : 'Uno R3 shield'}</h3>
      <p className="small-note">
        {carrier
          ? 'Place parts, holes and the module on the board. Edits save with the project.'
          : 'Board summary and tscircuit exports for the saved project.'}
      </p>

      {isPreview && (
        <p className="small-note">
          Preview projects do not have a saved board. Save the project on the
          local server to build a PCB.
        </p>
      )}
      {!serverOnline && (
        <p className="small-note">PCB tools need the local server.</p>
      )}
      {specLoading && !spec && (
        <p className="small-note">Loading board summary...</p>
      )}
      {specError && (
        <p className="pcb-error" role="alert">
          {specError}
        </p>
      )}

      {spec && carrier && specIsCurrent && (
        <div className="pcb-carrier">
          {design ? (
            <BoardEditor
              design={design}
              spec={spec}
              readOnly={blocked}
              onChange={setPcbDesign}
              onReset={resetPcbDesign}
            />
          ) : (
            <p className="small-note">Board design is not available for this project.</p>
          )}
          <div className="pcb-group pcb-checks">
            <p className="pcb-group-title">Board checks</p>
            {checks.length === 0 ? (
              <p className="small-note">No board check problems.</p>
            ) : (
              <>
                <p className="small-note">{checkSummary}</p>
                <ul className="pcb-warning-list">
                  {checks.map((check, index) => (
                    <li
                      key={`${check.code}-${check.part_id ?? check.net_id ?? index}`}
                      className={`pcb-warning pcb-warning-${check.severity}`}
                    >
                      <span className="mono">{check.code}</span> {check.message}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        </div>
      )}

      {spec && projectId && !carrier && (
        <div className="pcb-fit">
          <div className="pcb-preview-frame">
            <img
              src={pcbFitCheckUrl(projectId, 'board', serverRevision)}
              alt={`True-scale shield layout with ${specParts.length} parts, four screw holes and the Uno sockets`}
            />
          </div>
          <p className="small-note">
            Before you order: print the fit check at 100% and lay it on your
            Uno. Clone boards can differ.
          </p>
          <div className="pcb-fit-actions">
            {(['fit-letter', 'fit-a4'] as const).map((key) => (
              <button
                key={key}
                type="button"
                className="btn pcb-download"
                disabled={blocked || busy !== null}
                title={blockedMessage ?? 'Download a true-scale page to print'}
                onClick={() => void runDownload(key)}
              >
                <span>Fit check</span>
                <span className="mono pcb-format">{key === 'fit-a4' ? 'A4' : 'Letter'}</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {spec && (
        <div className="pcb-summary">
          <dl className="pcb-facts">
            <div>
              <dt>Board size</dt>
              <dd className="mono">
                {spec.width_mm} x {spec.height_mm} mm
              </dd>
            </div>
            <div>
              <dt>Thickness</dt>
              <dd className="mono">{spec.thickness_mm} mm</dd>
            </div>
            <div>
              <dt>Template</dt>
              <dd className="mono">{spec.template}</dd>
            </div>
            <div>
              <dt>Mounting holes</dt>
              <dd className="mono">
                {specHoles.length} x{' '}
                {specHoles[0]?.diameter_mm ?? 3.2} mm
              </dd>
            </div>
          </dl>

          <div className="pcb-group">
            <p className="pcb-group-title">Headers</p>
            <ul className="pcb-list">
              {specHeaders.map((header) => (
                <li key={header.id}>
                  <span className="mono">{header.id}</span>
                  <span>{header.pin_count} pins</span>
                  <span className="pcb-meta">{header.label}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className="pcb-group">
            <p className="pcb-group-title">Parts</p>
            {specParts.length === 0 ? (
              <p className="small-note">
                {carrier ? 'No parts on the board yet.' : 'No parts on the shield yet.'}
              </p>
            ) : (
              <ul className="pcb-list">
                {specParts.map((part) => (
                  <li
                    key={part.id}
                    title={`${part.footprint}; placed at ${part.x_mm}, ${part.y_mm} mm; ${part.height_mm} mm high`}
                  >
                    <span className="mono">{part.ref}</span>
                    <span>{partValueLabel(part)}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="pcb-group">
            <p className="pcb-group-title">Nets</p>
            <p className="small-note">
              {routedNets.length} routed of {specNets.length} nets.
            </p>
            {routedNets.length > 0 && (
              <ul className="pcb-list">
                {routedNets.map((net) => (
                  <li key={net.id}>
                    <span className="mono">{net.label ?? net.id}</span>
                    <span className="pcb-meta">{net.nodes.length} pins</span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="pcb-group">
            <p className="pcb-group-title">Warnings</p>
            {specWarnings.length === 0 ? (
              <p className="small-note">No warnings.</p>
            ) : (
              <ul className="pcb-warning-list">
                {specWarnings.map((warning, index) => (
                  <li
                    key={`${warning.code}-${index}`}
                    className={`pcb-warning pcb-warning-${warning.severity}`}
                  >
                    <span className="mono">{warning.code}</span>{' '}
                    {warning.message}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}

      <div className="pcb-actions">
        <button
          type="button"
          className="btn btn-primary pcb-download"
          disabled={blocked || busy !== null}
          title={
            blockedMessage ?? 'Download the generated tscircuit TSX (no CLI needed)'
          }
          onClick={() => void runDownload('tsx')}
        >
          <span>tscircuit TSX</span>
          <span className="mono pcb-format">TSX</span>
        </button>
        {PCB_EXPORTS.map((item) => (
          <button
            key={item.key}
            type="button"
            className="btn pcb-download"
            disabled={blocked || busy !== null}
            title={
              blockedMessage ?? `Download ${item.label} from the saved project`
            }
            onClick={() => void runDownload(item.key)}
          >
            <span>{item.label}</span>
            <span className="mono pcb-format">{item.format}</span>
          </button>
        ))}
      </div>
      {busyLabel && (
        <p className="small-note pcb-busy" role="status">
          {busyLabel}
        </p>
      )}
      {error && (
        <div className="pcb-error" role="alert">
          <p className="pcb-error-title">{error}</p>
          {errorHint && <p className="pcb-hint">{errorHint}</p>}
          {detailText && <pre className="pcb-error-detail">{detailText}</pre>}
        </div>
      )}
      <p className="small-note">
        TSX download works without the tscircuit CLI.
        {carrier ? ' BOM CSV and Placement CSV work without the CLI too.' : ''} Other
        exports need tsci on the server. Downloads read the saved project.
        Kassiter did not run electrical sign-off.
      </p>

      <div className="pcb-preview-head">
        <p className="eyebrow">Routed copper</p>
        <button
          type="button"
          className="btn pcb-preview-refresh"
          disabled={
            blocked || preview.state === 'loading' || busy !== null
          }
          title={blockedMessage ?? 'Generate the PCB SVG preview'}
          onClick={() => {
            if (projectId) loadPreview(projectId);
          }}
        >
          {preview.state === 'loading'
            ? 'Generating preview...'
            : preview.state === 'idle'
              ? 'Generate preview'
              : 'Refresh preview'}
        </button>
      </div>
      {preview.state === 'loading' && (
        <p className="small-note pcb-preview-note" role="status">
          Generating PCB preview...
        </p>
      )}
      {preview.state === 'ready' && (
        <div className="pcb-preview-frame">
          <img src={preview.url} alt="Generated PCB layout preview" loading="lazy" />
        </div>
      )}
      {preview.state === 'missing' && (
        <p className="small-note pcb-preview-note">{preview.text}</p>
      )}
      {preview.state === 'error' && (
        <p className="small-note pcb-preview-note pcb-preview-error">
          {preview.text}
        </p>
      )}
      {preview.state === 'idle' && !blocked && (
        <p className="small-note pcb-preview-note">
          Preview is not generated yet.
        </p>
      )}
    </section>
  );
}
