import { useEffect, useId, useRef, useState } from 'react';
import { buildStepsMarkdownUrl, getBuildSteps } from '../api';
import { wireColorValue } from '../state/docOps';
import { useProject } from '../state/project';
import type { BuildSteps } from '../types';
import '../build.css';

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

export function BuildPanel() {
  const project = useProject((state) => state.project);
  const serverOnline = useProject((state) => state.serverOnline);
  const saveState = useProject((state) => state.saveState);
  const flushSave = useProject((state) => state.flushSave);
  const setNotice = useProject((state) => state.setNotice);

  const [guide, setGuide] = useState<BuildSteps | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<Record<number, boolean>>({});
  const token = useRef(0);
  const headingId = useId();

  const projectId = project?.id ?? null;
  const revision = project?.revision ?? 0;

  useEffect(() => {
    token.current += 1;
    setGuide(null);
    setError(null);
    setLoading(false);
    setDone({});
  }, [projectId]);

  useEffect(() => {
    if (!projectId || projectId === 'preview-blink' || !serverOnline) return;
    if (saveState === 'conflict' || saveState === 'error') return;
    const run = ++token.current;
    setLoading(true);
    const timer = window.setTimeout(async () => {
      try {
        await flushSave();
        const current = useProject.getState().project;
        if (!current || current.id !== projectId) return;
        const result = await getBuildSteps(projectId);
        if (token.current !== run) return;
        if (useProject.getState().project?.id !== projectId) return;
        setGuide(result);
        setError(null);
      } catch (fetchError) {
        if (token.current !== run) return;
        setError(errorMessage(fetchError, 'Build steps could not be loaded.'));
      } finally {
        if (token.current === run) setLoading(false);
      }
    }, 180);
    return () => window.clearTimeout(timer);
  }, [projectId, revision, serverOnline, saveState, flushSave]);

  if (!project) return null;

  const preview = project.id === 'preview-blink';
  const blockedReason = preview
    ? 'Build steps use the saved project.'
    : !serverOnline
      ? 'Build steps need the local server.'
      : saveState === 'conflict'
        ? 'Reload the server copy before building.'
        : null;
  const current = guide && guide.project_id === project.id ? guide : null;
  const steps = current?.steps ?? [];
  const doneCount = steps.filter((step) => done[step.number]).length;
  const warnings = current?.checks.warnings ?? [];

  const toggle = (number: number) => {
    setDone((prev) => ({ ...prev, [number]: !prev[number] }));
  };

  const download = async () => {
    const ok = await flushSave();
    const latest = useProject.getState().project;
    if (!ok || !latest) {
      setNotice({
        kind: 'error',
        text:
          useProject.getState().saveState === 'conflict'
            ? 'Reload the server copy before downloading.'
            : 'The build guide needs a saved project and the local server.',
      });
      return;
    }
    const link = document.createElement('a');
    link.href = buildStepsMarkdownUrl(latest.id);
    link.download = '';
    document.body.appendChild(link);
    link.click();
    link.remove();
  };

  return (
    <section
      className="dock-section build-panel"
      aria-labelledby={headingId}
      data-testid="build-panel"
    >
      <p className="eyebrow">Build guide</p>
      <h3 id={headingId}>Build it step by step</h3>

      {blockedReason ? (
        <p className="small-note">{blockedReason}</p>
      ) : error ? (
        <p className="small-note build-error" role="alert">
          {error}
        </p>
      ) : !current ? (
        <p className="small-note">{loading ? 'Working out the steps' : 'No build steps yet.'}</p>
      ) : (
        <>
          <p className="build-meta">
            {current.board.name} · {current.counts.parts} part
            {current.counts.parts === 1 ? '' : 's'} · {current.counts.wires} wire
            {current.counts.wires === 1 ? '' : 's'} · {current.counts.steps} step
            {current.counts.steps === 1 ? '' : 's'}
          </p>

          {warnings.length === 0 ? (
            <p className="build-check is-clear" data-testid="build-check">
              Circuit check: clear.
            </p>
          ) : (
            <div className="build-check is-warn" data-testid="build-check">
              <p className="build-check-title">
                {warnings.length} check finding{warnings.length === 1 ? '' : 's'} before you build
              </p>
              <ul className="build-check-list">
                {warnings.slice(0, 4).map((warning, index) => (
                  <li key={`${warning.code}-${index}`} data-severity={warning.severity}>
                    {warning.title}
                  </li>
                ))}
              </ul>
              {warnings.length > 4 ? (
                <p className="small-note">Open Diagnostics for every finding.</p>
              ) : null}
            </div>
          )}

          {steps.length === 0 ? (
            <p className="small-note">
              Place parts and wires on the bench to get the first step.
            </p>
          ) : (
            <>
              <p className="build-progress">
                {doneCount} of {steps.length} done
              </p>
              <ol className="build-list">
                {steps.map((step) => {
                  const checked = Boolean(done[step.number]);
                  return (
                    <li
                      key={`${step.kind}-${step.number}`}
                      className={checked ? 'build-step is-done' : 'build-step'}
                      data-testid="build-step"
                      data-kind={step.kind}
                    >
                      <label className="build-step-check">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggle(step.number)}
                        />
                        <span className="build-step-body">
                          <span className="build-step-title">
                            <span className="build-step-num num">{step.number}</span>
                            {step.kind === 'wire' ? (
                              <span
                                className="build-swatch"
                                style={{ background: wireColorValue(step.color) }}
                                aria-hidden="true"
                              />
                            ) : null}
                            {step.title}
                          </span>
                          <span className="build-step-detail">{step.detail}</span>
                        </span>
                      </label>
                    </li>
                  );
                })}
              </ol>
            </>
          )}

          <div className="build-actions">
            <button
              type="button"
              className="btn"
              onClick={() => window.print()}
              disabled={steps.length === 0}
              data-testid="build-print"
            >
              Print
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => void download()}
              data-testid="build-download"
            >
              Build guide MD
            </button>
          </div>
          <p className="small-note">
            Power off while you build. Steps follow the saved project. Kassiter did not run
            electrical sign-off.
          </p>
        </>
      )}
    </section>
  );
}
