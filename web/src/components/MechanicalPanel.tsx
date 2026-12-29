import { useEffect, useId, useRef, useState } from 'react';
import {
  MAX_CASING_BYTES,
  MechanicalApiError,
  enclosureDownloadUrl,
  formatDimensions,
  formatMm,
  formatNumber,
  formatTimestamp,
  getMechanical,
  importCasingPackage,
  purposeLabel,
  runMechanicalReview,
  severityLabel,
  type MechanicalProjectPayload,
  type MechanicalResponse,
  type StoredCasing,
} from '../mechanical';
import { useProject } from '../state/project';
import type { ProjectDoc } from '../types';
import '../mechanical.css';

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

export function MechanicalPanel() {
  const project = useProject((state) => state.project);
  const serverOnline = useProject((state) => state.serverOnline);
  const saveState = useProject((state) => state.saveState);
  const flushSave = useProject((state) => state.flushSave);
  const setNotice = useProject((state) => state.setNotice);
  const projectId = project?.id ?? null;

  const [data, setData] = useState<MechanicalResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [importing, setImporting] = useState(false);
  const [reviewing, setReviewing] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [statusNote, setStatusNote] = useState<string | null>(null);
  const loadToken = useRef(0);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const headingId = useId();

  useEffect(() => {
    const token = ++loadToken.current;
    setData(null);
    setLoadError(null);
    setActionError(null);
    setStatusNote(null);
    setImporting(false);
    setReviewing(false);
    if (!projectId || !serverOnline || projectId === 'preview-blink') {
      setLoading(false);
      return;
    }
    setLoading(true);
    getMechanical(projectId)
      .then((result) => {
        if (loadToken.current !== token) return;
        setData(result);
      })
      .catch((error) => {
        if (loadToken.current !== token) return;
        setLoadError(errorMessage(error, 'Could not load enclosure details.'));
      })
      .finally(() => {
        if (loadToken.current === token) setLoading(false);
      });
    return () => {
      loadToken.current += 1;
    };
  }, [projectId, serverOnline]);

  if (!project) return null;

  const preview = project.id === 'preview-blink';
  const blockedReason = preview
    ? 'Enclosure needs a saved project'
    : !serverOnline
      ? 'Enclosure needs the local server'
      : saveState === 'conflict'
        ? 'Reload the server copy before changing the enclosure'
        : null;
  const blocked = blockedReason !== null;
  const busy = importing || reviewing;
  const currentData = data && data.project_id === project.id ? data : null;
  const board = currentData?.board ?? null;
  const enclosure = currentData?.enclosure ?? null;
  const casing = currentData?.casing ?? null;
  const review = casing?.review ?? null;
  const findings = review ? review.checks.filter((check) => check.severity !== 'ok') : [];
  const printReport = casing?.package?.print_report ?? null;
  const printIssues = printReport?.issues ?? [];

  const handleDownload = async () => {
    if (busy || blocked) return;
    setActionError(null);
    setStatusNote(null);
    const ok = await flushSave();
    if (!ok) {
      setActionError(
        useProject.getState().saveState === 'conflict'
          ? 'Reload the server copy before downloading the case.'
          : 'Download needs a saved project and the local server.',
      );
      return;
    }
    const current = useProject.getState().project;
    if (!current) return;
    const link = document.createElement('a');
    link.href = enclosureDownloadUrl(current.id);
    link.download = '';
    document.body.appendChild(link);
    link.click();
    link.remove();
    setStatusNote('Case JSON downloaded. Open it in Replicator, then import the casing package here.');
  };

  const applyProject = (payload: MechanicalProjectPayload, reviewStatus?: string) => {
    const doc = payload as unknown as ProjectDoc;
    useProject.setState({
      project: doc,
      serverRevision: doc.revision,
      saveState: 'saved',
      saveError: null,
      conflictProject: null,
    });
    const record = (payload as { mechanical?: StoredCasing }).mechanical;
    setData((current) => {
      if (!current) return current;
      return {
        ...current,
        revision: doc.revision,
        casing: record ?? current.casing,
      };
    });
    if (reviewStatus) {
      setNotice({
        kind: reviewStatus === 'error' ? 'error' : 'good',
        text: `Casing review: ${severityLabel(reviewStatus)}.`,
      });
    }
  };

  const handleImportFile = async (file: File | null) => {
    if (!file || busy || blocked) return;
    setActionError(null);
    setStatusNote(null);
    if (file.size > MAX_CASING_BYTES) {
      setActionError('Casing package is larger than 1 MiB.');
      return;
    }
    setImporting(true);
    try {
      const saved = await flushSave();
      if (!saved) {
        setActionError(
          useProject.getState().saveState === 'conflict'
            ? 'Reload the server copy before importing a casing package.'
            : 'Import needs a saved project and the local server.',
        );
        return;
      }
      const current = useProject.getState().project;
      if (!current) return;
      const result = await importCasingPackage(current.id, file, current.revision);
      if (useProject.getState().project?.id !== current.id) return;
      applyProject(result.project, result.review.status);
      setStatusNote(`Casing package imported. Review status: ${severityLabel(result.review.status)}.`);
    } catch (error) {
      if (error instanceof MechanicalApiError && error.status === 409) {
        setActionError('This project changed on the server. Reload the server copy and import again.');
      } else if (error instanceof MechanicalApiError && error.status === 404) {
        setActionError('Project not found on the server.');
      } else if (error instanceof MechanicalApiError && error.status === 413) {
        setActionError('Casing package is larger than 1 MiB.');
      } else {
        setActionError(errorMessage(error, 'Casing import failed.'));
      }
    } finally {
      setImporting(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleReview = async () => {
    if (busy || blocked || !casing) return;
    setActionError(null);
    setStatusNote(null);
    setReviewing(true);
    try {
      const saved = await flushSave();
      if (!saved) {
        setActionError(
          useProject.getState().saveState === 'conflict'
            ? 'Reload the server copy before running the review.'
            : 'Review needs a saved project and the local server.',
        );
        return;
      }
      const current = useProject.getState().project;
      if (!current) return;
      const result = await runMechanicalReview(current.id, current.revision);
      if (useProject.getState().project?.id !== current.id) return;
      applyProject(result.project);
      setStatusNote(`Review updated: ${severityLabel(result.review.status)}.`);
    } catch (error) {
      if (error instanceof MechanicalApiError && error.status === 404) {
        setActionError('No casing package is stored yet. Import one first.');
      } else if (error instanceof MechanicalApiError && error.status === 409) {
        setActionError('This project changed on the server. Reload the server copy and run the review again.');
      } else {
        setActionError(errorMessage(error, 'Review failed.'));
      }
    } finally {
      setReviewing(false);
    }
  };

  const mountX = board && board.mounting_holes.length > 0
    ? Math.max(...board.mounting_holes.map((hole) => Math.abs(hole.x_mm)))
    : null;
  const mountY = board && board.mounting_holes.length > 0
    ? Math.max(...board.mounting_holes.map((hole) => Math.abs(hole.y_mm)))
    : null;
  const holeDiameter = board?.mounting_holes[0]?.diameter_mm ?? null;

  return (
    <section
      className="dock-section mechanical-panel"
      aria-labelledby={headingId}
      aria-busy={loading || busy}
    >
      <p className="eyebrow">Enclosure</p>
      <h3 id={headingId}>Mechanical</h3>

      {blockedReason && <p className="small-note">{blockedReason}.</p>}
      {loading && !currentData && (
        <p className="small-note" role="status">
          Loading board and enclosure details
        </p>
      )}
      {loadError && (
        <p className="inline-error" role="alert">
          {loadError}
        </p>
      )}

      {board && enclosure && (
        <>
          <div className="mech-card">
            <div className="mech-card-head">
              <span className="mech-card-title">Board</span>
              <span className="mech-meta mono">{board.template}</span>
            </div>
            <p className="mech-dim mono">
              {formatNumber(board.width_mm)} x {formatNumber(board.depth_mm)} x{' '}
              {formatNumber(board.thickness_mm)} mm
            </p>
            <p className="small-note">
              {board.name} with {board.mounting_holes.length} M3 mounting holes
              {mountX !== null && mountY !== null && holeDiameter !== null
                ? ` at +/-${formatNumber(mountX)} / +/-${formatNumber(mountY)} mm, ${formatMm(holeDiameter)} diameter`
                : ''}
              . Part allowance {formatMm(board.part_allowance_mm)} above board (
              {board.part_allowance_source === 'default' ? 'conservative default' : 'from project parts'}).
            </p>
            <ul className="mech-list">
              {board.ports.map((port) => (
                <li key={port.id}>
                  <span>{port.label}</span>
                  <span className="mech-list-meta mono">
                    {purposeLabel(port.purpose)} / {port.face} / {formatMm(port.width_mm)} x{' '}
                    {formatMm(port.height_mm)}
                  </span>
                </li>
              ))}
            </ul>
          </div>

          <div className="mech-card">
            <div className="mech-card-head">
              <span className="mech-card-title">Generated case</span>
              <span className="mech-meta mono">mm</span>
            </div>
            <p className="mech-dim mono">{formatDimensions(enclosure.outer)} outer</p>
            <p className="small-note">
              Cavity {formatDimensions(enclosure.inner)}. Wall {formatMm(enclosure.wall_mm)},
              floor {formatMm(enclosure.floor_mm)}, lid {formatMm(enclosure.lid_mm)}.{' '}
              {enclosure.standoffs.length} standoffs and {enclosure.openings.length} port openings.
            </p>
            <ul className="mech-list">
              {enclosure.openings.map((opening) => (
                <li key={opening.id}>
                  <span>{opening.label}</span>
                  <span className="mech-list-meta mono">
                    {purposeLabel(opening.purpose)} / {opening.face} / u{' '}
                    {formatNumber(opening.center_u_mm)} v {formatNumber(opening.center_v_mm)} mm
                  </span>
                </li>
              ))}
            </ul>
          </div>

          <div className="mech-actions">
            <button
              type="button"
              className="btn btn-primary mech-action"
              disabled={blocked || busy}
              title={blockedReason ?? 'Download the generated Replicator BuildProgram'}
              onClick={() => void handleDownload()}
            >
              Download Replicator case (.json)
            </button>
            <label
              className={`btn mech-file-label${blocked || busy ? ' mech-disabled' : ''}`}
              aria-disabled={blocked || busy}
            >
              <span>{importing ? 'Importing casing package' : 'Import casing package'}</span>
              <input
                ref={fileInputRef}
                className="mech-file-input"
                type="file"
                accept=".json,application/json"
                disabled={blocked || busy}
                aria-label="Import casing package JSON"
                onChange={(event) => {
                  const file = event.target.files?.[0] ?? null;
                  void handleImportFile(file);
                }}
              />
            </label>
            <button
              type="button"
              className="btn mech-action"
              disabled={blocked || busy || !casing}
              title={
                !casing
                  ? 'Import a casing package first'
                  : (blockedReason ?? 'Recompute the fit review against the current board')
              }
              onClick={() => void handleReview()}
            >
              {reviewing ? 'Running review' : 'Run review'}
            </button>
          </div>
        </>
      )}

      {actionError && (
        <p className="inline-error" role="alert">
          {actionError}
        </p>
      )}
      {statusNote && (
        <p className="small-note" role="status">
          {statusNote}
        </p>
      )}
      {(importing || reviewing) && (
        <p className="small-note" role="status">
          {importing ? 'Importing casing package' : 'Running fit review'}
        </p>
      )}

      {!loading && !loadError && currentData && !casing && (
        <div className="mech-empty">
          <p className="mech-empty-title">No casing package yet</p>
          <p className="small-note">
            Download the Replicator case, open the JSON in Replicator, run its checks and print
            it, then import the casing package here. The review compares the casing dimensions,
            standoffs, openings and print report with this board.
          </p>
        </div>
      )}

      {casing && review && (
        <div className="mech-card mech-casing">
          <div className="mech-card-head">
            <span className="mech-card-title">Imported casing</span>
            <span className={`mech-chip mech-${review.status}`}>{severityLabel(review.status)}</span>
          </div>
          <p className="small-note">
            Imported {formatTimestamp(casing.imported_at)} from {casing.package.source.tool}{' '}
            {casing.package.source.version}. Captured {formatTimestamp(casing.package.captured_at)}.
          </p>
          <p className="mech-dim mono">
            {formatDimensions(casing.package.enclosure.outer)} outer
          </p>
          <p className="small-note">
            Cavity {formatDimensions(casing.package.enclosure.inner)}. Wall{' '}
            {formatMm(casing.package.enclosure.wall_mm)}, floor{' '}
            {formatMm(casing.package.enclosure.floor_mm)}, lid{' '}
            {formatMm(casing.package.enclosure.lid_mm)}. {casing.package.enclosure.standoffs.length}{' '}
            standoffs and {casing.package.enclosure.openings.length} openings.
          </p>
          <p className="small-note mech-meta">
            Board fingerprint{' '}
            <span className="mono">{casing.package.board.fingerprint.slice(0, 16)}</span>
          </p>

          <div className="mech-block">
            <span className="mech-subhead">Standoffs</span>
            <ul className="mech-list">
              {casing.package.enclosure.standoffs.map((standoff) => (
                <li key={standoff.id}>
                  <span className="mono">{standoff.id}</span>
                  <span className="mech-list-meta mono">
                    {formatMm(standoff.x_mm)} / {formatMm(standoff.y_mm)}, {formatMm(standoff.height_mm)}{' '}
                    tall, {formatMm(standoff.hole_diameter_mm)} hole
                  </span>
                </li>
              ))}
            </ul>
          </div>

          <div className="mech-block">
            <span className="mech-subhead">Openings</span>
            <ul className="mech-list">
              {casing.package.enclosure.openings.map((opening) => (
                <li key={opening.id}>
                  <span>{opening.label}</span>
                  <span className="mech-list-meta mono">
                    {purposeLabel(opening.purpose)} / {opening.face} / u{' '}
                    {formatNumber(opening.center_u_mm)} v {formatNumber(opening.center_v_mm)} mm
                  </span>
                </li>
              ))}
            </ul>
          </div>

          <div className="mech-block">
            <span className="mech-subhead">Print report</span>
            {printReport ? (
              <>
                <p className="small-note">
                  {printReport.ok ? 'Print report passed' : 'Print report has blocking issues'}.
                  Minimum wall {formatMm(printReport.wall_min_mm)}, overhang area{' '}
                  {formatNumber(printReport.overhang_mm2, 1)} mm2, smallest feature{' '}
                  {formatMm(printReport.feature_mm)}.{' '}
                  {printIssues.length === 1 ? '1 print issue' : `${printIssues.length} print issues`}.
                </p>
                {printIssues.length > 0 && (
                  <ul className="mech-findings">
                    {printIssues.map((issue, index) => (
                      <li key={`${issue.kind}-${index}`} className="mech-finding mech-finding-warn">
                        <div className="mech-finding-head">
                          <span className="mech-chip mech-warn">{issue.severity}</span>
                          <span className="mech-finding-title">{issue.kind}</span>
                        </div>
                        <p className="mech-finding-message">{issue.message}</p>
                      </li>
                    ))}
                  </ul>
                )}
              </>
            ) : (
              <p className="small-note">
                No print report in this package. Import a package with a print report to check
                printability.
              </p>
            )}
          </div>

          <div className="mech-block">
            <span className="mech-subhead">Fit review</span>
            <p className="small-note">
              {review.summary.ok} pass, {review.summary.warn} warn, {review.summary.error} error.
            </p>
            {findings.length === 0 ? (
              <p className="small-note mech-all-ok">All checks passed.</p>
            ) : (
              <ul className="mech-findings">
                {findings.map((check) => (
                  <li key={check.id} className={`mech-finding mech-finding-${check.severity}`}>
                    <div className="mech-finding-head">
                      <span className={`mech-chip mech-${check.severity}`}>
                        {severityLabel(check.severity)}
                      </span>
                      <span className="mech-finding-title">{check.title}</span>
                    </div>
                    <p className="mech-finding-message">{check.message}</p>
                    {check.suggestion && (
                      <p className="mech-finding-suggestion">{check.suggestion}</p>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {review.notes.length > 0 && (
              <ul className="mech-notes">
                {review.notes.map((note, index) => (
                  <li key={index}>{note}</li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}

      <p className="small-note mech-footer">
        Model checks cannot replace a test print or a physical fit check.
      </p>
    </section>
  );
}
