import { useEffect, useId, useRef, useState } from 'react';
import {
  ReadinessApiError,
  fetchReadiness,
  formatCounts,
  formatTimestamp,
  severityLabel,
  statusLabel,
  type ReadinessReport,
} from '../readiness';
import { useProject } from '../state/project';
import '../readiness.css';

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

export function ReadinessPanel() {
  const project = useProject((state) => state.project);
  const serverOnline = useProject((state) => state.serverOnline);
  const saveState = useProject((state) => state.saveState);
  const flushSave = useProject((state) => state.flushSave);
  const projectId = project?.id ?? null;

  const [report, setReport] = useState<ReadinessReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const runToken = useRef(0);
  const headingId = useId();

  useEffect(() => {
    runToken.current += 1;
    setReport(null);
    setError(null);
    setLoading(false);
  }, [projectId]);

  if (!project) return null;

  const preview = project.id === 'preview-blink';
  const blockedReason = preview
    ? 'Build review needs a saved project'
    : !serverOnline
      ? 'Build review needs the local server'
      : saveState === 'conflict'
        ? 'Reload the server copy before running the review'
        : null;
  const blocked = blockedReason !== null;
  const disabled = blocked || loading;
  const currentReport = report && report.project_id === project.id ? report : null;

  const handleRun = async () => {
    if (disabled) return;
    setError(null);
    setLoading(true);
    const token = ++runToken.current;
    try {
      const saved = await flushSave();
      if (runToken.current !== token) return;
      if (!saved) {
        setError(
          useProject.getState().saveState === 'conflict'
            ? 'Reload the server copy before running the review.'
            : 'The review needs a saved project and the local server.',
        );
        return;
      }
      const current = useProject.getState().project;
      if (!current) return;
      const result = await fetchReadiness(current.id);
      if (runToken.current !== token) return;
      if (useProject.getState().project?.id !== current.id) return;
      setReport(result);
    } catch (runError) {
      if (runToken.current !== token) return;
      if (runError instanceof ReadinessApiError && runError.status === 404) {
        setError('Project not found on the server.');
      } else {
        setError(errorMessage(runError, 'Build review failed.'));
      }
    } finally {
      if (runToken.current === token) setLoading(false);
    }
  };

  return (
    <section
      className="dock-section readiness-panel"
      aria-labelledby={headingId}
      aria-busy={loading}
    >
      <p className="eyebrow">Readiness</p>
      <h3 id={headingId}>Build review</h3>
      <p className="lede">Checks circuit, firmware compile, casing fit and print report.</p>

      {blockedReason && <p className="small-note">{blockedReason}.</p>}

      <div className="readiness-actions">
        <button
          type="button"
          className="btn btn-primary readiness-run"
          disabled={disabled}
          title={blockedReason ?? 'Check the saved project before building'}
          onClick={() => void handleRun()}
        >
          {loading ? 'Running build review' : 'Run build review'}
        </button>
      </div>

      {loading && (
        <p className="small-note" role="status">
          Running build review. Compiling the sketch can take a second.
        </p>
      )}
      {error && (
        <p className="inline-error" role="alert">
          {error}
        </p>
      )}

      {!loading && !error && !currentReport && (
        <div className="readiness-empty">
          <p className="readiness-empty-title">No build review yet</p>
          <p className="small-note">
            Run the review to check the saved project. It reads the saved project and does not test
            live simulation or hardware.
          </p>
        </div>
      )}

      {currentReport && (
        <>
          <div className="readiness-summary" role="status" aria-live="polite">
            <div className="readiness-summary-head">
              <span className={`readiness-chip readiness-${currentReport.status}`}>
                {statusLabel(currentReport.status)}
              </span>
              <span className="readiness-counts">{formatCounts(currentReport.counts)}</span>
            </div>
            <p className="readiness-meta">
              Revision {currentReport.revision ?? 'n/a'}, generated{' '}
              {formatTimestamp(currentReport.generated_at)}.
            </p>
          </div>

          <ul className="readiness-checks">
            {currentReport.checks.map((check) => (
              <li key={check.id} className={`readiness-check readiness-check-${check.severity}`}>
                <div className="readiness-check-head">
                  <span
                    className={`readiness-dot readiness-dot-${check.severity}`}
                    aria-hidden="true"
                  />
                  <span className={`readiness-severity readiness-severity-${check.severity}`}>
                    {severityLabel(check.severity)}
                  </span>
                  <span className="readiness-check-title">{check.title}</span>
                </div>
                <p className="readiness-check-message">{check.message}</p>
                {check.suggestion && (
                  <p className="readiness-check-suggestion">
                    <span className="readiness-suggestion-label">Next step</span>
                    <span>{check.suggestion}</span>
                  </p>
                )}
                {check.detail && (
                  <details className="readiness-details">
                    <summary>Details</summary>
                    <pre className="readiness-detail-text mono" tabIndex={0}>
                      {check.detail}
                    </pre>
                  </details>
                )}
              </li>
            ))}
          </ul>

          {currentReport.notes.length > 0 && (
            <ul className="readiness-notes">
              {currentReport.notes.map((note, index) => (
                <li key={index}>{note}</li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}
