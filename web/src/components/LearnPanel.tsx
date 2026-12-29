import { useEffect, useState } from 'react';
import '../learn.css';
import { useProject } from '../state/project';
import type { LessonId } from '../types';
import { CheckIcon } from './Icons';

type LessonMeta = {
  title: string;
  summary: string;
  complete: string;
};

const LESSON_ORDER: LessonId[] = [
  'blink-uno',
  'ohms-law',
  'series-resistors',
  'parallel-resistors',
  'led-current',
];

const LESSON_META: Record<LessonId, LessonMeta> = {
  'blink-uno': {
    title: 'Blink on Uno',
    summary: 'Wire one LED to D13 through a resistor, then power the bench.',
    complete: 'Lesson complete. The LED is lit from D13 through the resistor.',
  },
  'ohms-law': {
    title: "Ohm's law",
    summary: 'Wire one resistor from 5V to GND and compare the current with I = V / R.',
    complete: 'Lesson complete. The resistor current matches I = V / R.',
  },
  'series-resistors': {
    title: 'Series resistors',
    summary: 'Wire two resistors in series from 5V to GND and check the current through both.',
    complete: 'Lesson complete. Both resistors share one current and R total = R1 + R2.',
  },
  'parallel-resistors': {
    title: 'Parallel resistors',
    summary: 'Wire two resistors across 5V and GND and check both branches and the total current.',
    complete: 'Lesson complete. Both resistors see 5 V and their currents add.',
  },
  'led-current': {
    title: 'LED current',
    summary: 'Wire a resistor and an LED from 5V to GND and keep the LED current between 5 and 25 mA.',
    complete: 'Lesson complete. The resistor sets the LED current in the 5 to 25 mA range.',
  },
};

export function LearnPanel() {
  const project = useProject((state) => state.project);
  const circuit = useProject((state) => state.circuit);
  const circuitError = useProject((state) => state.circuitError);
  const setLesson = useProject((state) => state.setLesson);
  const [openHints, setOpenHints] = useState<Set<string>>(new Set());

  useEffect(() => {
    setOpenHints(new Set());
  }, [project?.lesson]);

  if (!project) return null;

  const activeLesson = project.lesson;
  const meta = activeLesson ? LESSON_META[activeLesson] : null;
  const liveLesson =
    activeLesson !== null && circuit?.lesson?.id === activeLesson ? circuit.lesson : null;
  const steps = liveLesson?.steps ?? [];
  const doneCount = steps.filter((step) => step.done).length;
  const activeIndex = steps.findIndex((step) => !step.done);
  const title = liveLesson?.title ?? meta?.title ?? 'Lesson';
  const summary = liveLesson?.summary ?? meta?.summary ?? '';
  const completeText = meta?.complete ?? 'Lesson complete.';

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

      {activeLesson && meta ? (
        <>
          <h2>{title}</h2>
          <p className="lede">{summary}</p>
        </>
      ) : (
        <>
          <h2>Choose a lesson</h2>
          <p className="lede">
            Pick a guided DC lesson. The bench stays free to build, and Lab mode hides the steps.
          </p>
        </>
      )}

      <div className="learn-selector" role="group" aria-label="Lesson">
        {LESSON_ORDER.map((id) => {
          const item = LESSON_META[id];
          const isActive = activeLesson === id;
          return (
            <button
              key={id}
              type="button"
              className={`learn-selector-btn${isActive ? ' is-active' : ''}`}
              aria-pressed={isActive}
              onClick={() => {
                if (isActive) return;
                setOpenHints(new Set());
                setLesson(id);
              }}
            >
              {item.title}
            </button>
          );
        })}
      </div>

      {activeLesson && meta && (
        <>
          <div className="learn-selector-reset">
            <button
              type="button"
              className="link-btn"
              onClick={() => {
                setOpenHints(new Set());
                setLesson(null);
              }}
            >
              Clear lesson
            </button>
          </div>

          {circuitError && (
            <p className="inline-error" role="status">
              {circuitError}
            </p>
          )}

          {!liveLesson && !circuitError && <p className="small-note">Checking the bench</p>}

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

              {liveLesson?.complete && (
                <p className="lesson-done" role="status">
                  {completeText}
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
        </>
      )}
    </section>
  );
}
