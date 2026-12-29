import { useState } from 'react';
import { useProject } from '../state/project';
import { CheckIcon } from './Icons';

export function LearnPanel() {
  const project = useProject((state) => state.project);
  const circuit = useProject((state) => state.circuit);
  const circuitError = useProject((state) => state.circuitError);
  const newProject = useProject((state) => state.newProject);
  const [openHints, setOpenHints] = useState<Set<string>>(new Set());

  if (!project) return null;

  if (project.lesson !== 'blink-uno') {
    return (
      <section className="dock-section learn-panel">
        <p className="eyebrow">Guided lesson</p>
        <h2>No lesson in this project</h2>
        <p className="lede">
          This project is a free lab bench. Start the blink lesson, or keep building and switch to
          Lab.
        </p>
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => void newProject('blink-uno')}
        >
          Start Blink on Uno
        </button>
      </section>
    );
  }

  const lesson = circuit?.lesson ?? null;
  const steps = lesson?.steps ?? [];
  const doneCount = steps.filter((step) => step.done).length;
  const activeIndex = steps.findIndex((step) => !step.done);

  const toggleHint = (id: string) => {
    setOpenHints((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  return (
    <section className="dock-section lesson-panel learn-panel">
      <p className="eyebrow">Guided lesson</p>
      <h2>Blink on Uno</h2>
      <p className="lede">Wire one LED to D13 through a resistor, then power the bench.</p>

      {circuitError && (
        <p className="inline-error" role="status">
          {circuitError}
        </p>
      )}

      {!circuit && !circuitError && <p className="small-note">Checking the bench</p>}

      {steps.length > 0 && (
        <>
          <div className="lesson-progress">
            <div
              className="lesson-progress-track"
              role="progressbar"
              aria-valuemin={0}
              aria-valuemax={steps.length}
              aria-valuenow={doneCount}
              aria-label={`${doneCount} of ${steps.length} steps done`}
            >
              <div
                className="lesson-progress-fill"
                style={{ transform: `scaleX(${doneCount / steps.length})` }}
              />
            </div>
            <span className="mono">
              {doneCount}/{steps.length}
            </span>
          </div>

          {lesson?.complete && (
            <p className="lesson-done" role="status">
              Lesson complete. The LED is lit from D13 through the resistor.
            </p>
          )}

          <ol className="lesson-steps">
            {steps.map((step, index) => {
              const isActive = index === activeIndex;
              const hintOpen = openHints.has(step.id);
              return (
                <li
                  key={step.id}
                  className={`lesson-step${step.done ? ' is-done' : ''}${isActive ? ' is-active' : ''}`}
                >
                  <div className="lesson-step-row">
                    <span className="step-dot" aria-hidden="true">
                      {step.done ? <CheckIcon /> : index + 1}
                    </span>
                    <span className="step-title">{step.title}</span>
                  </div>
                  {isActive && (
                    <div className="step-hint-row">
                      <button
                        type="button"
                        className="link-btn"
                        onClick={() => toggleHint(step.id)}
                        aria-expanded={hintOpen}
                      >
                        {hintOpen ? 'Hide hint' : 'Hint'}
                      </button>
                      {hintOpen && <p className="hint-text">{step.hint}</p>}
                    </div>
                  )}
                </li>
              );
            })}
          </ol>
        </>
      )}
    </section>
  );
}
