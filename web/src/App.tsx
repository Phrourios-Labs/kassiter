import { useEffect, useState } from 'react';
import { getHealth, type Health } from './api';
import { CameraIcon, MicIcon } from './components/Icons';
import { Mark } from './components/Mark';
import { Bench } from './scene/Bench';
import { BOARD_TEMPLATES, useProject } from './state/project';

export default function App() {
  const mode = useProject((state) => state.mode);
  const setMode = useProject((state) => state.setMode);
  const boardTemplate = useProject((state) => state.boardTemplate);
  const [health, setHealth] = useState<Health | null | undefined>(undefined);

  useEffect(() => {
    const controller = new AbortController();
    getHealth(controller.signal).then(setHealth);
    return () => controller.abort();
  }, []);

  const activeBoard =
    BOARD_TEMPLATES.find((board) => board.id === boardTemplate) ?? BOARD_TEMPLATES[0];
  const serverLabel =
    health === undefined ? 'checking' : health ? `server ok · v${health.version}` : 'preview only';

  return (
    <div className="app" data-mode={mode}>
      <header className="topbar">
        <div className="brand">
          <Mark size={24} />
          <span className="brand-name">Padstack</span>
          <span className="brand-tag">engineering lab</span>
        </div>

        <div className="mode-switch" role="group" aria-label="Workspace mode">
          {(['learn', 'lab'] as const).map((item) => (
            <button
              key={item}
              type="button"
              className={mode === item ? 'mode active' : 'mode'}
              aria-pressed={mode === item}
              onClick={() => setMode(item)}
            >
              {item === 'learn' ? 'Learn' : 'Lab'}
            </button>
          ))}
        </div>

        <div
          className={health ? 'server-pill is-live' : 'server-pill'}
          title="Local server status"
          aria-live="polite"
        >
          <span className="dot" aria-hidden="true" />
          <span className="pill-label">{serverLabel}</span>
        </div>
      </header>

      <aside className="dock dock-left" aria-label="Bench">
        <section>
          <p className="eyebrow">Phase 0 preview</p>
          <h2>Bench</h2>
          <p className="lede">
            {mode === 'learn'
              ? 'Guided projects, hints first, checks before power.'
              : 'Free build, instruments, firmware and diagnostics.'}
          </p>
        </section>

        <section>
          <h3>Board templates</h3>
          <ul className="board-list">
            {BOARD_TEMPLATES.map((board) => (
              <li
                key={board.id}
                className={board.id === boardTemplate ? 'board active' : 'board'}
              >
                <span>{board.name}</span>
                <span className="note">{board.id === boardTemplate ? 'in view' : board.note}</span>
              </li>
            ))}
          </ul>
          <p className="small-note">Only the Uno scene is built in this preview.</p>
        </section>

        <section>
          <h3>Parts and wiring</h3>
          <p className="muted">
            Parts tray, breadboard snapping and wire drawing arrive in Phase 1.
          </p>
        </section>
      </aside>

      <main className="stage">
        <div className="canvas-wrap">
          <Bench />
        </div>
        <div className="stage-meta">
          <span className="meta-chip">Preview scene</span>
          <span className="meta-hint">drag to orbit · scroll to zoom</span>
        </div>
      </main>

      <aside className="dock dock-right" aria-label="Agent">
        <section>
          <p className="eyebrow">Local agent</p>
          <h2>Not wired yet</h2>
          <p className="lede">
            The agent will read this project, look through the bench camera, mark pins on screen and
            answer by voice.
          </p>
        </section>

        <div className="agent-actions">
          <button type="button" className="agent-btn" disabled title="Camera capture arrives in Phase 1">
            <CameraIcon />
            <span>See bench</span>
            <span className="soon">Phase 1</span>
          </button>
          <button type="button" className="agent-btn" disabled title="Voice arrives in Phase 1">
            <MicIcon />
            <span>Talk</span>
            <span className="soon">Phase 1</span>
          </button>
        </div>

        <section className="agent-plan">
          <h3>Planned loop</h3>
          <ol>
            <li>See the board or photo</li>
            <li>Read the project and netlist</li>
            <li>Mark pins, probes or edits</li>
            <li>Check, then act behind approval</li>
          </ol>
        </section>

        <p className="local-note">Local only. No cloud model, no telemetry.</p>
      </aside>

      <footer className="statusbar">
        <span>Phase 0 scaffold</span>
        <span className="status-mid">
          {mode === 'learn' ? 'Learn mode' : 'Lab mode'} · {activeBoard.name}
        </span>
        <span className="mono">127.0.0.1:8768</span>
      </footer>
    </div>
  );
}
